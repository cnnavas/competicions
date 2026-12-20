#!/usr/bin/env python3
"""v34 · Enllaços públics d'una sola competició (els del Telegram).

L'enllaç porta ?c=<competició>&k=<clau>. La clau surt del TORRE_SECRET (només és a la torre), així que
amb l'enllaç d'una competició no se'n pot fer un altre per a una altra. A dades/public.json només hi ha
el resum (SHA-256) de cada clau, que és el que comprova el visor.
"""
import hashlib
import hmac
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import marques

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = 'https://cnnavas.github.io/competicions/'


def clau(cid):
    s = (marques._env().get('TORRE_SECRET') or '').encode()
    return hmac.new(s, ('visor|' + cid).encode(), hashlib.sha256).hexdigest()[:14] if s else ''


def enllac(cid):
    k = clau(cid)
    return f'{BASE}?c={cid}&k={k}#{cid}' if k else f'{BASE}#{cid}'


def publica(cfg, dades):
    """Escriu dades/public.json amb el resum de la clau de cada competició."""
    out = {}
    for c in cfg.get('competicions', []):
        k = clau(c['id'])
        if k:
            out[c['id']] = hashlib.sha256(k.encode()).hexdigest()
    p = os.path.join(dades, 'public.json')
    try:
        if json.load(open(p)) == out:
            return
    except Exception:
        pass
    json.dump(out, open(p, 'w'), indent=0)


if __name__ == '__main__':
    print(enllac(sys.argv[1]) if len(sys.argv) > 1 else __doc__)
