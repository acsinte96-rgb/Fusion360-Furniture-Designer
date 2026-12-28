"""
commands/conectori.py — Modulul Asamblare

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Distribuie automat conectori pe toate cele 4 îmbinări ale corpului.
    
    Tipuri de conectori:
    - Cep din lemn (dowel): cilindru BRep bilateral care traversează
      ambele panouri. Diametru tipic: 8mm, lungime: 30mm.
    - Șurub confirmat (euroșurub): pornește din exteriorul panoului,
      traversează primul panou și intră în al doilea. Diametru: 5-7mm.
    
    Parametri de distribuție:
    - Offset de la margine (cant): distanța primului conector față de
      marginea panoului. Tipic: 50mm.
    - Pas de distribuție: distanța între conectori consecutivi. Tipic: 64mm.
    - Offset față de grosime: deplasarea față de centrul grosimii.
    
    Pozițiile sunt calculate pe axa Y (adâncime) și distribuite
    pe toate cele 4 îmbinări: Fund-Lat_St, Fund-Lat_Dr,
    Capac-Lat_St, Capac-Lat_Dr.

Atribute salvate: MOBIA/machining (JSON cu operații de găurire)

Funcții cheie:
    _add_cyl_at_joint() — Creează cep bilateral cu găuri în ambele panouri
    _add_screw() — Creează gaură de șurub confirmat
    _plaseaza_la_imbinari() — Distribuie conectori pe toate îmbinările
    _save_ops() — Salvează operațiile CNC ca atribute
"""
import os, json, traceback, math
import adsk.core, adsk.fusion

PALETTE_ID = 'mobia_feronerie_panel'
_palette   = None
_handlers  = []
_pending   = None


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_feronerie')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'Feronerie')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_feronerie', 'Feronerie', 'Feronerie pentru asamblare: cepuri, șuruburi confirmat, biscuiți Lamello', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_feronerie')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    global _palette
    if _palette:
        try: _palette.deleteMe()
        except: pass
        _palette = None
    d = ui.commandDefinitions.itemById('mobia_feronerie')
    if d: d.deleteMe()
    d2 = ui.commandDefinitions.itemById('mobia_sel_feronerie')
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
                hp = os.path.join(self._root, 'ui', 'conectori.html')
                html = 'file:///' + hp.replace('\\', '/')
                _palette = ui.palettes.add(
                    PALETTE_ID, 'MOBIA — Feronerie',
                    html, True, True, True, 310, 540)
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
            if args.action != 'aplica_conectori': return
            global _pending
            _pending = json.loads(args.data)
            try: args.firingEvent.sender.isVisible = False
            except: pass
            _start_sel()
        except Exception as e:
            _reply(args, False, str(e))


def _reply(args, ok, msg):
    try:
        key = 'nr' if ok else 'eroare'
        args.firingEvent.sender.sendInfoToHTML(
            'raspuns', json.dumps({'ok': ok, key: str(msg)}))
    except: pass


def _start_sel():
    ui = adsk.core.Application.get().userInterface
    d  = ui.commandDefinitions.itemById('mobia_sel_feronerie')
    if not d:
        d = ui.commandDefinitions.addButtonDefinition(
            'mobia_sel_feronerie', 'Selecteaza corp', '', '')
        h = _SelCreated(); _handlers.append(h)
        d.commandCreated.add(h)
    d.execute()


class _SelCreated(adsk.core.CommandCreatedEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            sel = args.command.commandInputs.addSelectionInput(
                'corp', 'Corp',
                'Click pe corpul unde se plaseaza conectorii')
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
            if not sel_inp or sel_inp.selectionCount == 0: return

            entity = sel_inp.selection(0).entity
            if hasattr(entity, 'assemblyContext') and entity.assemblyContext:
                comp = entity.assemblyContext.component
            elif hasattr(entity, 'parentComponent'):
                comp = entity.parentComponent
            elif hasattr(entity, 'component'):
                comp = entity.component
            else:
                comp = adsk.fusion.Design.cast(
                    adsk.core.Application.get().activeProduct).rootComponent

            d   = _pending
            tip = d.get('tip', 'cep')
            nr  = _plaseaza_la_imbinari(comp, d)
            ui.messageBox('Plasati ' + str(nr) + ' conectori (' + tip + ') la imbinari', 'MOBIA')
            _pending = None

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-400:])


# Logica plasare la imbinari
def cm(mm): return mm / 10.0


def _fb(comp, suffix):
    for b in comp.bRepBodies:
        try:
            if b.name == suffix or b.name.endswith('_' + suffix):
                return b
        except: pass
    return None


def _get_imbinare(comp):
    """Citeste tipul de imbinare din atribut."""
    try:
        attr = comp.attributes.itemByName('MOBIA', 'imbinare')
        if attr: return attr.value
    except: pass
    return 'capac_intre_laterale'


