"""v43 · Correus de la FCN (natacio@natacio.cat) → la torre ho revisa al moment.

Els correus arriben a tecnicscnnavas, un filtre de Gmail els reenvia a cnnavas.adm, i el fitxer
CorreusFCN.gs de «CNN App · servidor» n'extreu els números de convocatòria (natacio.cat/convocation/?id=NNNN).
Aquí la torre els demana a Apps Script (com a molt cada 5 minuts) i:
  · si la convocatòria ja la seguim → torna a llegir ara els rànquings, les llistes i la fitxa;
  · si és nova → la busca a la FCN (fcn_descobreix), que avisa per Telegram com sempre.
No es desa res del correu: només els números de convocatòria.
"""
import json, os, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import marques

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESTAT = os.path.expanduser('~/.cnn-correus-fcn.json')
CADA = 300


def _load(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except Exception:
        return d


def demana():
    """Números de convocatòria nous que han arribat per correu (Apps Script els dona un sol cop)."""
    c = marques._env()
    if not c.get('APPS_URL') or not c.get('TORRE_SECRET'):
        return []
    req = urllib.request.Request(c['APPS_URL'], json.dumps({'accio': 'fcnCorreusTorre', 'secret': c['TORRE_SECRET']}).encode(),
                                 {'Content-Type': 'text/plain;charset=utf-8'})
    d = json.loads(urllib.request.urlopen(req, timeout=60).read().decode('utf-8'))
    if not d.get('ok'):
        print('  ! correus fcn', d.get('error'))
        return []
    return sorted({int(x) for x in d.get('ids') or [] if str(x).isdigit()})


def revisa(cfg, index=None, forca=False):
    """Retorna True si ha canviat alguna cosa (cal publicar)."""
    e = _load(ESTAT, {})
    if not forca and time.time() - e.get('t', 0) < CADA:
        return False
    e['t'] = time.time()
    json.dump(e, open(ESTAT, 'w'))
    try:
        ids = demana()
    except Exception as ex:
        print('  ! correus fcn', type(ex).__name__, ex)
        return False
    if not ids:
        return False
    print('  📧 correus de la FCN:', ids)
    import ranquing, fitxa_fcn, fcn_descobreix
    canvi = False
    seguides = {i for c in cfg.get('competicions', []) for i in c.get('fcn', [])}
    for idc in [i for i in ids if i not in seguides]:            # convocatòries noves
        try:
            canvi = fcn_descobreix.cerca(cfg, idc, idc, forca=True) or canvi
        except Exception as ex:
            print('  ! correus fcn · descobreix', idc, ex)
    if canvi:
        fcn_descobreix.competicions_descobertes(cfg)
    try:
        canvi = ranquing.actualitza(cfg, forca=True) or canvi
    except Exception as ex:
        print('  ! correus fcn · rànquings', ex)
    try:
        ef = fitxa_fcn._load(fitxa_fcn.ESTAT)         # només torna a llegir les normatives que la FCN ha canviat
        ef['t'] = 0
        json.dump(ef, open(fitxa_fcn.ESTAT, "w"), indent=1)
        canvi = fitxa_fcn.revisa(cfg) or canvi
    except Exception as ex:
        print('  ! correus fcn · fitxa', ex)
    if canvi and index:
        index(cfg)
    return canvi


if __name__ == '__main__':
    cfg = json.load(open(os.path.join(ROOT, 'config.json'), encoding='utf-8'))
    print('canvis:', revisa(cfg, forca=True))
