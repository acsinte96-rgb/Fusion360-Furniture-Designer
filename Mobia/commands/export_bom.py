"""
commands/export_bom.py — Modulul Listă piese (BOM)

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Scanează întregul design Fusion 360 și exportă un CSV complet cu:
    
    1. Rezumat materiale — grupate per tip+grosime (PAL 18mm, HDF 3mm etc.)
       cu estimare număr plăci necesare (eficiență 75%)
    
    2. Feronerie Blum — citită din atributele MOBIA ale componentelor:
       balamale (cod, denumire, cantitate) și glisiere (cod, cantitate)
    
    3. Cantbandare — calcul automat al lungimii de bandă de cant
       per panou, agregat per grosime, cu total în metri liniari
    
    4. Detalii panouri — fiecare panou cu dimensiuni, material, cant
    
    Clasificarea materialelor se face pe baza grosimii:
    - ≤ 8mm → HDF
    - 8-12mm + sertar → Placaj
    - restul → PAL
    
    Conectorii (cepuri, suruburi, lamello) NU mai apar in lista de
    materiale: modulul Feronerie executa doar perforatiile, iar lista
    contine exclusiv panourile, feroneria Blum si cantbandarea
    (corpurile vechi de tip cep/surub/_hole/_temp/_tool, din proiecte
    anterioare, raman filtrate automat).

Format CSV: separator virgulă, encoding UTF-8-sig, directivă sep=,
Compatibil: Microsoft Excel, LibreOffice Calc, Google Sheets

Funcții cheie:
    _scan_design(design) — Scanează toate body-urile și clasifică
    _calc_cant(body_name, lung, lat, gros) — Calculează cantbandarea
    _export_csv(ui, bom, doc_name) — Generează fișierul CSV
"""
import os, json, traceback, math, csv
import adsk.core, adsk.fusion

_handlers = []


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_lista_materiale')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'ListaMateriale')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_lista_materiale', 'Listă materiale', 'Generează listă completă de materiale, feronerie și debitare', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_lista_materiale')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    # Curata palete vechi
    for pid in ['mobia_export_v2', 'mobia_lista_materiale_panel']:
        p = ui.palettes.itemById(pid)
        if p:
            try: p.deleteMe()
            except: pass
    d = ui.commandDefinitions.itemById('mobia_lista_materiale')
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

            bom = _scan_design(design)

            # Numele proiectului
            doc_name = 'Fara nume'
            try:
                doc = adsk.core.Application.get().activeDocument
                if doc: doc_name = doc.name
            except: pass

            if bom['total_panouri'] == 0:
                ui.messageBox('Nu s-au gasit panouri in design.', 'MOBIA')
                return

            # Rezumat scurt
            msg = '{} panouri ({} repere distincte)'.format(
                bom['total_panouri'], len(bom['cutlist']))
            if bom.get('blum'):
                for b in bom['blum']:
                    msg += '\n{} — {} buc'.format(b['articol'], b['cantitate'])
            if bom.get('cant_total'):
                msg += '\n\nCANT (bandă de cant):'
                for key, val in sorted(bom['cant_total'].items()):
                    msg += '\n  {} : {:.1f} mm ({:.2f} m)'.format(
                        key, val['ml'], val['ml'] / 1000.0)
                msg += '\n  TOTAL: {:.2f} m'.format(bom['cant_total_m'])
            msg += '\n\nExportă CSV?'

            result = ui.messageBox(msg, 'MOBIA - Listă materiale: ' + doc_name,
                                   adsk.core.MessageBoxButtonTypes.YesNoButtonType)
            if result == adsk.core.DialogResults.DialogYes:
                _export_csv(ui, bom, doc_name)

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-400:])