def _plaseaza_la_imbinari(comp, d):
    """
    Plaseaza conectori automat la toate imbinarile dintre panouri.
    Detecteaza tipul de imbinare si pozitioneaza corect.
    """
    tip            = d.get('tip', 'cep')
    offset_cant    = float(d.get('offset_cant', 32))
    distanta       = float(d.get('distanta', 64))
    offset_grosime = float(d.get('offset_grosime', 9))

    # Protectie: verifica daca corpul accepta conectori standard
    # Modulul stie sa plaseze cepuri/suruburi doar pe cele 4 imbinari standard
    # (Lateral_St/Dr ↔ Fund/Capac). Corpurile specializate au alta geometrie.
    try:
        a = comp.attributes.itemByName('MOBIA', 'tip_corp')
        tip_corp = a.value if a else None
    except:
        tip_corp = None

    _OK_PT_CONECTORI = (None, 'corp_baza', 'corp_suspendat', 'corp_inalt',
                        'noptiera', 'biblioteca', 'dulap', 'pat', 'masa')
    if tip_corp not in _OK_PT_CONECTORI:
        raise ValueError(f'Tipul "{tip_corp}" nu suporta conectori.')

    # DISPATCH dupa tip_corp
    if tip_corp == 'pat':
        return _plaseaza_pat(comp, d)
    if tip_corp == 'masa':
        return _plaseaza_masa(comp, d)

    # Cabinet standard (logica originala)
    lat_st = _fb(comp, 'Lateral_St')
    lat_dr = _fb(comp, 'Lateral_Dr')
    fund   = _fb(comp, 'Fund')
    capac  = _fb(comp, 'Capac')

    if not all([lat_st, lat_dr, fund, capac]):
        raise ValueError('Bodies lipsa: Lateral_St/Dr, Fund, Capac. Selecteaza un corp valid.')

    tip_imb = _get_imbinare(comp)

    # Pentru cabinete, modul 'auto' = 'mixt' (recomandare implicita)
    if tip == 'auto':
        tip = 'mixt'

    # Parametri conector
    if tip == 'cep':
        radius = float(d.get('diam', 8)) / 2
        adanc  = float(d.get('adanc', 15))
        prefix = 'Cep'
    elif tip == 'surub':
        radius = float(d.get('diam', 4)) / 2
        lung   = float(d.get('lung', 40))
        prefix = 'Surub'
    elif tip == 'mixt':
        # Mixt: parametri pentru ambele tipuri (cep + surub)
        cep_radius  = float(d.get('cep_diam', 8)) / 2
        cep_adanc   = float(d.get('cep_adanc', 15))
        surub_radius = float(d.get('surub_diam', 4)) / 2
        surub_lung   = float(d.get('surub_lung', 40))
        # radius/adanc/prefix raman folosite ca defaults pentru lume legacy
        radius, adanc, lung, prefix = cep_radius, cep_adanc, surub_lung, 'Mix'
    elif tip == 'lamello':
        # Lamello #10: slot oblong 53 x 4 mm, adancime 10mm in fiecare panou
        lam_lung   = float(d.get('lung', 53))
        lam_gros   = float(d.get('gros', 4))
        lam_adanc  = float(d.get('adanc', 10))
        radius, adanc, prefix = lam_gros/2, lam_adanc, 'Lam'  # defaults aliase
    else:
        raise ValueError(f'Tip conector necunoscut: {tip}')

    # Bounding boxes in mm
    def bb_mm(body):
        bb = body.boundingBox
        return {
            'x0': bb.minPoint.x * 10, 'x1': bb.maxPoint.x * 10,
            'y0': bb.minPoint.y * 10, 'y1': bb.maxPoint.y * 10,
            'z0': bb.minPoint.z * 10, 'z1': bb.maxPoint.z * 10,
        }

    bb_ls = bb_mm(lat_st)
    bb_lr = bb_mm(lat_dr)
    bb_f  = bb_mm(fund)
    bb_c  = bb_mm(capac)

    total = 0

    # Pozitiile pe adancime (axa Y)
    # Ambele capete (fata si spate) respecta offset_cant.
    # Distribuie uniform intre ele, cu pas ≤ distanta dorita.
    D = bb_ls['y1'] - bb_ls['y0']
    y_start = bb_ls['y0']
    util = D - 2 * offset_cant   # zona utila intre cele 2 margini
    if util <= 0:
        # margine prea mare pentru adancime — un singur cep la mijloc
        nr = 1
        y_positions = [y_start + D/2]
    elif util < distanta:
        # incap doar 2 cepuri: cate unul la fiecare margine
        nr = 2
        y_positions = [y_start + offset_cant, y_start + D - offset_cant]
    else:
        # nr_intervale = cate intervale incap, rotunjit IN SUS ca pasul efectiv ≤ distanta dorita
        nr_intervale = int(math.ceil(util / distanta))
        nr = nr_intervale + 1
        if nr > 20:
            nr = 20
            nr_intervale = 19
        pas_efectiv = util / nr_intervale   # pas redistribuit egal
        y_positions = [y_start + offset_cant + i * pas_efectiv for i in range(nr)]

    # Pentru tipul MIXT: primul + ultimul + mijloc = surub, restul = cep
    # Daca incap doar 1 sau 2 conectori, toate sunt suruburi (mai puternice la margini).
    def _kind_at(i):
        """Returneaza 'cep', 'surub' sau 'lamello' pentru pozitia i."""
        if tip == 'cep':     return 'cep'
        if tip == 'surub':   return 'surub'
        if tip == 'lamello': return 'lamello'
        # tip == 'mixt'
        if nr <= 2:
            return 'surub'  # toate suruburi
        # primul, ultimul, mijloc = surub
        if i == 0 or i == nr - 1 or i == nr // 2:
            return 'surub'
        return 'cep'

    if tip_imb == 'capac_intre_laterale':
        g = bb_ls['x1'] - bb_ls['x0']

        for i, y in enumerate(y_positions):
            kind = _kind_at(i)
            cz   = bb_f['z0'] + offset_grosime if offset_grosime else bb_f['z0'] + (bb_f['z1']-bb_f['z0'])/2
            cz_c = bb_c['z1'] - offset_grosime if offset_grosime else bb_c['z0'] + (bb_c['z1']-bb_c['z0'])/2

            if kind == 'cep':
                r = cep_radius if tip == 'mixt' else radius
                a = cep_adanc  if tip == 'mixt' else adanc
                _add_cyl_at_joint(comp, bb_f['x0'], y, cz,   r, a, -1, 0, 0, prefix+'_F_LS_'+str(i+1), lat_st, fund)
                _add_cyl_at_joint(comp, bb_f['x1'], y, cz,   r, a,  1, 0, 0, prefix+'_F_LR_'+str(i+1), lat_dr, fund)
                _add_cyl_at_joint(comp, bb_c['x0'], y, cz_c, r, a, -1, 0, 0, prefix+'_C_LS_'+str(i+1), lat_st, capac)
                _add_cyl_at_joint(comp, bb_c['x1'], y, cz_c, r, a,  1, 0, 0, prefix+'_C_LR_'+str(i+1), lat_dr, capac)
            elif kind == 'surub':
                r = surub_radius if tip == 'mixt' else radius
                l = surub_lung   if tip == 'mixt' else lung
                _add_screw(comp, bb_ls['x0'], y, cz,   r, l,  1, 0, 0, prefix+'_F_LS_'+str(i+1), lat_st, fund)
                _add_screw(comp, bb_lr['x1'], y, cz,   r, l, -1, 0, 0, prefix+'_F_LR_'+str(i+1), lat_dr, fund)
                _add_screw(comp, bb_ls['x0'], y, cz_c, r, l,  1, 0, 0, prefix+'_C_LS_'+str(i+1), lat_st, capac)
                _add_screw(comp, bb_lr['x1'], y, cz_c, r, l, -1, 0, 0, prefix+'_C_LR_'+str(i+1), lat_dr, capac)
            elif kind == 'lamello':
                # Slot oblong la fata de imbinare — orientat pe Y (adancimea corpului)
                _add_lamello_slot(comp, bb_f['x0'], y, cz,   lam_lung, lam_gros, lam_adanc, -1, 0, 0, prefix+'_F_LS_'+str(i+1), lat_st, fund)
                _add_lamello_slot(comp, bb_f['x1'], y, cz,   lam_lung, lam_gros, lam_adanc,  1, 0, 0, prefix+'_F_LR_'+str(i+1), lat_dr, fund)
                _add_lamello_slot(comp, bb_c['x0'], y, cz_c, lam_lung, lam_gros, lam_adanc, -1, 0, 0, prefix+'_C_LS_'+str(i+1), lat_st, capac)
                _add_lamello_slot(comp, bb_c['x1'], y, cz_c, lam_lung, lam_gros, lam_adanc,  1, 0, 0, prefix+'_C_LR_'+str(i+1), lat_dr, capac)
            total += 4

    elif tip_imb == 'laterale_intre_capac_fund':
        g = bb_ls['x1'] - bb_ls['x0']

        for i, y in enumerate(y_positions):
            kind = _kind_at(i)
            cx_ls = bb_ls['x0'] + offset_grosime if offset_grosime else bb_ls['x0'] + g/2
            cx_lr = bb_lr['x1'] - offset_grosime if offset_grosime else bb_lr['x0'] + (bb_lr['x1']-bb_lr['x0'])/2

            if kind == 'cep':
                r = cep_radius if tip == 'mixt' else radius
                a = cep_adanc  if tip == 'mixt' else adanc
                _add_cyl_at_joint(comp, cx_ls, y, bb_ls['z0'], r, a, 0, 0, -1, prefix+'_LS_F_'+str(i+1), fund,  lat_st)
                _add_cyl_at_joint(comp, cx_lr, y, bb_lr['z0'], r, a, 0, 0, -1, prefix+'_LR_F_'+str(i+1), fund,  lat_dr)
                _add_cyl_at_joint(comp, cx_ls, y, bb_ls['z1'], r, a, 0, 0,  1, prefix+'_LS_C_'+str(i+1), capac, lat_st)
                _add_cyl_at_joint(comp, cx_lr, y, bb_lr['z1'], r, a, 0, 0,  1, prefix+'_LR_C_'+str(i+1), capac, lat_dr)
            elif kind == 'surub':
                r = surub_radius if tip == 'mixt' else radius
                l = surub_lung   if tip == 'mixt' else lung
                _add_screw(comp, cx_ls, y, bb_f['z0'], r, l, 0, 0,  1, prefix+'_LS_F_'+str(i+1), fund,  lat_st)
                _add_screw(comp, cx_lr, y, bb_f['z0'], r, l, 0, 0,  1, prefix+'_LR_F_'+str(i+1), fund,  lat_dr)
                _add_screw(comp, cx_ls, y, bb_c['z1'], r, l, 0, 0, -1, prefix+'_LS_C_'+str(i+1), capac, lat_st)
                _add_screw(comp, cx_lr, y, bb_c['z1'], r, l, 0, 0, -1, prefix+'_LR_C_'+str(i+1), capac, lat_dr)
            elif kind == 'lamello':
                _add_lamello_slot(comp, cx_ls, y, bb_ls['z0'], lam_lung, lam_gros, lam_adanc, 0, 0, -1, prefix+'_LS_F_'+str(i+1), fund,  lat_st)
                _add_lamello_slot(comp, cx_lr, y, bb_lr['z0'], lam_lung, lam_gros, lam_adanc, 0, 0, -1, prefix+'_LR_F_'+str(i+1), fund,  lat_dr)
                _add_lamello_slot(comp, cx_ls, y, bb_ls['z1'], lam_lung, lam_gros, lam_adanc, 0, 0,  1, prefix+'_LS_C_'+str(i+1), capac, lat_st)
                _add_lamello_slot(comp, cx_lr, y, bb_lr['z1'], lam_lung, lam_gros, lam_adanc, 0, 0,  1, prefix+'_LR_C_'+str(i+1), capac, lat_dr)
            total += 4

    elif tip_imb == 'unghi_45':
        g = bb_ls['x1'] - bb_ls['x0']
        for i, y in enumerate(y_positions):
            kind = _kind_at(i)
            cz_f = bb_f['z0'] + (bb_f['z1'] - bb_f['z0']) / 2
            cz_c = bb_c['z0'] + (bb_c['z1'] - bb_c['z0']) / 2
            if kind == 'cep':
                r = cep_radius if tip == 'mixt' else radius
                a = cep_adanc  if tip == 'mixt' else adanc
                _add_cyl_at_joint(comp, bb_ls['x1'], y, cz_f, r, a, -1, 0, 0, prefix+'_F_LS_'+str(i+1), lat_st, fund)
                _add_cyl_at_joint(comp, bb_lr['x0'], y, cz_f, r, a,  1, 0, 0, prefix+'_F_LR_'+str(i+1), lat_dr, fund)
                _add_cyl_at_joint(comp, bb_ls['x1'], y, cz_c, r, a, -1, 0, 0, prefix+'_C_LS_'+str(i+1), lat_st, capac)
                _add_cyl_at_joint(comp, bb_lr['x0'], y, cz_c, r, a,  1, 0, 0, prefix+'_C_LR_'+str(i+1), lat_dr, capac)
            elif kind == 'surub':
                r = surub_radius if tip == 'mixt' else radius
                l = surub_lung   if tip == 'mixt' else lung
                _add_screw(comp, bb_ls['x0'], y, cz_f, r, l,  1, 0, 0, prefix+'_F_LS_'+str(i+1), lat_st, fund)
                _add_screw(comp, bb_lr['x1'], y, cz_f, r, l, -1, 0, 0, prefix+'_F_LR_'+str(i+1), lat_dr, fund)
                _add_screw(comp, bb_ls['x0'], y, cz_c, r, l,  1, 0, 0, prefix+'_C_LS_'+str(i+1), lat_st, capac)
                _add_screw(comp, bb_lr['x1'], y, cz_c, r, l, -1, 0, 0, prefix+'_C_LR_'+str(i+1), lat_dr, capac)
            elif kind == 'lamello':
                _add_lamello_slot(comp, bb_ls['x1'], y, cz_f, lam_lung, lam_gros, lam_adanc, -1, 0, 0, prefix+'_F_LS_'+str(i+1), lat_st, fund)
                _add_lamello_slot(comp, bb_lr['x0'], y, cz_f, lam_lung, lam_gros, lam_adanc,  1, 0, 0, prefix+'_F_LR_'+str(i+1), lat_dr, fund)
                _add_lamello_slot(comp, bb_ls['x1'], y, cz_c, lam_lung, lam_gros, lam_adanc, -1, 0, 0, prefix+'_C_LS_'+str(i+1), lat_st, capac)
                _add_lamello_slot(comp, bb_lr['x0'], y, cz_c, lam_lung, lam_gros, lam_adanc,  1, 0, 0, prefix+'_C_LR_'+str(i+1), lat_dr, capac)
            total += 4

    return total


