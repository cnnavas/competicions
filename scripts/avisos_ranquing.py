#!/usr/bin/env python3
"""v18 · Avisos a la App CNN quan un nedador del club queda classificat (o en reserva) en un rànquing DEFINITIU.

Llegeix els dades/<id>/ranquing.json que ja fa ranquing.py. Només avisa quan la llista és definitiva:
el PDF no diu «Provisional» i el nom del document de la Federació tampoc.
- Classificat/da → avís al nedador i als seus pares («Felicitats, Diana! …»).
- No classificat però a prop (com a molt ESPERA_MAX en espera) → avís de reserva.
- Al Jaime (ADMIN), un resum per competició i, a més, un avís cada vegada que la Federació publica o canvia
  algun document o rànquing (també els provisionals).
Cada nedador s'avisa un sol cop per competició i estat (si passa de reserva a classificat, rep l'avís nou).
Estat dels avisos enviats: ~/.cnn-ranquing-avisos.json (només a la torre).

L'enviament el fa l'Apps Script «CNN App · servidor» (acció «ranquingTorre», amb TORRE_SECRET), que troba
el nedador per la llicència de Temps i fa servir les notificacions de l'app (tipus «ranquing»).

Prova a mà (pestanya de la torre):
    python3 scripts/avisos_ranquing.py --mostra ds-reis-2027   → què enviaria (encara que sigui provisional), sense enviar res
    python3 scripts/avisos_ranquing.py --prova ds-reis-2027    → ho envia NOMÉS al Jaime, amb «[PROVA]» davant
"""
import json
import os
import sys
import urllib.request

import marques
import telegram

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADES = os.path.join(ROOT, 'dades')
ESTAT = os.path.join(marques.CASA, '.cnn-ranquing-avisos.json')
ESPERA_MAX = 10          # avisa de la reserva només si com a molt és el 10è en espera


def definitiu(r):
    return not r.get('provisional') and 'provisional' not in marques._sa(r.get('nom_doc', ''))


def _nedadors():
    d = marques.baixa()
    return [dict(n, _t=marques._tokens(n.get('nom'))) for n in d.get('nedadors', [])]


def _nom_curt(nom):
    """«LOPEZ PEREZ, Ivet» → «Ivet L.» (per al resum del Jaime)"""
    if ',' in nom:
        cog, n = [x.strip() for x in nom.split(',', 1)]
        return f"{n.title()} {cog[:1].upper()}."
    return nom.title()


def avisos_comp(c, ned, totes=False):
    """Llista d'avisos d'una competició (totes=True: encara que sigui provisional)."""
    try:
        rq = json.load(open(os.path.join(DADES, c['id'], 'ranquing.json'), encoding='utf-8'))
    except Exception:
        return []
    out = []
    for r in rq.get('ranquings', []):
        if not (totes or definitiu(r)):
            continue
        for s in r.get('seccions', []):
            for x in s.get('club', []):
                if x['estat'] == 'C':
                    pass
                elif x['estat'] == 'N' and x.get('espera') and x['espera'] <= ESPERA_MAX:
                    pass
                else:
                    continue
                out.append({'ll': marques._llicencia(x['nom'], s['any'], ned), 'nom': x['nom'], 'sexe': s['sexe'],
                            'estat': x['estat'], 'espera': x.get('espera'),
                            'ordinal': telegram.ord_txt(x.get('espera'), s['sexe']) if x['estat'] == 'N' else '',
                            'clau': f"{c['id']}|{r.get('t', '')}|{s['sexe']}{s['any']}|{marques._sa(x['nom'])}"})
    return out


def resum(avs):
    cl = [_nom_curt(a['nom']) for a in avs if a['estat'] == 'C']
    rs = [f"{_nom_curt(a['nom'])} ({a['ordinal']})" for a in avs if a['estat'] == 'N']
    t = []
    if cl:
        t.append('Classificats: ' + ', '.join(cl))
    if rs:
        t.append('En reserva: ' + ', '.join(rs))
    return ' · '.join(t)


def envia(comp_nom, avs, prova=False, nomes_admin=None):
    """nomes_admin = (títol, text): no avisa ningú més que els ADMIN (canvis de la Federació)."""
    c = marques._env()
    if not c.get('APPS_URL') or not c.get('TORRE_SECRET'):
        print('  avisos rànquing: falten APPS_URL / TORRE_SECRET a ~/.cnn-telegram.env')
        return None
    cos = {'accio': 'ranquingTorre', 'secret': c['TORRE_SECRET'], 'prova': prova, 'comp': comp_nom,
           'avisos': [{k: a[k] for k in ('ll', 'nom', 'sexe', 'estat', 'espera', 'ordinal')} for a in avs],
           'resum': resum(avs)}
    if nomes_admin:
        cos.update({'avisos': [], 'nomesAdmin': True, 'titol': nomes_admin[0], 'resum': nomes_admin[1]})
    try:
        req = urllib.request.Request(c['APPS_URL'], json.dumps(cos).encode(), {'Content-Type': 'text/plain;charset=utf-8'})
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print('  ! avisos rànquing', type(e).__name__, e)
        return None
    if not d.get('ok'):
        print('  ! avisos rànquing: el servidor diu', d.get('error'))
        return None
    if nomes_admin:
        print(f"  avís al Jaime ({comp_nom}): {nomes_admin[0]}")
        return d
    print(f"  avisos rànquing {comp_nom}: {d.get('enviats')} enviats" + (f" · sense trobar a Temps: {', '.join(d['noTrobats'])}" if d.get('noTrobats') else ''))
    return d