def _scan_design(design):
    root = design.rootComponent
    panouri = []
    total_m2 = 0.0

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
                continue   # corpuri vechi de conectori — nu intra in BOM

            is_hdf = 'hdf' in bname.lower() or 'spate' in bname.lower()
            is_sertar = 'sertar' in bname.lower()

            if is_hdf or gros <= 8:
                material = 'HDF'
            elif gros <= 12 and is_sertar:
                material = 'Placaj'
            else:
                material = 'PAL'

            m2 = round(lung * lat / 1000000.0, 4)
            total_m2 += m2

            # Calcul cant (edge banding) per muchie — conventia L1/L2/W1/W2
            edges = _cant_edges(bname)
            cant_ml = round((edges[0] + edges[1]) * lung
                            + (edges[2] + edges[3]) * lat, 1)

            panouri.append({
                'corp': comp_name, 'nume': bname,
                'lung': lung, 'lat': lat, 'gros': gros,
                'material': material, 'm2': m2,
                'cant_ml': cant_ml, 'edges': edges,
            })

    grupuri = {}
    for p in panouri:
        key = p['material'] + ' ' + str(p['gros']) + 'mm'
        if key not in grupuri:
            grupuri[key] = {'nr': 0, 'm2': 0.0}
        grupuri[key]['nr'] += 1
        grupuri[key]['m2'] = round(grupuri[key]['m2'] + p['m2'], 4)

    placi_est = {}
    sup_placa = 2.8 * 2.07
    for key, val in grupuri.items():
        placi_est[key] = max(1, math.ceil(val['m2'] / (sup_placa * 0.75)))

    # Cut list standard (stil Polyboard/MaxCut): reperele identice
    # (aceleasi dimensiuni, material si cant) se grupeaza cu cantitate (Buc)
    cutlist = []
    cl_map = {}
    for p in panouri:
        key = (p['lung'], p['lat'], p['gros'], p['material'], p['edges'])
        if key not in cl_map:
            rec = {'nume': p['nume'], 'buc': 0,
                   'lung': p['lung'], 'lat': p['lat'], 'gros': p['gros'],
                   'material': p['material'], 'edges': p['edges'],
                   'cant_ml': p['cant_ml'], 'nume_set': []}
            cl_map[key] = rec
            cutlist.append(rec)
        cl_map[key]['buc'] += 1
        if p['nume'] not in cl_map[key]['nume_set']:
            cl_map[key]['nume_set'].append(p['nume'])
    for rec in cutlist:
        if len(rec['nume_set']) > 1:
            rec['nume'] = ' / '.join(rec['nume_set'][:4])

    # Calcul total cant per grosime
    cant_total = {}
    for p in panouri:
        if p['cant_ml'] > 0:
            key = str(p['gros']) + 'mm'
            if key not in cant_total:
                cant_total[key] = {'ml': 0.0, 'nr_piese': 0}
            cant_total[key]['ml'] = round(cant_total[key]['ml'] + p['cant_ml'], 1)
            cant_total[key]['nr_piese'] += 1
    # Total general cant in metri
    cant_total_m = round(sum(v['ml'] for v in cant_total.values()) / 1000.0, 2)

    # Citeste feroneria Blum din atribute MOBIA
    blum = []
    for occ in root.occurrences:
        comp = occ.component
        comp_name = comp.name

        def _attr(name):
            try:
                a = comp.attributes.itemByName('MOBIA', name)
                if a: return a.value
            except: pass
            return None

        fata_tip = _attr('fata_tip')
        if fata_tip == 'usa':
            b_nume = _attr('balama_nume') or 'Balama Blum'
            b_cod  = _attr('balama_cod') or ''
            b_total = _attr('balama_total') or '0'
            nr_usi = _attr('nr_usi') or '1'
            blum.append({
                'corp': comp_name,
                'articol': b_nume,
                'cod': b_cod,
                'cantitate': int(b_total),
                'nota': nr_usi + ' usa/usi',
            })
        elif fata_tip == 'sertar':
            g_nume = _attr('glisiera_nume') or 'Glisiera Blum'
            g_cod  = _attr('glisiera_cod') or ''
            g_total = _attr('glisiera_total') or '0'
            nr_s = _attr('nr_sertare') or '0'
            blum.append({
                'corp': comp_name,
                'articol': g_nume,
                'cod': g_cod,
                'cantitate': int(g_total),
                'nota': nr_s + ' sertare (2 buc/sertar)',
            })

    return {
        'panouri': panouri, 'grupuri': grupuri, 'cutlist': cutlist,
        'placi_estimate': placi_est,
        'blum': blum,
        'cant_total': cant_total, 'cant_total_m': cant_total_m,
        'total_m2': round(total_m2, 3), 'total_panouri': len(panouri),
    }