# ═══════════════════════════════════════════════════════════════════════════
#  CONECTORI PENTRU TIPURI SPECIALIZATE: PAT, MASA
# ═══════════════════════════════════════════════════════════════════════════

def _apply_at_joint(comp, kind, cx, cy, cz, nx, ny, nz, name,
                    target_body, source_body,
                    cep_radius=4, cep_adanc=15,
                    surub_radius=2, surub_lung=40,
                    lam_lung=53, lam_gros=4, lam_adanc=10):
    """
    Helper unificat — plaseaza un singur conector la o imbinare.
    kind in {'cep', 'surub', 'lamello'}.

    Pentru SURUB: start_x/y/z = exteriorul panoului source (opus directiei nx,ny,nz)
    Pentru CEP/LAMELLO: cx/cy/cz = chiar pe fata de imbinare.
    """
    if kind == 'cep':
        _add_cyl_at_joint(comp, cx, cy, cz, cep_radius, cep_adanc,
                          nx, ny, nz, name, target_body, source_body)
    elif kind == 'surub':
        # Pentru surub, calculam punctul de start de pe fata exterioara a source_body
        # Daca source_body e cunoscut, folosim bounding box-ul lui pentru start
        if source_body is not None:
            bb = source_body.boundingBox
            # punctul de start = pe fata externa a source, opus directiei nx,ny,nz
            if   nx > 0:  sx, sy, sz = bb.minPoint.x * 10, cy, cz
            elif nx < 0:  sx, sy, sz = bb.maxPoint.x * 10, cy, cz
            elif ny > 0:  sx, sy, sz = cx, bb.minPoint.y * 10, cz
            elif ny < 0:  sx, sy, sz = cx, bb.maxPoint.y * 10, cz
            elif nz > 0:  sx, sy, sz = cx, cy, bb.minPoint.z * 10
            else:         sx, sy, sz = cx, cy, bb.maxPoint.z * 10
        else:
            sx, sy, sz = cx, cy, cz
        _add_screw(comp, sx, sy, sz, surub_radius, surub_lung,
                   nx, ny, nz, name, source_body, target_body)
    elif kind == 'lamello':
        _add_lamello_slot(comp, cx, cy, cz, lam_lung, lam_gros, lam_adanc,
                          nx, ny, nz, name, target_body, source_body)


