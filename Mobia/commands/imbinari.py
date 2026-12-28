"""
commands/imbinari.py — Modulul Construcție

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Implementează 3 tipuri de îmbinări pentru corpuri de mobilier:
    
    Tip 1 — Capac între laterale (standard industrial):
        Lateralele au înălțimea completă H.
        Capacul și fundul se inserează între laterale.
        Cel mai frecvent în mobilierul de bucătărie.
    
    Tip 2 — Laterale între capac și fund:
        Capacul și fundul au lățimea completă L.
        Lateralele se inserează între ele.
        Utilizat pentru dulapuri și biblioteci.
    
    Tip 3 — Unghi 45° cu chamfer:
        Se aplică teșitură la 45° pe muchiile de îmbinare
        folosind ChamferFeatures din API-ul Fusion 360.
        Aspect vizual premium, mai dificil de realizat în producție.
    
    Fiecare tip reconstruiește panourile din dimensiunile originale
    citite din atributele MOBIA (nu din geometria curentă care poate
    fi modificată de operații anterioare precum boolean cuts).

Atribute citite: MOBIA/L, MOBIA/H, MOBIA/D, MOBIA/g, MOBIA/x0
Atribute salvate: MOBIA/imbinare, MOBIA/machining (pentru chamfer 45°)

Dependențe: adsk.core, adsk.fusion
"""
import os, json, traceback
import adsk.core, adsk.fusion

PALETTE_ID   = 'mobia_tip_imbinare_panel'
_palette     = None
_handlers    = []
_pending     = None
_sel_activa  = False   # True cand asteptam click pe corp
_mouse_h     = None    # mouse click handler


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_tip_imbinare')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'TipImbinare')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_tip_imbinare', 'Tip îmbinare', 'Mod de îmbinare a panourilor (capac între laterale, laterale între capac/fund, unghi 45°)', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_tip_imbinare')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    global _palette
    if _palette:
        try: _palette.deleteMe()
        except: pass
        _palette = None
    d = ui.commandDefinitions.itemById('mobia_tip_imbinare')
    if d: d.deleteMe()
    d2 = ui.commandDefinitions.itemById('mobia_sel_imbinare')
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
                hp = os.path.join(self._root, 'ui', 'imbinari.html')
                html = 'file:///' + hp.replace('\\', '/')
                _palette = ui.palettes.add(
                    PALETTE_ID, 'MOBIA — Tip îmbinare',
                    html, True, True, True, 310, 420)
                _palette.dockingState = adsk.core.PaletteDockingStates.PaletteDockStateRight
                h = _HTML(); _handlers.append(h)
                _palette.incomingFromHTML.add(h)
            else:
                _palette.isVisible = True
                # Reseteaza butonul la redeschidere
                try:
                    import json as _j
                    _palette.sendInfoToHTML('resetBtn', '')
                except: pass
        except: adsk.core.Application.get().userInterface.messageBox(traceback.format_exc())


