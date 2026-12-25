"""v44 · Nedadors del club convocats per una federació (selecció catalana, FFAA…).

Als resultats d'aquestes competicions, al camp «club» no hi surt el club sinó la federació
(«Cataluña», «Catalunya», «Federació Catalana»…). Aquí es busquen els nedadors del club pel nom
i els cognoms (i l'any de naixement) a la llista de Temps › NEDADORS que la torre ja té
(~/.cnn-marques.json, mai a GitHub). Si n'hi ha un, la fila passa a dir el club i es guarda
la federació a «sel», perquè tot el que ve després (visor, avisos, MMP, Temps) el tracti com del club.

Només es fa quan el «club» és una federació o una selecció: si un nom del club surt amb un altre
club, és un altre nedador amb el mateix nom (o un error) i no es toca.
"""
import re

import marques

FEDERACIO = re.compile(r'catalun|federaci|selecci|\bfcn\b|\bfed\b|^cat$', re.I)


def es_federacio(club):
    return bool(FEDERACIO.search(marques._sa(club or '')))


def aplica(res, club, dades=None):
    """Retorna quantes files ha canviat."""
    d = dades if dades is not None else marques._llegeix()
    ned = [dict(n, _t=marques._tokens(n.get('nom'))) for n in d.get('nedadors', [])]
    ned = [n for n in ned if len(n['_t']) >= 2]            # nom i com a mínim un cognom
    if not ned:
        return 0
    canvis = 0
    for e in res.get('events', []):
        if e.get('relay'):
            continue                                       # un relleu de la selecció no és del club
        for part in (e.get('results'), e.get('start')):
            for g in (part or {}).get('groups', []):
                for r in g.get('rows', []):
                    if r.get('sel') or r.get('members') or not es_federacio(r.get('club')):
                        continue
                    t = marques._tokens(r.get('name'))
                    any_ = str(r.get('year') or '')[-2:]
                    cands = [n for n in ned if n['_t'] <= t and (not any_ or not n.get('any') or str(n['any'])[-2:] == any_)]
                    if len(cands) > 1:
                        mx = max(len(n['_t']) for n in cands)
                        cands = [n for n in cands if len(n['_t']) == mx]
                    if len(cands) == 1:
                        r['sel'] = r.get('club')
                        r['club'] = club.get('nom', 'C.N. Navàs')
                        canvis += 1
    return canvis
