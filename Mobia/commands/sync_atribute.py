"""
commands/sync_atribute.py — Modulul Sincronizare atribute

Autor: Proiect MOBIA (dizertatie 2025)
Versiune: 1.0

Descriere:
    Modulele MOBIA comunica prin atributele salvate pe componenta
    (L, H, D, g, nr_rafturi, nr_sertare, machining etc.). Cand
    utilizatorul modifica MANUAL geometria in Fusion — adauga o polita,
    scurteaza un sertar, redimensioneaza un panou — atributele raman
    in urma si modulele de iesire (BOM, reconstructie, CNC) ar lucra
    cu date vechi.

    Comanda "Sincronizare" parcurge toate corpurile din design si
    actualizeaza atributele MOBIA dupa geometria REALA:

    1. Dimensiuni principale (L, H, D, g, x0, y0, z0) — re-masurate
       din bounding box-urile panourilor Lateral_St/Dr, Fund, Capac.

    2. nr_rafturi — numarate body-urile de tip Raft_* / Polita*
       (inclusiv cele adaugate manual de utilizator).

    3. nr_sertare + sertar_adancime — numarate sertarele dupa indecsii
       din numele body-urilor (Sertar_<i>_...) si re-masurata adancimea
       cutiei (utila cand utilizatorul scurteaza un sertar).

    4. machining — operatiile CNC care nu mai sunt valide se elimina:
       fie body-ul nu mai exista, fie pozitia gaurii a ramas in afara
       panoului redimensionat (ex: gauri dincolo de noua lungime a
       unui sertar scurtat).

Atribute actualizate: MOBIA/L, H, D, g, x0, y0, z0, nr_rafturi,
                      nr_sertare, sertar_adancime, machining
"""
import os, re, json, traceback
import adsk.core, adsk.fusion

_handlers = []

_TOL_DIM = 0.5   # mm — sub aceasta diferenta, dimensiunea nu se considera schimbata
_TOL_OP  = 2.0   # mm — toleranta la validarea pozitiei operatiilor CNC


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_sync_atribute')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'CorpMobilier')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_sync_atribute', 'Sincronizare',
        'Actualizeaza atributele MOBIA dupa modificarile manuale '
        '(rafturi adaugate, sertare redimensionate etc.)', icon)
    h = _Created(); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_sync_atribute')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    d = ui.commandDefinitions.itemById('mobia_sync_atribute')
    if d: d.deleteMe()
    _handlers.clear()


