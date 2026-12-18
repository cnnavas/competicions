#!/usr/bin/env python3
"""v29 · Fitxa de les competicions de la FCN a partir de la normativa.

Per a cada competició del visor que ve d'una convocatòria de la FCN, la torre baixa la normativa (dues vegades
al dia, i de nou si la FCN la canvia), en treu el que pot i ho desa a dades/<id>/fitxa.json:
instal·lació, piscina, carrers, relleus, accés, marques vàlides, preinscripció, inscripció i llistes.
El visor ho ensenya a «ℹ️ Fitxa de la competició» amb l'avís que, en cas de dubte, mana la normativa.

Prova a mà:
    python3 scripts/fitxa_fcn.py --docs 6492        → documents de la convocatòria
    python3 scripts/fitxa_fcn.py --text 6492        → text de la normativa
    python3 scripts/fitxa_fcn.py --fitxa 6492       → la fitxa que en trauria
    python3 scripts/fitxa_fcn.py --ara              → revisa ara totes les competicions
"""
import datetime as dt
import json
import os
import re
import time
import subprocess
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ranquing

NORMA = re.compile(r'normativa|instruccions|instrucciones|reglament|bases|convocat', re.I)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
ESTAT = os.path.join(os.path.dirname(ROOT), '.cnn-fitxes.json')
CADA = 12 * 3600
D = r'(\d{1,2}/\d{1,2}/\d{4})'


