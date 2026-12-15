#!/usr/bin/env python3
"""v14 · Rànquings d'accés de la FCN (p. ex. DS Nedador Complet de Reis) llegits del PDF.

Al PDF el color de cada fila diu l'estat:  negre = classificat · gris = no classificat · vermell = renúncia/baixa.
Es desa a dades/<id>/ranquing.json, per a cada sexe i any: quants classificats, no classificats i renúncies,
i les files dels nedadors del club (posició, temps, estat i, si no entren, quin lloc ocupen a la llista d'espera).

Config (config.json › competicions › …):  "ranquings": [{"t": "Benjamí", "u": "https://www.natacio.cat/wp-json/files/ow-getFile?file=22801"}]
La torre el torna a baixar com a molt cada 2 hores mentre falti menys d'un mes per a la competició.

Prova a mà:  python3 scripts/ranquing.py fitxer.pdf      → ensenya què ha entès
"""
import datetime as dt
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
UA = 'Mozilla/5.0 (CN Navas visor)'
CADA = 2 * 3600
FILA = re.compile(r'^(\d+)\.\s*(.+?)\s*((?:19|20)\d{2})\s*(.+?)\s+((?:\d+:)?\d{1,2},\d{2})\s+(25M|50M)\s+(\d{2}/\d{2}/\d{2})')
SECCIO = re.compile(r'^(Femen\w*|Mascul\w*)\s*((?:19|20)\d{2})\s*$', re.I)


def _sa(s):
    return unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()


def es_club(nom, club):
    n = re.sub(r'[^a-z]', '', _sa(nom))
    return any(re.sub(r'[^a-z]', '', _sa(b)) in n for b in club.get('buscar', []))


def _estat(color):
    c = tuple(color) if isinstance(color, (list, tuple)) else (color,)
    if len(c) == 3 and c[0] > 0.8 and c[1] < 0.3 and c[2] < 0.3:
        return 'R'                       # vermell: renúncia / baixa
    if len(c) == 1 and c[0] > 0.5 or len(c) == 3 and min(c) > 0.5:
        return 'N'                       # gris: no classificat
    return 'C'                           # negre: classificat


def llegeix(pdf_bytes, club):
    import pdfplumber
    seccions, actual, data, prov = [], None, '', False
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for p in pdf.pages:
            for li in p.extract_text_lines():
                t = li['text'].strip()
                m = SECCIO.match(t.replace(' ', ' '))
                if m:
                    sx = 'F' if m[1].lower().startswith('f') else 'M'
                    if not actual or (actual['sexe'], actual['any']) != (sx, m[2]):
                        actual = {'sexe': sx, 'any': m[2], 'files': []}
                        seccions.append(actual)
                    continue
                if re.match(r'^\d{2}/\d{2}/\d{4}$', t):
                    data = t
                if 'Provisional' in t:
                    prov = True
                f = FILA.match(t)
                if f and actual is not None:
                    cols = [c.get('non_stroking_color') for c in li['chars'] if c['text'].strip()]
                    col = max(set(map(str, cols)), key=[str(c) for c in cols].count) if cols else '(0,)'
                    actual['files'].append({'pos': int(f[1]), 'nom': f[2].strip(), 'club': f[4].strip(), 'temps': f[5],
                                            'estat': _estat(eval(col) if col.startswith('(') else (0,))})
    out = []
    for s in seccions:
        fs = s['files']
        nc = sum(1 for x in fs if x['estat'] == 'C')
        nn = sum(1 for x in fs if x['estat'] == 'N')
        nr = sum(1 for x in fs if x['estat'] == 'R')
        meus = [{'pos': x['pos'], 'nom': x['nom'], 'temps': x['temps'], 'estat': x['estat'],
                 'espera': (x['pos'] - nc) if x['estat'] == 'N' else None}
                for x in fs if es_club(x['club'], club)]
        out.append({'sexe': s['sexe'], 'any': s['any'], 'classificats': nc, 'no_classificats': nn, 'renuncies': nr, 'club': meus})
    return {'data': data, 'provisional': prov, 'seccions': out}


def actualitza(cfg, forca=False):
    """Baixa i llegeix els rànquings de les competicions properes. Retorna True si algun ha canviat."""
    avui = dt.date.today().isoformat()
    limit = (dt.date.today() + dt.timedelta(days=31)).isoformat()
    canvi = False
    for c in cfg.get('competicions', []):
        if not c.get('ranquings') or not (avui <= (c.get('fi') or c.get('inici') or '') and (c.get('inici') or '9') <= limit):
            continue
        dest = os.path.join(DADES, c['id'], 'ranquing.json')
        try:
            if not forca and time.time() - os.path.getmtime(dest) < CADA:
                continue
        except OSError:
            pass
        llista = []
        for r in c['ranquings']:
            try:
                req = urllib.request.Request(r['u'], headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    d = llegeix(resp.read(), cfg['club'])
                llista.append(dict(d, t=r.get('t', ''), u=r['u']))
                print(f"  rànquing {r.get('t', '')}: {sum(len(s['club']) for s in d['seccions'])} del club")
            except Exception as e:
                print('  ! rànquing', r.get('t'), type(e).__name__, e)
        if not llista:
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            abans = json.load(open(dest, encoding='utf-8')).get('ranquings')
        except Exception:
            abans = None
        json.dump({'ranquings': llista, 'llegit': dt.datetime.now().isoformat(timespec='minutes')}, open(dest, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        canvi = canvi or llista != abans
    return canvi


if __name__ == '__main__':
    cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    if len(sys.argv) > 1 and sys.argv[1] == '--ara':
        print('canvis:', actualitza(cfg, forca=True))
    elif len(sys.argv) > 1:
        d = llegeix(open(sys.argv[1], 'rb').read(), cfg['club'])
        print('Data', d['data'], '· provisional' if d['provisional'] else '')
        for s in d['seccions']:
            print(f"{s['sexe']} {s['any']}: {s['classificats']} classificats · {s['no_classificats']} no · {s['renuncies']} renúncies")
            for x in s['club']:
                print('   ', x)
    else:
        print(__doc__)