def _resolve_params(d):
    """Extrage parametrii conector dintr-un payload, indiferent de tip."""
    return {
        'cep_radius':   float(d.get('cep_diam',   d.get('diam', 8))) / 2,
        'cep_adanc':    float(d.get('cep_adanc',  d.get('adanc', 15))),
        'surub_radius': float(d.get('surub_diam', d.get('diam', 4))) / 2,
        'surub_lung':   float(d.get('surub_lung', d.get('lung', 40))),
        'lam_lung':     float(d.get('lung', 53)),
        'lam_gros':     float(d.get('gros', 4)),
        'lam_adanc':    float(d.get('adanc', 10)),
    }


def _resolve_kind(tip_ui, kind_auto):
    """
    Daca utilizatorul a ales un tip specific in UI, il foloseste.
    Daca a ales 'auto', foloseste recomandarea automata per imbinare.
    """
    if tip_ui == 'auto':
        return kind_auto
    if tip_ui == 'mixt':
        # Pentru tipuri specializate (pat/masa), mixt = surub la coltri + cep restul
        # dar fiecare imbinare e tratata separat, deci aici returnam recomandarea auto
        return kind_auto
    return tip_ui  # 'cep' / 'surub' / 'lamello'


def _plaseaza_pat(comp, d):
    """
    Plaseaza conectori pe un PAT:
      - Longeron_St ↔ Tablie_Cap     (1 imbinare) — auto: surub
      - Longeron_St ↔ Tablie_Picioare (1) — auto: surub
      - Longeron_Dr ↔ Tablie_Cap     (1) — auto: surub
      - Longeron_Dr ↔ Tablie_Picioare (1) — auto: surub
      - Lamela_NN   ↔ Longeron_St    (N) — auto: cep
      - Lamela_NN   ↔ Longeron_Dr    (N) — auto: cep
    """
    tip_ui = d.get('tip', 'auto')
    p = _resolve_params(d)

    lst = _fb(comp, 'Longeron_St')
    ldr = _fb(comp, 'Longeron_Dr')
    tc  = _fb(comp, 'Tablie_Cap')
    tp  = _fb(comp, 'Tablie_Picioare')
    if not all([lst, ldr, tc, tp]):
        raise ValueError('Bodies lipsa pe pat: Longeron_St/Dr, Tablie_Cap/Picioare.')

    # Bounding boxes in mm
    def bbm(body):
        bb = body.boundingBox
        return {'x0': bb.minPoint.x*10, 'x1': bb.maxPoint.x*10,
                'y0': bb.minPoint.y*10, 'y1': bb.maxPoint.y*10,
                'z0': bb.minPoint.z*10, 'z1': bb.maxPoint.z*10}
    b_lst, b_ldr = bbm(lst), bbm(ldr)
    b_tc, b_tp   = bbm(tc),  bbm(tp)

    total = 0
    # 1. Longeron ↔ Tablie (4 imbinari colt) — auto: SURUB
    # Tablia e perpendiculara pe lungimea longeronului (axa Y)
    # Longeron_St.y0 == Tablie_Cap.y1+g (cele 2 tablii sunt la capete)
    kind = _resolve_kind(tip_ui, 'surub')
    # Inaltimea longeronului — punctul de intrare al surubului = centrul pe Z al longeronului
    z_long_st = (b_lst['z0'] + b_lst['z1']) / 2
    z_long_dr = (b_ldr['z0'] + b_ldr['z1']) / 2
    # Latimea longeronului — centrul pe X
    x_lst_ctr = (b_lst['x0'] + b_lst['x1']) / 2
    x_ldr_ctr = (b_ldr['x0'] + b_ldr['x1']) / 2

    # Longeron_St ↔ Tablie_Cap: longeronul intra in tablia cap din spate spre fata
    # Fata de imbinare: y = b_lst.y0 (= b_tc.y1)
    _apply_at_joint(comp, kind,
        x_lst_ctr, b_lst['y0'], z_long_st,
        0, -1, 0,                 # normala spre tablie cap (-Y, ca tablia e in fata)
        'Pat_LS_TC', tc, lst, **p)
    # Longeron_St ↔ Tablie_Picioare: y = b_lst.y1
    _apply_at_joint(comp, kind,
        x_lst_ctr, b_lst['y1'], z_long_st,
        0, 1, 0,
        'Pat_LS_TP', tp, lst, **p)
    # Longeron_Dr ↔ Tablie_Cap
    _apply_at_joint(comp, kind,
        x_ldr_ctr, b_ldr['y0'], z_long_dr,
        0, -1, 0,
        'Pat_LD_TC', tc, ldr, **p)
    # Longeron_Dr ↔ Tablie_Picioare
    _apply_at_joint(comp, kind,
        x_ldr_ctr, b_ldr['y1'], z_long_dr,
        0, 1, 0,
        'Pat_LD_TP', tp, ldr, **p)
    total += 4

    # 2. Lamela ↔ Longeron (toate lamelele × 2) — auto: CEP
    kind_lam = _resolve_kind(tip_ui, 'cep')
    # Cauta toate lamelele
    lamele = []
    for b in comp.bRepBodies:
        try:
            if b.name.startswith('Lamela_'):
                lamele.append(b)
        except: pass

    for lam in lamele:
        bb = bbm(lam)
        y_ctr = (bb['y0'] + bb['y1']) / 2
        z_ctr = (bb['z0'] + bb['z1']) / 2
        name_lam = lam.name
        # Lamela ↔ Longeron_St: fata de imbinare = bb.x0 (= b_lst.x1)
        _apply_at_joint(comp, kind_lam,
            bb['x0'], y_ctr, z_ctr,
            -1, 0, 0,
            name_lam + '_LS', lst, lam, **p)
        # Lamela ↔ Longeron_Dr: fata de imbinare = bb.x1
        _apply_at_joint(comp, kind_lam,
            bb['x1'], y_ctr, z_ctr,
            1, 0, 0,
            name_lam + '_LD', ldr, lam, **p)
        total += 2

    return total


