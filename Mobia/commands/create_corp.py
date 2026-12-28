"""
commands/create_corp.py — Modulul Corp nou

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.1

Descriere:
    Generează corpuri de mobilier parametrice. Tipuri disponibile:

    CORPURI STANDARD (4 panouri: Lateral_St, Lateral_Dr, Fund, Capac):
        - corp_baza      : corp de bază (bucătărie, dulapuri)
        - corp_suspendat : corp suspendat pe perete
        - corp_inalt     : corp înalt (cămară, dulap înalt)

    CORPURI CU RAFTURI INTERNE (4 panouri + rafturi):
        - noptiera   : corp mic cu 1 raft intern
        - biblioteca : corp cu N rafturi interne configurabile
        - dulap      : corp înalt cu divizor vertical + rafturi pe o latură

    MODEL PAT (geometrie complet diferită):
        - pat : tăblie cap + tăblie picioare + 2 longeroane + lamele

    MODEL MASĂ (geometrie complet diferită):
        - masa : blat + 4 picioare la colțuri

    Utilizează TemporaryBRepManager pentru crearea geometriei BRep
    direct în memorie, fără ciclul tradițional Sketch → Extrude.

    Dimensiunile originale sunt salvate ca atribute MOBIA pe componenta
    Fusion, permițând celorlalte module să le citească independent
    de modificările geometrice ulterioare.

Atribute salvate pe componentă (toate tipurile):
    MOBIA/L        — Lățimea corpului (mm)
    MOBIA/H        — Înălțimea corpului (mm)
    MOBIA/D        — Adâncimea corpului (mm)
    MOBIA/g        — Grosimea PAL (mm)
    MOBIA/x0       — Coordonata X de start (mm)
    MOBIA/tip_corp — Identificator tip (corp_baza, noptiera, pat etc.)
    MOBIA/imbinare — Tipul de îmbinare (capac_intre_laterale | pat)

Atribute suplimentare (după caz):
    MOBIA/nr_rafturi      — Pentru noptiera/biblioteca/dulap
    MOBIA/mattress_W      — Lățime saltea (pat)
    MOBIA/mattress_L      — Lungime saltea (pat)
    MOBIA/cadru_H         — Înălțime longeroane (pat)
    MOBIA/nr_lamele       — Număr lamele (pat)
    MOBIA/sectiune_picior — Sectiune patrata picior (masa)
    MOBIA/inset_picior    — Distanta de la marginea blatului la picior (masa)

Funcții principale:
    register(ui, panel, addin_root) — Înregistrează butonul în toolbar
    unregister(ui) — Curăță butonul și handlerii
    _build(design, d) — Dispatcher pe tip
    _build_corp(design, d) — Construiește corp cu 4 panouri (+ rafturi opționale)
    _build_pat(design, d)  — Construiește pat (tăblii + longeroane + lamele)
    _build_masa(design, d) — Construiește masa (blat + 4 picioare)
    _add_panels(comp, panouri) — Helper: creează BRep bodies din listă tuple
    _get_snap_x(root) — Calculează poziția X pentru plasare adiacentă

Dependențe: adsk.core, adsk.fusion (API Fusion 360)
"""
import os, json, traceback
import adsk.core, adsk.fusion

PALETTE_ID = 'mobia_corp_mobilier_panel'

_palette  = None
_handlers = []   # tinut in viata per-comanda

# Snap punct selectat pentru plasare manuala (None = plasare automata).
# Daca este setat: {'x': mm, 'y': mm, 'z': mm, 'nx': float, 'ny': float, 'nz': float}
# nx/ny/nz = normala fetei selectate (vectorul de iesire)
_snap_punct = None


def register(ui, panel, addin_root):
    """Inregistreaza butonul in panel si conecteaza handlerii."""
    # Curata definitia veche daca exista
    d = ui.commandDefinitions.itemById('mobia_corp_mobilier')
    if d: d.deleteMe()

    icon = os.path.join(addin_root, 'resources', 'CorpMobilier')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_corp_mobilier', 'Corp mobilier', 'Construiește un corp de mobilier parametric (corp bază/suspendat/înalt, noptieră, bibliotecă, dulap, pat, masă)', icon
    )

    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)

    # Sterge controlul vechi din panel daca exista
    existing_ctrl = panel.controls.itemById('mobia_corp_mobilier')
    if existing_ctrl:
        existing_ctrl.deleteMe()
    ctrl = panel.controls.addCommand(d)
    ctrl.isPromotedByDefault = True


