"""
commands/fata.py — Modulul Fronturi

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Cel mai complex modul (682 linii). Implementează:
    
    1. Uși (1 sau 2):
       - 3 tipuri montaj: aplicată, semi-încastrată, încastrată
       - Balamale Blum Clip Top cu/fără Blumotion
       - Calcul automat nr. balamale: max(2, ceil(H/600))
       - Găuri oală Ø35mm + găuri șuruburi Ø3.5mm
       - Coduri Blum: 71B3550/71B3550B, 71B3450/71B3450B, 71B3350/71B3350B
    
    2. Sertare (1-5):
       - Înălțimi egale sau personalizate
       - Glisiere Blum Movento 760H (30kg sau 40kg)
       - Joc lateral: 12.5mm per parte
       - Opțional: generare cutie sertar (laterale, spate, fund)
       - Coduri Blum: 760H3000S, 760H4000S
    
    3. Amenajare interioară:
       - Polițe (0-5): segmentate între separatoare
       - Separatoare verticale (0-3): cu retragere față
       - Adâncime limitată de poziția Spate_HDF
    
    Toate informațiile despre feronerie sunt salvate ca atribute
    MOBIA pe componentă, disponibile la exportul BOM.

Atribute salvate:
    MOBIA/fata_tip — usa | sertar
    MOBIA/nr_usi, MOBIA/balama_cod, MOBIA/balama_nume, MOBIA/balama_total
    MOBIA/nr_sertare, MOBIA/glisiera_cod, MOBIA/glisiera_nume, MOBIA/glisiera_total
    MOBIA/machining — JSON cu operații de găurire balamale

Constante:
    BALAMALE — Dicționar cu parametrii tehnici per tip balamă
    CODURI_BALAMALE — Coduri Blum per (tip, blumotion)
    NUME_BALAMALE — Denumiri complete
"""
import os, json, traceback, math
import adsk.core, adsk.fusion

PALETTE_ID = 'mobia_fronturi_panel'
_palette   = None
_handlers  = []
_pending   = None


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_fronturi')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'Fronturi')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_fronturi', 'Fronturi', 'Fronturi uși/sertare, mixt, polițe + feronerie Blum (balamale + glisiere)', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_fronturi')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    global _palette
    if _palette:
        try: _palette.deleteMe()
        except: pass
        _palette = None
    d = ui.commandDefinitions.itemById('mobia_fronturi')
    if d: d.deleteMe()
    d2 = ui.commandDefinitions.itemById('mobia_sel_fronturi')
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
                hp = os.path.join(self._root, 'ui', 'fata.html')
                html = 'file:///' + hp.replace('\\', '/')
                _palette = ui.palettes.add(
                    PALETTE_ID, 'MOBIA — Fronturi',
                    html, True, True, True, 320, 640)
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
            if args.action != 'aplica_fata': return
            global _pending
            _pending = json.loads(args.data)
            try: args.firingEvent.sender.isVisible = False
            except: pass
            _start_sel()
        except Exception as e:
            _reply(args, False, str(e))


def _reply(args, ok, msg):
    try:
        args.firingEvent.sender.sendInfoToHTML(
            'raspuns', json.dumps({'ok': ok, 'msg' if ok else 'eroare': msg}))
    except: pass


def _start_sel():
    ui = adsk.core.Application.get().userInterface
    d = ui.commandDefinitions.itemById('mobia_sel_fronturi')
    if not d:
        d = ui.commandDefinitions.addButtonDefinition(
            'mobia_sel_fronturi', 'Selecteaza corp', '', '')
        h = _SelCreated(); _handlers.append(h)
        d.commandCreated.add(h)
    d.execute()