def canvis_fcn(c, ned):
    """Firma del que hi ha publicat (documents + llista del club) i text per al Jaime."""
    try:
        rq = json.load(open(os.path.join(DADES, c['id'], 'ranquing.json'), encoding='utf-8'))
    except Exception:
        return None, None
    docs = sorted(f"{x.get('id')}|{x.get('data', '')}" for x in rq.get('docs', []))
    llistes = [[r.get('t'), r.get('data'), bool(r.get('provisional')),
                [[s['sexe'], s['any'], [[x['nom'], x['pos'], x['estat']] for x in s.get('club', [])]] for s in r.get('seccions', [])]]
               for r in rq.get('ranquings', [])]
    firma = json.dumps([docs, llistes], ensure_ascii=False, sort_keys=True)
    parts = []
    for r in rq.get('ranquings', []):
        cl, rs = [], []
        for s in r.get('seccions', []):
            for x in s.get('club', []):
                if x['estat'] == 'C':
                    cl.append(_nom_curt(x['nom']))
                elif x['estat'] == 'N':
                    rs.append(f"{_nom_curt(x['nom'])} ({telegram.ord_txt(x.get('espera'), s['sexe'])})")
        t = f"{r.get('t', '')} ({'definitiu' if definitiu(r) else 'provisional'}"
        t += f", {r['data']})" if r.get('data') else ')'
        t += ': ' + (' · '.join(([('✅ ' + ', '.join(cl))] if cl else []) + ([('⏳ ' + ', '.join(rs))] if rs else [])) or 'cap nedador del club')
        parts.append(t)
    return firma, ' | '.join(parts) or 'Documents nous a la convocatòria.'


def revisa(cfg):
    """Ho crida actualitza.py cada vegada: només envia el que és nou."""
    try:
        fet = json.load(open(ESTAT, encoding='utf-8'))
    except Exception:
        fet = {}
    ned = None
    for c in cfg.get('competicions', []):
        if not (c.get('ranquings') or c.get('fcn')):
            continue
        if not os.path.exists(os.path.join(DADES, c['id'], 'ranquing.json')):
            continue
        if ned is None:
            ned = _nedadors()
        firma, txt = canvis_fcn(c, ned)               # al Jaime, cada canvi de la Federació (també provisional)
        nom = c.get('nom_avis') or c.get('nom') or c['id']
        if firma and fet.get('firma|' + c['id']) != firma:
            if envia(nom, [], nomes_admin=('📄 ' + nom + ' · novetat de la Federació', txt)):
                fet['firma|' + c['id']] = firma
                _desa(fet)
        nous = [a for a in avisos_comp(c, ned) if fet.get(a['clau']) != a['estat']]
        if not nous:
            continue
        if envia(nom, nous):
            for a in nous:
                fet[a['clau']] = a['estat']
            _desa(fet)


def _desa(fet):
    tmp = ESTAT + '.tmp'
    json.dump(fet, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, ESTAT)


if __name__ == '__main__':
    cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    if len(sys.argv) == 3 and sys.argv[1] in ('--mostra', '--prova'):
        c = next((x for x in cfg['competicions'] if x['id'] == sys.argv[2]), None)
        if not c:
            sys.exit('No trobo ' + sys.argv[2] + ' a config.json')
        ned = _nedadors()
        avs = avisos_comp(c, ned, totes=True)
        nom = c.get('nom_avis') or c.get('nom') or c['id']
        try:
            rq = json.load(open(os.path.join(DADES, c['id'], 'ranquing.json'), encoding='utf-8'))
            for r in rq.get('ranquings', []):
                print(f"Rànquing {r.get('t')}: {'DEFINITIU' if definitiu(r) else 'provisional'} · {r.get('nom_doc', '')}")
        except Exception:
            print('Encara no hi ha ranquing.json d\'aquesta competició')
        for a in avs:
            print(f"  {'✅ classificat' if a['estat'] == 'C' else '⏳ reserva ' + a['ordinal']:16} {a['nom']:35} llicència: {a['ll'] or '¿? (no trobat a Temps)'}")
        print('Resum:', resum(avs) or '(res)')
        if sys.argv[1] == '--prova' and avs:
            envia(nom, avs, prova=True)
    else:
        print(__doc__)
