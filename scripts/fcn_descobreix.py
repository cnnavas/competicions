#!/usr/bin/env python3
"""v26 · La torre troba sola les convocatòries noves de la FCN (sense que el Jaime hagi de passar enllaços).

Els números de convocatòria de natacio.cat van seguits (DS Reis 2027: 6490 i 6491). Un cop al dia la torre
pregunta a l'API de la FCN pels números nous i compara el nom (i la data, si la porta) amb les competicions del
calendari del club marcades amb "fcn_vigila": true a config.json. Quan en troba una:
  · la desa a dades/fcn-descobertes.json (només dades públiques: número, nom, dates);
  · actualitza.py la converteix en competició del visor (com el DS de Reis): documents, rànquings i avisos;
  · avisa el Jaime per Telegram (privat).

Prova a mà:
    python3 scripts/fcn_descobreix.py --mostra 6491        → què retorna l'API d'una convocatòria (claus i dates)
    python3 scripts/fcn_descobreix.py --ara                 → fa la cerca ara (sense esperar el dia)
    python3 scripts/fcn_descobreix.py --rang 6420 6530      → cerca en aquest rang
"""
import base64
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
DESC = os.path.join(DADES, 'fcn-descobertes.json')
ESTAT = os.path.join(os.path.dirname(ROOT), '.cnn-fcn-ids.json')
API = 'https://esb.optimalwayconsulting.com/fcnat/1/Se6zwx4E4nd8facPWIaM1knT2fh11tC9/Competition/getById/'
UA = 'CN-Navas-resultats/1.0 (+https://cnnavas.github.io/competicions)'
CADA = 12 * 3600            # dues vegades al dia
ENDAVANT = 40               # quants números nous mira cada vegada
GENERIQUES = {'de', 'del', 'la', 'el', 'les', 'els', 'i', 'a', 'cct', 'trofeu', 'campionat', 'catalunya', 'cn', 'ce', 'club',
              'natacio', 'per', 'd', 'l', 'copa', 'catalana', 'especial', 'internacional'}


def _sa(s):
    return unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()


def _paraules(s):
    return {w for w in re.findall(r'[a-z0-9]+', _sa(s)) if w not in GENERIQUES and len(w) > 1}


