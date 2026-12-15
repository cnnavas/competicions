#!/usr/bin/env python3
"""v13 · MMP (millor marca personal) dels nedadors del club.

La torre baixa, com a molt un cop per hora, les marques de Temps › RESULTATS
(Apps Script «CNN App · servidor», acció «marquesTorre», amb TORRE_SECRET) i les desa en privat
a ~/.cnn-marques.json (mai a GitHub). Després marca amb "mmp": true els resultats de la competició
que milloren la millor marca anterior (mateixa prova i piscina, abans del primer dia de la competició).
Al visor públic només hi va la marca "mmp": true, mai el temps anterior.

Prova a mà (pestanya de la torre):
    python3 scripts/marques.py --baixa            → baixa les marques ara i diu quantes n'hi ha
    python3 scripts/marques.py --mostra cchj-2627 → llista les MMP que trobaria en aquella competició
"""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASA = os.path.dirname(ROOT)
ENV = os.environ.get('CNN_TELEGRAM_ENV', os.path.join(CASA, '.cnn-telegram.env'))
FITXER = os.path.join(CASA, '.cnn-marques.json')
CADA = 3600          # segons entre baixades

ESTILS = [('L', ('lliure', 'libre', 'free', 'crol')), ('E', ('esquena', 'espalda', 'back')),
          ('B', ('braca', 'braza', 'breast')), ('P', ('papallona', 'mariposa', 'fly', 'butter')),
          ('X', ('estils', 'estilos', 'medley', 'im'))]


def _sa(s):
    return unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()


def _env():
    c = {}
    try:
        for l in open(ENV, encoding='utf-8'):
            if '=' in l and not l.lstrip().startswith('#'):
                k, v = l.strip().split('=', 1)
                c[k.strip()] = v.strip().strip('"\'')
    except OSError:
        pass
    return c


def clau_prova(dist, estil):
    e = _sa(estil)
    for k, paraules in ESTILS:
        if any(p in e for p in paraules):
            return f'{int(dist)}|{k}'
    return None


def clau_temps(prova):
    """«100 Braça» → «100|B»."""
    m = re.match(r'\s*(\d+)\s*(?:m\b)?\s*(.*)', str(prova or ''))
    return clau_prova(m[1], m[2]) if m else None


def piscina(txt):
    d = re.findall(r'(25|50)', str(txt or ''))
    return d[0] if d else ''


def baixa(forca=False):
    """Baixa les marques si fa més d'una hora (o si forca). Retorna les dades (o les que ja hi havia)."""
    try:
        if not forca and time.time() - os.path.getmtime(FITXER) < CADA:
            return json.load(open(FITXER, encoding='utf-8'))
    except OSError:
        pass
    c = _env()
    if not c.get('APPS_URL') or not c.get('TORRE_SECRET'):
        print('  marques: falten APPS_URL / TORRE_SECRET a ~/.cnn-telegram.env')
        return _llegeix()
    try:
        req = urllib.request.Request(c['APPS_URL'], json.dumps({'accio': 'marquesTorre', 'secret': c['TORRE_SECRET']}).encode(),
                                     {'Content-Type': 'text/plain;charset=utf-8'})
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print('  ! marques', type(e).__name__, e)
        return _llegeix()
    if not d.get('ok'):
        print('  ! marques: el servidor diu', d.get('error'))
        return _llegeix()
    tmp = FITXER + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, FITXER)
    print(f"  marques: {len(d.get('marques', []))} marques de {len(d.get('nedadors', []))} nedadors")
    return d


def _llegeix():
    try:
        return json.load(open(FITXER, encoding='utf-8'))
    except Exception:
        return {}


def _secs(t):
    try:
        p = str(t).replace(',', '.').split(':')
        return float(p[-1]) + (int(p[-2]) * 60 if len(p) > 1 else 0)
    except Exception:
        return None


def _tokens(nom):
    return set(re.findall(r'[a-z]+', _sa(nom)))


def _llicencia(nom, any_, nedadors):
    """Nom de la Federació («IWAN STAWIANA, Claudia») → llicència de Temps («Claudia Iwan»)."""
    t = _tokens(nom)
    cands = [n for n in nedadors if n['_t'] and n['_t'] <= t]
    if any_ and len(cands) > 1:
        cands = [n for n in cands if not n.get('any') or str(n['any'])[-2:] == str(any_)[-2:]] or cands
    if len(cands) > 1:                      # el que coincideix amb més paraules
        mx = max(len(n['_t']) for n in cands)
        cands = [n for n in cands if len(n['_t']) == mx]
    return cands[0]['ll'] if len(cands) == 1 else None


def _rang_dates(t):
    """«4-6/12/2026», «3-4/1/2027», «28/9/2026-4/4/2027», «12-14/3/2027» → (inici, fi) ISO, o None."""
    t = str(t or '').replace(' ', '')
    m = re.match(r'^(\d{1,2})(?:/(\d{1,2}))?(?:/(\d{4}))?-(\d{1,2})/(\d{1,2})/(\d{4})$', t) or re.match(r'^(\d{1,2})/(\d{1,2})/(\d{4})$', t)
    if not m:
        return None
    g = m.groups()
    try:
        if len(g) == 3:
            d = dt.date(int(g[2]), int(g[1]), int(g[0]))
            return d.isoformat(), d.isoformat()
        d2 = dt.date(int(g[5]), int(g[4]), int(g[3]))
        d1 = dt.date(int(g[2] or g[5]), int(g[1] or g[4]), int(g[0]))
        return d1.isoformat(), d2.isoformat()
    except ValueError:
        return None


PARAULES = ('infantil', 'junior', 'alevi', 'benjami', 'absolut', 'open', 'reis', 'lliga', 'hivern', 'estiu', 'invierno', 'verano', 'p25', 'p50', 'combinat', 'trials')