class _Created(adsk.core.CommandCreatedEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            h = _Execute(); _handlers.append(h)
            args.command.execute.add(h)
        except:
            adsk.core.Application.get().userInterface.messageBox(traceback.format_exc())


class _Execute(adsk.core.CommandEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        ui = adsk.core.Application.get().userInterface
        try:
            design = adsk.fusion.Design.cast(
                adsk.core.Application.get().activeProduct)
            if not design:
                ui.messageBox('Nu exista design activ', 'MOBIA')
                return

            rapoarte, scanate = [], 0
            for occ in design.rootComponent.occurrences:
                rep = _sync_component(occ.component)
                if rep is None:
                    continue
                scanate += 1
                if rep:                      # lista ne-goala = schimbari
                    rapoarte.append(occ.component.name + ':\n  - '
                                    + '\n  - '.join(rep))

            if scanate == 0:
                ui.messageBox('Nu s-a gasit niciun corp MOBIA in design.',
                              'MOBIA — Sincronizare')
            elif not rapoarte:
                ui.messageBox('{} corpuri verificate — atributele erau '
                              'deja sincronizate cu geometria.'.format(scanate),
                              'MOBIA — Sincronizare')
            else:
                ui.messageBox('Atribute actualizate dupa geometria reala:\n\n'
                              + '\n\n'.join(rapoarte),
                              'MOBIA — Sincronizare')
        except Exception as e:
            ui.messageBox('Eroare sincronizare:\n' + str(e) + '\n'
                          + traceback.format_exc()[-400:])


# Helpers
def _bb_mm(body):
    """Bounding box-ul unui body, in mm: (x0, y0, z0, x1, y1, z1)."""
    bb = body.boundingBox
    return (bb.minPoint.x * 10, bb.minPoint.y * 10, bb.minPoint.z * 10,
            bb.maxPoint.x * 10, bb.maxPoint.y * 10, bb.maxPoint.z * 10)


def _get(comp, name):
    try:
        a = comp.attributes.itemByName('MOBIA', name)
        return a.value if a else None
    except:
        return None


def _set(comp, name, val):
    try:
        comp.attributes.add('MOBIA', name, str(val))
    except:
        pass


def _getf(comp, name):
    """Atribut numeric sau None."""
    v = _get(comp, name)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _difera(vechi, nou):
    return vechi is None or abs(vechi - nou) > _TOL_DIM


# Sincronizarea unei componente
def _sync_component(comp):
    """
    Returneaza:
      None  — componenta nu este un corp MOBIA (se ignora)
      []    — corp MOBIA, dar nimic de actualizat
      [...] — lista schimbarilor efectuate (text)
    """
    bodies = {}
    for b in comp.bRepBodies:
        try:
            if not b.name.startswith('_'):
                bodies[b.name] = b
        except:
            pass

    este_mobia = _get(comp, 'tip_corp') is not None
    are_panouri = any('lateral' in n.lower() for n in bodies)
    if not este_mobia and not are_panouri:
        return None

    schimbari = []

    # 1) Dimensiunile principale, re-masurate din panourile reale
    lat_st = next((b for n, b in bodies.items()
                   if n.lower().endswith('lateral_st')), None)
    lat_dr = next((b for n, b in bodies.items()
                   if n.lower().endswith('lateral_dr')), None)
    if lat_st:
        x0, y0, z0, x1, y1, z1 = _bb_mm(lat_st)
        g = round(x1 - x0, 1)
        H = round(z1 - z0, 1)
        D = round(y1 - y0, 1)
        L = round((_bb_mm(lat_dr)[3] - x0), 1) if lat_dr else None

        for nume, nou in (('g', g), ('H', H), ('D', D), ('L', L),
                          ('x0', round(x0, 1)), ('y0', round(y0, 1)),
                          ('z0', round(z0, 1))):
            if nou is None:
                continue
            vechi = _getf(comp, nume)
            if _difera(vechi, nou):
                _set(comp, nume, nou)
                schimbari.append('{}: {} -> {} mm'.format(
                    nume, vechi if vechi is not None else '?', nou))

    # 2) Rafturi / polite — inclusiv cele adaugate manual
    nr_rafturi = sum(1 for n in bodies
                     if re.match(r'(raft|polita|polit)', n.lower()))
    vechi_r = _getf(comp, 'nr_rafturi')
    if nr_rafturi > 0 or vechi_r is not None:
        if vechi_r is None or int(vechi_r) != nr_rafturi:
            _set(comp, 'nr_rafturi', nr_rafturi)
            schimbari.append('nr_rafturi: {} -> {}'.format(
                int(vechi_r) if vechi_r is not None else '?', nr_rafturi))

    # 3) Sertare — numar si adancime re-masurata
    idx_sertare = set()
    adanc_max = 0.0
    for n, b in bodies.items():
        m = re.search(r'sertar[_ ]?(\d+)', n.lower())
        if m:
            idx_sertare.add(int(m.group(1)))
        if 'sertar' in n.lower() and 'front' not in n.lower():
            bb = _bb_mm(b)
            adanc_max = max(adanc_max, round(bb[4] - bb[1], 1))
    if idx_sertare:
        nr_sertare = len(idx_sertare)
        vechi_s = _getf(comp, 'nr_sertare')
        if vechi_s is None or int(vechi_s) != nr_sertare:
            _set(comp, 'nr_sertare', nr_sertare)
            schimbari.append('nr_sertare: {} -> {}'.format(
                int(vechi_s) if vechi_s is not None else '?', nr_sertare))
        if adanc_max > 0:
            vechi_a = _getf(comp, 'sertar_adancime')
            if _difera(vechi_a, adanc_max):
                _set(comp, 'sertar_adancime', adanc_max)
                schimbari.append('sertar_adancime: {} -> {} mm'.format(
                    vechi_a if vechi_a is not None else '?', adanc_max))

    # 4) Curatare operatii CNC invalidate de modificarile manuale
    raw = _get(comp, 'machining')
    if raw:
        try:
            ops = json.loads(raw)
        except:
            ops = []
        valide, eliminate = [], 0
        for rec in ops:
            bn = rec.get('body')
            if bn and bn not in bodies:
                eliminate += 1
                continue                    # body-ul a fost sters manual
            if bn and all(k in rec for k in ('x', 'y', 'z')):
                bx0, by0, bz0, bx1, by1, bz1 = _bb_mm(bodies[bn])
                t = _TOL_OP
                in_corp = (bx0 - t <= rec['x'] <= bx1 + t and
                           by0 - t <= rec['y'] <= by1 + t and
                           bz0 - t <= rec['z'] <= bz1 + t)
                if not in_corp:
                    eliminate += 1
                    continue                # gaura a ramas in afara panoului
            valide.append(rec)
        if eliminate:
            _set(comp, 'machining', json.dumps(valide))
            schimbari.append('{} operatii CNC invalide eliminate '
                             '(body sters sau gaura in afara panoului)'
                             .format(eliminate))

    return schimbari