class _SelCreated(adsk.core.CommandCreatedEventHandler):
    def __init__(self): super().__init__()
    def notify(self, args):
        try:
            sel = args.command.commandInputs.addSelectionInput(
                'corp', 'Corp', 'Click pe corpul unde se aplica fata')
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

            d = _pending
            tip = d.get('tip', 'usa')

            if tip == 'usa':
                msg = _aplica_usa(comp, d)
            elif tip == 'sertar':
                msg = _aplica_sertare(comp, d)
            elif tip == 'mixt':
                msg = _aplica_mixt(comp, d)
            elif tip == 'polite':
                msg = _aplica_polite(comp, d)
            else:
                msg = _aplica_usa(comp, d)

            ui.messageBox(msg, 'MOBIA')
            _pending = None

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-500:])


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
    # Protectie: doar corpurile cu 4 panouri standard accepta fete/sertare
    try:
        a = comp.attributes.itemByName('MOBIA', 'tip_corp')
        tip_corp = a.value if a else None
    except:
        tip_corp = None
    _OK_PT_FATA = (None, 'corp_baza', 'corp_suspendat', 'corp_inalt',
                   'noptiera', 'biblioteca', 'dulap')
    if tip_corp not in _OK_PT_FATA:
        _MSG = {
            'pat':  'Acest corp este un PAT — nu accepta fete sau sertare.',
            'masa': 'Acest corp este o MASA — nu accepta fete sau sertare.',
        }
        raise ValueError(_MSG.get(tip_corp, f'Tipul "{tip_corp}" nu accepta fete sau sertare.'))

    lat_st = _fb(comp, 'Lateral_St')
    lat_dr = _fb(comp, 'Lateral_Dr')
    fund   = _fb(comp, 'Fund')
    capac  = _fb(comp, 'Capac')
    if not lat_st:
        raise ValueError('Lateral_St nu a fost gasit. Selecteaza un corp valid.')
    bb = lat_st.boundingBox
    g  = round((bb.maxPoint.x - bb.minPoint.x) * 10, 2)
    H  = round((bb.maxPoint.z - bb.minPoint.z) * 10, 2)
    D  = round((bb.maxPoint.y - bb.minPoint.y) * 10, 2)
    x0 = round(bb.minPoint.x * 10, 2)
    y0 = round(bb.minPoint.y * 10, 2)
    z0 = round(bb.minPoint.z * 10, 2)
    L  = round((lat_dr.boundingBox.maxPoint.x - bb.minPoint.x) * 10, 2) if lat_dr else g*2+300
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
    try:
        body = comp.bRepBodies.add(brep)
    except:
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        body = comp.bRepBodies.add(brep, bf)
        bf.finishEdit()
    body.name = name
    return body


def _cut_cyl(comp, body, cx_mm, cy_mm, cz_mm, radius_mm, depth_mm, nx, ny, nz):
    """Taie o gaura cilindrica in body si salveaza operatia."""
    tmp = adsk.fusion.TemporaryBRepManager.get()
    p1 = adsk.core.Point3D.create(cm(cx_mm), cm(cy_mm), cm(cz_mm))
    p2 = adsk.core.Point3D.create(
        cm(cx_mm + nx * depth_mm),
        cm(cy_mm + ny * depth_mm),
        cm(cz_mm + nz * depth_mm))
    r = cm(radius_mm)
    brep = tmp.createCylinderOrCone(p1, r, p2, r)
    try:
        tool = comp.bRepBodies.add(brep)
    except:
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        tool = comp.bRepBodies.add(brep, bf)
        bf.finishEdit()
    tool.name = '_hole_temp'
    try:
        combines = comp.features.combineFeatures
        tc = adsk.core.ObjectCollection.create()
        tc.add(tool)
        ci = combines.createInput(body, tc)
        ci.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
        ci.isKeepToolBodies = False
        combines.add(ci)
    except:
        try: tool.deleteMe()
        except: pass

    # Salveaza operatia de gauire
    _save_machining(comp, {
        'op': 'bore', 'body': body.name,
        'x': round(cx_mm, 1), 'y': round(cy_mm, 1), 'z': round(cz_mm, 1),
        'dia': round(radius_mm * 2, 1), 'depth': round(depth_mm, 1),
        'nx': nx, 'ny': ny, 'nz': nz,
    })


