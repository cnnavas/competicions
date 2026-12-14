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


def _medalles(s, club, curt, amb_final=()):
    out, cap = [], 0
    for p in s['proves']:
        e = p['e']
        r = e.get('results')
        if not p['nostres'] or not r or (not e.get('final') and e.get('num') in amb_final):
            continue   # les sèries d'una prova amb final no donen medalla
        for g in r.get('groups', []):
            for row in g.get('rows', []):
                if not es_club(row.get('club', ''), club) or not row.get('place'):
                    continue
                if not e.get('relay') and amagat(row.get('name', ''), SENSE):
                    continue
                cap += 1
                if row['place'] <= 4:
                    icona = {1: '🥇', 2: '🥈', 3: '🥉', 4: '🍫'}[row['place']]
                    qui = 'Relleu' if e.get('relay') else curt.get(row['name'], row['name'])
                    cat = f" ({g['label']})" if g.get('label') and len(r.get('groups', [])) > 1 and not e.get('final') else ''
                    out.append(f"{icona} {qui} · {prova(e)}{cat} · {row.get('time') or ''}".rstrip(' ·'))
    return out, cap


def missatges(comp, res, club, ara=None):
    """Llista de (clau, text, quan_toca) per a una competició. No envia res."""
    ara = ara or (dt.datetime.now(TZ) if TZ else dt.datetime.now())
    ara = ara.replace(tzinfo=None)
    SENSE[:] = _sense_anunci()
    ss = sessions(res, club)
    tots = sorted({n for s in ss for n in s['nedadors']})
    curt = noms_curts(tots)
    nom, lloc = res.get('meet', {}).get('name') or comp.get('nom', ''), res.get('meet', {}).get('place') or comp.get('lloc', '')
    url = VISOR + comp['id']
    out = []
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
            med, cap = _medalles(s, club, curt, {e.get('num') for e in res.get('events', []) if e.get('final')})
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
    if canvi:
        est[comp['id']] = sorted(fet)
        _save(ESTAT, est)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['--prova']:
        envia('🏊 Prova del bot del CN Navàs. Aquí sortiran els avisos de les competicions en directe!')
    elif a[:1] == ['--mostra'] and len(a) > 1:
        cfg = _load(os.path.join(ROOT, 'config.json'), {})
        comp = next((c for c in cfg.get('competicions', []) if c['id'] == a[1]), {'id': a[1]})
        res = _load(os.path.join(ROOT, 'dades', a[1], 'resultats.json'), {})
        for clau, txt, des_de, fins in missatges(comp, res, cfg.get('club', {})):
            print(f'--- {clau} · s\'enviaria entre {des_de:%d/%m %H:%M} i {fins:%d/%m %H:%M}\n{txt}\n')
    else:
        print(__doc__)