def _plaseaza_masa(comp, d):
    """
    Plaseaza conectori pe o MASA:
      - Picior_FS ↔ Rama_Fata + Picior_FS ↔ Rama_St   (2)
      - Picior_FD ↔ Rama_Fata + Picior_FD ↔ Rama_Dr   (2)
      - Picior_BS ↔ Rama_Spate + Picior_BS ↔ Rama_St  (2)
      - Picior_BD ↔ Rama_Spate + Picior_BD ↔ Rama_Dr  (2)
      → 8 imbinari picior-rama, auto: SURUB

      - Blat ↔ Rama_Fata/Spate/St/Dr (4) — auto: CEP
    """
    tip_ui = d.get('tip', 'auto')
    p = _resolve_params(d)

    blat = _fb(comp, 'Blat')
    p_fs = _fb(comp, 'Picior_FS')
    p_fd = _fb(comp, 'Picior_FD')
    p_bs = _fb(comp, 'Picior_BS')
    p_bd = _fb(comp, 'Picior_BD')
    r_f  = _fb(comp, 'Rama_Fata')
    r_sp = _fb(comp, 'Rama_Spate')
    r_st = _fb(comp, 'Rama_St')
    r_dr = _fb(comp, 'Rama_Dr')

    if not all([blat, p_fs, p_fd, p_bs, p_bd]):
        raise ValueError('Bodies lipsa pe masa: Blat sau Picior_FS/FD/BS/BD.')

    has_rama = all([r_f, r_sp, r_st, r_dr])
    if not has_rama:
        raise ValueError('Masa nu are rama (apron). Conectorii necesita rama. Recreeaza masa cu Inaltime rama > 0.')

    def bbm(body):
        bb = body.boundingBox
        return {'x0': bb.minPoint.x*10, 'x1': bb.maxPoint.x*10,
                'y0': bb.minPoint.y*10, 'y1': bb.maxPoint.y*10,
                'z0': bb.minPoint.z*10, 'z1': bb.maxPoint.z*10}

    b_blat = bbm(blat)
    b_fs, b_fd = bbm(p_fs), bbm(p_fd)
    b_bs, b_bd = bbm(p_bs), bbm(p_bd)
    b_rf, b_rsp = bbm(r_f), bbm(r_sp)
    b_rst, b_rdr = bbm(r_st), bbm(r_dr)

    total = 0

    # 1. Picior ↔ Rama (8 imbinari) — auto: SURUB
    kind = _resolve_kind(tip_ui, 'surub')
    # Centrul pe Z al ramei (toate ramele au acelasi z)
    z_rama_ctr = (b_rf['z0'] + b_rf['z1']) / 2

    # Picior_FS ↔ Rama_Fata: rama in fata piciorului (Y=picior.y0+sec → spre +Y de la fata externa)
    # Fata de imbinare: y = b_rf.y1 (= b_fs.y0+sec ... aproximativ)
    # Mai simplu: fata in care intra rama in picior = b_fs.y1 (spre interiorul piciorului)
    # Cel mai sigur: punctul de imbinare = centrul ramei in axa scurta + colt picior
    # Pentru picior_FS la coltul fata-stanga:
    #   - rama fata intra in picior din directia +Y (rama e la y mic, picior e la y mai mic dar mai gros)
    # Verific: piciorul FS e la inset, inset si rama incepe la inset+sec
    # Fata de imbinare picior-rama_fata = y la care se ating
    y_imb_fs_rf = (b_fs['y1'] + b_rf['y0']) / 2 if b_rf['y0'] > b_fs['y0'] else (b_fs['y0'] + b_rf['y1']) / 2
    x_ctr_fs = (b_fs['x0'] + b_fs['x1']) / 2
    x_ctr_fd = (b_fd['x0'] + b_fd['x1']) / 2
    x_ctr_bs = (b_bs['x0'] + b_bs['x1']) / 2
    x_ctr_bd = (b_bd['x0'] + b_bd['x1']) / 2
    y_ctr_fs = (b_fs['y0'] + b_fs['y1']) / 2
    y_ctr_fd = (b_fd['y0'] + b_fd['y1']) / 2
    y_ctr_bs = (b_bs['y0'] + b_bs['y1']) / 2
    y_ctr_bd = (b_bd['y0'] + b_bd['y1']) / 2

    # Picior_FS ↔ Rama_Fata (rama merge spre +X de la picior)
    _apply_at_joint(comp, kind,
        b_fs['x1'], y_ctr_fs, z_rama_ctr,
        1, 0, 0,
        'Masa_PFS_RF', r_f, p_fs, **p)
    # Picior_FS ↔ Rama_St (rama merge spre +Y de la picior)
    _apply_at_joint(comp, kind,
        x_ctr_fs, b_fs['y1'], z_rama_ctr,
        0, 1, 0,
        'Masa_PFS_RS', r_st, p_fs, **p)

    # Picior_FD ↔ Rama_Fata (rama merge spre -X de la picior)
    _apply_at_joint(comp, kind,
        b_fd['x0'], y_ctr_fd, z_rama_ctr,
        -1, 0, 0,
        'Masa_PFD_RF', r_f, p_fd, **p)
    # Picior_FD ↔ Rama_Dr (rama merge spre +Y)
    _apply_at_joint(comp, kind,
        x_ctr_fd, b_fd['y1'], z_rama_ctr,
        0, 1, 0,
        'Masa_PFD_RD', r_dr, p_fd, **p)

    # Picior_BS ↔ Rama_Spate (rama merge spre +X de la picior)
    _apply_at_joint(comp, kind,
        b_bs['x1'], y_ctr_bs, z_rama_ctr,
        1, 0, 0,
        'Masa_PBS_RSp', r_sp, p_bs, **p)
    # Picior_BS ↔ Rama_St (rama merge spre -Y de la picior)
    _apply_at_joint(comp, kind,
        x_ctr_bs, b_bs['y0'], z_rama_ctr,
        0, -1, 0,
        'Masa_PBS_RS', r_st, p_bs, **p)

    # Picior_BD ↔ Rama_Spate
    _apply_at_joint(comp, kind,
        b_bd['x0'], y_ctr_bd, z_rama_ctr,
        -1, 0, 0,
        'Masa_PBD_RSp', r_sp, p_bd, **p)
    # Picior_BD ↔ Rama_Dr
    _apply_at_joint(comp, kind,
        x_ctr_bd, b_bd['y0'], z_rama_ctr,
        0, -1, 0,
        'Masa_PBD_RD', r_dr, p_bd, **p)
    total += 8

    # 2. Blat ↔ Rama (4 imbinari) — auto: CEP
    kind_blat = _resolve_kind(tip_ui, 'cep')
    # Cepul intra de jos in sus din rama spre blat
    # Fata de imbinare: z = b_blat.z0 (= b_rf.z1)
    z_imb_blat = b_blat['z0']

    # Blat ↔ Rama_Fata: 2 cepuri distribuite pe lungimea ramei
    for (rama_body, rama_bb, prefix_nm) in [(r_f, b_rf, 'RF'), (r_sp, b_rsp, 'RSp'),
                                              (r_st, b_rst, 'RS'), (r_dr, b_rdr, 'RD')]:
        # Centrul ramei in plan (X,Y)
        rx_ctr = (rama_bb['x0'] + rama_bb['x1']) / 2
        ry_ctr = (rama_bb['y0'] + rama_bb['y1']) / 2
        # 2 cepuri la 1/3 si 2/3 din lungimea ramei
        is_long_x = (rama_bb['x1'] - rama_bb['x0']) > (rama_bb['y1'] - rama_bb['y0'])
        for k, frac in enumerate([0.33, 0.67]):
            if is_long_x:
                cx = rama_bb['x0'] + frac * (rama_bb['x1'] - rama_bb['x0'])
                cy = ry_ctr
            else:
                cx = rx_ctr
                cy = rama_bb['y0'] + frac * (rama_bb['y1'] - rama_bb['y0'])
            _apply_at_joint(comp, kind_blat,
                cx, cy, z_imb_blat,
                0, 0, 1,
                f'Masa_Blat_{prefix_nm}_{k+1}',
                blat, rama_body, **p)
        total += 2

    return total