def _save_machining(comp, operation):
    """Adauga o operatie de prelucrare la lista MOBIA/machining."""
    try:
        attr = comp.attributes.itemByName('MOBIA', 'machining')
        if attr:
            ops = json.loads(attr.value)
        else:
            ops = []
        ops.append(operation)
        comp.attributes.add('MOBIA', 'machining', json.dumps(ops))
    except:
        try:
            comp.attributes.add('MOBIA', 'machining', json.dumps([operation]))
        except: pass


# Balamale Blum
BALAMALE = {
    'aplicata':        {'gaura_oala_diam': 35, 'gaura_oala_adanc': 13,
                        'dist_fata': 3, 'dist_margine': 22,
                        'surub_dist': 32, 'surub_diam': 3.5, 'surub_adanc': 12,
                        'fa_lateral': 17},
    'semi_incastrata': {'gaura_oala_diam': 35, 'gaura_oala_adanc': 13,
                        'dist_fata': 3, 'dist_margine': 22,
                        'surub_dist': 32, 'surub_diam': 3.5, 'surub_adanc': 12,
                        'fa_lateral': 9},
    'incastrata':      {'gaura_oala_diam': 35, 'gaura_oala_adanc': 13,
                        'dist_fata': 3, 'dist_margine': 22,
                        'surub_dist': 32, 'surub_diam': 3.5, 'surub_adanc': 12,
                        'fa_lateral': 2},
}


def _calc_nr_balamale(h_front_mm):
    """max(2, ceil(h / 600))"""
    return max(2, math.ceil(h_front_mm / 600))


def _calc_pozitii_balamale(h_front_mm, nr):
    """Pozitii Z relative pe front, offset 100mm de la sus/jos, echidistant."""
    off = 100
    if nr == 1:
        return [h_front_mm / 2]
    if nr == 2:
        return [off, h_front_mm - off]
    poz = []
    space = (h_front_mm - 2 * off) / (nr - 1)
    for i in range(nr):
        poz.append(off + i * space)
    return poz