def normativa(comp, dades=None):
    """La fila de Temps › COMPETICIONS que correspon a aquesta competició (per dates i paraules del nom)."""
    d = dades if dades is not None else _llegeix()
    ini, fi = comp.get('inici') or '', comp.get('fi') or comp.get('inici') or ''
    nom = set(re.findall(r'[a-z0-9]+', _sa(comp.get('nom'))))
    millor, punts = None, 0
    for n in d.get('competicions', []):
        r = _rang_dates(n.get('dates'))
        if not r or not ini or r[1] < ini or r[0] > fi:
            continue
        pn = set(re.findall(r'[a-z0-9]+', _sa(n.get('nom', '') + ' ' + n.get('clau', ''))))
        p = 1 + len({w for w in PARAULES if w in nom and w in pn})
        if 'hivern' in nom and 'invierno' in pn or 'estiu' in nom and 'verano' in pn:
            p += 1
        llarga = (dt.date.fromisoformat(r[1]) - dt.date.fromisoformat(r[0])).days > 6   # p. ex. una lliga de tota la temporada
        if p == 1 and llarga:
            continue                    # només coincideixen les dates: no és la mateixa competició
        if p > punts:
            millor, punts = n, p
    return millor


def piscina_comp(comp, res, dades=None):
    if comp.get('piscina'):
        return str(comp['piscina'])
    n = normativa(comp, dades)
    if n and piscina(n.get('piscina')):
        return piscina(n['piscina'])
    p = piscina(re.sub(r'\d{4}', '', (comp.get('nom') or '') + ' ' + ((res or {}).get('meet') or {}).get('name', '')).replace('P25', ' 25 ').replace('P50', ' 50 '))
    if p:
        return p
    ini = comp.get('inici') or ''
    mes = int(ini[5:7]) if len(ini) >= 7 else 12
    return '25' if mes >= 9 or mes <= 4 else '50'


def marca(res, comp, club, escriu=True, dades=None):
    """Afegeix "mmp": true a les files del club que són MMP. Retorna {(num, final, nom): millora en segons}."""
    from telegram import es_club   # mateix criteri de club
    d = dades if dades is not None else _llegeix()
    if not d.get('marques'):
        return {}
    ned = [dict(n, _t=_tokens(n.get('nom'))) for n in d.get('nedadors', [])]
    ini = comp.get('inici') or min(((e.get('results') or {}).get('date') or '99/99/9999' for e in res.get('events', [])), default='')
    if '/' in ini:
        ini = dt.datetime.strptime(ini, '%d/%m/%Y').date().isoformat()
    pisc = piscina_comp(comp, res, d)
    # tot es compara en cronometratge electrònic: a les marques manuals se'ls suma el que diu Temps › REGLES (NT_01 art. 1.7)
    reg = d.get('regles') or {}
    suma = lambda k: float(reg.get('manual50', 0.29)) if k.startswith('50|') else float(reg.get('manual100', 0.19))
    comp_manual = str(comp.get('crono', '')).upper().startswith('M')
    millor = {}
    for m in d['marques']:
        k = clau_temps(m.get('prova'))
        # només marques de la mateixa prova i la mateixa piscina, d'abans de la competició
        if not k or piscina(m.get('pisc')) != pisc or not m.get('data') or m['data'] >= ini or not m.get('s'):
            continue
        s_ = m['s'] + (suma(k) if m.get('crono') == 'M' else 0)
        kk = (m['ll'], k)
        if kk not in millor or s_ < millor[kk]:
            millor[kk] = s_
    # el millor temps de cada nedador i prova dins d'aquesta competició
    cand = {}
    for e in res.get('events', []):
        r = e.get('results')
        if not r or e.get('relay'):
            continue
        k = clau_prova(e.get('distance') or 0, e.get('style'))
        if not k:
            continue
        for g in r.get('groups', []):
            for row in g.get('rows', []):
                if escriu:
                    row.pop('mmp', None)
                if not es_club(row.get('club', ''), club) or row.get('status') or not row.get('time'):
                    continue
                s = _secs(row['time'])
                ll = _llicencia(row.get('name'), row.get('year'), ned)
                if s is None or not ll:
                    continue
                if comp_manual:
                    s += suma(k)
                kk = (ll, k)
                if kk not in cand or s < cand[kk][0]:
                    cand[kk] = (s, e, row)
    out = {}
    for kk, (s, e, row) in cand.items():
        ant = millor.get(kk)
        if ant and s < ant - 0.001:
            if escriu:
                row['mmp'] = True
            out[(e.get('num'), bool(e.get('final')), row.get('name'))] = round(ant - s, 2)
    return out


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    a = sys.argv[1:]
    if a[:1] == ['--baixa']:
        baixa(forca=True)
    elif a[:1] == ['--mostra'] and len(a) > 1:
        cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
        comp = next((c for c in cfg['competicions'] if c['id'] == a[1]), {'id': a[1]})
        res = json.load(open(os.path.join(ROOT, 'dades', a[1], 'resultats.json'), encoding='utf-8'))
        m = marca(res, comp, cfg['club'], escriu=False)
        n = normativa(comp)
        print(f"Normativa a Temps: {n['nom'] if n else '— no trobada (es dedueix pel calendari)'}")
        print(f"Piscina {piscina_comp(comp, res)} · crono {'manual' if str(comp.get('crono','')).upper().startswith('M') else 'electrònic'} · {len(m)} MMP")
        for (num, fin, nom), dif in sorted(m.items(), key=lambda x: x[0][2]):
            print(f"  {nom} · prova {num}{' final' if fin else ''} · −{dif:.2f} s")
    else:
        print(__doc__)