def baixa_text(u):
    req = urllib.request.Request(u, headers={'User-Agent': ranquing.UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = r.read()
    with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
        f.write(data)
        f.flush()
        return subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', f.name, '-'], capture_output=True).stdout.decode('utf-8', 'replace')



def _iso(d):
    dd, mm, aa = d.split('/')
    return f'{aa}-{int(mm):02d}-{int(dd):02d}'


def _data_despres(t, etiqueta):
    m = re.search(etiqueta + r'[^\n]*?' + D, t, re.I)
    return _iso(m.group(1)) if m else None


def extreu(t, repesca=False):
    """Fitxa a partir del text de la normativa. Només el que surt clar; la resta es deixa en blanc."""
    f = {}
    if repesca and re.search(r'\bRepesca\b', t):              # la part de la repesca ve després del títol «Jornada Repesca»
        m = re.search(r'Jornada\s+Repesca', t, re.I)
        t_ins = t[m.start():] if m else t
    else:
        t_ins = t
    m = re.search(r"instal[·.]?laci[óo] (?:de |del |d[’'])?([A-ZÀ-Ú][^\n(,]{2,60})", t)
    if m:
        f['installacio'] = m.group(1).strip(' .').title()
    m = re.search(r'\bP-?\s?(25|50)\s?m\b', t) or re.search(r'piscina (?:coberta |descoberta )?de (25|50) ?m(?:etres)?\b(?! ?(?:\.|,)? ?(?:si|per))', t, re.I)
    if m and not re.search(r'(obtingut|acreditat)[^\n]{0,40}$', t[max(0, m.start() - 60):m.start()], re.I):
        f['piscina'] = int(m.group(1))
    m = re.search(r'(\d{1,2}) carrers', t, re.I)
    if m:
        f['carrers'] = int(m.group(1))
    m = re.search(r'Marques v[àa]lides[^\n]*?' + D + r'\s*(?:a|al|fins|-|–)\s*' + D, t, re.I)
    if m:
        f['marques'] = f'{m.group(1)} – {m.group(2)}'
    pre = _data_despres(t, r'Tancament\s+Preinscripci')
    if pre:
        f['preinscripcio'] = pre
    ter = _data_despres(t_ins, r'Tancament\s+[Ii]nscripci')
    if ter:
        f['termini'] = ter
    lp = _data_despres(t_ins, r'Llistat\s+(?:de\s+)?(?:participants\s+)?provisional')
    ld = _data_despres(t_ins, r'Llistat\s+(?:de\s+)?(?:participants\s+)?definitiu')
    if lp:
        f['llista_prov'] = lp
    if ld:
        f['llista_def'] = ld
    if re.search(r'PROGRAMA', t):
        f['relleus'] = 'Sí' if re.search(r'relleu|4\s?x\s?(50|100|200)', t, re.I) else 'No'
    acc = []
    if re.search(r'm[íi]nim(a|es)\b', t, re.I):
        acc.append('Marca mínima')
    elif re.search(r"tall de participaci", t, re.I):
        acc.append('Temps acreditat (tall per nombre de sèries)')
    elif re.search(r'r[àa]nquing[^\n]{0,40}(acc[ée]s|classifica)', t, re.I):
        acc.append('Per rànquing')
    m = re.search(r'categoria (benjamina|alevina|infantil|j[úu]nior|absoluta)', t, re.I)
    if m and not acc:
        acc.append('Categoria ' + m.group(1).lower())
    m = re.search(r'proves per nedador[^\n]*?(\d)', t, re.I) or re.search(r'm[àa]xim (?:de )?(\d) proves', t, re.I)
    if m:
        acc.append(f'màx. {m.group(1)} proves')
    if acc:
        f['acces'] = ', '.join(acc)
    return f


def _normativa(docs):
    """El document de la normativa (en català si n'hi ha) i, si existeixen, les instruccions tècniques."""
    nor = [d for d in docs if re.search(r'normativa|reglament|bases', d['nom'], re.I) and not re.search(r'english|castell', d['nom'], re.I)]
    nor = nor or [d for d in docs if re.search(r'normativa|reglament|bases', d['nom'], re.I)]
    it = [d for d in docs if re.search(r'instruccions', d['nom'], re.I)]
    return (nor[:1] + it[:1]) or None


def fitxa(idc, repesca=False):
    nom, docs = ranquing.fcn_docs(idc)
    tria = _normativa(docs)
    if not tria:
        return None, None
    f, font = {}, []
    for d in tria:
        t = baixa_text(d['u'])
        for k, v in extreu(t, repesca).items():
            f.setdefault(k, v)
        font.append(f"{d['id']}@{d['data']}")
    f['normativa'] = tria[0]['u']
    f['auto'] = True
    return f, '|'.join(font)


def revisa(cfg, forca=False):
    """Fitxa de cada competició amb convocatòria de la FCN (2 cops al dia; només torna a llegir si la FCN canvia el document)."""
    e = _load(ESTAT)
    if not forca and time.time() - e.get('t', 0) < CADA:
        return False
    canvis = False
    avui = dt.date.today().isoformat()
    for c in cfg.get('competicions', []):
        if not c.get('fcn') or (c.get('fi') or c.get('inici', '')) < avui:
            continue
        idc = c['fcn'][0]
        try:
            nom, docs = ranquing.fcn_docs(idc)
            tria = _normativa(docs)
            if not tria:
                continue
            font = '|'.join(f"{d['id']}@{d['data']}" for d in tria)
            if e.get(c['id']) == font and not forca:
                continue
            f, font = fitxa(idc, 'repesca' in c.get('nom', '').lower())
            os.makedirs(os.path.join(DADES, c['id']), exist_ok=True)
            p = os.path.join(DADES, c['id'], 'fitxa.json')
            json.dump(f, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            e[c['id']] = font
            canvis = True
            print('  ✓ fitxa', c['id'], ', '.join(f))
        except Exception as ex:
            print('  ! fitxa', c['id'], ex)
    e['t'] = time.time()
    json.dump(e, open(ESTAT, 'w'), indent=1)
    return canvis


def _load(p):
    try:
        return json.load(open(p))
    except Exception:
        return {}


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) == 2 and a[0] in ('--docs', '--text'):
        nom, docs = ranquing.fcn_docs(int(a[1]))
        print('==', nom)
        for d in docs:
            print('-', d['nom'], '·', d['data'][:10])
        if a[0] == '--text':
            tria = [d for d in docs if NORMA.search(d['nom'])] or docs[:1]
            for d in tria[:2]:
                print('\n==========', d['nom'], '==========')
                t = baixa_text(d['u'])
                print('\n'.join(l.rstrip() for l in t.splitlines() if l.strip())[:9000])
    elif len(a) == 2 and a[0] == '--fitxa':
        print(json.dumps(fitxa(int(a[1]))[0], ensure_ascii=False, indent=1))
    elif a[:1] == ['--ara']:
        import fcn_descobreix
        cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
        fcn_descobreix.competicions_descobertes(cfg)
        print('Canvis:', revisa(cfg, forca=True))
    else:
        print(__doc__)