# Aplicare Ușă
def _aplica_usa(comp, d):
    dims = _get_dims(comp)
    L, H, D, g = dims['L'], dims['H'], dims['D'], dims['g']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']

    # Pentru modul mixt: zona se restrange la jumatatea superioara/inferioara
    if d.get('_zona_h') is not None:
        H = float(d['_zona_h'])
    if d.get('_zona_z0') is not None:
        z0 = float(d['_zona_z0'])

    nr_usi      = int(d.get('nr_usi', 1))
    gf          = float(d.get('grosime', 18))
    joc         = float(d.get('joc', 2))
    tip_balama  = d.get('tip_balama', 'aplicata')
    blumotion   = d.get('blumotion', True)

    bal = BALAMALE[tip_balama]

    # Coduri Blum
    CODURI_BALAMALE = {
        ('aplicata', False):        '71B3550',
        ('aplicata', True):         '71B3550B',
        ('semi_incastrata', False): '71B3450',
        ('semi_incastrata', True):  '71B3450B',
        ('incastrata', False):      '71B3350',
        ('incastrata', True):       '71B3350B',
    }
    NUME_BALAMALE = {
        'aplicata': 'Clip Top 110 aplicata',
        'semi_incastrata': 'Clip Top 110 semi-incastrata',
        'incastrata': 'Clip Top 110 incastrata',
    }
    cod_balama = CODURI_BALAMALE.get((tip_balama, blumotion), '71B3550')
    nume_balama = 'Blum ' + NUME_BALAMALE.get(tip_balama, '') + (' Blumotion' if blumotion else '')

    # Dimensiunile frontului
    # Aplicata: exact dimensiunile corpului (aceeasi circumferinta)
    # Semi-incastrata: acopera jumatate din lateral
    # Incastrata: intre laterale, la m cu corpul (flush cu fata lateralelor)
    if tip_balama == 'aplicata':
        front_h = H
        front_z = z0
    elif tip_balama == 'semi_incastrata':
        front_h = H
        front_z = z0
    else:  # incastrata — intre laterale si capac/fund
        front_h = H - 2 * g
        front_z = z0 + g

    if nr_usi == 1:
        if tip_balama == 'aplicata':
            front_w = L  # exact cat corpul
            front_x = x0
        elif tip_balama == 'semi_incastrata':
            front_w = L - g
            front_x = x0 + g / 2
        else:  # incastrata
            front_w = L - 2 * g
            front_x = x0 + g

        # Frontul se pune in fata corpului, flush cu fata lateralelor
        front_y = y0 - gf
        front_body = _add_body(comp, front_x, front_y, front_z,
                               front_w, gf, front_h, 'Front_Usa')

        # Balamale pe lateral stang
        nr_bal = _calc_nr_balamale(front_h)
        poz_z = _calc_pozitii_balamale(front_h, nr_bal)

        for i, z_rel in enumerate(poz_z):
            z_abs = front_z + z_rel
            # Gaura oala in front (pe fata interioara, directia +Y)
            cx_oala = front_x + bal['dist_margine']
            cy_oala = front_y + gf  # fata interioara a frontului
            _cut_cyl(comp, front_body, cx_oala, cy_oala, z_abs,
                     bal['gaura_oala_diam']/2, bal['gaura_oala_adanc'],
                     0, -1, 0)  # taie in interior (spre -Y)

            # Gauri suruburi in lateralul stang (pe fata interioara)
            lat_st = dims['lat_st']
            sx = x0 + g  # fata interioara lateral st
            sy1 = y0 + bal['fa_lateral']
            sy2 = y0 + bal['fa_lateral'] + bal['surub_dist']
            _cut_cyl(comp, lat_st, sx, sy1, z_abs,
                     bal['surub_diam']/2, bal['surub_adanc'], -1, 0, 0)
            _cut_cyl(comp, lat_st, sx, sy2, z_abs,
                     bal['surub_diam']/2, bal['surub_adanc'], -1, 0, 0)

        # Salveaza info feronerie pe componenta
        try:
            comp.attributes.add('MOBIA', 'fata_tip', 'usa')
            comp.attributes.add('MOBIA', 'nr_usi', str(nr_usi))
            comp.attributes.add('MOBIA', 'balama_cod', cod_balama)
            comp.attributes.add('MOBIA', 'balama_nume', nume_balama)
            comp.attributes.add('MOBIA', 'balama_nr_per_usa', str(nr_bal))
            comp.attributes.add('MOBIA', 'balama_total', str(nr_bal))
        except: pass

        return 'Usa cu ' + str(nr_bal) + ' balamale Blum' + _aplica_interior(comp, dims, d)

    else:  # 2 usi
        if tip_balama == 'aplicata':
            front_w = (L - joc) / 2  # jumatate din corp minus joc intre usi
            front_x_st = x0
            front_x_dr = x0 + front_w + joc
        elif tip_balama == 'semi_incastrata':
            front_w = (L - g - joc) / 2
            front_x_st = x0 + g / 2
            front_x_dr = x0 + g / 2 + front_w + joc
        else:  # incastrata
            front_w = (L - 2 * g - joc) / 2
            front_x_st = x0 + g
            front_x_dr = x0 + g + front_w + joc

        front_y = y0 - gf

        front_st = _add_body(comp, front_x_st, front_y, front_z,
                             front_w, gf, front_h, 'Front_Usa_St')
        front_dr = _add_body(comp, front_x_dr, front_y, front_z,
                             front_w, gf, front_h, 'Front_Usa_Dr')

        nr_bal = _calc_nr_balamale(front_h)
        poz_z = _calc_pozitii_balamale(front_h, nr_bal)

        for i, z_rel in enumerate(poz_z):
            z_abs = front_z + z_rel

            # Usa stanga — balamale pe lateral stang
            cx_oala_st = front_x_st + bal['dist_margine']
            cy_oala = front_y + gf
            _cut_cyl(comp, front_st, cx_oala_st, cy_oala, z_abs,
                     bal['gaura_oala_diam']/2, bal['gaura_oala_adanc'],
                     0, -1, 0)
            lat_st = dims['lat_st']
            sx = x0 + g
            sy1 = y0 + bal['fa_lateral']
            sy2 = y0 + bal['fa_lateral'] + bal['surub_dist']
            _cut_cyl(comp, lat_st, sx, sy1, z_abs,
                     bal['surub_diam']/2, bal['surub_adanc'], -1, 0, 0)
            _cut_cyl(comp, lat_st, sx, sy2, z_abs,
                     bal['surub_diam']/2, bal['surub_adanc'], -1, 0, 0)

            # Usa dreapta — balamale pe lateral drept
            cx_oala_dr = front_x_dr + front_w - bal['dist_margine']
            _cut_cyl(comp, front_dr, cx_oala_dr, cy_oala, z_abs,
                     bal['gaura_oala_diam']/2, bal['gaura_oala_adanc'],
                     0, -1, 0)
            lat_dr = dims['lat_dr']
            sx_dr = x0 + L - g
            _cut_cyl(comp, lat_dr, sx_dr, sy1, z_abs,
                     bal['surub_diam']/2, bal['surub_adanc'], 1, 0, 0)
            _cut_cyl(comp, lat_dr, sx_dr, sy2, z_abs,
                     bal['surub_diam']/2, bal['surub_adanc'], 1, 0, 0)

        # Salveaza info feronerie pe componenta
        try:
            comp.attributes.add('MOBIA', 'fata_tip', 'usa')
            comp.attributes.add('MOBIA', 'nr_usi', '2')
            comp.attributes.add('MOBIA', 'balama_cod', cod_balama)
            comp.attributes.add('MOBIA', 'balama_nume', nume_balama)
            comp.attributes.add('MOBIA', 'balama_nr_per_usa', str(nr_bal))
            comp.attributes.add('MOBIA', 'balama_total', str(nr_bal * 2))
        except: pass

        return '2 usi cu ' + str(nr_bal) + ' balamale Blum fiecare' + _aplica_interior(comp, dims, d)