class _HTML(adsk.core.HTMLEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            if args.action == 'inchide':
                try: args.firingEvent.sender.isVisible = False
                except: pass
                return

            if args.action == 'get_corpuri':
                import json as _j
                app    = adsk.core.Application.get()
                design = adsk.fusion.Design.cast(app.activeProduct)
                corpuri = []
                if design:
                    for occ in design.rootComponent.occurrences:
                        try: corpuri.append(occ.component.name)
                        except: pass
                args.firingEvent.sender.sendInfoToHTML(
                    'listaCorpori', _j.dumps(corpuri))
                return

            if args.action == 'anula_selectie':
                global _sel_activa
                _sel_activa = False
                return

            if args.action == 'activa_selectie':
                # Activeaza modul selectie — urmatorul click pe corp il capteaza
                _activa_selectie_corp(args.firingEvent.sender)
                return

            if args.action != 'aplica_imbinare':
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


def _activa_selectie_corp(palette):
    """
    Activeaza selectia corpului din viewport.
    Foloseste MouseEvent pe ViewportMousePressEvent.
    """
    global _sel_activa, _mouse_h, _handlers
    _sel_activa = True

    app = adsk.core.Application.get()
    ui  = app.userInterface

    # Schimba cursorul / hint
    palette.sendInfoToHTML('modSelectie', 'true')

    # Conecteaza la selectia activa din Fusion
    h = _CorpClickHandler(palette)
    _handlers.append(h)
    _mouse_h = h
    ui.activeSelections.clear()

    # Folosim SelectionEvent pe UserInterface
    h2 = _SelChangedHandler(palette)
    _handlers.append(h2)
    ui.selectionEventArgs.add(h2) if hasattr(ui, 'selectionEventArgs') else None


class _CorpClickHandler(adsk.core.MouseEventHandler):
    def __init__(self, palette): super().__init__(); self._pal = palette
    def notify(self, args):
        pass  # nu e folosit direct


class _SelChangedHandler(adsk.core.SelectionEventHandler):
    def __init__(self, palette): super().__init__(); self._pal = palette
    def notify(self, args):
        global _sel_activa
        if not _sel_activa:
            return
        try:
            sel = args.selection
            entity = sel.entity
            if hasattr(entity, 'assemblyContext') and entity.assemblyContext:
                comp = entity.assemblyContext.component
            elif hasattr(entity, 'parentComponent'):
                comp = entity.parentComponent
            elif hasattr(entity, 'component'):
                comp = entity.component
            else:
                return
            import json as _j
            self._pal.sendInfoToHTML('corpSelectat', _j.dumps(comp.name))
            _sel_activa = False
        except:
            pass


def _gaseste_comp(design, nume):
    root = design.rootComponent
    occs = root.occurrences
    if not occs or occs.count == 0:
        return None
    if not nume:
        return occs.item(occs.count - 1).component
    for i in range(occs.count):
        occ = occs.item(i)
        if occ.component.name == nume or occ.name.startswith(nume):
            return occ.component
    return None


def _start_sel_corp(palette):
    """Lanseaza selectie corp si trimite numele inapoi la HTML."""
    global _handlers
    ui = adsk.core.Application.get().userInterface
    d  = ui.commandDefinitions.itemById('mobia_sel_corp2')
    if d: d.deleteMe()
    d = ui.commandDefinitions.addButtonDefinition('mobia_sel_corp2','Sel Corp','','')
    h = _SelCorpCreated(palette); _handlers.append(h)
    d.commandCreated.add(h)
    d.execute()


class _SelCorpCreated(adsk.core.CommandCreatedEventHandler):
    def __init__(self, palette): super().__init__(); self._pal = palette
    def notify(self, args):
        try:
            sel = args.command.commandInputs.addSelectionInput(
                'corp2', 'Corp', 'Click pe corp in viewport')
            sel.addSelectionFilter('Occurrences')
            sel.addSelectionFilter('SolidBodies')
            sel.setSelectionLimits(1, 1)
            h = _SelCorpExec(self._pal); _handlers.append(h)
            args.command.execute.add(h)
        except Exception as e:
            adsk.core.Application.get().userInterface.messageBox(str(e))


class _SelCorpExec(adsk.core.CommandEventHandler):
    def __init__(self, palette): super().__init__(); self._pal = palette
    def notify(self, args):
        try:
            sel_inp = args.command.commandInputs.itemById('corp2')
            if not sel_inp or sel_inp.selectionCount == 0:
                return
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
            # Trimite numele componentei inapoi la HTML
            import json as _j
            self._pal.sendInfoToHTML('corpSelectat', _j.dumps(comp.name))
        except Exception as e:
            adsk.core.Application.get().userInterface.messageBox(str(e))


def _start_sel():
    ui = adsk.core.Application.get().userInterface
    d  = ui.commandDefinitions.itemById('mobia_sel_imbinare')
    if not d:
        d = ui.commandDefinitions.addButtonDefinition(
            'mobia_sel_imbinare', 'Selecteaza corp', '', '')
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
                ui.messageBox('Niciun corp selectat.')
                return

            entity = sel_inp.selection(0).entity
            design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)

            # Obtine componenta
            if hasattr(entity, 'assemblyContext') and entity.assemblyContext:
                comp = entity.assemblyContext.component
            elif hasattr(entity, 'parentComponent'):
                comp = entity.parentComponent
            elif hasattr(entity, 'component'):
                comp = entity.component
            else:
                comp = design.rootComponent

            tip = _pending.get('tip', 'capac_intre_laterale')

            # Protectie: doar pat si masa raman blocate (geometrie complet diferita)
            # Pentru biblioteca/dulap/noptiera, reconstruim si panourile interne (rafturi, divizor)
            # dupa ce schimbam tipul de imbinare.
            try:
                a = comp.attributes.itemByName('MOBIA', 'tip_corp')
                tip_corp = a.value if a else None
            except:
                tip_corp = None

            _BLOCATE_PT_IMBINARI = ('pat', 'masa')
            if tip_corp in _BLOCATE_PT_IMBINARI:
                _MSG = {
                    'pat':  'Acest corp este un PAT — nu se aplica tipuri de imbinare standard.',
                    'masa': 'Acest corp este o MASA — nu se aplica tipuri de imbinare standard.',
                }
                raise ValueError(_MSG[tip_corp])

            if tip == 'capac_intre_laterale':
                _tip1_capac_intre_laterale(comp)
                label = 'Capac si fund intre laterale'
            elif tip == 'laterale_intre_capac_fund':
                _tip2_laterale_intre_capac_fund(comp)
                label = 'Laterale intre capac si fund'
            elif tip == 'unghi_45':
                _tip3_unghi_45(comp)
                label = 'Unghi 45'

            # Pentru corpuri cu panouri interne, regenereaza rafturile/divizorul
            # cu noile dimensiuni interne dupa schimbarea imbinarii
            if tip_corp in ('noptiera', 'biblioteca', 'dulap'):
                _rebuild_internal_panels(comp, tip, tip_corp)

            # Salveaza tipul de imbinare ca atribut pe componenta
            try: comp.attributes.add('MOBIA', 'imbinare', tip)
            except: pass

            pass  # fara MessageBox
            _pending = None

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-400:])


