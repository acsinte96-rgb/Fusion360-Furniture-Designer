"""
commands/nesting.py — Modulul Plan debitare (Nesting)

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Optimizează plasarea panourilor pe plăci standard de material
    folosind algoritmul Guillotine Best Area Fit cu rotație.
    
    Algoritm:
    1. Sortare panouri descrescător după arie (cele mai mari primele)
    2. Pentru fiecare panou, se caută spațiul liber cu cel mai mic
       surplus (waste) — strategia Best Area Fit
    3. Se evaluează ambele orientări (normal + rotit 90°)
    4. La plasare, spațiul rămas se divide prin tăietură guillotine
       în două zone: dreapta și sus
    5. Dacă panoul nu încape pe nicio placă existentă, se adaugă
       o placă nouă
    
    Dimensiuni plăci standard:
    - PAL/HDF: 2800 × 2070 mm
    - Placaj: 2500 × 1250 mm
    - Lățime pânză fierăstrău: 4 mm
    
    Două formate de export:
    - CSV detaliat: cu poziții X, Y per placă (pentru operatorul de debitare)
    - CSV MaxCut: format compatibil cu MaxCut Community Edition
      (Type, Name, Length, Width, Qty, Material, Can Rotate)

Funcții cheie:
    _nesting_guillotine(panouri, placa_w, placa_h) — Algoritmul principal
    _place_in_sheet(sheet, item, placa_w, placa_h) — Plasare cu Best Fit
    _export_csv(ui, rezultate, doc_name) — Export CSV detaliat
    _export_maxcut(ui, panouri, doc_name) — Export CSV MaxCut
"""
import os, json, traceback, math, csv
import adsk.core, adsk.fusion

_handlers = []

# Dimensiuni placi standard (mm)
PLACI = {
    'PAL':    (2800, 2070),
    'HDF':    (2800, 2070),
    'Placaj': (2500, 1250),
}
TAIERE = 4  # latime panza fierastrau (mm)


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_plan_debitare')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'PlanDebitare')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_plan_debitare', 'Plan debitare', 'Optimizare tăiere a plăcilor PAL și HDF (nesting algoritmic)', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_plan_debitare')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    d = ui.commandDefinitions.itemById('mobia_plan_debitare')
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
                ui.messageBox('Nu exista design activ')
                return

            doc_name = 'Proiect'
            try:
                doc = adsk.core.Application.get().activeDocument
                if doc: doc_name = doc.name
            except: pass

            # Scaneaza panouri
            panouri = _scan_panouri(design)
            if not panouri:
                ui.messageBox('Nu s-au gasit panouri.', 'MOBIA')
                return

            # Grupeaza pe material + grosime
            grupuri = {}
            for p in panouri:
                key = p['material'] + ' ' + str(p['gros']) + 'mm'
                if key not in grupuri:
                    grupuri[key] = []
                grupuri[key].append(p)

            # Nesting per grup
            rezultate = {}
            total_placi = 0
            for key, pans in grupuri.items():
                mat = pans[0]['material']
                placa_w, placa_h = PLACI.get(mat, (2800, 2070))
                sheets = _nesting_guillotine(pans, placa_w, placa_h)
                rezultate[key] = sheets
                total_placi += len(sheets)

            result = ui.messageBox(
                'Format export:\n\n'
                '[Da] = CSV detaliat (plan debitare)\n'
                '[Nu] = CSV pentru MaxCut',
                'MOBIA - Plan debitare: ' + doc_name,
                adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType)

            if result == adsk.core.DialogResults.DialogYes:
                _export_csv(ui, rezultate, doc_name)
            elif result == adsk.core.DialogResults.DialogNo:
                _export_maxcut(ui, panouri, doc_name)

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-500:])


# Scanare panouri
def _scan_panouri(design):
    root = design.rootComponent
    panouri = []

    for occ in root.occurrences:
        comp = occ.component
        comp_name = comp.name
        for body in comp.bRepBodies:
            bname = body.name
            try:
                bb = body.boundingBox
                dx = round((bb.maxPoint.x - bb.minPoint.x) * 10, 1)
                dy = round((bb.maxPoint.y - bb.minPoint.y) * 10, 1)
                dz = round((bb.maxPoint.z - bb.minPoint.z) * 10, 1)
            except:
                continue

            dims = sorted([dx, dy, dz], reverse=True)
            lung, lat, gros = dims[0], dims[1], dims[2]

            if gros < 2 or lung < 10:
                continue

            is_feron = any(x in bname.lower() for x in
                          ['cep', 'surub', '_hole', '_temp', '_tool'])
            if is_feron:
                continue

            is_hdf = 'hdf' in bname.lower() or 'spate' in bname.lower()
            is_sertar = 'sertar' in bname.lower()

            if is_hdf or gros <= 8:
                material = 'HDF'
            elif gros <= 12 and is_sertar:
                material = 'Placaj'
            else:
                material = 'PAL'

            panouri.append({
                'corp': comp_name, 'nume': bname,
                'lung': lung, 'lat': lat, 'gros': gros,
                'material': material,
            })

    return panouri


