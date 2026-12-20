#!/usr/bin/env python3
"""v12 · Avisos al canal de Telegram del club (t.me/clubnatacionavas) durant les competicions.

- Quan està a punt de començar una sessió on neda algú del club: «🔴 EN DIRECTE · Comença la 1a sessió…» + ànims amb els noms.
- Quan s'acaba aquesta sessió (ja hi ha els resultats): resum amb medalles i xocolata.

Els noms surten com «Nom + inicial del cognom» (Claudia I.). Si dos nedadors del club coincideixen, s'allarga el cognom.
El token NO és al repositori: és a ~/.cnn-telegram.env (al costat de la carpeta competicions), amb permisos 600:
    TELEGRAM_TOKEN=123456:ABC…
    TELEGRAM_CANAL=@clubnatacionavas
L'estat (què ja s'ha enviat) es desa a ~/.cnn-telegram-estat.json, fora del repositori.

Proves a mà (pestanya de la torre):
    python3 scripts/telegram.py --mostra cchj-2627    → ensenya els missatges que enviaria (no envia res)
    python3 scripts/telegram.py --prova               → envia un missatge de prova al canal
"""
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASA = os.path.dirname(ROOT)
ENV = os.environ.get('CNN_TELEGRAM_ENV', os.path.join(CASA, '.cnn-telegram.env'))
ESTAT = os.path.join(CASA, '.cnn-telegram-estat.json')
VISOR = 'https://cnnavas.github.io/competicions/#'
TARDA = '14:30'            # abans d'aquesta hora és sessió de matí; després, de tarda
AVIS_ABANS = 40            # minuts abans de la primera prova de la sessió
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('Europe/Madrid')
except Exception:          # pragma: no cover
    TZ = None


def _llegeix_env():
    cfg = {}
    try:
        for l in open(ENV, encoding='utf-8'):
            if '=' in l and not l.lstrip().startswith('#'):
                k, v = l.strip().split('=', 1)
                cfg[k.strip()] = v.strip().strip('"\'')
    except OSError:
        pass
    return cfg


