"""
commands/spate.py — Modulul Panou spate

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Implementează 3 tipuri de montaj pentru panoul spate HDF:
    
    1. Aplicat — HDF lipit pe exteriorul corpului.
       Cel mai simplu, dar vizibil din spate.
    
    2. Semi-încastrat (falț) — Se frezează o treaptă (falț) DESCHISĂ
       spre spate, pe muchia posterioară a celor 4 panouri, prin
       CombineFeatures.CutFeatureOperation. HDF-ul se aplică din
       spate, după asamblarea corpului, și se așază în falț.
    
    3. Canal lateral — Canale tăiate pe 3 laturi (Lateral_St,
       Lateral_Dr, Capac). Fundul este retras. HDF-ul pornește
       de la buza inferioară a fundului și intră în canalul capacului.
    
    Toate variantele folosesc tăiere boolean in-place, păstrând
    starea îmbinărilor și conectorilor aplicați anterior.
    
    Funcția _remove_old_spate() șterge spatele existent înainte
    de re-aplicare, permițând schimbarea tipului oricând.

Atribute salvate: MOBIA/spate (aplicat | semi_incastrat | canal_lateral)

Funcții cheie:
    _cut_feder_in_body(comp, body, tool_brep) — Tăiere boolean in-place
    _mk_box_brep(x, y, z, sx, sy, sz) — Creează corp BRep temporar
    _aplica_canal_lateral(comp, gs, off, ac, rf) — Canal pe 3 laturi
"""
import os, json, traceback
import adsk.core, adsk.fusion

PALETTE_ID = 'mobia_spate_corp_panel'
_palette   = None
_handlers  = []
_pending   = None


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_spate_corp')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'SpateCorp')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_spate_corp', 'Spate corp', 'Montaj panou spate din HDF (aplicat, semi-încastrat, în canal)', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_spate_corp')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    global _palette
    if _palette:
        try: _palette.deleteMe()
        except: pass
        _palette = None
    d = ui.commandDefinitions.itemById('mobia_spate_corp')
    if d: d.deleteMe()
    d2 = ui.commandDefinitions.itemById('mobia_sel_spate')
    if d2: d2.deleteMe()
    _handlers.clear()


class _Created(adsk.core.CommandCreatedEventHandler):
    def __init__(self, root): super().__init__(); self._root = root
    def notify(self, args):
        try:
            h = _Execute(self._root); _handlers.append(h)
            args.command.execute.add(h)
        except: adsk.core.Application.get().userInterface.messageBox(traceback.format_exc())


class _Execute(adsk.core.CommandEventHandler):
    def __init__(self, root): super().__init__(); self._root = root
    def notify(self, args):
        try:
            global _palette
            ui = adsk.core.Application.get().userInterface
            _palette = ui.palettes.itemById(PALETTE_ID)
            if _palette is None:
                hp   = os.path.join(self._root, 'ui', 'spate.html')
                html = 'file:///' + hp.replace('\\', '/')
                _palette = ui.palettes.add(
                    PALETTE_ID, 'MOBIA — Spate corp',
                    html, True, True, True, 310, 560)
                _palette.dockingState = adsk.core.PaletteDockingStates.PaletteDockStateRight
                h = _HTML(); _handlers.append(h)
                _palette.incomingFromHTML.add(h)
            else:
                _palette.isVisible = True
        except: adsk.core.Application.get().userInterface.messageBox(traceback.format_exc())


