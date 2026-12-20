#!/usr/bin/env python3
"""v41 · PDF de progressió de Splash (ProgressionDetails.pdf i ProgressionSummary.pdf).

L'organització els penja quan s'ha acabat la competició:
  · Detall: per a cada nedador, cada prova amb lloc, temps, punts, marca d'inscripció i % de progressió.
    Serveix per omplir les proves que no tenen resultats a la web (p. ex. les eliminatòries de 50 m).
  · Sumari: rànquing de progressió per clubs (el % de millora de cada club).
Quan surten, la torre dona la competició per acabada.

Prova a mà:  python3 scripts/progressio.py ProgressionDetails.txt ProgressionSummary.txt
"""
import json
import re
import sys

TIME = r'(?:\d{1,2}:)?\d{1,2}[.,]\d{2}'
ESTILS = {'lliure': 'Lliure', 'esquena': 'Esquena', 'braça': 'Braça', 'braca': 'Braça', 'papallona': 'Papallona', 'estils': 'Estils'}
NED = re.compile(r'^\s{1,4}(?P<nom>[^,\d][^,]*,[^,\d]+),\s*(?P<any>\d{4})\s*\(\d+ anys\),\s*(?P<gen>Fem|Masc)\.\s*(?P<pb>\d+|-)?\s*$')
PROVA = re.compile(r'^\s{4,}(?P<dist>\d+)m\s+(?P<estil>\S+)')


def detall(text):
    """[{nom, any, club, gen, dist, estil, lloc, estat, temps, pts, inscr, pct}]"""
    out, club, ned = [], None, None
    for l in text.splitlines():
        if not l.strip() or 'Splash Meet' in l or 'Progressió dels' in l or re.match(r'^\s+Prova\s+Fase', l):
            continue
        m = NED.match(l)
        if m:
            ned = {'nom': ' '.join(m['nom'].split()), 'any': m['any'][2:], 'gen': 'F' if m['gen'] == 'Fem' else 'M', 'club': club}
            continue
        m = PROVA.match(l)
        if m and ned:
            t = re.split(r'\s{2,}', l.strip())
            if len(t) < 4:
                continue
            lloc = t[2]
            x = dict(ned, dist=int(m['dist']), estil=ESTILS.get(m['estil'].lower(), m['estil']))
            if re.fullmatch(r'\d+\.', lloc):
                x['lloc'] = int(lloc[:-1])
                x['temps'] = t[3] if re.fullmatch(TIME, t[3]) else None
                x['pts'] = int(t[4]) if len(t) > 4 and t[4].isdigit() else None
                x['inscr'] = t[5] if len(t) > 5 and re.fullmatch(TIME, t[5]) else None
            else:
                x['estat'] = {'BX': 'Baixa', 'DSQ': 'DSQ', 'NP': 'NP'}.get(lloc, lloc)
            pc = re.search(r'(\d+)%\s*$', l)
            x['pct'] = int(pc[1]) if pc else None
            out.append(x)
            continue
        # capçalera de club: text a l'esquerra i el nombre de MMP a la dreta
        if not l.startswith(' ') and re.search(r'\s{6,}(\d+|-)\s*$', l):
            club = re.split(r'\s{6,}', l.strip())[0]
            ned = None
    return out


def sumari(text):
    """[{lloc, club, pct, nedadors, resultats}] ordenat pel rànquing."""
    out, ant = [], None
    for l in text.splitlines():
        m = re.match(r'^\s+(?:(\d+)\.)?\s+(\S.*?)\s{2,}(\S+)\s+(.*?)\s(\d+)%\s*$', l)
        if not m or 'Sumari de' in l:
            continue
        lloc = int(m[1]) if m[1] else ant
        ant = lloc
        nums = re.findall(r'\d+%|\d+|-', m[4])
        out.append({'lloc': lloc, 'club': m[2].strip(), 'pct': int(m[5]), 'detall': ' '.join(nums)})
    return out


def omple(res, files, es_club=None):
    """Afegeix a resultats.json les proves que no tenen resultats a partir del detall de progressió."""
    evs = res.get('events', [])
    for e in evs:
        if e.get('relay') or e.get('results'):
            continue
        cand = [x for x in files if x['dist'] == e.get('distance') and x['estil'] == e.get('style') and x['gen'] == str(e.get('gender') or '')[:1].upper()]
        if not cand:
            continue
        germans = [o for o in evs if not o.get('relay') and o.get('distance') == e.get('distance') and o.get('style') == e.get('style') and o.get('gender') == e.get('gender')]
        if any(o.get('results') for o in germans if o is not e) and len(germans) > 1:
            continue                                   # la prova ja té resultats en una altra fase: no hi barregem res
        rows = sorted(cand, key=lambda x: (x.get('lloc') is None, x.get('lloc') or 0))
        pt = e.get('start') or e.get('entry') or {}
        e['results'] = {'date': pt.get('date'), 'hour': pt.get('hour'), 'pdf': 'ProgressionDetails.pdf', 'progressio': True,
                        'groups': [{'label': '1a ronda per temps (del resum de progressió)', 'rows': [
                            {'place': x.get('lloc'), 'status': x.get('estat'), 'name': x['nom'], 'year': x['any'], 'club': x.get('club') or '',
                             'time': x.get('temps'), **({'pts': x['pts']} if x.get('pts') else {})} for x in rows]}]}
    return res


if __name__ == '__main__':
    d = detall(open(sys.argv[1], encoding='utf-8').read())
    print(len(d), 'files ·', d[:2])
    if len(sys.argv) > 2:
        print(json.dumps(sumari(open(sys.argv[2], encoding='utf-8').read()), ensure_ascii=False, indent=1))