def _load(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return d


def _save(p, d):
    tmp = p + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _sa(s):
    return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()


def _sense_anunci():
    """Noms que no han de sortir mai (TELEGRAM_SENSE_ANUNCI=Nom Cognom;Nom Cognom a ~/.cnn-telegram.env, fora del repositori)."""
    return [set(re.findall(r'[a-z]+', _sa(x))) for x in _llegeix_env().get('TELEGRAM_SENSE_ANUNCI', '').split(';') if x.strip()]


def amagat(nom, sense):
    p = set(re.findall(r'[a-z]+', _sa(nom)))
    return any(x and x <= p for x in sense)


def peu(club):
    """Línia de patrocinadors (config.json › club › patrocinadors)."""
    l = club.get('patrocinadors') or []
    return f"\n\n💛🖤 Amb el suport de: {' · '.join(l)}" if l else ''


def es_club(nom, club):
    n = re.sub(r'[^a-z]', '', _sa(nom))
    return any(re.sub(r'[^a-z]', '', _sa(b)) in n for b in club.get('buscar', []))


def envia(text):
    c = _llegeix_env()
    if not c.get('TELEGRAM_TOKEN') or not c.get('TELEGRAM_CANAL'):
        print('  telegram: falta ~/.cnn-telegram.env (no s\'envia res)')
        return False
    dades = urllib.parse.urlencode({'chat_id': c['TELEGRAM_CANAL'], 'text': text, 'disable_web_page_preview': 'true'}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{c['TELEGRAM_TOKEN']}/sendMessage", dades, timeout=20) as r:
            ok = json.loads(r.read().decode()).get('ok')
    except Exception as e:
        print('  ! telegram', type(e).__name__)
        return False
    print('  telegram: enviat' if ok else '  telegram: error')
    return bool(ok)


def _api(metode, camps, fitxer=None):
    c = _llegeix_env()
    if not c.get('TELEGRAM_TOKEN'):
        return None
    url = f"https://api.telegram.org/bot{c['TELEGRAM_TOKEN']}/{metode}"
    if fitxer:
        b = '----cnn' + os.urandom(6).hex()
        cos = b''
        for k, v in camps.items():
            cos += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        cos += f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="resum.png"\r\nContent-Type: image/png\r\n\r\n'.encode()
        cos += open(fitxer, 'rb').read() + f'\r\n--{b}--\r\n'.encode()
        req = urllib.request.Request(url, cos, {'Content-Type': 'multipart/form-data; boundary=' + b})
    else:
        req = urllib.request.Request(url, urllib.parse.urlencode(camps).encode())
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print('  ! telegram', metode, type(e).__name__)
        return None


def soc_jo():
    """Desa a ~/.cnn-telegram.env el xat privat de qui ha escrit l'últim missatge al bot (el Jaime)."""
    r = _api('getUpdates', {}) or {}
    xats = [u['message']['chat'] for u in r.get('result', []) if u.get('message', {}).get('chat', {}).get('type') == 'private']
    if not xats:                                    # v25: el carrusel ja ha llegit els missatges
        d = _load(os.path.join(CASA, '.cnn-carrusel.json'), {}).get('desconegut')
        if d:
            xats = [{'id': int(d['id']), 'first_name': d.get('first_name', '')}]
    if not xats:
        print('No trobo cap missatge privat. Escriu «hola» al bot des de Telegram i torna-ho a provar.')
        return
    x = xats[-1]
    ja = [i for i in _llegeix_env().get('TELEGRAM_ADMIN', '').split(',') if i.strip()]
    if str(x['id']) not in ja:
        ja.append(str(x['id']))                       # v12: s'hi afegeix (Jaime, Ilona…), no se substitueix
    l = [l for l in open(ENV, encoding='utf-8') if not l.startswith('TELEGRAM_ADMIN=')]
    l.append(f"TELEGRAM_ADMIN={','.join(ja)}\n")
    open(ENV, 'w', encoding='utf-8').writelines(l)
    os.chmod(ENV, 0o600)
    print('GUARDAT: els resums d\'Instagram s\'enviaran a', x.get('first_name', ''))
    _api('sendMessage', {'chat_id': x['id'], 'text': '✅ Fet! Aquí rebràs el resum per a Instagram de cada competició (imatge + text).'})


# ---------- noms curts: «Claudia I.» ----------
def _parts(nom):
    if ',' in nom:
        cg, n = nom.split(',', 1)
    else:
        p = nom.split()
        n, cg = (p[0], ' '.join(p[1:])) if len(p) > 1 else (nom, '')
    return n.strip().title(), [x.title() for x in cg.split()]


def noms_curts(noms):
    """{nom complet: nom curt}, sense repeticions dins del club."""
    out, llarg = {}, {n: 1 for n in noms}
    for _ in range(8):
        for n in noms:
            pila, cg = _parts(n)
            k = llarg[n]
            if not cg:
                out[n] = pila
            elif k <= len(cg[0]):
                out[n] = f'{pila} {cg[0][:k]}.'
            else:                                   # el primer cognom sencer i inicial del segon
                out[n] = f'{pila} {cg[0]}' + (f' {cg[1][0]}.' if len(cg) > 1 else '')
        vist = {}
        for n, c in out.items():
            vist.setdefault(c, []).append(n)
        dup = [n for l in vist.values() if len(l) > 1 for n in l]
        if not dup:
            break
        for n in dup:
            llarg[n] += 1
    return out


def llista(noms):
    noms = list(dict.fromkeys(noms))
    return noms[0] if len(noms) == 1 else ', '.join(noms[:-1]) + ' i ' + noms[-1]


def ordinal(n):
    return {1: '1a', 2: '2a', 3: '3a', 4: '4a'}.get(n, f'{n}a')


def prova(e):
    t = f"{e.get('distance') or ''}m {e.get('style') or ''}".strip()
    if e.get('relay'):
        t = '4×' + t + ' (relleu)'
    return t + (' · final' if e.get('final') else '')


# ---------- sessions ----------
SENSE = []


def sessions(res, club):
    """Agrupa les proves per dia i matí/tarda. Cada sessió: data, hora d'inici, proves i nedadors del club."""
    ss = {}
    for e in res.get('events', []):
        info = e.get('start') or e.get('results') or e.get('entry')
        if not info or not info.get('date') or not info.get('hour'):
            continue
        d = dt.datetime.strptime(info['date'], '%d/%m/%Y').date().isoformat()
        k = d + ('T' if info['hour'] >= TARDA else 'M')
        s = ss.setdefault(k, {'clau': k, 'data': d, 'inici': info['hour'], 'fi': info['hour'], 'proves': [], 'nedadors': []})
        s['inici'], s['fi'] = min(s['inici'], info['hour']), max(s['fi'], info['hour'])
        files = [r for g in info.get('groups', []) for r in g.get('rows', [])]
        nostres = [r for r in files if es_club(r.get('club', ''), club)]
        noms = [r['name'] for r in nostres if not e.get('relay')]
        noms += [m['name'] for r in nostres if e.get('relay') for m in r.get('members', [])]
        s['nedadors'] += [n for n in noms if not amagat(n, SENSE)]
        s['proves'].append({'e': e, 'nostres': bool(nostres)})
    l = sorted(ss.values(), key=lambda s: s['clau'])
    for i, s in enumerate(l, 1):
        s['num'], s['darrera'] = i, i == len(l)
    return l


def _secs(t):
    try:
        p = str(t).replace(',', '.').split(':')
        return float(p[-1]) + (int(p[-2]) * 60 if len(p) > 1 else 0)
    except Exception:
        return 9e9


def posicions(res, comp):
    """Com el visor: {id(fila): (posició, medalla)}. Medalles només a les finals (si n'hi ha);
    si la competició és «per_any», posició i medalla dins de cada any de naixement."""
    per_any = (comp.get('medalles') or res.get('medalles')) == 'per_any'
    evs = res.get('events', [])
    amb_finals = any(e.get('final') for e in evs)
    out = {}
    for e in evs:
        r = e.get('results')
        if not r:
            continue
        ok = not amb_finals or e.get('final')
        files = [row for g in r.get('groups', []) for row in g.get('rows', [])]
        if per_any and not e.get('relay'):
            per = {}
            for row in files:
                if not row.get('status') and row.get('time'):
                    per.setdefault(row.get('year'), []).append(row)
            for l in per.values():
                for i, row in enumerate(sorted(l, key=lambda x: _secs(x['time'])), 1):
                    out[id(row)] = (i, i if ok and i <= 4 else None)
        else:
            for row in files:
                pl = row.get('place') if not row.get('status') else None
                out[id(row)] = (pl, pl if ok and pl and pl <= 4 else None)
    return out


def difs(res, comp, club):
    """{(num, final, nom): millora en segons} de les MMP (scripts/marques.py). Buit si encara no hi ha marques."""
    try:
        import marques
        return marques.marca(res, comp, club, escriu=False)
    except Exception as e:
        print('  ! mmp', e)
        return {}


def seg(x):
    return f"{x:.2f}".replace('.', ',')


def _medalles(s, club, curt, pos, mmp=None):
    out, cap, mm = [], 0, []
    for p in s['proves']:
        e = p['e']
        r = e.get('results')
        if not p['nostres'] or not r:
            continue
        for g in r.get('groups', []):
            for row in g.get('rows', []):
                if not es_club(row.get('club', ''), club):
                    continue
                if not e.get('relay') and amagat(row.get('name', ''), SENSE):
                    continue
                cap += 1
                dif = (mmp or {}).get((e.get('num'), bool(e.get('final')), row.get('name')))
                if dif is not None and not e.get('relay'):
                    mm.append(f"🔥 {curt.get(row['name'], row['name'])} · {prova(e)} · {row.get('time') or ''} (−{seg(dif)} s)")
                md = pos.get(id(row), (None, None))[1]
                if md:
                    icona = {1: '🥇', 2: '🥈', 3: '🥉', 4: '🍫'}[md]
                    qui = 'Relleu' if e.get('relay') else curt.get(row['name'], row['name'])
                    cat = f" ({g['label']})" if g.get('label') and len(r.get('groups', [])) > 1 and not e.get('final') else ''
                    out.append(f"{icona} {qui} · {prova(e)}{cat} · {row.get('time') or ''}".rstrip(' ·'))
    if mm:
        out += ([''] if out else []) + [f"Millors marques personals ({len(mm)}):"] + mm
    return out, cap


def missatges(comp, res, club, ara=None):
    """Llista de (clau, text, quan_toca) per a una competició. No envia res."""
    ara = ara or (dt.datetime.now(TZ) if TZ else dt.datetime.now())
    ara = ara.replace(tzinfo=None)
    SENSE[:] = _sense_anunci()
    MMP = difs(res, comp, club)
    ss = sessions(res, club)
    tots = sorted({n for s in ss for n in s['nedadors']})
    curt = noms_curts(tots)
    nom, lloc = res.get('meet', {}).get('name') or comp.get('nom', ''), res.get('meet', {}).get('place') or comp.get('lloc', '')
    try:                                           # v34: enllaç que només obre aquesta competició
        import acces
        url = acces.enllac(comp['id'])
    except Exception:
        url = VISOR + comp['id']
    out = []
    # v24 · previa: 2 dies abans (de 18 a 22 h) o, si no ha pogut ser, l'endemà de 9 a 22 h
    amb = [x for x in ss if x['nedadors']]
    if amb:
        primer = dt.datetime.fromisoformat(f"{amb[0]['data']}T{amb[0]['inici']}")
        des_de = dt.datetime.combine(primer.date() - dt.timedelta(days=2), dt.time(18, 0))
        fins = primer - dt.timedelta(hours=3)
        if des_de <= ara <= fins and 9 <= ara.hour < 22:
            falten = (primer.date() - ara.date()).days
            DIES = ['dilluns', 'dimarts', 'dimecres', 'dijous', 'divendres', 'dissabte', 'diumenge']
            quan = 'Avui' if falten == 0 else 'Demà' if falten == 1 else f"Aquest {DIES[primer.weekday()]}"
            gens = set()
            for x in amb:
                for pv in x['proves']:
                    if pv['nostres']:
                        g = str(pv['e'].get('gender') or '')[:1].upper()
                        gens |= {'F', 'M'} if g not in ('F', 'M') else {g}
            n = len(tots)
            qui, _ = _qui(gens or {'F', 'M'}, n)
            dies = sorted({x['data'] for x in amb})
            txt = (f"📣 {quan}, {nom}" + (f" ({lloc})" if lloc else '') + '!\n'
                   f"Hi competiran {qui} del club: {llista([curt[t] for t in tots]).rstrip('.')}. 💛🖤\n"
                   f"🕓 Primera sessió: {_dates_txt(dies[:1])} a les {amb[0]['inici']}"
                   + (f" · fins al {_dates_txt(dies[-1:])}" if len(dies) > 1 else '') + '.\n'
                   f"👉 Horaris, sèries i resultats en directe: {url}" + peu(club))
            out.append(('previa', txt, des_de, fins))
    for s in ss:
        if not s['nedadors']:
            continue
        ses = 'la darrera sessió' if s['darrera'] and s['num'] > 1 else f"la {ordinal(s['num'])} sessió"
        inici = dt.datetime.fromisoformat(f"{s['data']}T{s['inici']}")
        noms = llista([curt[n] for n in s['nedadors']])
        txt = (f"🔴 EN DIRECTE · Comença {ses} del {nom}" + (f" ({lloc})" if lloc else '') + '.\n'
               f"Ànims a {noms}! 💪💛🖤\n"
               f"👉 Segueix-ho en directe: {url}" + peu(club))
        out.append(('inici-' + s['clau'], txt, inici - dt.timedelta(minutes=AVIS_ABANS),
                    inici + dt.timedelta(hours=2)))
        # resum: quan totes les proves amb nedadors del club tenen resultats
        if all(p['e'].get('results') for p in s['proves'] if p['nostres']):
            med, cap = _medalles(s, club, curt, posicions(res, comp), MMP)
            cos = '\n'.join(med) if med else 'Bona feina, equip! 👏'
            fi = f"✅ Acabada {ses} del {nom}.\n{cos}"
            if s['darrera']:
                fi += f"\n\n🏁 Final de la competició. Totes les marques i el resum: {url}"
            else:
                fi += f"\n👉 Resultats: {url}"
            fi += peu(club)
            fi_ses = dt.datetime.fromisoformat(f"{s['data']}T{s['fi']}")
            out.append(('final-' + s['clau'], fi, fi_ses, fi_ses + dt.timedelta(hours=10)))
    return out


# ---------- resum per a Instagram (v12) ----------
HASHTAGS = '#CNNavàs #Navàs #natació #natacio #swimming #MillorMarcaPersonal'


def _dades_resum(res, club, comp):
    ss = sessions(res, club)
    tots = sorted({n for s in ss for n in s['nedadors']})
    curt = noms_curts(tots)
    pos = posicions(res, comp)
    med, per = {1: 0, 2: 0, 3: 0, 4: 0}, {}
    finals = 0
    for e in res.get('events', []):
        r = e.get('results')
        if not r:
            continue
        for g in r.get('groups', []):
            for row in g.get('rows', []):
                if not es_club(row.get('club', ''), club) or (not e.get('relay') and amagat(row.get('name', ''), SENSE)):
                    continue
                if e.get('final'):
                    finals += 1
                pl = pos.get(id(row), (None, None))[1]
                if pl:
                    med[pl] += 1
                    qui = 'Relleu' if e.get('relay') else curt.get(row['name'], row['name'])
                    per.setdefault(qui, []).append(({1: '🥇', 2: '🥈', 3: '🥉', 4: '🍫'}[pl], prova(e), row.get('time') or '', pl))
    dies = sorted({s['data'] for s in ss})
    mm = difs(res, comp, club)
    mm = {k: v for k, v in mm.items() if not amagat(k[2], SENSE)}
    return {'nedadors': len(tots), 'med': med, 'finals': finals, 'per': per, 'dies': dies, 'mmp': mm}


def _dates_txt(dies):
    if not dies:
        return ''
    M = ['gener', 'febrer', 'març', 'abril', 'maig', 'juny', 'juliol', 'agost', 'setembre', 'octubre', 'novembre', 'desembre']
    a, b = dt.date.fromisoformat(dies[0]), dt.date.fromisoformat(dies[-1])
    de = lambda m: "d'" if M[m - 1][0] in 'aeiou' else 'de '
    if a == b:
        return f'{a.day} {de(a.month)}{M[a.month - 1]}'
    return f'{a.day}{"" if a.month == b.month else " " + de(a.month) + M[a.month - 1]} al {b.day} {de(b.month)}{M[b.month - 1]}'


def _qui(gens, n):
    """«4 nedadores», «3 nedadors», «5 nedadors i nedadores» segons el gènere de les proves."""
    if gens == {'F'}:
        return f"{n} nedador{'a' if n == 1 else 'es'}", 'F'
    if gens == {'M'}:
        return f"{n} nedador{'' if n == 1 else 's'}", 'M'
    return f"{n} nedadors i nedadores", 'X'


def _per_nedador(res, club, comp):
    """Per a cada nedador del club: les seves proves amb posició i temps (la millor primer)."""
    out, pos, mm = {}, posicions(res, comp), difs(res, comp, club)
    for e in res.get('events', []):
        r = e.get('results')
        if not r or e.get('relay'):
            continue
        sx = 'F' if str(e.get('gender', '')).lower().startswith(('f', 'w', 'd')) else 'M'
        for g in r.get('groups', []):
            for row in g.get('rows', []):
                if not es_club(row.get('club', ''), club) or amagat(row.get('name', ''), SENSE) or not row.get('time'):
                    continue
                ps, medal = pos.get(id(row), (row.get('place'), None))
                out.setdefault(row['name'], {'sx': sx, 'p': []})['p'].append(
                    {'prova': f"{e.get('distance')}m {str(e.get('style') or '').lower()}", 'final': bool(e.get('final')),
                     'pos': ps, 'temps': row['time'], 'medal': medal, 'cat': g.get('label') or '',
                     'mmp': mm.get((e.get('num'), bool(e.get('final')), row.get('name')))})
    for v in out.values():
        fin = {x['prova'] for x in v['p'] if x['final']}
        v['p'] = [x for x in v['p'] if x['final'] or x['prova'] not in fin]   # si ha fet la final, no cal la sèrie
        v['p'].sort(key=lambda x: (x['medal'] or 9, x['mmp'] is None, not x['final'], x['pos'] or 999))
    return out


def ord_txt(n, sx):
    if not n:
        return ''
    if sx == 'F':
        return f'{n}a'
    return {1: '1r', 2: '2n', 3: '3r', 4: '4t'}.get(n, f'{n}è')


def text_instagram(comp, res, club):
    d = _dades_resum(res, club, comp)
    nom, lloc = res.get('meet', {}).get('name') or comp.get('nom', ''), res.get('meet', {}).get('place') or comp.get('lloc', '')
    tots = sorted({n for s in sessions(res, club) for n in s['nedadors']})
    curt = noms_curts(tots)
    per = _per_nedador(res, club, comp)
    gens = {v['sx'] for v in per.values()} or {'X'}
    qui, g = _qui(gens, len(tots))
    m = d['med']
    nmed = m[1] + m[2] + m[3]
    ambit = " de Catalunya" if 'catalunya' in _sa(nom) else " d'Espanya" if 'espanya' in _sa(nom) or 'espana' in _sa(nom) else ''
    els = {'F': 'Les nostres', 'M': 'Els nostres', 'X': 'Els nostres'}[g]
    fites = []
    if m[1]: fites.append(f"{m[1]} or{'' if m[1] == 1 else 's'}")
    if m[2]: fites.append(f"{m[2]} plata{'' if m[2] == 1 else 'tes'}")
    if m[3]: fites.append(f"{m[3]} bronze{'' if m[3] == 1 else 's'}")
    if d['mmp']: fites.append(f"{len(d['mmp'])} MMP 🔥")
    if d['finals']: fites.append(f"{d['finals']} final{'' if d['finals'] == 1 else 's'}")
    l = [f"🏆 {nom}", f"📍 {lloc} · {_dates_txt(d['dies'])}".strip(' ·'), '',
         f"{els} {qui} han defensat el groc i negre" + (f" amb {llista(fites)}" if fites else ' amb moltes ganes') + '! 💛🖤', '']
    MED = {1: '🥇', 2: '🥈', 3: '🥉', 4: '🍫'}
    NUM = {2: 'doble', 3: 'triple', 4: 'quàdruple'}
    for n, v in sorted(per.items(), key=lambda x: (x[1]['p'][0]['medal'] or 9, not x[1]['p'][0]['final'], curt.get(x[0], x[0]))):
        nomc = curt.get(n, n).upper()
        ors = sum(1 for x in v['p'] if x['medal'] == 1 and x['final'])
        cap = MED.get(v['p'][0]['medal'], '🔹')
        if ors and ambit:
            tit = f"campi{'ona' if v['sx'] == 'F' else 'ó'}{ambit}"
            l.append(f"{cap} {nomc}, {NUM[ors] + ' ' if ors > 1 else ''}{tit}!")
        else:
            l.append(f"{cap} {nomc}")
        meds = [x for x in v['p'] if x['medal'] or x['mmp'] is not None]
        for x in meds + [x for x in v['p'] if x not in meds][:max(0, 3 - len(meds))]:
            pr = x['prova'][0].upper() + x['prova'][1:] + (' (final)' if x['final'] and not x['medal'] else '')
            mm = f" · 🔥 MMP (−{seg(x['mmp'])} s)" if x['mmp'] is not None else ''
            if x['medal']:
                l.append(f"{MED[x['medal']]} {pr} · {x['temps']}{mm}")
            else:
                l.append(f"{ord_txt(x['pos'], v['sx'])} · {pr} · {x['temps']}{mm}".lstrip(' ·'))
        l.append('')
    tanca = ["Gràcies famílies per l'empenta des de la grada! 📣", "Orgullosos de la feina de tot l'equip! 👏",
             "Seguim treballant, això tot just comença! 💪"][sum(map(ord, comp.get('id', ''))) % 3]
    l += [tanca, '', "Amb el suport de: " + ' '.join(club.get('patrocinadors_ig') or club.get('patrocinadors') or []), '', HASHTAGS]
    return '\n'.join(l)


def imatge_instagram(comp, res, club, sortida):
    from PIL import Image, ImageDraw, ImageFont
    d = _dades_resum(res, club, comp)
    W, H, GROC, NEGRE = 1080, 1350, (255, 204, 0), (17, 17, 17)
    im = Image.new('RGB', (W, H), NEGRE)
    g = ImageDraw.Draw(im)
    F = lambda m, b=True: ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans' + ('-Bold' if b else '') + '.ttf', m)
    g.rectangle([0, 0, W, 18], fill=GROC)
    try:
        e = Image.open(os.path.join(ROOT, 'icones', 'logo-cap.png')).convert('RGBA')   # v13: logo daurat del club
        e.thumbnail((190, 220))
        im.paste(e, (W - 60 - e.width, 60), e)
    except Exception:
        pass
    def ajusta(text, mida, ample):
        paraules, linies, ara = text.split(' '), [], ''
        for p in paraules:
            prova_ = (ara + ' ' + p).strip()
            if g.textlength(prova_, font=F(mida)) > ample and ara:
                linies.append(ara); ara = p
            else:
                ara = prova_
        return linies + [ara]
    nom = (res.get('meet', {}).get('name') or comp.get('nom', '')).upper()
    y = 80
    for li in ajusta(nom, 54, W - 330)[:4]:
        g.text((60, y), li, font=F(54), fill='white'); y += 66
    lloc = res.get('meet', {}).get('place') or comp.get('lloc', '')
    g.text((60, y + 10), f"{lloc} · {_dates_txt(d['dies'])}".strip(' ·'), font=F(32, False), fill=GROC)
    y = max(y + 90, 300)
    m = d['med']
    gens = {v['sx'] for v in _per_nedador(res, club, comp).values()}
    xifres = [(str(d['nedadors']), {frozenset('F'): 'NEDADORES', frozenset('M'): 'NEDADORS'}.get(frozenset(gens), 'NEDADORS')), (str(m[1] + m[2] + m[3]), 'MEDALLA' if m[1] + m[2] + m[3] == 1 else 'MEDALLES'), (str(len(d['mmp'])), 'MMP')]
    cw = (W - 120 - 40) // 3
    for i, (n, t) in enumerate(xifres):
        x = 60 + i * (cw + 20)
        g.rounded_rectangle([x, y, x + cw, y + 200], 26, fill=GROC)
        g.text((x + cw / 2, y + 85), n, font=F(110), fill=NEGRE, anchor='mm')
        g.text((x + cw / 2, y + 165), t, font=F(30), fill=NEGRE, anchor='mm')
    y += 250
    COL = {1: (255, 204, 0), 2: (200, 200, 205), 3: (205, 127, 50), 4: (140, 90, 50)}
    files = sorted(((qui, y_) for qui, ll in d['per'].items() for y_ in ll), key=lambda x: (x[1][3], x[0]))
    # v13: les MMP que no són medalla, amb una etiqueta vermella
    curt_ = noms_curts(sorted({n for s_ in sessions(res, club) for n in s_['nedadors']}))
    for n, v in _per_nedador(res, club, comp).items():
        for x in v['p']:
            if x['mmp'] is not None and not x['medal']:
                files.append((curt_.get(n, n), ('', x['prova'][0].upper() + x['prova'][1:], x['temps'] + f"  (−{seg(x['mmp'])} s)", 'M')))
    medallats = {q for q, _ in files if _[3] != 'M'}
    for qui, (ic, pr, tm, pl) in files[:9]:
        if pl == 'M':
            g.rounded_rectangle([52, y + 12, 120, y + 48], 8, fill=(220, 38, 38))
            g.text((86, y + 30), 'MMP', font=F(22), fill='white', anchor='mm')
        else:
            g.ellipse([60, y + 4, 112, y + 56], fill=COL[pl])
            g.text((86, y + 30), str(pl), font=F(30), fill=NEGRE, anchor='mm')
            if any(k[2] and curt_.get(k[2]) == qui for k in d['mmp']) and tm and any(
                    x['mmp'] is not None and x['temps'] == tm for n2, v2 in _per_nedador(res, club, comp).items() if curt_.get(n2) == qui for x in v2['p']):
                tm += '  · MMP'
        g.text((135, y + 2), qui, font=F(36), fill='white')
        g.text((135, y + 44), f'{pr}  {tm}', font=F(26, False), fill=(190, 190, 190))
        y += 92
    if not files:
        g.text((60, y), 'Bona feina, equip!', font=F(60), fill='white'); y += 100
    resta = [n for n in sorted(set(noms_curts(sorted({n for s_ in sessions(res, club) for n in s_['nedadors']})).values())) if n not in d['per'] and n not in {q for q, _ in files}]
    if resta and y < H - 330:
        g.text((60, y + 20), 'HAN COMPETIT', font=F(26), fill=GROC); y += 64
        for li in ajusta(' · '.join(x.replace(' ', '\u00a0') for x in resta), 34, W - 120):
            if y > H - 220:
                break
            g.text((60, y), li.replace('\u00a0', ' '), font=F(34, False), fill='white'); y += 48
    pat = club.get('patrocinadors') or []
    g.rectangle([0, H - 150, W, H], fill=GROC)
    g.text((W / 2, H - 112), 'AMB EL SUPORT DE', font=F(24), fill=NEGRE, anchor='mm')
    for i, li in enumerate([x.replace('\u00a0', ' ') for x in ajusta(' · '.join(p.replace(' ', '\u00a0') for p in pat), 30, W - 100)][:2]):
        g.text((W / 2, H - 70 + i * 38), li, font=F(30, False), fill=NEGRE, anchor='mm')
    im.save(sortida)
    return sortida


def envia_instagram(comp, res, club):
    c = _llegeix_env()
    if not c.get('TELEGRAM_ADMIN'):
        print('  telegram: falta TELEGRAM_ADMIN (executa: python3 scripts/telegram.py --soc-jo)')
        return False
    SENSE[:] = _sense_anunci()
    txt, ok = text_instagram(comp, res, club), False
    for xat in [i.strip() for i in c['TELEGRAM_ADMIN'].split(',') if i.strip()]:
        r2 = _api('sendMessage', {'chat_id': xat, 'text': txt})          # v25b: només el text (la imatge, si cal, amb /carrusel)
        _api('sendMessage', {'chat_id': xat, 'text': '📸 Per al carrusel: envia\'m les fotos i escriu /carrusel (l\'última imatge serà el resum).'})
        ok = bool(r2 and r2.get('ok')) or ok
    print('  instagram → privat:', 'enviat' if ok else 'error')
    return ok


def revisa(comp, res, club, ara=None):
    """Es crida a cada ronda d'actualitza.py. Envia el que toqui ara i encara no s'hagi enviat."""
    if not os.path.exists(ENV):
        return
    ara = (ara or (dt.datetime.now(TZ) if TZ else dt.datetime.now())).replace(tzinfo=None)
    est = _load(ESTAT, {})
    fet = set(est.get(comp['id'], []))
    canvi = False
    for clau, txt, des_de, fins in missatges(comp, res, club, ara):
        if clau in fet or not (des_de <= ara <= fins):
            continue
        if envia(txt):
            fet.add(clau)
            canvi = True
    ss = sessions(res, club)
    if ss and 'insta' not in fet and all(p['e'].get('results') for s in ss for p in s['proves'] if p['nostres']):
        fi = dt.datetime.fromisoformat(f"{ss[-1]['data']}T{ss[-1]['fi']}")
        if fi <= ara <= fi + dt.timedelta(days=2) and envia_instagram(comp, res, club):
            fet.add('insta')
            canvi = True
    if canvi:
        est[comp['id']] = sorted(fet)
        _save(ESTAT, est)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['--soc-jo']:
        soc_jo()
    elif a[:1] == ['--instagram'] and len(a) > 1:
        cfg = _load(os.path.join(ROOT, 'config.json'), {})
        comp = next((c for c in cfg.get('competicions', []) if c['id'] == a[1]), {'id': a[1]})
        envia_instagram(comp, _load(os.path.join(ROOT, 'dades', a[1], 'resultats.json'), {}), cfg.get('club', {}))
    elif a[:1] == ['--prova']:
        envia('🏊 Prova del bot del CN Navàs. Aquí sortiran els avisos de les competicions en directe!')
    elif a[:1] == ['--mostra'] and len(a) > 1:
        cfg = _load(os.path.join(ROOT, 'config.json'), {})
        comp = next((c for c in cfg.get('competicions', []) if c['id'] == a[1]), {'id': a[1]})
        res = _load(os.path.join(ROOT, 'dades', a[1], 'resultats.json'), {})
        for clau, txt, des_de, fins in missatges(comp, res, cfg.get('club', {})):
            print(f'--- {clau} · s\'enviaria entre {des_de:%d/%m %H:%M} i {fins:%d/%m %H:%M}\n{txt}\n')
    else:
        print(__doc__)