def unregister(ui):
    """Curata la stop add-in."""
    global _palette
    if _palette:
        try: _palette.deleteMe()
        except: pass
        _palette = None
    d = ui.commandDefinitions.itemById('mobia_corp_mobilier')
    if d: d.deleteMe()
    _handlers.clear()


# Handlers
class _Created(adsk.core.CommandCreatedEventHandler):
    """La apasarea butonului Corp mobilier, creeaza un dialog Fusion cu
       SelectionInput pentru PUNCT de snap (vertex sau mijloc muchie).
       La OK, deschide paleta cu snap-ul setat (sau plasare auto daca nu a selectat)."""
    def __init__(self, root): super().__init__(); self._root = root
    def notify(self, args):
        try:
            cmd = args.command
            cmd.isOKButtonVisible = True
            cmd.okButtonText = 'Deschide paleta →'
            cmd.cancelButtonText = 'Renunță'

            inputs = cmd.commandInputs

            # SelectionInput optional pentru punct snap (vertex sau muchie)
            sel = inputs.addSelectionInput('snap_point', 'Punct snap (opțional)',
                'Click pe un colț (vertex) sau o muchie pentru a poziționa spatele corpului nou — sau OK direct pentru plasare automată.')
            sel.addSelectionFilter('Vertices')
            sel.addSelectionFilter('LinearEdges')
            sel.setSelectionLimits(0, 1)   # minim 0 → optional

            # Info text
            inputs.addTextBoxCommandInput(
                'snap_info', '',
                '<b>Cum folosești:</b><br>'
                '• Click pe un <b>vertex</b> (colț corp) → spatele corpului nou se aliniază exact acolo<br>'
                '• Click pe o <b>muchie</b> → spatele corpului nou la mijlocul muchiei<br>'
                '• Apasă <b>OK</b> direct → corp nou la dreapta ultimului<br>'
                '<i>Corpul nou se extinde de la punct spre față (-Y).</i>',
                5, True
            )

            h_exec = _Execute(self._root); _handlers.append(h_exec)
            cmd.execute.add(h_exec)
        except: adsk.core.Application.get().userInterface.messageBox(traceback.format_exc())


class _Execute(adsk.core.CommandEventHandler):
    """La OK pe dialogul de selectie: salveaza snap-ul (daca exista) si deschide paleta."""
    def __init__(self, root): super().__init__(); self._root = root
    def notify(self, args):
        try:
            global _palette, _snap_punct
            ui = adsk.core.Application.get().userInterface
            cmd = args.command

            # Citeste selectia daca exista
            _snap_punct = None
            sel_input = cmd.commandInputs.itemById('snap_point')
            if sel_input and sel_input.selectionCount >= 1:
                _capture_snap_from_point(sel_input.selection(0).entity)

            # Deschide / arata paleta
            _palette = ui.palettes.itemById(PALETTE_ID)
            if _palette is None:
                html = 'file:///' + os.path.join(self._root, 'ui', 'corp_nou.html').replace('\\', '/')
                _palette = ui.palettes.add(
                    PALETTE_ID, 'MOBIA — Corp mobilier',
                    html, True, True, True, 300, 500
                )
                _palette.dockingState = adsk.core.PaletteDockingStates.PaletteDockStateRight
                h = _HTML(); _handlers.append(h)
                _palette.incomingFromHTML.add(h)
            else:
                _palette.isVisible = True

            # Notifica paleta despre snap-ul curent (pentru afisare)
            try:
                import json as _json
                if _snap_punct:
                    msg = {'ok': True, 'snap': True,
                           'x': round(_snap_punct['x'], 1),
                           'y': round(_snap_punct['y'], 1),
                           'z': round(_snap_punct['z'], 1)}
                else:
                    msg = {'ok': True, 'snap': False}
                _palette.sendInfoToHTML('snap_setat', _json.dumps(msg))
            except: pass
        except: adsk.core.Application.get().userInterface.messageBox(traceback.format_exc())