def _export_csv(ui, bom, doc_name=''):
    dlg = ui.createFileDialog()
    dlg.title = 'Salveaza Lista materiale ca CSV'
    dlg.filter = 'CSV (*.csv);;All (*.*)'
    dlg.isMultiSelectEnabled = False
    safe_name = doc_name.replace(' ', '_').replace('/', '_').replace('\\', '_')
    dlg.initialFilename = 'Lista_materiale_{}.csv'.format(safe_name) if safe_name else 'MOBIA_Lista_materiale.csv'

    if dlg.showSave() != adsk.core.DialogResults.DialogOK:
        return

    filepath = dlg.filename
    try:
        with open(filepath, 'w', newline='', encoding='utf-8-sig') as f:
            f.write('sep=,\n')  # directiva Excel: separator = virgula
            w = csv.writer(f, delimiter=',')
            w.writerow(['MOBIA - Lista de materiale'])
            w.writerow(['Proiect', doc_name])
            w.writerow([])
            w.writerow(['Material', 'Nr panouri', 'Total m2', 'Placi est.'])
            for key, val in sorted(bom['grupuri'].items()):
                placi = bom['placi_estimate'].get(key, 0)
                w.writerow([key, val['nr'], val['m2'], placi])
            w.writerow(['TOTAL', bom['total_panouri'], bom['total_m2']])
            w.writerow([])
            if bom.get('blum'):
                w.writerow(['Feronerie Blum', 'Cod', 'Cantitate', 'Nota'])
                for b in bom['blum']:
                    w.writerow([b['articol'], b['cod'], b['cantitate'], b['nota']])
                w.writerow([])
            if bom.get('cant_total'):
                w.writerow(['=== CANT (banda de cant) ==='])
                w.writerow(['Grosime', 'Total mm', 'Total m', 'Nr piese'])
                for key, val in sorted(bom['cant_total'].items()):
                    w.writerow([key, val['ml'],
                                round(val['ml'] / 1000.0, 2), val['nr_piese']])
                w.writerow(['TOTAL', '', bom['cant_total_m']])
                w.writerow([])
            # Cut list standard: repere grupate, cant per muchie (L1/L2/W1/W2)
            w.writerow(['Nr', 'Reper', 'Buc', 'Lungime (mm)', 'Latime (mm)',
                        'Grosime (mm)', 'Material',
                        'Cant L1', 'Cant L2', 'Cant W1', 'Cant W2',
                        'Cant/buc (mm)'])
            for i, p in enumerate(bom['cutlist'], 1):
                e = p['edges']
                w.writerow([i, p['nume'], p['buc'],
                    p['lung'], p['lat'], p['gros'], p['material'],
                    e[0], e[1], e[2], e[3], p['cant_ml']])
        ui.messageBox('Lista materiale exportata:\n' + filepath, 'MOBIA')
    except Exception as e:
        ui.messageBox('Eroare export:\n' + str(e))


# Calcul cant per muchie (edge banding, conventia L1/L2/W1/W2)
def _cant_edges(body_name):
    """
    Returneaza un tuple (L1, L2, W1, W2) cu 1/0 — care dintre cele patru
    muchii ale panoului se cantbandeaza. Conventia L1/L2/W1/W2 este cea
    folosita de software-ul de debitare (Polyboard/OptiCut, MaxCut,
    CutList Evolution): L = muchiile lungi, W = muchiile scurte.

    Reguli standard tamplarie:
    - Spate / HDF / Fund sertar: niciuna (nu se cantbandeaza)
    - Front usa / Front sertar: toate 4 muchiile
    - Laterale corp, Fund, Capac, Polite, Divizoare: 1 muchie lunga
      (fata frontala vizibila)
    - Sertar laterale / spate: 1 muchie lunga (marginea superioara)
    """
    bn = body_name.lower()

    # Fara cant: spate HDF si fund de sertar
    if 'spate' in bn and 'sertar' not in bn:
        return (0, 0, 0, 0)
    if 'hdf' in bn:
        return (0, 0, 0, 0)
    if 'sertar' in bn and 'fund' in bn:
        return (0, 0, 0, 0)

    # Fronturi: toate 4 muchiile
    if any(x in bn for x in ['front', 'usa']):
        return (1, 1, 1, 1)

    # Restul (laterale, fund, capac, polite, divizoare, laterale/spate
    # de sertar): o singura muchie lunga vizibila
    return (1, 0, 0, 0)
