#!/usr/bin/env python3
"""v28b · Fitxa de les competicions de la FCN a partir de la normativa (pas 1: veure com són les normatives).

Prova a mà:
    python3 scripts/fitxa_fcn.py --docs 6492        → documents de la convocatòria
    python3 scripts/fitxa_fcn.py --text 6492        → text de la normativa (o instruccions tècniques)
"""
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ranquing

NORMA = re.compile(r'normativa|instruccions|instrucciones|reglament|bases|convocat', re.I)


def baixa_text(u):
    req = urllib.request.Request(u, headers={'User-Agent': ranquing.UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = r.read()
    with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
        f.write(data)
        f.flush()
        return subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', f.name, '-'], capture_output=True).stdout.decode('utf-8', 'replace')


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
    else:
        print(__doc__)