def _capture_snap_from_point(entity):
    """Extrage punctul 3D dintr-un vertex sau muchie selectata.
       Pentru vertex: coordonatele lui exacte.
       Pentru muchie: punctul de la mijlocul muchiei."""
    global _snap_punct
    try:
        # Caz 1: Vertex
        vertex = adsk.fusion.BRepVertex.cast(entity)
        if vertex:
            pct = vertex.geometry  # Point3D in cm
            _snap_punct = {
                'x': pct.x * 10.0, 'y': pct.y * 10.0, 'z': pct.z * 10.0,
            }
            return

        # Caz 2: Muchie liniara — luam mijlocul
        edge = adsk.fusion.BRepEdge.cast(entity)
        if edge:
            try:
                # Mijlocul muchiei = media dintre cele 2 capete
                v1 = edge.startVertex.geometry
                v2 = edge.endVertex.geometry
                _snap_punct = {
                    'x': (v1.x + v2.x) / 2 * 10.0,
                    'y': (v1.y + v2.y) / 2 * 10.0,
                    'z': (v1.z + v2.z) / 2 * 10.0,
                }
                return
            except: pass

            # Fallback: evaluator la parametrul 0.5
            try:
                evaluator = edge.evaluator
                ok, p0, p1 = evaluator.getParameterExtents()
                if ok:
                    t_mid = (p0 + p1) / 2.0
                    ok2, pct = evaluator.getPointAtParameter(t_mid)
                    if ok2:
                        _snap_punct = {
                            'x': pct.x * 10.0,
                            'y': pct.y * 10.0,
                            'z': pct.z * 10.0,
                        }
            except: pass
    except: pass


