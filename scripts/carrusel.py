#!/usr/bin/env python3
"""v25 · Carrusel d'Instagram amb les fotos que el Jaime envia al bot de Telegram.

Com funciona (des del xat privat amb el bot, només els TELEGRAM_ADMIN):
  1. Envia-li les fotos (millor com a «Fitxer», sense comprimir; també valen com a foto normal).
  2. Escriu  /carrusel            → et torna les imatges 1080×1350 amb el marc del club, a punt per a Instagram.
     o       /carrusel Títol que vulguis   → amb aquest títol a la portada (si no, el de l'última competició).
  3. /esborra  → descarta les fotos pendents.   /ajuda → recorda com va.

Les fotos surten netes, com les publica el club (sense marcs ni textos), retallades a 4:5 (1080×1350) sense tallar caps;
l'última imatge és el resum de la competició (si n'hi ha una d'acabada fa com a molt 3 dies). Màxim 10 imatges.
L'actualitza.py crida revisa() a cada volta (cada 30-60 s).

Prova a mà:  python3 scripts/carrusel.py --prova foto1.jpg foto2.jpg   → fa les imatges a ~/carrusel-prova/ sense Telegram
"""
import datetime as dt
import io
import json
import os
import sys
import time
import urllib.request

import telegram

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASA = telegram.CASA
ESTAT = os.path.join(CASA, '.cnn-carrusel.json')
W, H = 1080, 1350
GROC, NEGRE = (255, 204, 0), (17, 17, 17)
MAX_FOTOS = 9
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf'


def _F(mida, negreta=True):
    from PIL import ImageFont
    return ImageFont.truetype(FONT.format('-Bold' if negreta else ''), mida)


def _load():
    try:
        return json.load(open(ESTAT, encoding='utf-8'))
    except Exception:
        return {'offset': 0, 'fotos': []}


def _save(e):
    tmp = ESTAT + '.tmp'
    json.dump(e, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
    os.replace(tmp, ESTAT)


# ---------- dibuix ----------
def _retalla(im):
    """Omple 1080×1350 (4:5). En vertical deixa una mica més de dalt (caps) que de baix."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(im).convert('RGB')
    r = W / H
    w, h = im.size
    if w / h > r:                                   # massa ample: talla els costats
        nw = round(h * r)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:                                           # massa alta: talla més per baix
        nh = round(w / r)
        y0 = round((h - nh) * 0.35)
        im = im.crop((0, y0, w, y0 + nh))
    return im.resize((W, H), Image.LANCZOS)


def _degradat(im, des_de, opac):
    from PIL import Image
    alt = H - des_de
    m = Image.linear_gradient('L').resize((W, alt)).point(lambda v: int(v * opac))
    negre = Image.new('RGB', (W, alt), (0, 0, 0))
    im.paste(negre, (0, des_de), m)


def _ajusta(g, text, font, ample):
    paraules, linies, ara = text.split(), [], ''
    for p in paraules:
        pr = (ara + ' ' + p).strip()
        if g.textlength(pr, font=font) > ample and ara:
            linies.append(ara)
            ara = p
        else:
            ara = pr
    return linies + ([ara] if ara else [])


def _logo(mida):
    from PIL import Image
    try:
        e = Image.open(os.path.join(ROOT, 'icones', 'logo-cap.png')).convert('RGBA')
        e.thumbnail((mida, mida))
        return e
    except Exception:
        return None


def portada(foto, titol, sub):
    from PIL import ImageDraw
    im = _retalla(foto)
    _degradat(im, int(H * 0.42), 0.88)
    g = ImageDraw.Draw(im)
    g.rectangle([0, 0, W, 16], fill=GROC)
    lg = _logo(170)
    if lg:
        im.paste(lg, (W - 50 - lg.width, 50), lg)
    f = _F(76)
    linies = _ajusta(g, titol.upper(), f, W - 120)[:4]
    y = H - 120 - 92 * len(linies) - 60
    for li in linies:
        g.text((60, y), li, font=f, fill='white')
        y += 92
    g.text((60, y + 14), sub, font=_F(36, False), fill=GROC)
    g.rectangle([0, H - 22, W, H], fill=GROC)
    return im


def foto_marc(foto, titol, sub, n, tot):
    from PIL import ImageDraw
    im = _retalla(foto)
    _degradat(im, H - 300, 0.85)
    g = ImageDraw.Draw(im)
    lg = _logo(120)
    x = 50
    if lg:
        im.paste(lg, (50, H - 40 - lg.height), lg)
        x = 50 + lg.width + 26
    f = _F(34)
    linies = _ajusta(g, titol, f, W - x - 60)[:2]
    y = H - 46 - 44 * len(linies) - 42
    for li in linies:
        g.text((x, y), li, font=f, fill='white')
        y += 44
    g.text((x, y + 4), sub, font=_F(28, False), fill=GROC)
    g.rounded_rectangle([W - 120, 40, W - 40, 84], 22, fill=(0, 0, 0))
    g.text((W - 80, 62), f'{n}/{tot}', font=_F(24), fill=GROC, anchor='mm')
    g.rectangle([0, H - 14, W, H], fill=GROC)
    return im


# ---------- competició de context ----------
def _competicio(titol_usuari=''):
    """(titol, subtítol, comp, res) de l'última competició acabada fa com a molt 3 dies (o la d'avui)."""
    cfg = telegram._load(os.path.join(ROOT, 'config.json'), {})
    avui = dt.date.today()
    millor = None
    for c in cfg.get('competicions', []):
        fi = c.get('fi') or c.get('inici')
        if not fi:
            continue
        d = dt.date.fromisoformat(fi)
        if not (avui - dt.timedelta(days=3) <= d <= avui):
            continue
        res = telegram._load(os.path.join(ROOT, 'dades', c['id'], 'resultats.json'), {})
        if res.get('events') and (millor is None or d > millor[0]):
            millor = (d, c, res)
    club = cfg.get('club', {})
    if millor:
        _, c, res = millor
        dies = sorted({x for x in [c.get('inici'), c.get('fi')] if x})
        sub = ' · '.join(x for x in [c.get('lloc') or res.get('meet', {}).get('place', ''), telegram._dates_txt(dies)] if x)
        return (titol_usuari or res.get('meet', {}).get('name') or c.get('nom', '')), sub, c, res, club
    return (titol_usuari or 'CN Navàs'), telegram._dates_txt([avui.isoformat()]), None, None, club


def fes_carrusel(fotos, titol_usuari=''):
    """fotos: llista d'imatges PIL → llista de rutes PNG/JPG a punt per enviar."""
    titol, sub, c, res, club = _competicio(titol_usuari)
    carpeta = os.path.join(CASA, '.cnn-carrusel')
    os.makedirs(carpeta, exist_ok=True)
    for f in os.listdir(carpeta):
        os.remove(os.path.join(carpeta, f))
    fotos = fotos[:MAX_FOTOS]
    resum = c is not None
    tot = len(fotos) + (1 if resum else 0)
    sortides = []
    for i, f in enumerate(fotos):
        im = _retalla(f)                            # v25b: com fa el club, foto neta sense res al damunt
        p = os.path.join(carpeta, f'{i + 1:02d}.jpg')
        im.save(p, quality=95)
        sortides.append(p)
    if resum:
        try:
            telegram.SENSE[:] = telegram._sense_anunci()
            sortides.append(telegram.imatge_instagram(c, res, club, os.path.join(carpeta, f'{tot:02d}.png')))
        except Exception as e:
            print('  ! carrusel resum', e)
    return sortides