# Tip 1: Capac/Fund intre laterale
# Acesta e default-ul din create_corp — nu schimbam nimic
# Dar daca utilizatorul vine de la Tip 2, refacem geometria la normal


def _read_or_save_dims(comp):
    """
    Citeste dimensiunile originale din atribute MOBIA.
    Daca nu exista (corp creat inainte de fix), le calculeaza din bodies si le salveaza.
    Returneaza (L, H, D, g, x0).
    """
    def _attr(name):
        try:
            a = comp.attributes.itemByName('MOBIA', name)
            if a: return float(a.value)
        except: pass
        return None

    L = _attr('L')
    if L is not None:
        return L, _attr('H'), _attr('D'), _attr('g'), _attr('x0')

    # Fallback: calculeaza din bodies curente si salveaza
    # Trebuie sa detectam tipul curent pt a reconstitui dimensiunile originale
    tip_imb = 'capac_intre_laterale'
    try:
        a = comp.attributes.itemByName('MOBIA', 'imbinare')
        if a: tip_imb = a.value
    except: pass

    def fb(suffix):
        for b in comp.bRepBodies:
            try:
                if b.name == suffix or b.name.endswith('_' + suffix):
                    return b
            except: pass
        return None

    lat_st = fb('Lateral_St')
    lat_dr = fb('Lateral_Dr')
    if not lat_st:
        raise ValueError('Lateral_St nu a fost gasit')

    bb = lat_st.boundingBox
    g_cur = round((bb.maxPoint.x - bb.minPoint.x) * 10, 2)
    H_cur = round((bb.maxPoint.z - bb.minPoint.z) * 10, 2)
    D = round((bb.maxPoint.y - bb.minPoint.y) * 10, 2)
    x0 = round(bb.minPoint.x * 10, 2)
    L_cur = round((lat_dr.boundingBox.maxPoint.x - bb.minPoint.x) * 10, 2) if lat_dr else g_cur * 2 + 300

    # Reconstituie dim originale
    if tip_imb == 'laterale_intre_capac_fund':
        H = H_cur + 2 * g_cur
        L = L_cur
    else:
        H = H_cur
        L = L_cur

    g = g_cur

    # Salveaza pt viitor
    try:
        comp.attributes.add('MOBIA', 'L', str(L))
        comp.attributes.add('MOBIA', 'H', str(H))
        comp.attributes.add('MOBIA', 'D', str(D))
        comp.attributes.add('MOBIA', 'g', str(g))
        comp.attributes.add('MOBIA', 'x0', str(x0))
    except: pass

    return L, H, D, g, x0