# Algoritm Nesting (Guillotine Best Area Fit)
def _nesting_guillotine(panouri, placa_w, placa_h):
    """
    Plaseaza panouri pe placi standard folosind Guillotine packing.
    Fiecare panou e taiat cu panza de TAIERE mm.
    Returneaza lista de placi cu panouri plasate + pozitii.
    """
    # Sorteaza descrescator dupa arie (panouri mari primele)
    items = []
    for p in panouri:
        w = p['lung'] + TAIERE  # adauga panza
        h = p['lat'] + TAIERE
        items.append({
            'w': w, 'h': h,
            'w_raw': p['lung'], 'h_raw': p['lat'],
            'info': p,
        })
    items.sort(key=lambda x: x['w_raw'] * x['h_raw'], reverse=True)

    sheets = []

    for item in items:
        placed = False

        # Incearca sa plaseze pe o placa existenta
        for sheet in sheets:
            if _place_in_sheet(sheet, item, placa_w, placa_h):
                placed = True
                break

        # Placa noua daca nu incape
        if not placed:
            sheet = {
                'panouri': [],
                'spatii': [{'x': 0, 'y': 0, 'w': placa_w, 'h': placa_h}],
                'arie_ocupata': 0,
                'eficienta': 0,
            }
            sheets.append(sheet)
            _place_in_sheet(sheet, item, placa_w, placa_h)

    # Calculeaza eficienta
    for sheet in sheets:
        arie_placa = placa_w * placa_h
        sheet['eficienta'] = (sheet['arie_ocupata'] / arie_placa) * 100

    return sheets


def _place_in_sheet(sheet, item, placa_w, placa_h):
    """Incearca sa plaseze un panou intr-un spatiu liber, cu rotatie."""
    best_idx = -1
    best_orient = None  # (w, h) - orientarea aleasa
    best_waste = float('inf')

    for i, sp in enumerate(sheet['spatii']):
        # Orientare normala
        if item['w'] <= sp['w'] and item['h'] <= sp['h']:
            waste = sp['w'] * sp['h'] - item['w'] * item['h']
            if waste < best_waste:
                best_waste = waste
                best_idx = i
                best_orient = (item['w'], item['h'], item['w_raw'], item['h_raw'], False)

        # Orientare rotita 90°
        if item['h'] <= sp['w'] and item['w'] <= sp['h']:
            waste = sp['w'] * sp['h'] - item['w'] * item['h']
            if waste < best_waste:
                best_waste = waste
                best_idx = i
                best_orient = (item['h'], item['w'], item['h_raw'], item['w_raw'], True)

    if best_idx < 0:
        return False

    sp = sheet['spatii'][best_idx]
    pw, ph, pw_raw, ph_raw, rotated = best_orient

    # Plaseaza panoul
    sheet['panouri'].append({
        'x': sp['x'], 'y': sp['y'],
        'w': pw_raw, 'h': ph_raw,
        'rotated': rotated,
        'info': item['info'],
    })
    sheet['arie_ocupata'] += item['w_raw'] * item['h_raw']

    # Taie spatiul ramas (guillotine split)
    # Imparte in doua spatii: dreapta si sus
    new_spaces = []

    # Spatiu dreapta
    rw = sp['w'] - pw
    if rw > 10:  # minim 10mm util
        new_spaces.append({
            'x': sp['x'] + pw,
            'y': sp['y'],
            'w': rw,
            'h': ph,  # doar inaltimea panoului
        })

    # Spatiu sus
    rh = sp['h'] - ph
    if rh > 10:
        new_spaces.append({
            'x': sp['x'],
            'y': sp['y'] + ph,
            'w': sp['w'],  # toata latimea spatiului original
            'h': rh,
        })

    # Inlocuieste spatiul folosit cu cele noi
    sheet['spatii'].pop(best_idx)
    sheet['spatii'].extend(new_spaces)

    # Sorteaza spatiile — cele mai mici primele (best fit)
    sheet['spatii'].sort(key=lambda s: s['w'] * s['h'])

    return True