def _add_cyl_at_joint(comp, cx_mm, cy_mm, cz_mm, radius_mm, depth_mm,
                       nx, ny, nz, name, target_body=None, source_body=None):
    """
    Creeaza un cilindru (cep) la imbinare care patrunde in AMBELE panouri.
    cx, cy, cz = centrul pe fata de imbinare (mm)
    nx, ny, nz = directia in care cilindrul patrunde in panoul vecin (target)
    depth_mm = adancimea gaurii in FIECARE panou
    target_body = panoul in care intra cepul (ex: laterala)
    source_body = panoul din care iese cepul (ex: fund/capac)
    """
    try:
        tmp = adsk.fusion.TemporaryBRepManager.get()

        # Cepul merge in ambele directii de la fata de imbinare
        # p1 = in interiorul source (directia opusa)
        # p2 = in interiorul target (directia normala)
        p1 = adsk.core.Point3D.create(
            cm(cx_mm - nx * depth_mm),
            cm(cy_mm - ny * depth_mm),
            cm(cz_mm - nz * depth_mm))
        p2 = adsk.core.Point3D.create(
            cm(cx_mm + nx * depth_mm),
            cm(cy_mm + ny * depth_mm),
            cm(cz_mm + nz * depth_mm))

        r = cm(radius_mm)

        # 1) Nu se mai creeaza body vizibil pentru cep — se executa doar
        #    perforatiile in cele doua panouri si se inregistreaza operatiile
        #    CNC, pentru a nu incarca modelul si lista de materiale.

        # 2) Taie gaura in panoul-tinta (target)
        if target_body:
            brep_hole = tmp.createCylinderOrCone(p1, r, p2, r)
            try:
                tool_body = comp.bRepBodies.add(brep_hole)
            except:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                tool_body = comp.bRepBodies.add(brep_hole, bf)
                bf.finishEdit()
            tool_body.name = '_hole_temp'
            try:
                combines = comp.features.combineFeatures
                tool_col = adsk.core.ObjectCollection.create()
                tool_col.add(tool_body)
                ci = combines.createInput(target_body, tool_col)
                ci.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
                ci.isKeepToolBodies = False
                combines.add(ci)
            except:
                try: tool_body.deleteMe()
                except: pass

        # 3) Taie gaura in panoul-sursa (source)
        if source_body:
            brep_hole2 = tmp.createCylinderOrCone(p1, r, p2, r)
            try:
                tool_body2 = comp.bRepBodies.add(brep_hole2)
            except:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                tool_body2 = comp.bRepBodies.add(brep_hole2, bf)
                bf.finishEdit()
            tool_body2.name = '_hole_temp2'
            try:
                combines = comp.features.combineFeatures
                tool_col2 = adsk.core.ObjectCollection.create()
                tool_col2.add(tool_body2)
                ci2 = combines.createInput(source_body, tool_col2)
                ci2.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
                ci2.isKeepToolBodies = False
                combines.add(ci2)
            except:
                try: tool_body2.deleteMe()
                except: pass

        # Salveaza operatiile de gauire
        if target_body:
            _save_ops(comp, target_body.name, cx_mm, cy_mm, cz_mm,
                      radius_mm * 2, depth_mm, nx, ny, nz)
        if source_body:
            _save_ops(comp, source_body.name, cx_mm, cy_mm, cz_mm,
                      radius_mm * 2, depth_mm, -nx, -ny, -nz)
    except:
        pass