def _rebuild_internal_panels(comp, tip_imbinare, tip_corp):
    """
    Sterge panourile interne vechi (Raft_*, Divizor, Raft_st_*) si le regenereaza
    cu noile dimensiuni interne care depind de tipul de imbinare.

    Citeste numarul de rafturi din atributul MOBIA/nr_rafturi.
    Pentru biblioteca/dulap, distributia se face dupa formula uniforma:
        gap = (zone_h - N*g) / (N + 1)
    """
    def cm(mm): return mm / 10.0

    L, H, D, g, x0 = _read_or_save_dims(comp)

    # Citeste numar de rafturi
    try:
        a = comp.attributes.itemByName('MOBIA', 'nr_rafturi')
        nr_rafturi = int(a.value) if a else 1
    except:
        nr_rafturi = 1

    # Sterge body-urile interne vechi (Raft_*, Divizor, Raft_st_*)
    to_delete = []
    for b in comp.bRepBodies:
        try:
            nm = b.name
            if nm.startswith('Raft_') or nm == 'Divizor' or nm.startswith('Raft_st_'):
                to_delete.append(b)
        except: pass
    for b in to_delete:
        try: b.deleteMe()
        except: pass

    # Calculeaza zona interna disponibila pentru rafturi.
    # La toate cele 3 tipuri, zona libera pe Z e intre fund si capac:
    #   tip 1 (capac intre laterale):  fund la z=0..g, capac la H-g..H → zona = [g, H-g]
    #   tip 2 (laterale intre capac/fund): fund la 0..g, capac la H-g..H → zona = [g, H-g]
    #   tip 3 (unghi 45): fund la 0..g pe X=g..L-g, capac la H-g..H → zona = [g, H-g]
    # Zona pe X depinde de tip:
    #   tip 1: laterale fac H complet, intre ele = [g, L-g]
    #   tip 2: laterale doar intre fund/capac, capac/fund umpla pana la X=0..L → rafturile intre laterale = [g, L-g]
    #   tip 3: similar tip 1 → [g, L-g]
    z_fund_top = g           # varful fundului (de la care incepe zona libera)
    zone_h     = H - 2 * g   # inaltimea zonei libere intre fund si capac
    x_int_st   = x0 + g      # X stanga zona interna
    li         = L - 2 * g   # latimea interna

    tmp = adsk.fusion.TemporaryBRepManager.get()

    def add_panel(name, px, py, pz, pw, pd, ph):
        if pw <= 0 or pd <= 0 or ph <= 0: return
        ctr = adsk.core.Point3D.create(cm(px+pw/2), cm(py+pd/2), cm(pz+ph/2))
        obb = adsk.core.OrientedBoundingBox3D.create(
            ctr,
            adsk.core.Vector3D.create(1, 0, 0),
            adsk.core.Vector3D.create(0, 1, 0),
            cm(pw), cm(pd), cm(ph))
        brep = tmp.createBox(obb)
        try:
            bf = comp.features.baseFeatures.add()
            bf.startEdit()
            body = comp.bRepBodies.add(brep, bf)
            body.name = name
            bf.finishEdit()
        except:
            body = comp.bRepBodies.add(brep)
            body.name = name

    if tip_corp == 'noptiera':
        # 1 raft la mijloc
        z = z_fund_top + (zone_h - g) / 2.0
        add_panel('Raft_1', x_int_st, 0, z, li, D, g)

    elif tip_corp == 'biblioteca':
        # Formula identica cu create_corp.py: z = i*(g+gap)
        N = max(1, nr_rafturi)
        gap = max(0, (zone_h - N * g) / (N + 1))
        for i in range(1, N + 1):
            z = i * (g + gap)
            add_panel('Raft_' + str(i), x_int_st, 0, z, li, D, g)

    elif tip_corp == 'dulap':
        # Divizor vertical la mijloc
        x_div = x0 + L / 2.0 - g / 2.0
        add_panel('Divizor', x_div, 0, z_fund_top, g, D, zone_h)
        # N rafturi pe partea stanga (intre lateral_st si divizor)
        lat_st_zone = (L - 3 * g) / 2.0
        N = max(1, nr_rafturi)
        gap = max(0, (zone_h - N * g) / (N + 1))
        for i in range(1, N + 1):
            z = i * (g + gap)
            add_panel('Raft_st_' + str(i), x_int_st, 0, z, lat_st_zone, D, g)



    """
    Laterale: H completa, X de la 0
    Capac/Fund: W = L-2g, X de la g
    Reconstruieste bodies din dimensiunile originale.
    """
    def cm(mm): return mm / 10.0

    L, H, D, g, x0 = _read_or_save_dims(comp)
    li = L - 2 * g

    def fb(suffix):
        for b in comp.bRepBodies:
            try:
                if b.name == suffix or b.name.endswith('_' + suffix):
                    return b
            except: pass
        return None

    lat_st = fb('Lateral_St')
    lat_dr = fb('Lateral_Dr')
    fund   = fb('Fund')
    capac  = fb('Capac')

    if not all([lat_st, lat_dr, fund, capac]):
        raise ValueError('Bodies lipsa: Lateral_St/Dr, Fund, Capac')

    tmp = adsk.fusion.TemporaryBRepManager.get()

    def replace_body(old_body, nx, ny, nz, nw, nd, nh, name):
        ctr = adsk.core.Point3D.create(cm(nx+nw/2), cm(ny+nd/2), cm(nz+nh/2))
        obb = adsk.core.OrientedBoundingBox3D.create(
            ctr,
            adsk.core.Vector3D.create(1,0,0),
            adsk.core.Vector3D.create(0,1,0),
            cm(nw), cm(nd), cm(nh))
        brep = tmp.createBox(obb)
        old_body.deleteMe()
        try:
            bf = comp.features.baseFeatures.add()
            bf.startEdit()
            nb = comp.bRepBodies.add(brep, bf)
            nb.name = name
            bf.finishEdit()
        except Exception:
            nb = comp.bRepBodies.add(brep)
            nb.name = name
        return nb

    # Reconstruieste la tip 1: laterale H complet, fund/capac L-2g
    replace_body(lat_st, x0,     0, 0,   g,  D, H, 'Lateral_St')
    replace_body(lat_dr, x0+L-g, 0, 0,   g,  D, H, 'Lateral_Dr')
    replace_body(fund,   x0+g,   0, 0,   li, D, g, 'Fund')
    replace_body(capac,  x0+g,   0, H-g, li, D, g, 'Capac')