# Export CSV
def _export_csv(ui, rezultate, doc_name=''):
    dlg = ui.createFileDialog()
    dlg.title = 'Salveaza Plan Debitare CSV'
    dlg.filter = 'CSV (*.csv);;All (*.*)'
    dlg.isMultiSelectEnabled = False
    safe = doc_name.replace(' ', '_').replace('/', '_').replace('\\', '_')
    dlg.initialFilename = 'Nesting_{}.csv'.format(safe) if safe else 'MOBIA_Nesting.csv'

    if dlg.showSave() != adsk.core.DialogResults.DialogOK:
        return

    filepath = dlg.filename
    try:
        with open(filepath, 'w', newline='', encoding='utf-8-sig') as f:
            f.write('sep=,\n')  # directiva Excel: separator = virgula
            w = csv.writer(f, delimiter=',')
            w.writerow(['MOBIA - Plan Debitare (Nesting)'])
            w.writerow(['Proiect', doc_name])
            w.writerow(['Panza fierastrau', str(TAIERE) + ' mm'])
            w.writerow([])

            # Rezumat
            w.writerow(['Material', 'Nr placi', 'Dimensiune placa'])
            total = 0
            for key, sheets in sorted(rezultate.items()):
                mat = key.split(' ')[0]
                pw, ph = PLACI.get(mat, (2800, 2070))
                w.writerow([key, len(sheets), '{}x{}'.format(pw, ph)])
                total += len(sheets)
            w.writerow(['TOTAL', total])
            w.writerow([])

            # Detalii per placa
            for key, sheets in sorted(rezultate.items()):
                mat = key.split(' ')[0]
                pw, ph = PLACI.get(mat, (2800, 2070))

                w.writerow(['=== {} ==='.format(key)])
                w.writerow([])

                for i, sheet in enumerate(sheets):
                    w.writerow(['Placa {}'.format(i+1),
                                'Dimensiune: {}x{}'.format(pw, ph),
                                'Eficienta: {:.1f}%'.format(sheet['eficienta'])])
                    w.writerow(['Corp', 'Panou', 'Lungime', 'Latime',
                                'Pozitie X', 'Pozitie Y', 'Rotit'])
                    for p in sheet['panouri']:
                        w.writerow([
                            p['info']['corp'],
                            p['info']['nume'],
                            p['w'], p['h'],
                            p['x'], p['y'],
                            'Da' if p['rotated'] else 'Nu',
                        ])
                    w.writerow([])

        ui.messageBox('Plan debitare exportat:\n' + filepath, 'MOBIA')
    except Exception as e:
        ui.messageBox('Eroare export:\n' + str(e))


def _export_maxcut(ui, panouri, doc_name=''):
    """
    Exporta CSV compatibil MaxCut.
    Format: Type, Name, Length, Width, Qty, Material, Can Rotate
    Grupeaza panourile identice (aceleasi dimensiuni + material).
    Delimiter: virgula (default MaxCut).
    """
    dlg = ui.createFileDialog()
    dlg.title = 'Salveaza CSV pentru MaxCut'
    dlg.filter = 'CSV (*.csv);;All (*.*)'
    dlg.isMultiSelectEnabled = False
    safe = doc_name.replace(' ', '_').replace('/', '_').replace('\\', '_')
    dlg.initialFilename = 'MaxCut_{}.csv'.format(safe) if safe else 'MaxCut_Import.csv'

    if dlg.showSave() != adsk.core.DialogResults.DialogOK:
        return

    filepath = dlg.filename
    try:
        # Grupeaza panouri identice (dim + material)
        grupate = {}
        for p in panouri:
            key = (p['lung'], p['lat'], p['gros'], p['material'], p['nume'])
            if key in grupate:
                grupate[key]['qty'] += 1
            else:
                grupate[key] = {
                    'name': p['nume'],
                    'length': p['lung'],
                    'width': p['lat'],
                    'qty': 1,
                    'material': p['material'] + ' ' + str(p['gros']) + 'mm',
                    'corp': p['corp'],
                }

        with open(filepath, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f, delimiter=',')
            # Header — campurile pe care MaxCut le recunoaste
            w.writerow(['Type', 'Name', 'Length', 'Width', 'Qty', 'Material', 'Can Rotate'])
            for key, g in grupate.items():
                w.writerow([
                    'Panel',
                    g['corp'] + ' - ' + g['name'],
                    g['length'],
                    g['width'],
                    g['qty'],
                    g['material'],
                    'Yes',
                ])

        ui.messageBox(
            'CSV MaxCut exportat:\n' + filepath +
            '\n\nIn MaxCut: Import > Import CSV file\n'
            'Delimiter: Comma\n'
            'Mapeaza: Name, Length, Width, Qty, Material, Can Rotate',
            'MOBIA')
    except Exception as e:
        ui.messageBox('Eroare export:\n' + str(e))
