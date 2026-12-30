"""Lector dels PDF de Splash Meet Manager (FCN) un cop passats a text amb
`pdftotext -layout`. Converteix ResultList_N(F).pdf i StartList_N(F).pdf en dades.

Prova-ho en local:  python3 scripts/parser.py fitxer.txt
"""
import json
import re
import sys

TIME = r'(?:\d{1,2}:)?\d{2}\.\d{2}'
STATUS = r'DSQ|BX|NP|NN|RET|DNS|DNF|Baja|Desc\.?'

# "Prova 15, Masc., 200m  Braça, Prelim, 16 anys masculí"  /  "Prova 15 Masc., 200m  Braça 15 anys masculí"
EVENT = re.compile(r'^\s*(?:Prova|Prueba)\s+(?P<num>\d+),?\s+(?P<gen>Masc\.|Fem\.|Mixte|Mixto),?\s+(?P<rest>.+?)\s*$')
DIST = re.compile(r'(?P<relay>\d+\s*x\s*)?(?P<dist>\d+)m\s+(?P<style>Lliure|Esquena|Braça|Papallona|Estils|Libre|Espalda|Braza|Mariposa|Estilos)', re.I)
STYLE_CA = {'libre': 'Lliure', 'espalda': 'Esquena', 'braza': 'Braça', 'mariposa': 'Papallona', 'estilos': 'Estils'}
# "13/12/2024 - 10:44 Resultats Prelim"  /  "02/12/2023 - 9:00 Llistat de sortida"
WHEN = re.compile(r'^\s*(?P<date>\d{1,2}/\d{1,2}/\d{4})(?:\s*-\s*(?P<hour>\d{1,2}:\d{2}))?\s+(?P<kind>Resultats|Resultados|Llistat de sortida|Lista de salida|Listado de inscritos?|Llistat d.inscrits|Llista d.inscrits|Entry List)(?P<rest>.*)$')
# "1. MORENO BLANCO, Jordi   09 C.N. Sabadell   2:29.14   35,00"  (o sense lloc si és empat, o amb DSQ/BX…)
ROW = re.compile(
    r'^\s*(?:(?P<place>\d+)\.|(?P<st>' + STATUS + r'))?\s*'
    r'(?P<name>[^\d,]+,[^\d]+?)\s*(?P<year>\d{2})\s+(?P<club>.+?)'
    r'(?:\s+(?P<time>' + TIME + r'))?(?:\s+(?P<pts>\d+,\d{2}|-))?\s*$')
# RFEN: "13. IWAN STAWIANA Claudia   10   ESP C.N. Navas   +0,59   2:15.61   647"  (sense coma; any i país; RT i punts WA)
UP = r"A-ZÀ-ÖØ-Þ"
ROW_RFEN = re.compile(
    r'^\s*(?:(?P<place>\d+)\.|(?P<st>' + STATUS + r'))?\s*'
    r'(?P<sur>(?:[' + UP + r'][' + UP + r"'´\-\.]*\s+)+?)(?P<given>[" + UP + r'][a-zß-ÿ][^\d]*?)\s+'
    r'(?:(?P<year>\d{2})\s+(?P<nat>[A-Z]{3})|(?P<nat2>[A-Z]{3})\s+(?P<year2>\d{2}))\s+(?P<club>.+?)'
    r'(?:\s+[+-]\d+[,.]\d{2})?(?:\s+(?P<time>' + TIME + r'))?(?:\s+\d+)?\s*$')
# "3 TERRAZA JACINTO, Ainara 08 C.N. Martorell  2:44.50 50M 16/04/2023 ..."
START = re.compile(
    r'^\s*(?P<lane>\d{1,2})\s+(?P<name>[^\d,]+,[^\d]+?)\s*(?P<year>\d{2})\s+(?P<club>.+?)\s+'
    r'(?P<time>' + TIME + r'|\d\.\d{2}|NT)\b(?:\s+(?P<pool>(?:25|50)[mM])\b)?')   # v48: també 9.60 (benjamins, 25 m)