# Tip 2: Laterale intre capac si fund
def _tip2_laterale_intre_capac_fund(comp):
    """
    Capac/Fund: X de la 0, W = L completa
    Laterale: Z de la g, H = H - 2g
    Reconstruieste bodies din dimensiunile originale.
    """
    def cm(mm): return mm / 10.0

    L, H, D, g, x0 = _read_or_save_dims(comp)
    li = L - 2 * g

    def fb2(suffix):
        for b in comp.bRepBodies:
            try:
                if b.name == suffix or b.name.endswith('_' + suffix):
                    return b
            except: pass
        return None

    lat_st = fb2('Lateral_St')
    lat_dr = fb2('Lateral_Dr')
    fund   = fb2('Fund')
    capac  = fb2('Capac')

    if not all([lat_st, lat_dr, fund, capac]):
        raise ValueError('Bodies lipsa: Lateral_St/Dr, Fund, Capac')

    tmp  = adsk.fusion.TemporaryBRepManager.get()

    def replace_body(old_body, nx, ny, nz, nw, nd, nh, name):
        """Sterge body vechi si creeaza unul nou cu noile dimensiuni."""
        ctr  = adsk.core.Point3D.create(
            cm(nx + nw/2), cm(ny + nd/2), cm(nz + nh/2))
        obb  = adsk.core.OrientedBoundingBox3D.create(
            ctr,
            adsk.core.Vector3D.create(1,0,0),
            adsk.core.Vector3D.create(0,1,0),
            cm(nw), cm(nd), cm(nh))
        brep = tmp.createBox(obb)

        old_body.deleteMe()

        try:
            bf = comp.features.baseFeatures.add()
            bf.startEdit()
            nb = comp.bRepBodies.add(brep, bf)
            nb.name = name
            bf.finishEdit()
        except Exception:
            nb = comp.bRepBodies.add(brep)
            nb.name = name
        return nb

    # Capac/Fund: extinde la L completa, pastrand x0
    bb_c = capac.boundingBox
    bb_f = fund.boundingBox
    replace_body(capac, x0, bb_c.minPoint.y*10, bb_c.minPoint.z*10,
                 L, D, g, 'Capac')
    replace_body(fund,  x0, bb_f.minPoint.y*10, bb_f.minPoint.z*10,
                 L, D, g, 'Fund')

    # Laterale: scurteaza H cu g sus si jos, muta cu g in Z
    replace_body(lat_st,
                 x0, 0, g,
                 g, D, H - 2*g, 'Lateral_St')
    replace_body(lat_dr,
                 x0+L-g, 0, g,
                 g, D, H - 2*g, 'Lateral_Dr')