# Polite si Divizori
def _aplica_interior(comp, dims, d):
    """Adauga polite si divizori in interiorul corpului, fara conflicte."""
    L, H, D, g = dims['L'], dims['H'], dims['D'], dims['g']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']

    nr_polite    = int(d.get('nr_polite', 0))
    g_polita     = float(d.get('g_polita', 18))
    retragere    = float(d.get('retragere_polita', 20))
    nr_divizori  = int(d.get('nr_divizori', 0))
    g_divizor    = float(d.get('g_divizor', 18))
    retr_div     = float(d.get('retragere_divizor', 20))

    li = L - 2 * g   # latime interna
    hi = H - 2 * g   # inaltime interna
    msg = ''

    # Detecteaza spatele (HDF) si limiteaza adancimea interioara
    spate = _fb(comp, 'Spate_HDF')
    if spate:
        bb_spate = spate.boundingBox
        d_int = round(bb_spate.minPoint.y * 10, 2) - y0  # de la fata pana la spate HDF
    else:
        d_int = D  # fara spate, toata adancimea

    # Calculeaza pozitiile X ale divizorilor (centrul fiecaruia)
    div_positions = []
    if nr_divizori > 0:
        spatiu_div = li / (nr_divizori + 1)
        for i in range(nr_divizori):
            x_center = x0 + g + spatiu_div * (i + 1)
            div_positions.append(x_center)

    # Calculeaza segmentele X pentru polite (intre laterale si divizori)
    # Fiecare segment = (x_start, width)
    segments = []
    x_cursor = x0 + g  # incepem de la lateralul stang
    for xc in div_positions:
        x_div_start = xc - g_divizor / 2
        seg_w = x_div_start - x_cursor
        if seg_w > 0:
            segments.append((x_cursor, seg_w))
        x_cursor = xc + g_divizor / 2
    # Ultimul segment pana la lateralul drept
    seg_w = (x0 + L - g) - x_cursor
    if seg_w > 0:
        segments.append((x_cursor, seg_w))

    # Daca nu sunt divizori, un singur segment = toata latimea interna
    if not segments:
        segments = [(x0 + g, li)]

    # Creeaza polite segmentate
    if nr_polite > 0:
        spatiu_pol = hi / (nr_polite + 1)
        for i in range(nr_polite):
            z_polita = z0 + g + spatiu_pol * (i + 1) - g_polita / 2
            for j, (sx, sw) in enumerate(segments):
                suffix = str(i + 1)
                if nr_divizori > 0:
                    suffix += '_' + chr(65 + j)  # A, B, C...
                _add_body(comp,
                          sx, y0, z_polita,
                          sw, d_int - retragere, g_polita,
                          'Polita_' + suffix)
        msg += ', ' + str(nr_polite) + ' polite'

    # Creeaza divizori (lipit de spate, retras din fata)
    if nr_divizori > 0:
        for i, xc in enumerate(div_positions):
            x_div = xc - g_divizor / 2
            _add_body(comp,
                      x_div, y0 + retr_div, z0 + g,
                      g_divizor, d_int - retr_div, hi,
                      'Divizor_' + str(i + 1))
        msg += ', ' + str(nr_divizori) + ' divizori'

    return msg