# ---------- Telegram ----------
def _baixa(file_id):
    from PIL import Image
    r = telegram._api('getFile', {'file_id': file_id}) or {}
    cami = (r.get('result') or {}).get('file_path')
    if not cami:
        return None
    tok = telegram._llegeix_env()['TELEGRAM_TOKEN']
    with urllib.request.urlopen(f'https://api.telegram.org/file/bot{tok}/{cami}', timeout=60) as u:
        return Image.open(io.BytesIO(u.read()))


def _album(xat, fitxers, peu):
    """sendMediaGroup amb fitxers locals (fins a 10)."""
    tok = telegram._llegeix_env().get('TELEGRAM_TOKEN')
    b = '----cnn' + os.urandom(6).hex()
    media = [{'type': 'photo', 'media': f'attach://f{i}'} for i in range(len(fitxers))]
    media[0]['caption'] = peu
    cos = b''
    for k, v in {'chat_id': str(xat), 'media': json.dumps(media, ensure_ascii=False)}.items():
        cos += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for i, f in enumerate(fitxers):
        tipus = 'image/png' if f.endswith('.png') else 'image/jpeg'
        cos += f'--{b}\r\nContent-Disposition: form-data; name="f{i}"; filename="{os.path.basename(f)}"\r\nContent-Type: {tipus}\r\n\r\n'.encode()
        cos += open(f, 'rb').read() + b'\r\n'
    cos += f'--{b}--\r\n'.encode()
    req = urllib.request.Request(f'https://api.telegram.org/bot{tok}/sendMediaGroup', cos, {'Content-Type': 'multipart/form-data; boundary=' + b})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode()).get('ok')


def _diu(xat, text):
    telegram._api('sendMessage', {'chat_id': xat, 'text': text})


AJUDA = ('📸 Carrusel per a Instagram\n'
         '1. Envia\'m les fotos (millor com a «Fitxer», sense comprimir). Fins a 9.\n'
         '2. Escriu /carrusel.\n'
         'Et torno les fotos retallades per a Instagram (4:5) i, al final, el resum de la competició.\n'
         '/esborra per començar de nou.')