# Tip 3: Unghi 45°
def _tip3_unghi_45(comp):
    """
    1. Reconstruieste toate panourile la dimensiuni EXTERIOARE (L si H complete)
    2. Aplica chamfer = g pe muchiile de imbinare (paralele cu Y)
    
    Rezultat: toate 4 colturile perfect la 45 grade.
    """
    def cm(mm): return mm / 10.0

    def fb(suffix):
        for b in comp.bRepBodies:
            try:
                if b.name == suffix or b.name.endswith('_' + suffix):
                    return b
            except: pass
        return None

    lat_st = fb('Lateral_St')
    lat_dr = fb('Lateral_Dr')
    fund   = fb('Fund')
    capac  = fb('Capac')

    # Fallback: daca Capac lipseste, il gasim dupa pozitie (Z maxim)
    if not capac and lat_st:
        bb_lat = lat_st.boundingBox
        H_total = bb_lat.maxPoint.z
        best = None
        best_z = -1
        for b in comp.bRepBodies:
            if b in [lat_st, lat_dr, fund]: continue
            try:
                bb = b.boundingBox
                if bb.minPoint.z > best_z:
                    best_z = bb.minPoint.z
                    best = b
            except: pass
        if best:
            best.name = 'Capac'
            capac = best

    if not all([lat_st, lat_dr, fund, capac]):
        found = []
        for b in comp.bRepBodies:
            try: found.append(b.name)
            except: pass
        raise ValueError('Bodies lipsa. Gasite: ' + str(found))

    bb = lat_st.boundingBox
    L, H, D, g, x0 = _read_or_save_dims(comp)

    tmp = adsk.fusion.TemporaryBRepManager.get()

    def make_box(x, y, z, w, d, h):
        ctr = adsk.core.Point3D.create(cm(x+w/2), cm(y+d/2), cm(z+h/2))
        obb = adsk.core.OrientedBoundingBox3D.create(
            ctr,
            adsk.core.Vector3D.create(1,0,0),
            adsk.core.Vector3D.create(0,1,0),
            cm(w), cm(d), cm(h))
        return tmp.createBox(obb)

    def replace(name, x, z, w, h):
        b = fb(name)
        if b:
            try: b.deleteMe()
            except: pass
        brep = make_box(x, 0, z, w, D, h)
        try:
            nb = comp.bRepBodies.add(brep)
        except Exception:
            bf = comp.features.baseFeatures.add()
            bf.startEdit()
            nb = comp.bRepBodies.add(brep, bf)
            bf.finishEdit()
        nb.name = name
        return nb

    # Toate panourile la dimensiuni EXTERIOARE, la pozitia reala x0
    replace('Lateral_St', x0,       0,   g, H)
    replace('Lateral_Dr', x0+L-g,   0,   g, H)
    replace('Fund',       x0,        0,   L, g)
    replace('Capac',      x0,        H-g, L, g)

    # Acum aplica chamfer = g pe toate muchiile paralele cu Y
    # (toate muchiile verticale la intersectia panourilor)
    tol = 0.05
    edges_col = adsk.core.ObjectCollection.create()

    for body in comp.bRepBodies:
        nm = body.name
        is_lat_st = nm == 'Lateral_St' or nm.endswith('_Lateral_St')
        is_lat_dr = nm == 'Lateral_Dr' or nm.endswith('_Lateral_Dr')
        is_fund   = nm == 'Fund'  or nm.endswith('_Fund')
        is_capac  = nm == 'Capac' or nm.endswith('_Capac')
        if not any([is_lat_st, is_lat_dr, is_fund, is_capac]):
            continue

        for edge in body.edges:
            try:
                p1 = edge.startVertex.geometry
                p2 = edge.endVertex.geometry
                dx = abs(p2.x - p1.x)
                dy = abs(p2.y - p1.y)
                dz = abs(p2.z - p1.z)
                # Muchia paralela cu Y (adancime) = candidat la imbinare
                if dy > 0.01 and dx < tol and dz < tol:
                    x_pos = p1.x
                    add = False

                    # Laterale: includem muchia INTERIOARA
                    # Lateral_St interior = x0+g, Lateral_Dr interior = x0+L-g
                    if is_lat_st and abs(x_pos - cm(x0 + g)) < tol:
                        add = True
                    if is_lat_dr and abs(x_pos - cm(x0 + L - g)) < tol:
                        add = True

                    # Fund/Capac: includem DOAR muchia superioara de la capete
                    # Fund: muchia de sus (z = g = inaltimea fundului)
                    # Capac: muchia de sus (z = H = varful capacului)
                    if is_fund or is_capac:
                        z_pos  = p1.z
                        bb_b   = body.boundingBox
                        # Capetele fund/capac = x_min si x_max ale body-ului
                        x_min_b = bb_b.minPoint.x
                        x_max_b = bb_b.maxPoint.x
                        at_end = abs(x_pos - x_min_b) < tol or abs(x_pos - x_max_b) < tol
                        if is_fund:
                            # Fund: chamfer pe muchia de SUS (z_max)
                            z_ref = bb_b.maxPoint.z
                        else:
                            # Capac: chamfer pe muchia de JOS (z_min)
                            z_ref = bb_b.minPoint.z
                        if at_end and abs(z_pos - z_ref) < tol:
                            add = True

                    if add:
                        edges_col.add(edge)
            except:
                pass

    if edges_col.count == 0:
        raise ValueError('Nicio muchie de imbinare gasita')

    chi = comp.features.chamferFeatures.createInput(edges_col, True)
    chi.setToEqualDistance(adsk.core.ValueInput.createByReal(cm(g)))
    comp.features.chamferFeatures.add(chi)

    # Salveaza info chamfer pentru export CNC
    try:
        import json as _j
        attr = comp.attributes.itemByName('MOBIA', 'machining')
        ops = _j.loads(attr.value) if attr else []
        for body in comp.bRepBodies:
            nm = body.name
            if any(x in nm for x in ['Lateral_St', 'Lateral_Dr', 'Fund', 'Capac']):
                ops.append({
                    'op': 'chamfer', 'body': nm,
                    'angle': 45, 'size': g,
                })
        comp.attributes.add('MOBIA', 'machining', _j.dumps(ops))
    except: pass