def _add_lamello_slot(comp, cx_mm, cy_mm, cz_mm, lung_mm, gros_mm, adanc_mm,
                       nx, ny, nz, name, target_body=None, source_body=None):
    """
    Creeaza un slot Lamello (biscuit) la imbinare — paralelipiped orientat:
        lung_mm  = lungimea slotului (paralela cu axa imbinarii)
        gros_mm  = grosimea slotului (perpendiculara pe fata panoului)
        adanc_mm = adancimea in FIECARE panou
    Slotul patrunde in ambele panouri (sursa si target), centrat pe fata de imbinare.

    Orientare: lungimea slotului e perpendiculara pe normala (nx,ny,nz) si pe
    axa "groasa" a panoului (cea pe care e orientat gros_mm). Pentru imbinarile
    standard MOBIA:
      - imbinare laterala (nx=±1): slotul e pe Y (adancimea corpului), gros pe Z
      - imbinare orizontala (nz=±1): slotul e pe Y (adancimea corpului), gros pe X
    """
    try:
        tmp = adsk.fusion.TemporaryBRepManager.get()

        # Centrul slotului = chiar pe fata de imbinare (cx, cy, cz)
        # Slotul se extinde adanc_mm in fiecare directie pe normala
        # Total dimensiune pe normala = 2 * adanc_mm
        ctr = adsk.core.Point3D.create(cm(cx_mm), cm(cy_mm), cm(cz_mm))

        # Axele OBB:
        # - directia normala (nx,ny,nz) — dimensiune = 2*adanc_mm
        # - axa Y (depth) e mereu unitatea "lung" pentru aceste imbinari
        # - a treia axa = perpendiculara pe ambele (cross product), dimensiune = gros_mm
        normal = adsk.core.Vector3D.create(float(nx), float(ny), float(nz))
        # Axa "lung" — preferam axa Y daca normala nu e Y
        if abs(ny) > 0.5:
            lung_dir = adsk.core.Vector3D.create(1.0, 0.0, 0.0)  # fallback
        else:
            lung_dir = adsk.core.Vector3D.create(0.0, 1.0, 0.0)  # axa Y (adancime corp)
        # Axa "groasa" = normal × lung_dir
        gros_dir = adsk.core.Vector3D.create(
            normal.y * lung_dir.z - normal.z * lung_dir.y,
            normal.z * lung_dir.x - normal.x * lung_dir.z,
            normal.x * lung_dir.y - normal.y * lung_dir.x,
        )

        obb = adsk.core.OrientedBoundingBox3D.create(
            ctr, lung_dir, gros_dir,
            cm(lung_mm), cm(gros_mm), cm(2 * adanc_mm)
        )
        # OrientedBoundingBox3D.create(center, lengthDir, widthDir, length, width, height)
        # height = cm(2*adanc_mm), pe directia (lung_dir × gros_dir) — care e ±normala

        # 1) Cut in panoul target
        if target_body:
            brep_tool = tmp.createBox(obb)
            try:
                tool_body = comp.bRepBodies.add(brep_tool)
            except:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                tool_body = comp.bRepBodies.add(brep_tool, bf)
                bf.finishEdit()
            tool_body.name = '_lam_temp'
            try:
                combines = comp.features.combineFeatures
                tool_col = adsk.core.ObjectCollection.create()
                tool_col.add(tool_body)
                ci = combines.createInput(target_body, tool_col)
                ci.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
                ci.isKeepToolBodies = False
                combines.add(ci)
            except:
                try: tool_body.deleteMe()
                except: pass

        # 2) Cut in panoul source
        if source_body:
            brep_tool2 = tmp.createBox(obb)
            try:
                tool_body2 = comp.bRepBodies.add(brep_tool2)
            except:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                tool_body2 = comp.bRepBodies.add(brep_tool2, bf)
                bf.finishEdit()
            tool_body2.name = '_lam_temp'
            try:
                combines = comp.features.combineFeatures
                tool_col = adsk.core.ObjectCollection.create()
                tool_col.add(tool_body2)
                ci2 = combines.createInput(source_body, tool_col)
                ci2.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
                ci2.isKeepToolBodies = False
                combines.add(ci2)
            except:
                try: tool_body2.deleteMe()
                except: pass

        # 3) Nu se mai creeaza body vizibil pentru biscuit — raman doar
        #    sloturile taiate in cele doua panouri si operatiile CNC.

        # 4) Salveaza operatiile pentru CNC
        if target_body:
            _save_ops(comp, target_body.name, cx_mm, cy_mm, cz_mm,
                      lung_mm, adanc_mm, nx, ny, nz, op='lamello', gros=gros_mm)
        if source_body:
            _save_ops(comp, source_body.name, cx_mm, cy_mm, cz_mm,
                      lung_mm, adanc_mm, -nx, -ny, -nz, op='lamello', gros=gros_mm)
    except:
        pass


