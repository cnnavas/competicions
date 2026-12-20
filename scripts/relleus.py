#!/usr/bin/env python3
"""v32 · Ordre dels relleus indicat pel club (des del visor en mode admin, pestanya RELLEUS de la App CNN).

La torre ho demana al servidor de la App CNN (com a molt cada 2 minuts) i ho publica a
dades/<competició>/relleus.json, que el visor aplica a les proves de relleus.
Només hi ha noms dels nedadors del club i l'ordre de les postes (res més).

Prova a mà:  python3 scripts/relleus.py --ara
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import marques

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
_ultim = [0]


def revisa(cfg, cada=120):
    """Retorna True si algun relleus.json ha canviat."""
    if time.time() - _ultim[0] < cada:
        return False
    _ultim[0] = time.time()
    c = marques._env()
    if not c.get('APPS_URL') or not c.get('TORRE_SECRET'):
        return False
    try:
        req = urllib.request.Request(c['APPS_URL'], json.dumps({'accio': 'relleusTorre', 'secret': c['TORRE_SECRET']}).encode(),
                                     {'Content-Type': 'text/plain;charset=utf-8'})
        d = json.loads(urllib.request.urlopen(req, timeout=60).read().decode('utf-8'))
    except Exception as e:
        print('  ! relleus', e)
        return False
    if not d.get('ok'):
        print('  ! relleus', d.get('error'))
        return False
    ids = {x['id'] for x in cfg.get('competicions', [])}
    canvi = False
    tots = d.get('relleus') or {}
    cls = d.get('classif') or {}
    for comp in ids:
        p = os.path.join(DADES, comp, 'relleus.json')
        nou = dict(tots.get(comp) or {})
        if cls.get(comp):
            nou['_classif'] = cls[comp]                # v34: classificacions manuals (proves sense resultats a la web)
        try:
            vell = json.load(open(p, encoding='utf-8'))
        except Exception:
            vell = None
        if not nou and vell is None:
            continue
        if nou != vell:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            json.dump(nou, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            print('  ✓ relleus', comp, len(nou))
            canvi = True
    return canvi


if __name__ == '__main__':
    if sys.argv[1:] == ['--ara']:
        cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
        print('Canvis:', revisa(cfg, 0))
    else:
        print(__doc__)
