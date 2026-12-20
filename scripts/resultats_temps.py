#!/usr/bin/env python3
"""v23 · Resultats del club → Temps › RESULTATS (amb revisió del Jaime).

Quan una competició s'ha acabat, la torre prepara les files del club en el format de Temps › RESULTATS
(una fila per prova; als relleus, una fila per rellevista amb Estat «Relleu») i les envia a l'Apps Script
«CNN App · servidor» (acció «resultatsTorre»). Allà queden a la pestanya RESULTATS_VISOR de «CNN App · dades»
per revisar-les; el Jaime les passa a Temps amb ⚙️ App CNN › 📥 Passar resultats del visor a Temps.
Les llicències només viatgen torre → Apps Script (mai a GitHub).

Si la Federació corregeix algun resultat i les files canvien, es tornen a enviar (substitueixen les pendents).

Prova a mà:
    python3 scripts/resultats_temps.py --mostra cchj-2627   → les files que enviaria
    python3 scripts/resultats_temps.py --envia cchj-2627    → les envia ara (encara que ja s'hagin enviat)
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.request

import marques
import telegram

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
ESTAT = os.path.join(marques.CASA, '.cnn-resultats-temps.json')
DIES_ENRERE = 14            # només competicions acabades fa com a molt 2 setmanes
ESTILS_RELLEU = ['Esquena', 'Braça', 'Papallona', 'Lliure']


def secs(t):
    if not t:
        return None
    p = str(t).replace(',', '.').split(':')
    try:
        return round(sum(float(x) * 60 ** i for i, x in enumerate(reversed(p))), 2)
    except ValueError:
        return None


def mmss(s):
    m = int(s // 60)
    return f"{m:02d}:{s - m * 60:05.2f}"


def acabada(c, res):
    fi = c.get('fi') or c.get('inici')
    if fi:
        d = dt.date.fromisoformat(fi)
        avui = dt.date.today()
        return d < avui <= d + dt.timedelta(days=DIES_ENRERE)
    return False


def _data_iso(d):
    try:
        return dt.datetime.strptime(d, '%d/%m/%Y').date().isoformat()
    except Exception:
        return ''


def _net(t):
    import unicodedata
    return ' '.join(unicodedata.normalize('NFKD', str(t).lower()).encode('ascii', 'ignore').decode().split())


def files(c, res, club, dades=None):
    """Llista de files: {data, comp, piscina, crono, nadador, ll, prova, estat, s, temps, parcials[], obs, clau}"""
    d = dades if dades is not None else marques._llegeix()
    ned = [dict(n, _t=marques._tokens(n.get('nom'))) for n in d.get('nedadors', [])]
    per_ll = {n['ll']: n for n in ned}
    nom_comp = res.get('meet', {}).get('name') or c.get('nom') or c['id']
    lloc = c.get('lloc') or res.get('meet', {}).get('place')
    comp_txt = f"{nom_comp} ({lloc})" if lloc and lloc.lower() not in nom_comp.lower() else nom_comp
    pisc = marques.piscina_comp(c, res, d)
    crono = 'Manual' if c.get('crono') == 'manual' else 'Electrònic'
    amb_final = {e['num'] for e in res.get('events', []) if e.get('final')}
    out = []

    def nedador(nom_fcn, any_):
        ll = marques._llicencia(nom_fcn, any_, ned)
        n = per_ll.get(ll)
        if n:
            return n['nom'], ll
        if ',' in nom_fcn:                                   # «LOPEZ PEREZ, Julia» → «Julia Lopez Perez»
            cog, pn = [x.strip() for x in nom_fcn.split(',', 1)]
            return f"{pn} {cog.title()}", ''
        return nom_fcn.title(), ''

    # v40: l'ordre dels relleus que el club indica al visor (dades/<id>/relleus.json) quan el PDF no porta els noms
    try:
        manual = json.load(open(os.path.join(DADES, c['id'], 'relleus.json'), encoding='utf-8'))
    except Exception:
        manual = {}
    canon = {}
    for e0 in res.get('events', []):
        if e0.get('relay'):
            continue
        for part in ('results', 'start', 'entry'):
            for g0 in (e0.get(part) or {}).get('groups', []):
                for x0 in g0.get('rows', []):
                    nm = x0.get('name', '')
                    if ',' in nm:
                        cog, pn = [t.strip() for t in nm.split(',', 1)]
                        canon.setdefault(_net(f"{pn} {cog}"), (nm, x0.get('year', '')))

    for e in res.get('events', []):
        r = e.get('results')
        if not r or r.get('provisional'):
            continue
        data = _data_iso(r.get('date', ''))
        for g in r.get('groups', []):
            for x in g.get('rows', []):
                if not telegram.es_club(x.get('club') or x.get('name', ''), club):
                    continue
                if e.get('final'):
                    fase = 'Final'
                elif e['num'] in amb_final:
                    fase = 'Prelim'
                else:
                    fase = ''
                if e.get('relay'):                      # com a Temps: la 1a posta compta (OK); la resta, «Relleu» sense temps oficial
                    t_rel = x.get('time') or x.get('status') or ''
                    ord_eq = f"equip {telegram.ord_txt(x['place'], 'M')} ({t_rel})" if x.get('place') else f"equip ({t_rel})"
                    nom_rel = f"relleu {e.get('legs') or 4}x{e['distance']} {e.get('style', '')}"
                    membres = x.get('members') or []
                    mk = manual.get(f"{e['num']}|{'F' if e.get('final') else ''}|{x.get('name', '')}")
                    if mk and any(mk.get('noms') or []):
                        postes = x.get('postes') or []
                        membres = []
                        for j, n in enumerate(mk['noms']):
                            if not n:
                                continue
                            nf, an = canon.get(_net(n), (n, ''))
                            membres.append({'name': nf, 'year': an, 'leg': postes[j] if j < len(postes) else None})
                    for i, m in enumerate(membres):
                        nom, ll = nedador(m.get('name', ''), m.get('year'))
                        estil = ESTILS_RELLEU[i] if e.get('style') == 'Estils' and i < 4 else e.get('style', '')
                        s = secs(m.get('leg'))
                        parc = []
                        if i == 0 and m.get('split') and s:
                            a50 = secs(m['split'])
                            if a50 and e['distance'] == 100:
                                parc = [a50, round(s - a50, 2)]
                        if i == 0:
                            obs = f"1a posta {nom_rel} · {ord_eq}"
                        else:
                            obs = f"{i + 1}a posta {nom_rel} · NO oficial (sortida llançada) · {ord_eq}"
                        out.append({'data': data, 'comp': comp_txt, 'piscina': pisc, 'crono': crono, 'nadador': nom, 'll': ll,
                                    'prova': f"{e['distance']} {estil}",
                                    'estat': ('OK' if i == 0 else 'Relleu') if s else ('DSQ' if x.get('status') == 'DSQ' else 'Baixa'),
                                    's': s if i == 0 else None, 'temps': mmss(s) if s else '', 'parcials': parc, 'obs': obs,
                                    'revisa': e.get('style') == 'Estils'})
                    continue
                nom, ll = nedador(x.get('name', ''), x.get('year'))
                st = x.get('status')
                s = secs(x.get('time')) if not st else None
                estat = 'OK' if s else ('DSQ' if st == 'DSQ' else 'Baixa')
                parc, ant = [], 0.0
                for sp in x.get('splits') or []:
                    v = secs(sp.get('t'))
                    if v is None:
                        parc = []
                        break
                    parc.append(round(v - ant, 2))
                    ant = v
                if len(parc) < 2 or len(parc) > 8:
                    parc = []
                if estat == 'OK':
                    obs = f"pos. {x['place']}" + (f" · {fase}" if fase else '') if x.get('place') else (fase or '')
                elif estat == 'DSQ':
                    obs = (f"{fase} · " if fase else '') + 'desqualificat'
                else:
                    obs = 'No presentat' if st in ('BX', 'DNS', 'NP') else (st or '')
                out.append({'data': data, 'comp': comp_txt, 'piscina': pisc, 'crono': crono, 'nadador': nom, 'll': ll,
                            'prova': f"{e['distance']} {e.get('style', '')}", 'estat': estat, 's': s,
                            'temps': mmss(s) if s else '', 'parcials': parc, 'obs': obs})
    for f in out:
        f.setdefault('revisa', False)
    return out


def envia(c, fs, comp_txt):
    cfg = marques._env()
    if not cfg.get('APPS_URL') or not cfg.get('TORRE_SECRET'):
        print('  resultats → Temps: falten APPS_URL / TORRE_SECRET a ~/.cnn-telegram.env')
        return None
    cos = {'accio': 'resultatsTorre', 'secret': cfg['TORRE_SECRET'], 'comp': c['id'], 'nom': comp_txt, 'files': fs}
    try:
        req = urllib.request.Request(cfg['APPS_URL'], json.dumps(cos).encode(), {'Content-Type': 'text/plain;charset=utf-8'})
        with urllib.request.urlopen(req, timeout=180) as r:
            d = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print('  ! resultats → Temps', type(e).__name__, e)
        return None
    if not d.get('ok'):
        print('  ! resultats → Temps: el servidor diu', d.get('error'))
        return None
    print(f"  resultats → Temps ({c['id']}): {d.get('noves')} files per revisar · {d.get('jaHiSon')} ja hi eren")
    return d


def revisa(cfg):
    """Ho crida actualitza.py: envia les competicions acabades amb files noves o canviades."""
    try:
        fet = json.load(open(ESTAT, encoding='utf-8'))
    except Exception:
        fet = {}
    dades = None
    for c in cfg.get('competicions', []):
        cami = os.path.join(DADES, c['id'], 'resultats.json')
        if not os.path.exists(cami):
            continue
        try:
            res = json.load(open(cami, encoding='utf-8'))
        except Exception:
            continue
        if not acabada(c, res):
            continue
        if dades is None:
            dades = marques.baixa()
        fs = files(c, res, cfg['club'], dades)
        if not fs:
            continue
        h = hashlib.sha1(json.dumps(fs, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if fet.get(c['id']) == h:
            continue
        if envia(c, fs, fs[0]['comp']):
            fet[c['id']] = h
            tmp = ESTAT + '.tmp'
            json.dump(fet, open(tmp, 'w', encoding='utf-8'), indent=1)
            os.replace(tmp, ESTAT)


if __name__ == '__main__':
    cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    if len(sys.argv) == 3 and sys.argv[1] in ('--mostra', '--envia'):
        c = next((x for x in cfg['competicions'] if x['id'] == sys.argv[2]), None)
        if not c:
            sys.exit('No trobo ' + sys.argv[2] + ' a config.json')
        res = json.load(open(os.path.join(DADES, c['id'], 'resultats.json'), encoding='utf-8'))
        fs = files(c, res, cfg['club'], marques.baixa())
        for f in fs:
            print(f"{f['data']}  {f['nadador']:22} {f['ll'] or '¿?':8} {f['prova']:14} {f['estat']:6} {f['temps']:9} "
                  f"{' '.join(f'{p:.2f}' for p in f['parcials']):28} {f['obs']}")
        print(f"{len(fs)} files · {sum(1 for f in fs if not f['ll'])} sense llicència · piscina {fs[0]['piscina'] if fs else '?'} · {fs[0]['crono'] if fs else ''}")
        if sys.argv[1] == '--envia' and fs:
            envia(c, fs, fs[0]['comp'])
    else:
        print(__doc__)