def revisa():
    env = telegram._llegeix_env()
    if not env.get('TELEGRAM_TOKEN') or not env.get('TELEGRAM_ADMIN'):
        return
    admins = {x.strip() for x in env['TELEGRAM_ADMIN'].split(',') if x.strip()}
    e = _load()
    r = telegram._api('getUpdates', {'offset': e.get('offset', 0), 'timeout': 0, 'allowed_updates': '["message"]'}) or {}
    noves = {}
    ordres = []
    for u in r.get('result', []):
        e['offset'] = u['update_id'] + 1
        m = u.get('message') or {}
        xat = str((m.get('chat') or {}).get('id', ''))
        if (m.get('chat') or {}).get('type') != 'private':
            continue
        if xat not in admins:                       # per a «telegram.py --soc-jo» (afegir la Ilona, etc.)
            e['desconegut'] = {'id': xat, 'first_name': (m.get('chat') or {}).get('first_name', '')}
            continue
        fid = None
        if m.get('photo'):
            fid = m['photo'][-1]['file_id']
        elif (m.get('document') or {}).get('mime_type', '').startswith('image/'):
            fid = m['document']['file_id']
        if fid:
            e.setdefault('fotos', []).append({'xat': xat, 'id': fid, 't': time.time()})
            noves[xat] = noves.get(xat, 0) + 1
        txt = (m.get('text') or '').strip()
        if txt.lower().startswith(('/carrusel', 'carrusel', '/carrousel')):
            ordres.append((xat, 'fes', txt.split(None, 1)[1] if ' ' in txt else ''))
        elif txt.lower().startswith(('/esborra', 'esborra', '/borra')):
            ordres.append((xat, 'esborra', ''))
        elif txt.lower().startswith(('/ajuda', '/start', '/help', 'ajuda')):
            ordres.append((xat, 'ajuda', ''))
    # fotos de fa més de 2 dies: fora
    e['fotos'] = [f for f in e.get('fotos', []) if time.time() - f['t'] < 2 * 86400]
    _save(e)
    for xat, n in noves.items():
        tens = sum(1 for f in e['fotos'] if f['xat'] == xat)
        if not any(o[0] == xat and o[1] == 'fes' for o in ordres):
            _diu(xat, f'📸 Tinc {tens} foto{"s" if tens != 1 else ""}' + (f' (només n\'utilitzaré {MAX_FOTOS})' if tens > MAX_FOTOS else '')
                 + '. Envia\'n més o escriu /carrusel quan acabis.')
    for xat, que, arg in ordres:
        if que == 'ajuda':
            _diu(xat, AJUDA)
        elif que == 'esborra':
            e['fotos'] = [f for f in e['fotos'] if f['xat'] != xat]
            _save(e)
            _diu(xat, '🗑️ Fet. No hi ha cap foto pendent.')
        elif que == 'fes':
            meves = [f for f in e['fotos'] if f['xat'] == xat]
            if not meves:
                _diu(xat, 'Encara no m\'has enviat cap foto. ' + AJUDA)
                continue
            _diu(xat, f'⏳ Preparant el carrusel amb {min(len(meves), MAX_FOTOS)} fotos…')
            try:
                ims = []
                for f in meves[:MAX_FOTOS]:
                    try:
                        im = _baixa(f['id'])
                        if im:
                            ims.append(im)
                    except Exception as ex:
                        print('  ! carrusel foto', type(ex).__name__)
                if not ims:
                    _diu(xat, '❌ No he pogut obrir les fotos. Torna-les a enviar com a foto normal (no com a fitxer).')
                    continue
                fitxers = fes_carrusel(ims, arg)
                ok = _album(xat, fitxers, f'✅ Carrusel llest: {len(fitxers)} imatges. Mantén premuda cada imatge › Desa, i a Instagram tria-les en aquest ordre.')
                if ok:
                    e['fotos'] = [f for f in e['fotos'] if f['xat'] != xat]
                    _save(e)
                    print('  carrusel enviat:', len(fitxers), 'imatges')
                else:
                    _diu(xat, '❌ No s\'ha pogut enviar el carrusel. Torna-ho a provar amb /carrusel.')
            except Exception as ex:
                print('  ! carrusel', type(ex).__name__, ex)
                _diu(xat, '❌ Hi ha hagut un error fent el carrusel. Torna-ho a provar amb /carrusel.')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['--prova'] and len(a) > 1:
        from PIL import Image
        ims = [Image.open(x) for x in a[1:]]
        fs = fes_carrusel(ims)
        print('\n'.join(fs))
    elif a[:1] == ['--ara']:
        revisa()
    else:
        print(__doc__)