# Aplicare Sertare
GLISIERE = {
    '30kg':       {'offset_fund_corp': 17, 'h_necesara': 87, 'surub_diam': 5, 'surub_adanc': 15},
    '40kg':       {'offset_fund_corp': 17, 'h_necesara': 87, 'surub_diam': 5, 'surub_adanc': 15},
    '30kg_tipon': {'offset_fund_corp': 17, 'h_necesara': 87, 'surub_diam': 5, 'surub_adanc': 15},
    '40kg_tipon': {'offset_fund_corp': 17, 'h_necesara': 87, 'surub_diam': 5, 'surub_adanc': 15},
}


def _aplica_sertare(comp, d):
    dims = _get_dims(comp)
    L, H, D, g = dims['L'], dims['H'], dims['D'], dims['g']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']

    # Pentru modul mixt: zona se restrange la jumatatea superioara/inferioara
    if d.get('_zona_h') is not None:
        H = float(d['_zona_h'])
    if d.get('_zona_z0') is not None:
        z0 = float(d['_zona_z0'])

    nr_sertare   = int(d.get('nr_sertare', 3))
    gf           = float(d.get('grosime', 18))
    joc          = float(d.get('joc', 3))
    tip_glisiera = d.get('tip_glisiera', '30kg')
    mod_h        = d.get('mod_h', 'egal')
    construieste = d.get('construieste_sertar', True)
    g_lat_s      = float(d.get('g_lat_sertar', 12))
    g_fund_s     = float(d.get('g_fund_sertar', 8))
    h_lat_s      = float(d.get('h_lat_sertar', 80))

    gli = GLISIERE[tip_glisiera]

    # Latime interna corp
    li = L - 2 * g

    # Calcul inaltimi fronturi
    if mod_h == 'custom' and d.get('inaltimi'):
        inaltimi = [float(h) for h in d['inaltimi']]
    else:
        # Egal: impartim inaltimea disponibila
        h_total_fronturi = H - (nr_sertare - 1) * joc
        h_front = h_total_fronturi / nr_sertare
        inaltimi = [h_front] * nr_sertare

    # Pozitionare fronturi de sus in jos
    z_cursor = z0 + H  # pornim de la capac in jos

    fronturi_info = []
    for i in range(nr_sertare):
        h_f = inaltimi[i]
        z_top = z_cursor
        z_cursor -= h_f
        z_bot = z_cursor
        z_cursor -= joc  # joc intre fronturi

        # Front sertar — exact cat latimea corpului
        front_x = x0
        front_w = L
        front_y = y0 - gf
        front_z = z_bot

        front_body = _add_body(comp, front_x, front_y, front_z,
                               front_w, gf, h_f, 'Front_Sertar_'+str(i+1))

        fronturi_info.append({
            'z_bot': z_bot, 'z_top': z_top, 'h': h_f, 'body': front_body
        })

    # Construieste cutia sertarului daca e selectat
    if construieste:
        for i, fi in enumerate(fronturi_info):
            z_bot_inner = fi['z_bot'] + gli['offset_fund_corp']

            # Latime interioara sertar = li - joc laterale glisiere (12.5mm per parte pt Movento)
            joc_glisiera = 12.5
            sertar_li = li - 2 * joc_glisiera
            sertar_x = x0 + g + joc_glisiera

            # Lateral stang sertar
            _add_body(comp, sertar_x, y0, z_bot_inner,
                      g_lat_s, D - gf, h_lat_s, 'Sertar_'+str(i+1)+'_Lat_St')
            # Lateral drept sertar
            _add_body(comp, sertar_x + sertar_li - g_lat_s, y0, z_bot_inner,
                      g_lat_s, D - gf, h_lat_s, 'Sertar_'+str(i+1)+'_Lat_Dr')
            # Spate sertar
            _add_body(comp, sertar_x + g_lat_s, y0 + D - gf - g_lat_s, z_bot_inner,
                      sertar_li - 2*g_lat_s, g_lat_s, h_lat_s, 'Sertar_'+str(i+1)+'_Spate')
            # Fund sertar
            _add_body(comp, sertar_x, y0, z_bot_inner,
                      sertar_li, D - gf, g_fund_s, 'Sertar_'+str(i+1)+'_Fund')

    # Gauri montaj glisiere pe lateralele corpului
    lat_st = dims['lat_st']
    lat_dr = dims['lat_dr']

    for i, fi in enumerate(fronturi_info):
        z_glisiera = fi['z_bot'] + gli['offset_fund_corp']

        # Gauri pe lateral stang (fata interioara, x = x0+g)
        sx = x0 + g
        sy1 = y0 + 37  # prima gaura la 37mm de la fata
        sy2 = y0 + 74  # a doua gaura la 74mm
        _cut_cyl(comp, lat_st, sx, sy1, z_glisiera,
                 gli['surub_diam']/2, gli['surub_adanc'], -1, 0, 0)
        _cut_cyl(comp, lat_st, sx, sy2, z_glisiera,
                 gli['surub_diam']/2, gli['surub_adanc'], -1, 0, 0)

        # Gauri pe lateral drept
        sx_dr = x0 + L - g
        _cut_cyl(comp, lat_dr, sx_dr, sy1, z_glisiera,
                 gli['surub_diam']/2, gli['surub_adanc'], 1, 0, 0)
        _cut_cyl(comp, lat_dr, sx_dr, sy2, z_glisiera,
                 gli['surub_diam']/2, gli['surub_adanc'], 1, 0, 0)

    # Coduri Blum glisiere
    CODURI_GLISIERE = {
        '30kg': '760H3000S',
        '40kg': '760H4000S',
        '30kg_tipon': '760H3000S_TIPON',
        '40kg_tipon': '760H4000S_TIPON',
    }
    NUME_GLISIERE = {
        '30kg': 'Movento 760H 30kg',
        '40kg': 'Movento 760H 40kg',
        '30kg_tipon': 'Movento 760H 30kg TIP-ON',
        '40kg_tipon': 'Movento 760H 40kg TIP-ON',
    }
    cod_glisiera = CODURI_GLISIERE.get(tip_glisiera, '760H3000S')
    nume_glisiera = 'Blum ' + NUME_GLISIERE.get(tip_glisiera, 'Movento')

    # Salveaza info feronerie pe componenta
    # 2 glisiere per sertar (stanga + dreapta)
    try:
        comp.attributes.add('MOBIA', 'fata_tip', 'sertar')
        comp.attributes.add('MOBIA', 'nr_sertare', str(nr_sertare))
        comp.attributes.add('MOBIA', 'glisiera_cod', cod_glisiera)
        comp.attributes.add('MOBIA', 'glisiera_nume', nume_glisiera)
        comp.attributes.add('MOBIA', 'glisiera_total', str(nr_sertare * 2))
    except: pass

    return str(nr_sertare) + ' sertare cu glisiere Blum Movento'