class _HTML(adsk.core.HTMLEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            global _snap_punct

            if args.action == 'inchide':
                try: args.firingEvent.sender.isVisible = False
                except: pass
                return

            if args.action != 'genereaza_corp':
                return

            # Inchide paleta imediat
            try: args.firingEvent.sender.isVisible = False
            except: pass

            d      = json.loads(args.data)
            app    = adsk.core.Application.get()
            design = adsk.fusion.Design.cast(app.activeProduct)
            if not design:
                _reply(args, False, 'Nu exista design activ')
                return

            occ_nou = _build(design, d)

            # Dupa creare, deschide comanda nativa MOVE cu corpul nou
            # preselectat — utilizatorul il pozitioneaza liber, cu
            # manipulatorul Fusion (sageti + rotire), apoi apasa OK.
            if occ_nou:
                try:
                    ui_ = adsk.core.Application.get().userInterface
                    ui_.activeSelections.clear()
                    ui_.activeSelections.add(occ_nou)
                    cmd_move = ui_.commandDefinitions.itemById('FusionMoveCommand')
                    if cmd_move:
                        cmd_move.execute()
                except:
                    pass   # daca Move nu porneste, corpul ramane la pozitia auto

            # Dupa generare, snap-ul se consuma
            _snap_punct = None
            _reply(args, True, d.get('nume', 'Corp'))

        except Exception as e:
            _reply(args, False, str(e))


def _reply(args, ok, msg):
    import json as _json
    try:
        p = args.firingEvent.sender
        key = 'nume' if ok else 'eroare'
        p.sendInfoToHTML('raspuns', _json.dumps({'ok': ok, key: msg}))
    except: pass


def _get_snap_x(root):
    """
    Gaseste X-ul maxim al tuturor bodies din design.
    Foloseste bounding box in world space pentru a evita erori
    dupa aplicarea imbinarilor care modifica geometria.
    """
    max_x = 0.0
    has_bodies = False

    # Bodies in root
    for body in root.bRepBodies:
        try:
            bb = body.boundingBox
            if bb:
                has_bodies = True
                max_x = max(max_x, bb.maxPoint.x * 10)
        except: pass

    # Bodies in sub-componente — folosim boundingBox in world space
    for occ in root.occurrences:
        try:
            # Bounding box al intregii componente in world space
            bb = occ.boundingBox
            if bb:
                has_bodies = True
                max_x = max(max_x, bb.maxPoint.x * 10)
        except:
            # Fallback: bodies individuale
            try:
                tx = occ.transform.translation.x * 10
                for body in occ.component.bRepBodies:
                    try:
                        bb = body.boundingBox
                        if bb:
                            has_bodies = True
                            max_x = max(max_x, tx + bb.maxPoint.x * 10)
                    except: pass
            except: pass

    return max_x if has_bodies else 0.0


def _get_origin(root, L, H, D, payload=None):
    """
    Calculeaza coltul de start (x0, y0, z0) pentru un corp nou cu dimensiunile L x D x H.

    Daca _snap_punct e setat (user a selectat un vertex sau muchie), corpul nou
    se pozitioneaza astfel incat SPATELE lui (fata Y maxim) sa fie pe punct:
       - Spate corp nou: Y = punct.y  →  Y0 (origine) = punct.y - D
       - Pe X: punct.x devine coltul stang (X0)
       - Pe Z: punct.z devine baza (Z0)
    Corpul se extinde:
       - In FATA (spre -Y, de la Y=punct.y - D pana la Y=punct.y)
       - La dreapta (de la X=punct.x pana la X=punct.x + L)
       - In sus (de la Z=punct.z pana la Z=punct.z + H)

    Altfel: plasare automata = _get_snap_x(root), y0=z0=0.
    """
    global _snap_punct
    if _snap_punct is None:
        return _get_snap_x(root), 0.0, 0.0

    p = _snap_punct
    px, py, pz = p['x'], p['y'], p['z']

    # Spate corp nou pe punct → Y0 = py - D (corpul se intinde de la py-D pana la py)
    x0 = px
    y0 = py - D
    z0 = pz

    return x0, y0, z0


def _slug(s):
    """Normalizeaza un nume pentru a fi folosit ca identificator component."""
    import unicodedata
    return (unicodedata.normalize('NFKD', s)
            .encode('ascii', 'ignore').decode().strip().replace(' ', '_'))


def _add_panels(comp, panouri):
    """
    Helper: creeaza body-uri BRep din lista (nume, px, py, pz, sx, sy, sz) in mm.
    Foloseste baseFeatures pentru direct-modeling history (cand e disponibil).
    """
    def cm(mm): return mm / 10.0
    tmp = adsk.fusion.TemporaryBRepManager.get()
    for (nm, px, py, pz, pw, pd, ph) in panouri:
        if pw <= 0 or pd <= 0 or ph <= 0:
            continue
        ctr  = adsk.core.Point3D.create(cm(px + pw/2), cm(py + pd/2), cm(pz + ph/2))
        obb  = adsk.core.OrientedBoundingBox3D.create(
            ctr,
            adsk.core.Vector3D.create(1, 0, 0),
            adsk.core.Vector3D.create(0, 1, 0),
            cm(pw), cm(pd), cm(ph)
        )
        brep = tmp.createBox(obb)
        try:
            bf = comp.features.baseFeatures.add()
            bf.startEdit()
            body = comp.bRepBodies.add(brep, bf)
            body.name = nm
            bf.finishEdit()
        except Exception:
            body = comp.bRepBodies.add(brep)
            body.name = nm


def _build(design, d):
    """Dispatcher pe tip — alege functia de constructie potrivita."""
    tip = d.get('tip', 'corp_baza')
    if tip == 'pat':
        return _build_pat(design, d)
    elif tip == 'masa':
        return _build_masa(design, d)
    else:
        return _build_corp(design, d)


def _build_corp(design, d):
    """
    Construieste corp standard cu 4 panouri (laterale, fund, capac).
    Pentru tipurile noptiera/biblioteca/dulap adauga panouri suplimentare:
        - noptiera   : 1 raft intern la jumatate
        - biblioteca : N rafturi distribuite uniform (N din UI)
        - dulap      : divizor vertical la mijloc + N rafturi pe partea stanga
    """
    root = design.rootComponent
    tip = d.get('tip', 'corp_baza')
    L   = float(d.get('latime', 600))
    H   = float(d.get('inaltime', 720))
    D   = float(d.get('adancime', 560))
    g   = float(d.get('grosime', 18))
    gs  = float(d.get('spate', 0))
    nr_rafturi = int(d.get('nr_rafturi', 0) or 0)
    li  = L - 2 * g
    s   = _slug(d.get('nume', 'Corp_nou'))

    # Snap: origin (x0, y0, z0) — auto sau snap manual la fata aleasa
    x0, y0, z0 = _get_origin(root, L, H, D, d)

    occ  = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp = occ.component
    comp.name = s

    # Atribute MOBIA pentru identificare si recompunere ulterioara
    comp.attributes.add('MOBIA', 'L', str(L))
    comp.attributes.add('MOBIA', 'H', str(H))
    comp.attributes.add('MOBIA', 'D', str(D))
    comp.attributes.add('MOBIA', 'g', str(g))
    comp.attributes.add('MOBIA', 'x0', str(x0))
    comp.attributes.add('MOBIA', 'y0', str(y0))
    comp.attributes.add('MOBIA', 'z0', str(z0))
    comp.attributes.add('MOBIA', 'tip_corp', tip)
    comp.attributes.add('MOBIA', 'imbinare', 'capac_intre_laterale')

    # Cele 4 panouri standard (toate offset-ate cu y0, z0 pentru snap)
    panouri = [
        ('Lateral_St', x0,        y0,    z0,      g,  D,    H    ),
        ('Lateral_Dr', x0+L-g,    y0,    z0,      g,  D,    H    ),
        ('Fund',       x0+g,      y0,    z0,      li, D,    g    ),
        ('Capac',      x0+g,      y0,    z0+H-g,  li, D,    g    ),
    ]
    if gs > 0:
        panouri.append(('Spate', x0+g, y0+D-gs, z0+g, li, gs, H-2*g))

    # Panouri suplimentare per tip
    if tip == 'noptiera':
        # 1 raft intern la mijlocul inaltimii libere
        zone_h = H - 2*g
        z = g + (zone_h - g) / 2.0
        panouri.append(('Raft_1', x0+g, y0, z0+z, li, D, g))
        comp.attributes.add('MOBIA', 'nr_rafturi', '1')

    elif tip == 'biblioteca':
        # N rafturi distribuite uniform, cu spatii egale intre ele
        N = max(1, nr_rafturi)
        zone_h = H - 2*g
        gap = max(0, (zone_h - N*g) / (N + 1))
        for i in range(1, N + 1):
            z = i * (g + gap)   # pozitia bottom a raftului i
            panouri.append((f'Raft_{i}', x0+g, y0, z0+z, li, D, g))
        comp.attributes.add('MOBIA', 'nr_rafturi', str(N))

    elif tip == 'dulap':
        # Divizor vertical la mijloc — separa zona haine (dreapta) de rafturi (stanga)
        zone_h = H - 2*g
        x_div = x0 + L/2.0 - g/2.0
        panouri.append(('Divizor', x_div, y0, z0+g, g, D, zone_h))
        # N rafturi numai pe partea stanga (zona de rafturi)
        N = max(1, nr_rafturi)
        gap = max(0, (zone_h - N*g) / (N + 1))
        # latimea zonei stangi = (L - 2g - g) / 2 = (L - 3g) / 2
        lat_st_zone = (L - 3*g) / 2.0
        for i in range(1, N + 1):
            z = i * (g + gap)
            panouri.append((f'Raft_st_{i}', x0+g, y0, z0+z, lat_st_zone, D, g))
        comp.attributes.add('MOBIA', 'nr_rafturi', str(N))

    _add_panels(comp, panouri)
    return occ


def _build_pat(design, d):
    """
    Construieste un pat simplu:
        - Tablie_Cap      : panou vertical la capul patului (mai inalt)
        - Tablie_Picioare : panou vertical la picioarele patului (mai scund)
        - Longeron_St/Dr  : 2 longeroane laterale care sustin saltea + lamele
        - Lamela_NN       : N lamele paralele cu latimea, sprijinite pe longeroane

    Saltea: pozitionata pe lamele, intre cele 2 tablii si intre cele 2 longeroane.
    """
    root = design.rootComponent
    MW = float(d.get('latime', 1600))           # latime saltea
    H_cap = float(d.get('inaltime', 900))        # inaltime tablie cap
    ML = float(d.get('adancime', 2000))          # lungime saltea
    g  = float(d.get('grosime', 18))
    H_cadru = float(d.get('inaltime_cadru', 250)) # inaltime longeroane
    N_lamele = int(d.get('nr_lamele', 14) or 14)
    H_pic = max(H_cadru + 200, 350)              # tablie picioare ~ 35-45 cm
    s  = _slug(d.get('nume', 'Pat'))

    # Snap: origin (x0, y0, z0) — auto sau snap manual la fata aleasa
    # Dimensiunile L_total x D_total x H_cap se calculeaza mai jos
    L_total = MW + 2*g
    D_total = ML + 2*g
    x0, y0, z0 = _get_origin(root, L_total, H_cap, D_total, d)

    occ  = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp = occ.component
    comp.name = s

    # Atribute MOBIA — L/H/D folosite de BOM si alte module
    comp.attributes.add('MOBIA', 'L', str(L_total))
    comp.attributes.add('MOBIA', 'H', str(H_cap))
    comp.attributes.add('MOBIA', 'D', str(D_total))
    comp.attributes.add('MOBIA', 'g', str(g))
    comp.attributes.add('MOBIA', 'x0', str(x0))
    comp.attributes.add('MOBIA', 'y0', str(y0))
    comp.attributes.add('MOBIA', 'z0', str(z0))
    comp.attributes.add('MOBIA', 'tip_corp', 'pat')
    comp.attributes.add('MOBIA', 'imbinare', 'pat')
    # Atribute specifice pat
    comp.attributes.add('MOBIA', 'mattress_W', str(MW))
    comp.attributes.add('MOBIA', 'mattress_L', str(ML))
    comp.attributes.add('MOBIA', 'cadru_H', str(H_cadru))
    comp.attributes.add('MOBIA', 'nr_lamele', str(N_lamele))

    panouri = []
    # Tablie cap — la y=0, latime totala
    panouri.append(('Tablie_Cap',      x0,             y0,         z0,         L_total, g,  H_cap))
    # Tablie picioare — la y=ML+g (capatul opus)
    panouri.append(('Tablie_Picioare', x0,             y0+ML+g,    z0,         L_total, g,  H_pic))
    # Longeron stang — pe lateral, intre cele 2 tablii
    panouri.append(('Longeron_St',     x0,             y0+g,       z0,         g,       ML, H_cadru))
    # Longeron drept — pe lateral dreapta
    panouri.append(('Longeron_Dr',     x0+L_total-g,   y0+g,       z0,         g,       ML, H_cadru))

    # Lamele — distribuite uniform pe lungimea zonei saltea
    lat_lamela = 70.0    # latimea unei lamele (Y)
    g_lamela = 18.0      # grosimea lamelei
    z_lamela = H_cadru - g_lamela   # asezate la varful longeroanelor
    if N_lamele > 0 and ML > N_lamele * lat_lamela:
        spatiu = (ML - N_lamele * lat_lamela) / (N_lamele + 1)
        for i in range(N_lamele):
            y = g + spatiu * (i + 1) + lat_lamela * i
            panouri.append((f'Lamela_{i+1:02d}', x0+g, y0+y, z0+z_lamela, MW, lat_lamela, g_lamela))

    _add_panels(comp, panouri)
    return occ


def _build_masa(design, d):
    """
    Construieste o masa simpla cu rama (apron) intre picioare si blat:
        - Blat                : panou orizontal in varful mesei (grosime g, lat L, adanc D)
        - Picior_FS, _FD, _BS, _BD : 4 picioare cu sectiune patrata la cele 4 colturi
        - Rama_Fata, _Spate, _St, _Dr : 4 panouri verticale sub blat, intre picioare

    Geometrie:
        H = inaltime totala masa (de la podea la varful blatului)
        Picioarele se opresc sub blat (inaltime = H - g)
        Picioarele sunt retrase de la margine cu "inset" pentru aspect curat
        Rama: 4 panouri verticale, flush cu fata exterioara a picioarelor,
              grosime = g (acelasi material ca blatul), inaltime = inaltime_rama
              Ofera rigiditate structurala si suport pentru blat.
    """
    root = design.rootComponent
    L  = float(d.get('latime', 1200))             # latime blat
    H  = float(d.get('inaltime', 750))             # inaltime totala masa
    D  = float(d.get('adancime', 900))             # adancime blat
    g  = float(d.get('grosime', 25))               # grosime blat
    sec    = float(d.get('sectiune_picior', 50))   # sectiune patrata picior
    inset  = float(d.get('inset_picior', 50))      # distanta margine → picior
    Hr     = float(d.get('inaltime_rama', 80))     # inaltime rama (apron) sub blat
    s  = _slug(d.get('nume', 'Masa'))

    # Snap: origin (x0, y0, z0) — auto sau snap manual la fata aleasa
    x0, y0, z0 = _get_origin(root, L, H, D, d)

    H_picior = H - g       # picioarele se opresc la baza blatului
    z_rama = H - g - Hr    # rama: de la z_rama la H-g (lipita sub blat)
    ga = g                 # grosimea panourilor de rama = grosimea blatului

    # Lungimi rama
    L_rama_FB = L - 2*(inset + sec)   # rama fata/spate: intre picioare in X
    L_rama_LR = D - 2*(inset + sec)   # rama stanga/dreapta: intre picioare in Y

    occ  = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp = occ.component
    comp.name = s

    # Atribute MOBIA
    comp.attributes.add('MOBIA', 'L', str(L))
    comp.attributes.add('MOBIA', 'H', str(H))
    comp.attributes.add('MOBIA', 'D', str(D))
    comp.attributes.add('MOBIA', 'g', str(g))
    comp.attributes.add('MOBIA', 'x0', str(x0))
    comp.attributes.add('MOBIA', 'y0', str(y0))
    comp.attributes.add('MOBIA', 'z0', str(z0))
    comp.attributes.add('MOBIA', 'tip_corp', 'masa')
    comp.attributes.add('MOBIA', 'imbinare', 'masa')
    comp.attributes.add('MOBIA', 'sectiune_picior', str(sec))
    comp.attributes.add('MOBIA', 'inset_picior', str(inset))
    comp.attributes.add('MOBIA', 'inaltime_rama', str(Hr))

    panouri = []
    # Blat — orizontal, sus pe picioare
    panouri.append(('Blat', x0, y0, z0+H_picior, L, D, g))

    # 4 picioare la colturi (FS=front-stanga, FD=front-dreapta, BS=back-stanga, BD=back-dreapta)
    panouri.append(('Picior_FS', x0 + inset,           y0 + inset,           z0, sec, sec, H_picior))
    panouri.append(('Picior_FD', x0 + L - inset - sec, y0 + inset,           z0, sec, sec, H_picior))
    panouri.append(('Picior_BS', x0 + inset,           y0 + D - inset - sec, z0, sec, sec, H_picior))
    panouri.append(('Picior_BD', x0 + L - inset - sec, y0 + D - inset - sec, z0, sec, sec, H_picior))

    # Rama (apron) — 4 panouri verticale lipite sub blat, intre picioare,
    # flush cu fata exterioara a picioarelor (stil modern)
    if Hr > 0 and L_rama_FB > 0 and L_rama_LR > 0:
        # Rama fata — pe latura din fata (Y mic), intre picioarele FS si FD
        panouri.append(('Rama_Fata',  x0 + inset + sec,    y0 + inset,            z0 + z_rama, L_rama_FB, ga,        Hr))
        # Rama spate — pe latura din spate (Y mare), intre picioarele BS si BD
        panouri.append(('Rama_Spate', x0 + inset + sec,    y0 + D - inset - ga,   z0 + z_rama, L_rama_FB, ga,        Hr))
        # Rama stanga — pe latura stanga (X mic), intre picioarele FS si BS
        panouri.append(('Rama_St',    x0 + inset,          y0 + inset + sec,      z0 + z_rama, ga,        L_rama_LR, Hr))
        # Rama dreapta — pe latura dreapta (X mare), intre picioarele FD si BD
        panouri.append(('Rama_Dr',    x0 + L - inset - ga, y0 + inset + sec,      z0 + z_rama, ga,        L_rama_LR, Hr))

    _add_panels(comp, panouri)
    return occ
