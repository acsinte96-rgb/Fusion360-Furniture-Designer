"""
commands/postproces.py — Modulul Post-procesare CNC

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Generează cod CNC din atributele MOBIA/machining salvate pe componentă.
    Trei formate de output:

    1. G-code ISO 6983 — standard universal pentru routere CNC
       Include: antet, schimbare unealtă, cicluri de găurire (G81/G83),
       coordonate absolute (G90), unități milimetri (G21).

    2. BPP (Biesse Parametric Programming) — format nativ Biesse bSuite
       Include: header, variabile panou (LPX/LPY/LPZ), găuriri verticale (BV),
       găuriri orizontale (BH), frezări profil (ROUTG).

    3. Raport prelucrări — rezumat text cu toate operațiile per panou,
       util pentru verificare manuală înainte de trimitere la mașină.

Atribute citite:
    MOBIA/machining — JSON array cu operații [{op, body, x, y, z, dia, depth, nx, ny, nz}]
    MOBIA/L, H, D, g — dimensiunile corpului

Funcții principale:
    _generate_gcode(name, lpx, lpy, lpz, ops) — Generează G-code ISO
    _generate_bpp(name, lpx, lpy, lpz, ops) — Generează BPP Biesse
    _generate_report(name, lpx, lpy, lpz, ops) — Generează raport text
"""
import os, json, traceback, math
import adsk.core, adsk.fusion

_handlers = []


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_program_cnc')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'ProgramCNC')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_program_cnc', 'Program CNC',
        'Generează program CNC (G-code) din operațiile MOBIA', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_program_cnc')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    d = ui.commandDefinitions.itemById('mobia_program_cnc')
    if d: d.deleteMe()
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
        ui = adsk.core.Application.get().userInterface
        try:
            design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)
            if not design:
                ui.messageBox('Nu există design activ')
                return

            # Alege formatul
            result = ui.messageBox(
                'Format post-procesare:\n\n'
                '[Da] = G-code (ISO 6983) — router CNC universal\n'
                '[Nu] = BPP (Biesse bSuite)',
                'MOBIA - Program CNC',
                adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType)
            if result == adsk.core.DialogResults.DialogCancel:
                return
            fmt = 'gcode' if result == adsk.core.DialogResults.DialogYes else 'bpp'

            # Alege folderul
            dlg = ui.createFolderDialog()
            dlg.title = 'Folder pentru fișierele ' + ('G-code' if fmt == 'gcode' else 'BPP')
            if dlg.showDialog() != adsk.core.DialogResults.DialogOK:
                return
            folder = dlg.folder

            root = design.rootComponent
            exported = 0
            total_ops = 0

            for occ in root.occurrences:
                comp = occ.component
                comp_name = comp.name

                # Citește atributele
                def _attr(name):
                    a = comp.attributes.itemByName('MOBIA', name)
                    return a.value if a else None

                machining_json = _attr('machining')
                if not machining_json:
                    continue

                ops = json.loads(machining_json)
                if not ops:
                    continue

                L = float(_attr('L') or 600)
                H = float(_attr('H') or 720)
                D = float(_attr('D') or 560)
                g = float(_attr('g') or 18)

                # Grupează operațiile per body
                bodies_ops = {}
                for op in ops:
                    bn = op.get('body', 'Unknown')
                    if bn not in bodies_ops:
                        bodies_ops[bn] = []
                    bodies_ops[bn].append(op)

                # Generează fișier per body cu operații
                for body_name, body_ops in bodies_ops.items():
                    safe = (comp_name + '_' + body_name).replace(' ', '_').replace('/', '_')

                    # Determină dimensiunile panoului din bounding box
                    body = None
                    for b in comp.bRepBodies:
                        if b.name == body_name:
                            body = b
                            break

                    if body:
                        bb = body.boundingBox
                        dx = round((bb.maxPoint.x - bb.minPoint.x) * 10, 1)
                        dy = round((bb.maxPoint.y - bb.minPoint.y) * 10, 1)
                        dz = round((bb.maxPoint.z - bb.minPoint.z) * 10, 1)
                        dims = sorted([dx, dy, dz], reverse=True)
                        lpx, lpy, lpz = dims[0], dims[1], dims[2]
                    else:
                        lpx, lpy, lpz = L, D, g

                    if fmt == 'gcode':
                        filepath = os.path.join(folder, safe + '.nc')
                        content = _generate_gcode(safe, lpx, lpy, lpz, body_ops)
                    else:
                        filepath = os.path.join(folder, safe + '.bpp')
                        content = _generate_bpp(safe, lpx, lpy, lpz, body_ops)

                    with open(filepath, 'w', encoding='utf-8') as f:
                        f.write(content)

                    exported += 1
                    total_ops += len(body_ops)

                # Generează și raportul de prelucrări
                report_path = os.path.join(folder, comp_name + '_RAPORT.txt')
                report = _generate_report(comp_name, L, H, D, g, ops, bodies_ops)
                with open(report_path, 'w', encoding='utf-8') as f:
                    f.write(report)

            if exported > 0:
                ext = 'G-code (.nc)' if fmt == 'gcode' else 'BPP (.bpp)'
                ui.messageBox(
                    'Post-procesare completă:\n'
                    '{} fișiere {} generate\n'
                    '{} operații CNC totale\n'
                    '+ raport prelucrări per corp\n\n'
                    'Folder: {}'.format(exported, ext, total_ops, folder),
                    'MOBIA - Program CNC')
            else:
                ui.messageBox(
                    'Nu s-au găsit operații de prelucrare.\n\n'
                    'Aplicați mai întâi Asamblare (cepuri/confirmat)\n'
                    'sau Fronturi (balamale/glisiere)\n'
                    'pentru a genera operații machining.',
                    'MOBIA')

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-500:])