class _HTML(adsk.core.HTMLEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            if args.action == 'inchide':
                try: args.firingEvent.sender.isVisible = False
                except: pass
                return
            if args.action != 'aplica_spate':
                return
            global _pending
            _pending = json.loads(args.data)
            try: args.firingEvent.sender.isVisible = False
            except: pass
            _start_sel()
        except Exception as e:
            _reply(args, False, str(e))


def _reply(args, ok, msg):
    try:
        key = 'tip' if ok else 'eroare'
        args.firingEvent.sender.sendInfoToHTML(
            'raspuns', json.dumps({'ok': ok, key: msg}))
    except: pass


def _start_sel():
    ui = adsk.core.Application.get().userInterface
    d  = ui.commandDefinitions.itemById('mobia_sel_spate')
    if not d:
        d = ui.commandDefinitions.addButtonDefinition(
            'mobia_sel_spate', 'Selecteaza corp', '', '')
        h = _SelCreated(); _handlers.append(h)
        d.commandCreated.add(h)
    d.execute()


class _SelCreated(adsk.core.CommandCreatedEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            sel = args.command.commandInputs.addSelectionInput(
                'corp', 'Corp', 'Click pe corp')
            sel.addSelectionFilter('Occurrences')
            sel.addSelectionFilter('SolidBodies')
            sel.setSelectionLimits(1, 1)
            h = _SelExec(); _handlers.append(h)
            args.command.execute.add(h)
        except Exception as e:
            adsk.core.Application.get().userInterface.messageBox(str(e))


class _SelExec(adsk.core.CommandEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        ui = adsk.core.Application.get().userInterface
        try:
            global _pending
            if not _pending: return
            sel_inp = args.command.commandInputs.itemById('corp')
            if not sel_inp or sel_inp.selectionCount == 0:
                return
            entity = sel_inp.selection(0).entity
            design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)
            if hasattr(entity, 'assemblyContext') and entity.assemblyContext:
                comp = entity.assemblyContext.component
            elif hasattr(entity, 'parentComponent'):
                comp = entity.parentComponent
            elif hasattr(entity, 'component'):
                comp = entity.component
            else:
                comp = design.rootComponent

            d   = _pending
            tip = d.get('tip', 'aplicat')
            gs  = float(d.get('grosime', 3))
            ac  = float(d.get('adanc_canal', 8))
            rf  = float(d.get('retragere_fund', 20))
            cant_spate = d.get('cant_spate', 'spate')
            frezate    = d.get('frezate', [])

            off = float(d.get('offset_cant', 8))

            if tip == 'aplicat':
                _aplica_aplicat(comp, gs)
            elif tip == 'semi_incastrat':
                _aplica_semi_incastrat(comp, gs, off, ac)
            elif tip == 'canal_lateral':
                _aplica_canal_lateral(comp, gs, off, ac, rf)

            _pending = None

        except Exception as e:
            ui.messageBox('Eroare spate:\n' + str(e) + '\n' + traceback.format_exc()[-400:])


# Helpers
def cm(mm): return mm / 10.0


def _fb(comp, suffix):
    for b in comp.bRepBodies:
        try:
            if b.name == suffix or b.name.endswith('_' + suffix):
                return b
        except: pass
    return None


def _get_dims(comp):
    lat_st = _fb(comp, 'Lateral_St')
    lat_dr = _fb(comp, 'Lateral_Dr')
    fund   = _fb(comp, 'Fund')
    capac  = _fb(comp, 'Capac')
    if not lat_st:
        bodies = [b for b in comp.bRepBodies]
        if not bodies: raise ValueError('Niciun body gasit')
        lat_st = bodies[0]
    bb  = lat_st.boundingBox
    g   = round((bb.maxPoint.x - bb.minPoint.x) * 10, 2)
    H   = round((bb.maxPoint.z - bb.minPoint.z) * 10, 2)
    D   = round((bb.maxPoint.y - bb.minPoint.y) * 10, 2)
    x0  = round(bb.minPoint.x * 10, 2)
    y0  = round(bb.minPoint.y * 10, 2)
    z0  = round(bb.minPoint.z * 10, 2)
    L   = round((lat_dr.boundingBox.maxPoint.x - bb.minPoint.x) * 10, 2) if lat_dr else g * 2 + 300
    return dict(g=g, H=H, D=D, L=L, x0=x0, y0=y0, z0=z0,
                lat_st=lat_st, lat_dr=lat_dr, fund=fund, capac=capac)


def _add_body(comp, x, y, z, w, d, h, name):
    tmp = adsk.fusion.TemporaryBRepManager.get()
    ctr = adsk.core.Point3D.create(cm(x+w/2), cm(y+d/2), cm(z+h/2))
    obb = adsk.core.OrientedBoundingBox3D.create(
        ctr,
        adsk.core.Vector3D.create(1,0,0),
        adsk.core.Vector3D.create(0,1,0),
        cm(w), cm(d), cm(h))
    brep = tmp.createBox(obb)
    # Incearca direct (Direct Modeling), fallback la baseFeature (Parametric)
    try:
        body = comp.bRepBodies.add(brep)
    except Exception:
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        body = comp.bRepBodies.add(brep, bf)
        bf.finishEdit()
    body.name = name
    return body


def _cant_to_body(dims, cant):
    """Mapeaza cant ('spate','fata','stanga','dreapta') la body."""
    m = {
        'spate':   dims.get('capac'),    # in plan de sus: spate = capac
        'fata':    dims.get('fund'),     # fata = fund  
        'stanga':  dims.get('lat_st'),
        'dreapta': dims.get('lat_dr'),
    }
    return m.get(cant)


def _frezeaza_canal_pe_body(comp, body, dims, gs, ac, off, tip_panou='lateral_st'):
    """
    NU modifica body-ul existent.
    Returneaza pozitia Y unde va fi plasat HDF-ul (feder-ul e vizibil prin pozitia HDF).
    """
    pass  # pozitia HDF se calculeaza in _aplica_semi_incastrat direct


def _remove_old_spate(comp):
    """Sterge body-ul Spate_HDF existent (daca exista) inainte de re-aplicare."""
    for b in list(comp.bRepBodies):
        try:
            if b.name == 'Spate_HDF' or b.name.endswith('_Spate_HDF'):
                b.deleteMe()
        except: pass


def _cut_feder_in_body(comp, body, tool_brep):
    """
    Taie un canal (tool_brep) din body-ul existent folosind CombineFeatures.
    Pastreaza body-ul original cu modificarile anterioare (imbinare etc).
    """
    tmp = adsk.fusion.TemporaryBRepManager.get()

    # Adauga tool body temporar in componenta
    try:
        tool_body = comp.bRepBodies.add(tool_brep)
    except:
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        tool_body = comp.bRepBodies.add(tool_brep, bf)
        bf.finishEdit()
    tool_body.name = '_tool_temp'

    # Boolean cut folosind CombineFeatures
    try:
        combines = comp.features.combineFeatures
        tool_bodies = adsk.core.ObjectCollection.create()
        tool_bodies.add(tool_body)
        ci = combines.createInput(body, tool_bodies)
        ci.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
        ci.isKeepToolBodies = False
        combines.add(ci)
    except Exception:
        # Fallback: sterge tool body daca combine esueaza
        try: tool_body.deleteMe()
        except: pass


def _mk_box_brep(x, y, z, w, d, h):
    """Creeaza un box BRep temporar (coordonate in mm)."""
    tmp = adsk.fusion.TemporaryBRepManager.get()
    ctr = adsk.core.Point3D.create(cm(x+w/2), cm(y+d/2), cm(z+h/2))
    obb = adsk.core.OrientedBoundingBox3D.create(
        ctr,
        adsk.core.Vector3D.create(1,0,0),
        adsk.core.Vector3D.create(0,1,0),
        cm(w), cm(d), cm(h))
    return tmp.createBox(obb)


def _aplica_aplicat(comp, gs):
    """HDF lipit pe exteriorul din spate."""
    _remove_old_spate(comp)
    dims = _get_dims(comp)
    L, H = dims['L'], dims['H']
    D = dims['D']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']
    _add_body(comp, x0, y0 + D, z0, L, gs, H, 'Spate_HDF')
    try: comp.attributes.add('MOBIA', 'spate', 'aplicat')
    except: pass


def _aplica_semi_incastrat(comp, gs, off, ac):
    """
    Semi-incastrat cu FALT (rabbet) deschis spre spate.

    In loc de canal inchis (care obliga la asamblarea corpului in jurul
    spatelui), se frezeaza o treapta deschisa pe muchia POSTERIOARA a
    celor patru panouri:
      - adancime in grosimea panoului: ac (pe fata interioara)
      - latime pe directia Y: off + gs, deschisa spre fata din spate

    HDF-ul se aplica DIN SPATE, dupa asamblarea corpului, si se aseaza
    in falt, retras cu `off` mm fata de muchia posterioara (off = 0
    inseamna la ras cu spatele corpului).
    """
    _remove_old_spate(comp)
    dims = _get_dims(comp)
    g, H, D, L = dims['g'], dims['H'], dims['D'], dims['L']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']

    tol = 0.1                      # mm toleranta pt cut
    y_falt   = y0 + D - off - gs   # inceputul faltului (catre interior)
    falt_len = off + gs + tol      # DESCHIS spre spate (trece de muchie)

    # Lateral_St: falt pe fata interioara (x = x0+g), deschis spre spate
    lat_st = dims['lat_st']
    if lat_st:
        bb = lat_st.boundingBox
        bz0 = bb.minPoint.z * 10; bz1 = bb.maxPoint.z * 10
        tool = _mk_box_brep(
            x0 + g - ac,  y_falt,  bz0 - tol,
            ac + tol,      falt_len,  (bz1 - bz0) + tol*2)
        _cut_feder_in_body(comp, lat_st, tool)

    # Lateral_Dr: falt pe fata interioara (x = x0+L-g), deschis spre spate
    lat_dr = dims['lat_dr']
    if lat_dr:
        bb = lat_dr.boundingBox
        bz0 = bb.minPoint.z * 10; bz1 = bb.maxPoint.z * 10
        tool = _mk_box_brep(
            x0 + L - g - tol,  y_falt,  bz0 - tol,
            ac + tol,           falt_len,  (bz1 - bz0) + tol*2)
        _cut_feder_in_body(comp, lat_dr, tool)

    # Fund: falt pe fata superioara, deschis spre spate
    fund = dims['fund']
    if fund:
        bb = fund.boundingBox
        bx0 = bb.minPoint.x * 10; bx1 = bb.maxPoint.x * 10
        fund_top_z = bb.maxPoint.z * 10
        tool = _mk_box_brep(
            bx0 - tol,  y_falt,  fund_top_z - ac,
            (bx1 - bx0) + tol*2,  falt_len,  ac + tol)
        _cut_feder_in_body(comp, fund, tool)

    # Capac: falt pe fata inferioara, deschis spre spate
    capac = dims['capac']
    if capac:
        bb = capac.boundingBox
        bx0 = bb.minPoint.x * 10; bx1 = bb.maxPoint.x * 10
        capac_bot_z = bb.minPoint.z * 10
        tool = _mk_box_brep(
            bx0 - tol,  y_falt,  capac_bot_z - tol,
            (bx1 - bx0) + tol*2,  falt_len,  ac + tol)
        _cut_feder_in_body(comp, capac, tool)

    # Adauga HDF — aplicat din spate, asezat in falt, retras cu `off`
    y_hdf = D - off - gs
    _add_body(comp, x0 + g - ac, y0 + y_hdf, z0 + g - ac,
              L - 2*g + 2*ac, gs, H - 2*g + 2*ac, 'Spate_HDF')

    try: comp.attributes.add('MOBIA', 'spate', 'semi_incastrat')
    except: pass


def _aplica_canal_lateral(comp, gs, off, ac, rf):
    """
    Canal pe 3 laturi: laterale + capac. Fund retras.
    HDF intra in canalele din laterale si capac.
    """
    _remove_old_spate(comp)
    dims = _get_dims(comp)
    g, H, D, L = dims['g'], dims['H'], dims['D'], dims['L']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']

    y_canal_start = y0 + D - off - gs
    y_canal_end   = y0 + D - off
    tol = 0.1

    # Lateral_St: canal interior
    lat_st = dims['lat_st']
    if lat_st:
        bb = lat_st.boundingBox
        bz0 = bb.minPoint.z * 10; bz1 = bb.maxPoint.z * 10
        tool = _mk_box_brep(
            x0 + g - ac,  y_canal_start - tol,  bz0 - tol,
            ac + tol,      gs + tol*2,            (bz1 - bz0) + tol*2)
        _cut_feder_in_body(comp, lat_st, tool)

    # Lateral_Dr: canal interior
    lat_dr = dims['lat_dr']
    if lat_dr:
        bb = lat_dr.boundingBox
        bz0 = bb.minPoint.z * 10; bz1 = bb.maxPoint.z * 10
        tool = _mk_box_brep(
            x0 + L - g - tol,  y_canal_start - tol,  bz0 - tol,
            ac + tol,           gs + tol*2,            (bz1 - bz0) + tol*2)
        _cut_feder_in_body(comp, lat_dr, tool)

    # Capac: canal pe fata inferioara
    capac = dims['capac']
    if capac:
        bb = capac.boundingBox
        bx0 = bb.minPoint.x * 10; bx1 = bb.maxPoint.x * 10
        capac_bot_z = bb.minPoint.z * 10
        tool = _mk_box_brep(
            bx0 - tol,  y_canal_start - tol,  capac_bot_z - tol,
            (bx1 - bx0) + tol*2,  gs + tol*2,  ac + tol)
        _cut_feder_in_body(comp, capac, tool)

    # Retrage fundul daca rf > 0
    if rf > 0:
        fund = dims['fund']
        if fund:
            bb = fund.boundingBox
            bx0 = bb.minPoint.x * 10; bx1 = bb.maxPoint.x * 10
            bz0f = bb.minPoint.z * 10; bz1f = bb.maxPoint.z * 10
            by1  = bb.maxPoint.y * 10
            tool = _mk_box_brep(
                bx0 - tol,  by1 - rf - tol,  bz0f - tol,
                (bx1 - bx0) + tol*2,  rf + tol*2,  (bz1f - bz0f) + tol*2)
            _cut_feder_in_body(comp, fund, tool)

    # HDF — de la fund (z0) pana in canalul capacului (z0 + H - g + ac)
    y_hdf = D - off - gs
    _add_body(comp, x0 + g - ac, y0 + y_hdf, z0,
              L - 2*g + 2*ac, gs, H - g + ac, 'Spate_HDF')

    try: comp.attributes.add('MOBIA', 'spate', 'canal_lateral')
    except: pass