def _add_screw(comp, start_x, start_y, start_z, radius_mm, lung_mm,
               nx, ny, nz, name, through_body=None, into_body=None):
    """
    Creeaza un surub de la exteriorul unui panou (capul la m cu corpul).
    start_x/y/z = punctul de pe fata exterioara (mm)
    nx,ny,nz = directia in care surubul intra (spre interior)
    lung_mm = lungimea totala a surubului
    through_body = panoul prin care trece (primul traversat)
    into_body = panoul in care intra varful
    """
    try:
        tmp = adsk.fusion.TemporaryBRepManager.get()

        # p1 = capul surubului (exterior, la m cu corpul)
        # p2 = varful surubului (interior)
        p1 = adsk.core.Point3D.create(cm(start_x), cm(start_y), cm(start_z))
        p2 = adsk.core.Point3D.create(
            cm(start_x + nx * lung_mm),
            cm(start_y + ny * lung_mm),
            cm(start_z + nz * lung_mm))

        r = cm(radius_mm)

        # 1) Nu se mai creeaza body vizibil pentru surub — se executa doar
        #    perforatiile (gaura de trecere si gaura pilot) si se
        #    inregistreaza operatiile CNC.

        # 2) Taie gaura in panoul traversat (through)
        if through_body:
            brep_h = tmp.createCylinderOrCone(p1, r, p2, r)
            try:
                tb = comp.bRepBodies.add(brep_h)
            except:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                tb = comp.bRepBodies.add(brep_h, bf)
                bf.finishEdit()
            tb.name = '_screw_hole1'
            try:
                combines = comp.features.combineFeatures
                tc = adsk.core.ObjectCollection.create()
                tc.add(tb)
                ci = combines.createInput(through_body, tc)
                ci.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
                ci.isKeepToolBodies = False
                combines.add(ci)
            except:
                try: tb.deleteMe()
                except: pass

        # 3) Taie gaura in panoul destinatie (into)
        if into_body:
            brep_h2 = tmp.createCylinderOrCone(p1, r, p2, r)
            try:
                ib = comp.bRepBodies.add(brep_h2)
            except:
                bf = comp.features.baseFeatures.add()
                bf.startEdit()
                ib = comp.bRepBodies.add(brep_h2, bf)
                bf.finishEdit()
            ib.name = '_screw_hole2'
            try:
                combines = comp.features.combineFeatures
                ic = adsk.core.ObjectCollection.create()
                ic.add(ib)
                ci2 = combines.createInput(into_body, ic)
                ci2.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
                ci2.isKeepToolBodies = False
                combines.add(ci2)
            except:
                try: ib.deleteMe()
                except: pass

        # Salveaza operatiile de gauire
        if through_body:
            _save_ops(comp, through_body.name, start_x, start_y, start_z,
                      radius_mm * 2, lung_mm, nx, ny, nz)
        if into_body:
            _save_ops(comp, into_body.name, start_x, start_y, start_z,
                      radius_mm * 2, lung_mm, nx, ny, nz)
    except:
        pass


def _save_ops(comp, body_name, x, y, z, dia, depth, nx, ny, nz, op='bore', gros=None):
    """Salveaza o operatie de prelucrare in MOBIA/machining.
       op='bore' (default): gaura cilindrica (cep/surub) — dia = diametrul
       op='lamello': slot oblong — dia = lungimea slotului, gros = grosimea
    """
    try:
        attr = comp.attributes.itemByName('MOBIA', 'machining')
        if attr:
            ops = json.loads(attr.value)
        else:
            ops = []
        rec = {
            'op': op, 'body': body_name,
            'x': round(x, 1), 'y': round(y, 1), 'z': round(z, 1),
            'depth': round(depth, 1),
            'nx': nx, 'ny': ny, 'nz': nz,
        }
        if op == 'lamello':
            rec['lung'] = round(dia, 1)
            rec['gros'] = round(gros, 1) if gros is not None else 4.0
        else:
            rec['dia'] = round(dia, 1)
        ops.append(rec)
        comp.attributes.add('MOBIA', 'machining', json.dumps(ops))
    except: pass