# G-code ISO 6983
def _generate_gcode(name, lpx, lpy, lpz, ops):
    """Generează G-code ISO 6983 pentru router CNC."""
    lines = []

    # Antet
    lines.append('( MOBIA Post-Processor v1.0 )')
    lines.append('( Panou: {} )'.format(name))
    lines.append('( Dimensiuni: {} x {} x {} mm )'.format(lpx, lpy, lpz))
    lines.append('( Operatii: {} )'.format(len(ops)))
    lines.append('')

    # Inițializare
    lines.append('G90       ( Coordonate absolute )')
    lines.append('G21       ( Unitati: milimetri )')
    lines.append('G17       ( Plan de lucru XY )')
    lines.append('G40       ( Anulare compensare raza )')
    lines.append('G49       ( Anulare compensare lungime )')
    lines.append('G80       ( Anulare cicluri fixe )')
    lines.append('')

    # Grupează operațiile pe diametru (= unealtă)
    tools = {}
    for op in ops:
        if op['op'] == 'bore':
            dia = op.get('dia', 8)
            if dia not in tools:
                tools[dia] = []
            tools[dia].append(op)

    tool_nr = 1
    for dia in sorted(tools.keys()):
        tool_ops = tools[dia]
        lines.append('( === Unealta T{}: Burghiu D{} mm === )'.format(tool_nr, dia))
        lines.append('T{} M06     ( Schimba unealta )'.format(tool_nr))
        lines.append('S{} M03    ( Turatie + rotire )'.format(
            _calc_rpm(dia)))
        lines.append('G43 H{} Z50.0 ( Compensare lungime + ridicare )'.format(tool_nr))
        lines.append('')

        for i, op in enumerate(tool_ops):
            x = op.get('x', 0)
            y = op.get('y', 0)
            depth = op.get('depth', 10)

            lines.append('( Gaura {}: X={} Y={} D={} Ad={} )'.format(
                i+1, x, y, dia, depth))

            if depth <= 20:
                # Ciclu de găurire simplu (adâncime mică)
                lines.append('G81 X{:.1f} Y{:.1f} Z{:.1f} R2.0 F{}'.format(
                    x, y, -depth, _calc_feed(dia)))
            else:
                # Ciclu de găurire cu evacuare (peck drilling)
                lines.append('G83 X{:.1f} Y{:.1f} Z{:.1f} R2.0 Q5.0 F{}'.format(
                    x, y, -depth, _calc_feed(dia)))

        lines.append('G80       ( Anulare ciclu fix )')
        lines.append('G00 Z50.0 ( Ridicare rapida )')
        lines.append('')
        tool_nr += 1

    # Chamfer operations
    chamfers = [op for op in ops if op['op'] == 'chamfer']
    if chamfers:
        ch = chamfers[0]
        size = ch.get('size', 18)
        lines.append('( === Frezare chamfer 45 grade === )')
        lines.append('T{} M06     ( Freza V 90 grade )'.format(tool_nr))
        lines.append('S12000 M03')
        lines.append('G43 H{} Z50.0'.format(tool_nr))
        lines.append('')
        lines.append('( Chamfer pe muchia de imbinare )')
        lines.append('G00 X0 Y0')
        lines.append('G01 Z{:.1f} F500'.format(-size * 0.707))
        lines.append('G01 X{:.1f} F800'.format(lpx))
        lines.append('G00 Z50.0')
        lines.append('')

    # Finalizare
    lines.append('M05       ( Oprire ax )')
    lines.append('G28 G91 Z0 ( Retragere la home Z )')
    lines.append('G28 X0 Y0  ( Retragere la home XY )')
    lines.append('M30       ( Sfarsit program )')
    lines.append('%')

    return '\n'.join(lines)