ENTRY_RK = re.compile(   # v48: llistat d'inscrits de la FCN sense temps, amb el lloc al rànquing al final
    r'^\s*(?P<n>\d{1,3})\s+(?P<name>[^\d,]+,[^\d]+?)\s*(?P<year>\d{2})\s+(?P<club>\S.*?)\s{2,}(?P<rk>\d{1,4})\s*$')
HEAT = re.compile(r'^\s*(?:Sèrie|Serie)\s+(?P<n>\d+)\s+de\s+(?P<of>\d+)')
# relleus: "1. C.N. Sabadell 1      C.N. Sabadell     4:19.25"  i a sota els 4 rellevistes
RELAY = re.compile(r'^\s*(?:(?P<place>\d+)\.|(?P<st>' + STATUS + r'))\s+(?P<team>\S.*?)\s{2,}(?P<club>\S.*?)(?:\s+(?P<time>' + TIME + r'))?(?:\s+(?P<pts>\d{1,4}|\d+,\d{2}))?\s*$')
MEMBER = re.compile(r'([^\d,]+,[^\d]+?)\s*(\d{2})\s+(' + TIME + r')\s+(' + TIME + r')')
SPLIT = re.compile(r'(\d+)m:\s*(' + TIME + r')')
# v33: "2. GONZALEZ CODINA, Carla 10  C.N. Navas   1:11.45   401   32.27   39.18" (punts sense decimals i els parcials de 50 en 50 a la mateixa línia)
ROW2 = re.compile(
    r'^\s*(?:(?P<place>\d+)\.|(?P<st>' + STATUS + r'))?\s*'
    r'(?P<name>[^\d,]+,[^\d]*?)\s*(?P<year>\d{2})\s+(?P<club>.+?)\s+(?P<time>' + TIME + r')'
    r'(?:\s+(?P<pts>\d+,\d{2}|\d{1,4}|-))?(?P<laps>(?:\s+' + TIME + r')*)\s*$')
# v33: postes d'un relleu sense noms: "      ,        29.00       ,        29.27"
LEGS = re.compile(r'^\s*,\s+(' + TIME + r')(?:\s+,\s+(' + TIME + r'))?\s*$')
# v33: motiu de la desqualificació: "DVI - DESQ VIRATGE IRREGULAR, ..."
DSQ_MOTIU = re.compile(r'^\s*[A-Z]{2,4}\s+-\s+(DESQ.*|DESC.*)$')
# v33: any enganxat al nom o partit: "Rafaela1 3" → "Rafaela 13", "B.0 9" → "B. 09"
ANY_PARTIT = re.compile(r'([A-Za-zÀ-ÿ.])(\d) (\d)(?=\s)')


def _parcials(laps, temps, dist):
    """Llista de parcials acumulats {d, t} a partir dels temps de la línia (de 50 en 50)."""
    vals = [secs(x) for x in laps]
    tf = secs(temps)
    if not vals or tf is None:
        return []
    if abs(sum(vals) - tf) < 0.06 or (len(vals) * 50 < (dist or 0) and vals[-1] < tf and all(v < 80 for v in vals)):
        acc, out = 0, []                              # temps de cada 50 (no acumulats)
        for i, v in enumerate(vals):
            acc += v
            out.append({'d': 50 * (i + 1), 't': fmt_t(acc)})
        return out
    return [{'d': 50 * (i + 1), 't': x} for i, x in enumerate(laps)]   # ja acumulats


def fmt_t(x):
    m, s = divmod(round(x * 100) / 100, 60)
    return f'{int(m)}:{s:05.2f}' if m else f'{s:.2f}'
GROUP = re.compile(r'^\s*(Final\s+[A-D]|.*\banys\b.*|Júnior.*|Infantil.*|Aleví.*|Absolut.*|Open|Sènior.*)\s*$', re.I)
SKIP = ('Splash Meet Manager', 'Mínima', 'Minima', 'Classificació', 'Clasificación', 'MME ', 'MMC ', 'Millor Marca', 'Mejor Marca', 'Rècord', 'Récord',
        'European Record', 'World Record', 'CR ', 'RC ', 'Pàgina', 'Página', 'ANY', 'Punts:', 'Puntos:')


