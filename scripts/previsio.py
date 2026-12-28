"""v46 · Previsió horària de la FCN (PDF «PREVISIO_HORARIA») → resum per sessions.

De cada sessió: obertura de la instal·lació, escalfaments, inici de la competició, sortida dels esportistes
i la llista de proves (número, tipus, hora d'inici i de final, prova, any i sexe).
El PDF té les sessions en columnes, una al costat de l'altra: es parteix cada línia per la columna «Nº».
"""
import re
import subprocess
import urllib.request

HORA = re.compile(r'(?<![\d:])(\d{1,2}:\d{2})(?![\d:])')
UA = 'Mozilla/5.0 (CNN visor)'


def text_pdf(dades):
    r = subprocess.run(['pdftotext', '-layout', '-', '-'], input=dades, capture_output=True, timeout=60)
    return r.stdout.decode('utf-8', 'replace')


def _talls(linia):
    """Posicions on comença cada sessió (columnes «Nº» de la capçalera)."""
    return [m.start() for m in re.finditer(r'N[º°o]\s', linia)]


def _troç(t):
    t = t.rstrip()
    if not t.strip():
        return None
    hores = list(HORA.finditer(t))
    if not hores:
        return None
    ini = hores[0]
    abans = t[:ini.start()].split()
    m = re.match(r'(.+?)(?=\s{2,}|$)', t[ini.end():].lstrip())
    desc = m.group(1).strip() if m else ''
    resta = t[ini.end():].lstrip()[len(desc):]
    num = abans[0] if abans and abans[0].isdigit() else ''
    tipus = abans[1] if len(abans) > 1 and num else ''
    fi = hores[-1].group(1) if len(hores) > 1 else ''
    any_ = re.search(r'\b(20\d\d)\b', resta)
    extra = re.match(r'\s*(Pr\.\s*\w+|[A-ZÀ-Úa-zà-ú][^\d]{2,}?)(?=\s{2,}|$)', resta)
    return {'num': num, 'tipus': tipus, 'h': ini.group(1), 'fi': fi, 'desc': desc,
            'any': any_.group(1) if any_ else '', 'extra': extra.group(1).strip() if extra and not any_ else ''}


def _sexe(desc):
    d = desc.upper()
    return 'F' if re.search(r'FEMEN|NOIES|DONES', d) else ('M' if re.search(r'MASCUL|NOIS|HOMES', d) else '')


def llegeix(text):
    linies = text.splitlines()
    cap = next((l for l in linies if len(_talls(l)) >= 1 and re.search(r'PROVA', l, re.I)), '')
    talls = _talls(cap) or [0]
    talls = [max(0, x - 3) for x in talls]
    titol = next((l.strip() for l in linies[:8] if re.search(r'\b(dilluns|dimarts|dimecres|dijous|divendres|dissabte|diumenge)\b', l, re.I)), '')
    ses = [{'n': i + 1, 'obertura': '', 'escalfament': [], 'inici': '', 'sortida': '', 'fi': '', 'proves': []} for i in range(len(talls))]
    for l in linies:
        if l is cap or re.search(r'Sessi[óo]', l):
            continue
        for i, a in enumerate(talls):
            b = talls[i + 1] if i + 1 < len(talls) else len(l) + 1
            x = _troç(l[a:b])
            if not x:
                continue
            s, d = ses[i], x['desc']
            if re.match(r'Obertura', d, re.I):
                s['obertura'] = x['h']
            elif re.match(r'Escalfament', d, re.I):
                s['escalfament'].append({'h': x['h'], 'fi': x['fi'], 'qui': x['extra']})
            elif re.match(r'Sortida', d, re.I):
                s['sortida'] = x['h']
                s['fi'] = x['fi'] or x['h']
            elif x['num'] and re.search(r'\d+\s*M\.?\s', d, re.I):
                s['proves'].append({'num': int(x['num']), 'tipus': x['tipus'], 'h': x['h'], 'fi': x['fi'],
                                    'prova': d.title().replace(' M. ', ' m ').replace('Masculi', 'masculí').replace('Femeni', 'femení'),
                                    'any': x['any'], 'sexe': _sexe(d)})
    for s in ses:
        if s['proves']:
            s['inici'] = min(s['proves'], key=lambda p: p['num'])['h']
            if not s['fi']:
                s['fi'] = max(s['proves'], key=lambda p: p['num'])['fi']
    ses = [s for s in ses if s['proves'] or s['obertura']]
    return {'titol': titol, 'sessions': ses} if ses else None


def de_url(u):
    req = urllib.request.Request(u, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return llegeix(text_pdf(r.read()))


if __name__ == '__main__':
    import json, sys
    print(json.dumps(llegeix(open(sys.argv[1], encoding='utf-8').read()), ensure_ascii=False, indent=1))