def _calc_rpm(dia):
    """Calculează turația în funcție de diametru (lemn)."""
    # Viteza de tăiere recomandata: 150-300 m/min pentru lemn
    # RPM = (Vc * 1000) / (pi * D)
    vc = 200  # m/min pentru PAL
    rpm = int((vc * 1000) / (3.14159 * dia))
    return min(max(rpm, 3000), 24000)  # Limitare 3000-24000


def _calc_feed(dia):
    """Calculează avansul în funcție de diametru (mm/min)."""
    # Avans per dinte: 0.05-0.15mm pentru lemn
    # Feed = fz * z * RPM (z=2 dinti pentru burghiu)
    fz = 0.08  # mm/dinte
    rpm = _calc_rpm(dia)
    feed = int(fz * 2 * rpm)
    return min(max(feed, 200), 3000)


# BPP Biesse
def _generate_bpp(name, lpx, lpy, lpz, ops):
    """Generează fișier BPP compatibil Biesse bSuite."""
    lines = []

    # Header
    lines.append('[HEADER]')
    lines.append('TYPE=10')
    lines.append('VER=150')
    lines.append('')

    # Description
    lines.append('[DESCRIPTION]')
    lines.append('|' + name)
    lines.append('|MOBIA Post-Processor v1.0')
    lines.append('')

    # Variables — dimensiuni panou
    lines.append('[VARIABLES]')
    lines.append('PAN=LPX|{}||4|'.format(lpx))
    lines.append('PAN=LPY|{}||4|'.format(lpy))
    lines.append('PAN=LPZ|{}||4|'.format(lpz))
    lines.append('PAN=ORLST|"5"||5|')
    lines.append('PAN=SIMESSION|0||1|')
    lines.append('')

    # Program
    lines.append('[PROGRAM]')

    # BG — Begin Geometry
    bg = '@ BG, "", "", 0, "", 0 : '
    bg += '"{}",'.format(name)
    bg += ' 1, "P1001", 0, 0, "", 1, 100, 0, 0, 32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,'
    bg += ' {}, {}, 0, 0, 0, "5", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0'.format(lpx, lpy)
    lines.append(bg)

    # Operații de găurire
    for op in ops:
        if op['op'] != 'bore':
            continue

        x = op.get('x', 0)
        y = op.get('y', 0)
        dia = op.get('dia', 8)
        depth = op.get('depth', 10)
        nx = op.get('nx', 0)
        ny = op.get('ny', 0)
        nz = op.get('nz', 0)

        # Determină tipul: vertical (pe față) sau orizontal (pe cant)
        if abs(nz) > 0.5:
            # BV — Boring Vertical
            side = 0 if nz > 0 else 1  # 0=top, 1=bottom
            bv = '@ BV, "", "", 0, "", 0 : '
            bv += '{}, "1", {}, {}, 0, {}, {}, '.format(side, x, y, depth, dia)
            bv += '1, rpNO, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, YES, NO, NO, 0, 1, 0, 0, 0, "", 0, 0'
            lines.append(bv)
        elif abs(nx) > 0.5 or abs(ny) > 0.5:
            # BH — Boring Horizontal
            side = 0
            if abs(nx) > 0.5:
                side = 1 if nx > 0 else 3  # 1=dreapta, 3=stanga
            else:
                side = 0 if ny > 0 else 2  # 0=fata, 2=spate
            bh = '@ BH, "", "", 0, "", 0 : '
            bh += '{}, "1", {}, {}, 0, {}, {}, '.format(side, x, y, depth, dia)
            bh += '1, rpNO, 0, 0, 0, 0, 0, 0, 0, YES, NO, NO, 0, 1, 0, 0, 0, "", 0, 0'
            lines.append(bh)

    # Operații de chamfer
    for op in ops:
        if op['op'] != 'chamfer':
            continue
        size = op.get('size', 18)
        lines.append('@ GEO, "", "", 0, "", 0 : "CHAMFER_45", 0, "P1002", 0')
        lines.append('@ LINE_EP, "", "", 0, "", 0 : 0, 0, {}, 0, 0, 0, 0, 0'.format(lpx))
        lines.append('@ ENDPATH, "", "", 0, "", 0 : ')
        lines.append('@ ROUTG, "", "", 0, "", 0 : "CHAMFER_45", 0, "1", {}, 45, 0, {}, 0, 0, 0, 0, 1, rpNO, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, YES, NO, 0'.format(
            size, size))

    return '\n'.join(lines)


