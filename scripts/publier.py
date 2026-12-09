"""Publie un preset validé : lit le formulaire de l'issue (variables d'environnement ISSUE_BODY, ISSUE_NUMBER),
télécharge le .zip joint, vérifie que c'est bien un preset Lucent et rien d'autre, puis l'ajoute :
  presets/<id>.lucent, thumbs/<id>.jpg et une entrée dans index.json (les plus récents en premier).
Les logos d'applis sont retirés (ce sont ceux des marques : la galerie ne les republie pas).
Écrit dans GITHUB_OUTPUT : id (vide si refusé) et message (la réponse postée sur l'issue)."""
import io, json, os, re, sys, unicodedata, urllib.request, zipfile
from datetime import date
from PIL import Image

MAX = 64 << 20
ALLOWED = re.compile(r'^(preset\.json|wallpaper\.jpg|thumb\.jpg|logos/\d{1,3}\.png)$')


def out(id_, message):
    with open(os.environ.get('GITHUB_OUTPUT', os.devnull), 'a', encoding='utf-8') as f:
        f.write('id=%s\n' % id_)
        f.write('message<<FIN\n%s\nFIN\n' % message)
    print(id_ or '(refusé)', '-', message)


def refuse(why):
    out('', 'Not added to the gallery: ' + why)
    sys.exit(0)


def field(body, label):
    m = re.search(r'^###\s*' + re.escape(label) + r'\s*$\s*(.*?)(?=^###\s|\Z)', body, re.M | re.S)
    v = (m.group(1).strip() if m else '')
    return '' if v == '_No response_' else v


body = os.environ.get('ISSUE_BODY', '').replace('\r\n', '\n')
name = re.sub(r'\s+', ' ', field(body, 'Preset name'))[:60].strip()
author = re.sub(r'\s+', ' ', field(body, 'Your name or nickname'))[:40].strip()
if not name:
    refuse('the preset has no name.')

urls = re.findall(r'https://github\.com/(?:user-attachments/files|[\w.-]+/[\w.-]+/files)/\d+/[^\s)\]"]+\.zip', field(body, 'Preset file'))
if len(urls) != 1:
    refuse('attach exactly one .zip file (your preset).')

req = urllib.request.Request(urls[0], headers={'User-Agent': 'lucent-gallery', 'Authorization': 'Bearer ' + os.environ.get('GH_TOKEN', '')})
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read(MAX + 1)
except Exception as e:
    refuse('the file could not be downloaded (%s).' % e)
if len(data) > MAX:
    refuse('the file is larger than 64 MB.')

# un preset Lucent et rien d'autre : preset.json valide, des images qui sont bien des images
try:
    z = zipfile.ZipFile(io.BytesIO(data))
except zipfile.BadZipFile:
    refuse('this is not a Lucent preset.')
names = [i.filename for i in z.infolist() if not i.is_dir()]
bad = [n for n in names if not ALLOWED.match(n)]
if bad:
    refuse('unexpected files in the preset: ' + ', '.join(bad[:5]))
if 'preset.json' not in names or sum(i.file_size for i in z.infolist()) > 4 * MAX:
    refuse('this is not a Lucent preset.')
try:
    meta = json.loads(z.read('preset.json').decode('utf-8'))
    assert isinstance(meta, dict) and 'lucent' in meta
except Exception:
    refuse('its preset.json is not valid.')
for n in names:
    if n.endswith(('.jpg', '.png')):
        try:
            Image.open(io.BytesIO(z.read(n))).verify()
        except Exception:
            refuse(n + ' is not a valid image.')
apps = 0
for c in ((meta.get('config') or {}).get('categories') or []):
    apps += len(c.get('apps') or []) if isinstance(c, dict) else 0

# l'aperçu : celui du preset, sinon son fond, en 480 x 270
src = 'thumb.jpg' if 'thumb.jpg' in names else ('wallpaper.jpg' if 'wallpaper.jpg' in names else None)
if src is None:
    refuse('the preset has no preview or background.')
im = Image.open(io.BytesIO(z.read(src))).convert('RGB')
k = max(480 / im.width, 270 / im.height)
im = im.resize((max(480, round(im.width * k)), max(270, round(im.height * k))), Image.LANCZOS)
l, t = (im.width - 480) // 2, (im.height - 270) // 2
im = im.crop((l, t, l + 480, t + 270))

# l'identifiant : le nom sans accents ni espaces, unique
base = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
base = re.sub(r'[^a-z0-9]+', '-', base).strip('-')[:48] or 'preset'
index = json.load(open('index.json', encoding='utf-8'))
taken = {p['id'] for p in index}
id_, n = base, 2
while id_ in taken:
    id_ = '%s-%d' % (base, n); n += 1

os.makedirs('presets', exist_ok=True); os.makedirs('thumbs', exist_ok=True)
meta['name'] = name   # le nom choisi dans le formulaire
for c in ((meta.get('config') or {}).get('categories') or []):
    for a in (c.get('apps') or []) if isinstance(c, dict) else []:
        if isinstance(a, dict): a.pop('image', None); a.pop('logo', None)
with zipfile.ZipFile('presets/%s.lucent' % id_, 'w', zipfile.ZIP_DEFLATED) as o:
    for n_ in names:
        if n_.startswith('logos/'): continue
        o.writestr(n_, json.dumps(meta, ensure_ascii=False).encode('utf-8') if n_ == 'preset.json' else z.read(n_))
im.save('thumbs/%s.jpg' % id_, 'JPEG', quality=85)
index.insert(0, {'id': id_, 'name': name, 'author': author, 'apps': apps, 'added': date.today().isoformat(),
                 'issue': int(os.environ.get('ISSUE_NUMBER', '0') or 0)})
with open('index.json', 'w', encoding='utf-8', newline='\n') as f:
    json.dump(index, f, ensure_ascii=False, indent=1)
    f.write('\n')
out(id_, 'Added to the gallery as **%s**. Thank you! It shows up in Lucent within a few minutes.' % name)