def _load(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return d


def _save(p, d):
    tmp = p + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def consulta(idc):
    req = urllib.request.Request(API + str(idc), headers={'User-Agent': UA, 'Origin': 'https://www.natacio.cat', 'Referer': 'https://www.natacio.cat/'})
    with urllib.request.urlopen(req, timeout=60) as r:
        cru = r.read()
    try:
        d = json.loads(cru)
    except ValueError:
        d = json.loads(base64.b64decode(cru))
    return d.get('messageData') or {}


def _data_nom(nom):
    """«… - CN Igualada (3-01-2027)» o «(5/02/2027 - 7/02/2027)» → (inici, fi)"""
    ds = re.findall(r'(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)', nom or '')
    isos = []
    for d, m, a in ds:
        a = ('20' + a) if len(a) == 2 else a
        if 1 <= int(m) <= 12 and 1 <= int(d) <= 31:
            isos.append(f'{a}-{int(m):02d}-{int(d):02d}')
    return (isos[0], isos[-1]) if isos else (None, None)


def _dates(m):
    """Dates de la convocatòria: primer les del nom («(3-01-2027)»), després qualsevol camp d'inici o de fi."""
    ini, fi = _data_nom(m.get('competitionName') or m.get('name') or '')
    if ini:
        return ini, fi
    for k, v in m.items():
        if not isinstance(v, str):
            continue
        x = re.match(r'(\d{4}-\d{2}-\d{2})', v) or re.match(r'(\d{2})/(\d{2})/(\d{4})', v)
        if not x:
            continue
        iso = x[1] if len(x.groups()) == 1 else f'{x[3]}-{x[2]}-{x[1]}'
        kk = k.lower()
        if any(w in kk for w in ('modif', 'creat', 'publi', 'updat', 'inscrip', 'registr', 'limit', 'deadline')):
            continue                                   # dates de gestió, no de la competició
        if any(w in kk for w in ('start', 'inici', 'begin', 'datefrom', 'fromdate')) or kk in ('date', 'competitiondate'):
            ini = ini or iso
        elif any(w in kk for w in ('enddate', 'dateend', 'datafi', 'datefi', 'dateto', 'todate', 'finish', 'final')) or kk == 'end':
            fi = fi or iso
    return ini, fi or ini


NO_ES = re.compile(r'm[aà]ster|etapa|lliga|proves nivell rfen|anul|eliminada|copa catalunya|copa catalana clubs|special olympics|\bvs\b|waterpolo|figures|open water', re.I)


def encaixa(nom, ini, cal):
    """La competició del calendari (marcada fcn_vigila) que correspon a aquesta convocatòria, o None.
    Cal que coincideixi el nom i, si la convocatòria porta data, que caigui dins les dates del calendari (±3 dies)."""
    if NO_ES.search(_sa(nom)) or NO_ES.search(nom):
        return None
    pn = _paraules(nom)
    millor = None
    for k in cal:
        if not k.get('fcn_vigila'):
            continue
        if ('repesca' in _sa(nom)) != ('repesca' in _sa(k['nom'])):
            continue                                   # la repesca és una altra competició
        base = _paraules(k['nom'].split('·')[0])
        pk = base | _paraules(k['nom'].split('·')[-1])
        if not base:
            continue
        comuns = len(pn & pk) / len(base)
        if ini:
            d0 = dt.date.fromisoformat(k['inici']) - dt.timedelta(days=3)
            d1 = dt.date.fromisoformat(k.get('fi') or k['inici']) + dt.timedelta(days=3)
            if not (d0 <= dt.date.fromisoformat(ini) <= d1):
                continue
            ok = comuns >= 0.5
        else:
            ok = comuns >= 0.8 and len(base) >= 2          # sense data, el nom ha de ser prou clar
        if ok and (not millor or comuns > millor[0]):
            millor = (comuns, k)
    return millor[1] if millor else None


ES_TROFEU = re.compile(r'trofeu|trofeo|\bct\.|campionat|copa catalana base|open|final|memorial|nedador compl', re.I)


def _avisa(text, titol='📄 Nova competició a la FCN'):
    """Telegram privat (admins) i notificació a la App CNN als ADMIN i TECNIC (mai als nedadors)."""
    try:
        import telegram
        env = telegram._llegeix_env()
        for x in [i.strip() for i in env.get('TELEGRAM_ADMIN', '').split(',') if i.strip()]:
            telegram._api('sendMessage', {'chat_id': x, 'text': text})
    except Exception as e:
        print('  ! avís telegram', e)
    try:
        import marques
        c = marques._env()
        if c.get('APPS_URL') and c.get('TORRE_SECRET'):
            cos = {'accio': 'ranquingTorre', 'secret': c['TORRE_SECRET'], 'nomesAdmin': True, 'rols': ['ADMIN', 'TECNIC'],
                   'titol': titol, 'resum': text.replace('\n', ' · ')[:300], 'comp': 'fcn'}
            req = urllib.request.Request(c['APPS_URL'], json.dumps(cos).encode(), {'Content-Type': 'text/plain;charset=utf-8'})
            urllib.request.urlopen(req, timeout=120).read()
    except Exception as e:
        print('  ! avís app', e)


def cerca(cfg, des_de=None, fins=None, forca=False):
    e = _load(ESTAT, {})
    if not forca and des_de is None and time.time() - e.get('t', 0) < CADA:
        return False
    coneguts = [i for c in cfg.get('competicions', []) for i in c.get('fcn', [])]
    ult = e.get('ultim') or (max(coneguts) if coneguts else 6491)
    if des_de is None:
        des_de = e.get('ultim', 6420) + 1 if e.get('ultim') else 6420          # el primer cop mira també enrere
        fins = ult + ENDAVANT
    desc = _load(DESC, {'convocatories': {}})
    noves, fora, buits = [], [], 0
    for idc in range(des_de, fins + 1):
        if str(idc) in desc['convocatories']:
            continue
        try:
            m = consulta(idc)
        except Exception as ex:
            print('  ! fcn', idc, type(ex).__name__)
            buits += 1
            continue
        finally:
            time.sleep(1)
        nom = m.get('competitionName') or m.get('name') or ''
        if not nom:
            buits += 1
            continue
        ult = max(ult, idc)
        ini, fi = _dates(m)
        k = encaixa(nom, ini, cfg.get('calendari', []))
        desc['convocatories'][str(idc)] = {'nom': nom, 'inici': ini, 'fi': fi, 'calendari': k['nom'] if k else None,
                                           'trobada': dt.date.today().isoformat()}
        if k:
            noves.append((idc, nom, k))
        elif ES_TROFEU.search(nom) and not NO_ES.search(nom) and (ini or '9') >= dt.date.today().isoformat() and e.get('ultim'):
            fora.append((idc, nom, ini))
        print(f"  fcn {idc}: {nom} {ini or ''} → {k['nom'] if k else '—'}")
    e.update({'t': time.time(), 'ultim': ult})
    _save(ESTAT, e)
    _save(DESC, desc)
    for idc, nom, ini in fora:                     # trofeus nous que no són al calendari del club: només a l'equip tècnic
        _avisa(f"🏊 Nova competició a la FCN (no és al calendari del club): {nom}\n"
               f"Si hi voleu anar, afegiu-la al calendari i la torre la seguirà.\nhttps://www.natacio.cat/convocation/?id={idc}")
    for idc, nom, k in noves:
        _avisa(f"📄 Nova convocatòria de la FCN: {nom}\n(n. {idc} · {k['inici']}) Ja és al visor: documents, rànquings i avisos.\n"
               f"https://www.natacio.cat/convocation/?id={idc}")
    return bool(noves)


def competicions_descobertes(cfg):
    """Afegeix a cfg['competicions'] les del calendari que ja tenen convocatòria de la FCN i encara no hi són."""
    desc = _load(DESC, {'convocatories': {}})['convocatories']
    ja = {i for c in cfg.get('competicions', []) for i in c.get('fcn', [])}
    per_cal = {}
    cal = cfg.get('calendari', [])
    for idc, x in desc.items():
        k = encaixa(x.get('nom', ''), _data_nom(x.get('nom', ''))[0], cal)
        if k and int(idc) not in ja:
            per_cal.setdefault(k['nom'], []).append(int(idc))
    for k in cfg.get('calendari', []):
        ids = per_cal.get(k['nom'])
        if not ids:
            continue
        if any(k['inici'] <= (c.get('fi') or c.get('inici', '')) and (k.get('fi') or k['inici']) >= c.get('inici', '9')
               and set(c.get('fcn', [])) & set(ids) for c in cfg['competicions']):
            continue
        slug = re.sub(r'[^a-z0-9]+', '-', _sa(k['nom']))[:40].strip('-')
        cfg['competicions'].append({'id': f"fcn-{k['inici'][:4]}-{slug}", 'nom': k['nom'], 'lloc': k.get('lloc', ''),
                                    'inici': k['inici'], 'fi': k.get('fi') or k['inici'], 'piscina': k.get('piscina'),
                                    'fcn': sorted(ids), 'nota': 'Convocatòria de la Federació (trobada automàticament)'})


if __name__ == '__main__':
    cfg = _load(os.path.join(ROOT, 'config.json'), {})
    a = sys.argv[1:]
    if a[:1] == ['--mostra'] and len(a) == 2:
        m = consulta(int(a[1]))
        print(json.dumps({k: (v if not isinstance(v, (list, dict)) else f'[{len(v)}]') for k, v in m.items()}, ensure_ascii=False, indent=1))
        print('Dates trobades:', _dates(m))
        print('Encaixa amb:', (encaixa(m.get('competitionName', ''), _dates(m)[0], cfg.get('calendari', [])) or {}).get('nom'))
        for k in ('convocations', 'gddocuments'):
            for x in (m.get(k) or [])[:2]:
                print(k, json.dumps(x, ensure_ascii=False)[:400])
    elif a[:1] == ['--ara']:
        cerca(cfg, forca=True)
    elif a[:1] == ['--rang'] and len(a) == 3:
        cerca(cfg, int(a[1]), int(a[2]), forca=True)
    else:
        print(__doc__)