# Raport prelucrări
def _generate_report(comp_name, L, H, D, g, all_ops, bodies_ops):
    """Generează raport text cu rezumatul prelucrărilor."""
    lines = []
    lines.append('=' * 60)
    lines.append('MOBIA — Raport prelucrări CNC')
    lines.append('=' * 60)
    lines.append('Corp: {}'.format(comp_name))
    lines.append('Dimensiuni: {} x {} x {} mm, PAL {} mm'.format(L, H, D, g))
    lines.append('Total operații: {}'.format(len(all_ops)))
    lines.append('')

    # Rezumat pe tipuri
    bores = [op for op in all_ops if op['op'] == 'bore']
    chamfers = [op for op in all_ops if op['op'] == 'chamfer']
    lines.append('Găuriri: {} operații'.format(len(bores)))
    if chamfers:
        lines.append('Chamfer 45°: {} operații'.format(len(chamfers)))
    lines.append('')

    # Rezumat pe diametre (= unelte necesare)
    diameters = {}
    for op in bores:
        dia = op.get('dia', 0)
        diameters[dia] = diameters.get(dia, 0) + 1
    lines.append('Unelte necesare:')
    for dia in sorted(diameters.keys()):
        lines.append('  Burghiu Ø{} mm — {} găuri'.format(dia, diameters[dia]))
    if chamfers:
        lines.append('  Freza V 90° — chamfer 45°')
    lines.append('')

    # Detalii per panou
    for body_name, body_ops in sorted(bodies_ops.items()):
        lines.append('-' * 40)
        lines.append('Panou: {}'.format(body_name))
        lines.append('Operații: {}'.format(len(body_ops)))
        lines.append('')
        for i, op in enumerate(body_ops):
            if op['op'] == 'bore':
                lines.append('  {}. Gaură Ø{} mm, adâncime {} mm'.format(
                    i+1, op.get('dia'), op.get('depth')))
                lines.append('     Poziție: X={} Y={} Z={}'.format(
                    op.get('x'), op.get('y'), op.get('z')))
                nx, ny, nz = op.get('nx',0), op.get('ny',0), op.get('nz',0)
                if abs(nz) > 0.5:
                    d = 'verticală (față {})'.format('sus' if nz > 0 else 'jos')
                else:
                    d = 'orizontală (cant)'
                lines.append('     Direcție: {}'.format(d))
            elif op['op'] == 'chamfer':
                lines.append('  {}. Chamfer 45° — dimensiune {} mm'.format(
                    i+1, op.get('size')))
        lines.append('')

    lines.append('=' * 60)
    lines.append('Generat de MOBIA Post-Processor v1.0')
    return '\n'.join(lines)