# ═══════════════════════════════════════════════════════════════════════════
#  TIPURI NOI: MIXT (usa + sertare) si POLITE (rafturi vizibile)
# ═══════════════════════════════════════════════════════════════════════════

def _aplica_mixt(comp, d):
    """
    Mixt: 50% din inaltime ușă + 50% sertare.
    Pozitia sertarelor (sus/jos) se alege din UI prin 'sertare_la' = 'sus' | 'jos'.
    Joc intre cele 2 zone = 'joc' (acelasi cu jocul dintre sertare/usi).
    """
    dims = _get_dims(comp)
    H, z0 = dims['H'], dims['z0']

    sertare_la = d.get('sertare_la', 'jos')
    joc        = float(d.get('joc', 3))

    # Inaltimile celor 2 zone: 50/50 minus jocul mediu
    h_zona = (H - joc) / 2.0

    # Construim payload-uri separate pentru fiecare zona
    d_usa = dict(d)
    d_usa['tip'] = 'usa'
    d_sertar = dict(d)
    d_sertar['tip'] = 'sertar'

    if sertare_la == 'jos':
        # Zona jos = sertare, zona sus = usa
        d_sertar['_zona_z0'] = z0
        d_sertar['_zona_h']  = h_zona
        d_usa['_zona_z0']    = z0 + h_zona + joc
        d_usa['_zona_h']     = h_zona
    else:  # 'sus'
        d_usa['_zona_z0']    = z0
        d_usa['_zona_h']     = h_zona
        d_sertar['_zona_z0'] = z0 + h_zona + joc
        d_sertar['_zona_h']  = h_zona

    msg_sertar = _aplica_sertare(comp, d_sertar)
    msg_usa    = _aplica_usa(comp, d_usa)

    return 'Mixt: ' + msg_usa + ' + ' + msg_sertar