def secs(t):
    """'1:05.20' -> 65.2"""
    if not t or t == 'NT':
        return None
    m, _, s = t.rpartition(':')
    return (int(m) * 60 if m else 0) + float(s)


def clean_name(n):
    return re.sub(r'\s+', ' ', n).strip().rstrip(',')


def parse(text, kind=None, file=None):
    """Retorna una llista de proves trobades al text (normalment una)."""
    events, ev, group, last = [], None, None, None
    lines = text.splitlines()
    head = []
    for l in lines:
        t = l.strip()
        if EVENT.match(l):
            break
        if t and not t.startswith('Splash Meet Manager'):
            head.append(t)
    meet = {'name': head[0] if head else '', 'place': head[1] if len(head) > 1 else ''}

    for line in lines:
        s = line.strip()
        if not s or s.startswith(SKIP) or (meet['name'] and s == meet['name']) or (meet['place'] and s == meet['place']):
            continue

        m = EVENT.match(line)
        if m:
            num = m['num']
            final = bool(file and re.search(r'_\d+F\.pdf$', file))
            if not ev or ev['num'] != num:
                d = DIST.search(m['rest'])
                ev = {'num': num, 'final': final, 'gender': m['gen'].rstrip('.'),
                      'distance': int(d['dist']) if d else None,
                      'style': STYLE_CA.get(d['style'].lower(), d['style'].capitalize()) if d else '',
                      'relay': bool(d and d['relay']),
                      'legs': int(re.sub(r'\D', '', d['relay'])) if d and d['relay'] else None,
                      'title': re.sub(r'\s+', ' ', f"{m['gen']} {m['rest']}").strip(),
                      'kind': kind, 'date': None, 'hour': None, 'provisional': False,
                      'file': file, 'groups': []}
                events.append(ev)
            # la categoria va al final de la capçalera repetida: "..., Prelim, 16 anys masculí"
            # o, a la primera pàgina, darrere l'estil: "200m  Braça 15 anys masculí"
            parts = [p.strip() for p in m['rest'].split(',')]
            if len(parts) > 1:
                label = parts[-1]
            else:
                d = DIST.search(m['rest'])
                label = m['rest'][d.end():].strip() if d else ''
            if label and not DIST.search(label) and label.lower() != 'open':
                # capçalera repetida a la pàgina següent amb la mateixa categoria: seguim al grup on érem (p. ex. Final C)
                if group is not None and label == ev.get('base'):
                    continue
                ev.setdefault('base', label)
                group = _group(ev, label)
            continue
        if not ev:
            continue

        m = WHEN.match(line)
        if m:
            ev['date'], ev['hour'] = m['date'], m['hour']
            ev['kind'] = 'entry' if re.search(r'inscri|Entry', m['kind']) else 'start' if re.search(r'sortida|salida', m['kind']) else 'results'
            ev['provisional'] = 'rovisional' in m['rest']
            if 'Final' in m['rest']:
                ev['final'] = True
            continue

        m = HEAT.match(line)
        if m:
            group = _group(ev, f"Sèrie {m['n']} de {m['of']}")
            continue
        line = ANY_PARTIT.sub(r'\1 \2\3', line)
        m = DSQ_MOTIU.match(line)
        if m and last is not None and last.get('status'):
            last['motiu'] = m[1].strip()
            continue

        if SPLIT.search(line) and not ROW.match(line):
            if last is not None:
                last.setdefault('splits', []).extend(
                    {'d': int(d), 't': t} for d, t in SPLIT.findall(line))
            continue

        if ev['relay'] and ev['kind'] != 'start':
            m = RELAY.match(line)
            if m and ',' not in m['team']:
                group = group or _group(ev, '')
                last = {'place': int(m['place']) if m['place'] else None, 'status': m['st'],
                        'name': m['team'].strip(), 'year': '', 'club': m['club'].strip(), 'time': m['time'], 'members': []}
                group['rows'].append(last)
                continue
            ml = LEGS.match(line)
            if ml and last is not None:               # v33: temps de cada posta, sense noms
                last.setdefault('postes', []).extend(t for t in ml.groups() if t)
                continue
            mm = MEMBER.findall(line)
            if mm and last is not None:
                last.setdefault('members', []).extend(
                    {'name': clean_name(n), 'year': y, 'split': a, 'leg': b} for n, y, a, b in mm)
                continue

        if ev['kind'] in ('start', 'entry'):
            m = START.match(line)
            if m:
                group = group or _group(ev, '')
                last = {'lane': int(m['lane']) if ev['kind'] == 'start' else None, 'name': clean_name(m['name']), 'year': m['year'],
                        'club': m['club'].strip(), 'time': None if m['time'] == 'NT' else m['time'],
                        'pool': (m['pool'] or '').lower() or None}
                group['rows'].append(last)
                continue
            m = ENTRY_RK.match(line) if ev['kind'] == 'entry' else None
            if m:
                group = group or _group(ev, '')
                last = {'lane': None, 'name': clean_name(m['name']), 'year': m['year'], 'club': m['club'].strip(),
                        'time': None, 'pool': None, 'rk': int(m['rk'])}
                group['rows'].append(last)
                continue
        else:
            m2 = ROW2.match(line)
            if m2 and not ev['relay']:
                group = group or _group(ev, '')
                prev = group['rows'][-1] if group['rows'] else None
                place = int(m2['place']) if m2['place'] else (None if m2['st'] or not prev else prev.get('place'))
                last = {'place': place, 'status': m2['st'], 'name': clean_name(m2['name']),
                        'year': m2['year'], 'club': m2['club'].strip(), 'time': m2['time']}
                if m2['pts'] and m2['pts'] != '-':
                    last['pts'] = int(m2['pts'].split(',')[0])
                laps = re.findall(TIME, m2['laps'] or '')
                if laps:
                    last['splits'] = _parcials(laps, m2['time'], ev['distance'])
                group['rows'].append(last)
                continue
            m = ROW.match(line)
            if not m or not (m['place'] or m['st'] or m['time']):
                r2 = ROW_RFEN.match(line)
                if r2 and (r2['place'] or r2['st'] or r2['time']):
                    group = group or _group(ev, '')
                    prev = group['rows'][-1] if group['rows'] else None
                    place = int(r2['place']) if r2['place'] else (None if r2['st'] or not prev else prev.get('place'))
                    last = {'place': place, 'status': r2['st'], 'name': f"{r2['sur'].strip()}, {r2['given'].strip()}",
                            'year': r2['year'] or r2['year2'], 'club': r2['club'].strip(), 'time': r2['time']}
                    group['rows'].append(last)
                    continue
            if m and (m['place'] or m['st'] or m['time']):
                group = group or _group(ev, '')
                prev = group['rows'][-1] if group['rows'] else None
                place = int(m['place']) if m['place'] else None
                if place is None and not m['st'] and prev:   # empat: mateixa posició que l'anterior
                    place = prev.get('place')
                last = {'place': place, 'status': m['st'], 'name': clean_name(m['name']),
                        'year': m['year'], 'club': m['club'].strip(), 'time': m['time']}
                group['rows'].append(last)
                continue

        if GROUP.match(line) and len(s) < 45:
            group = _group(ev, s)

    for e in events:   # treu grups buits
        e['groups'] = [g for g in e['groups'] if g['rows']]
        e.pop('base', None)
    return meet, events


def _group(ev, label):
    for g in ev['groups']:
        if g['label'] == label:
            return g
    g = {'label': label, 'rows': []}
    ev['groups'].append(g)
    return g


if __name__ == '__main__':
    path = sys.argv[1]
    meet, evs = parse(open(path, encoding='utf-8').read(), file=path)
    print(json.dumps({'meet': meet, 'events': evs}, ensure_ascii=False, indent=1))