def _aplica_polite(comp, d):
    """
    Polite: rafturi vizibile in interiorul corpului, fara usa.
    Latimea = li (latime interna), adancimea = D - retragere (default 20mm).
    Distributia uniforma cu spatii egale (acelasi algoritm ca biblioteca).
    """
    dims = _get_dims(comp)
    L, H, D, g = dims['L'], dims['H'], dims['D'], dims['g']
    x0, y0, z0 = dims['x0'], dims['y0'], dims['z0']

    nr_polite   = int(d.get('nr_polite', 3))
    g_polita    = float(d.get('g_polita', 18))
    retragere   = float(d.get('retragere_polita', 20))
    g_polita_y  = D - retragere  # adancimea politei (lasa retragere fata de fata)

    if nr_polite < 1:
        return 'Polite: zero polite cerute.'

    # Latime interna a corpului
    li = L - 2 * g
    # Inaltimea libera (intre fund si capac)
    H_lib = H - 2 * g
    # Distribuire uniforma: gap egal intre polite si la capete
    gap = max(0, (H_lib - nr_polite * g_polita) / (nr_polite + 1))

    panouri_create = 0
    for i in range(1, nr_polite + 1):
        # Pozitia bottom a politei i (de la fund spre capac)
        z_polita = z0 + g + i * (g_polita + gap) - g_polita
        # X: in zona libera dintre laterale
        x_polita = x0 + g
        # Y: aliniat cu spatele corpului, retras spre fata
        y_polita = y0
        _add_body(comp, x_polita, y_polita, z_polita,
                  li, g_polita_y, g_polita, 'Polita_' + str(i))
        panouri_create += 1

    # Salveaza atribute pentru BOM
    try:
        comp.attributes.add('MOBIA', 'polite_count', str(panouri_create))
        comp.attributes.add('MOBIA', 'polite_g', str(g_polita))
    except: pass

    return str(panouri_create) + ' polite adaugate (fara front)'
