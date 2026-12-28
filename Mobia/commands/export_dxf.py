"""
commands/export_dxf.py — Modulul Export CNC

Autor: Proiect MOBIA (dizertație 2025)
Versiune: 1.0

Descriere:
    Exportă fiecare panou ca fișier individual STEP sau STL,
    păstrând toată geometria 3D (găuri, chamfer-uri, canale).
    
    STEP (ISO 10303):
    - Geometrie exactă BREP cu suprafețe analitice
    - Recunoaștere automată features în software CNC
    - Recomandat pentru: bSuite (Biesse), Alphacam, Mastercam
    
    STL (Stereolithography):
    - Mesh 3D triangulat (MeshRefinementMedium)
    - Compatibilitate universală
    - Recomandat pentru: vizualizare, imprimare 3D
    
    Tehnica de export STEP:
    - Fusion 360 API nu poate exporta un body individual
    - Soluția: ascunde temporar toate celelalte body-uri din componentă,
      exportă componenta (cu un singur body vizibil), restaurează
    
    Filtrare automată:
    - Skip corpuri feronerie (cep, surub, _hole, _temp, _tool)
    - Skip corpuri sub 2mm grosime sau 10mm lungime

Funcții cheie:
    _export_step(body, folder, name) — Export STEP per body
    _export_stl(body, folder, name) — Export STL per body
"""
import os, traceback
import adsk.core, adsk.fusion

_handlers = []


def register(ui, panel, addin_root):
    d = ui.commandDefinitions.itemById('mobia_export_piese')
    if d: d.deleteMe()
    icon = os.path.join(addin_root, 'resources', 'ExportPiese')
    d = ui.commandDefinitions.addButtonDefinition(
        'mobia_export_piese', 'Export piese', 'Export piese individuale STEP/STL/DXF pentru prelucrare CNC', icon)
    h = _Created(addin_root); _handlers.append(h)
    d.commandCreated.add(h)
    c = panel.controls.itemById('mobia_export_piese')
    if c: c.deleteMe()
    panel.controls.addCommand(d).isPromotedByDefault = True


def unregister(ui):
    d = ui.commandDefinitions.itemById('mobia_export_piese')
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

            result = ui.messageBox(
                'Alege formatul:\n\n'
                '[Da] = STEP (.step) — geometrie exacta, importabil in bSuite/CAM\n'
                '[Nu] = STL (.stl) — mesh 3D',
                'MOBIA - Export CNC',
                adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType)
            if result == adsk.core.DialogResults.DialogCancel:
                return
            fmt = 'step' if result == adsk.core.DialogResults.DialogYes else 'stl'

            dlg = ui.createFolderDialog()
            dlg.title = 'Folder pentru fisierele ' + fmt.upper()
            if dlg.showDialog() != adsk.core.DialogResults.DialogOK:
                return
            folder = dlg.folder

            root = design.rootComponent
            exported = 0
            skipped = 0

            for occ in root.occurrences:
                comp = occ.component
                comp_name = comp.name

                for body in comp.bRepBodies:
                    bname = body.name

                    # Skip feronerie
                    is_feron = any(x in bname.lower() for x in
                                  ['cep', 'surub', '_hole', '_temp', '_tool'])
                    if is_feron:
                        skipped += 1
                        continue

                    try:
                        bb = body.boundingBox
                        dx = (bb.maxPoint.x - bb.minPoint.x) * 10
                        dy = (bb.maxPoint.y - bb.minPoint.y) * 10
                        dz = (bb.maxPoint.z - bb.minPoint.z) * 10
                        dims = sorted([dx, dy, dz], reverse=True)
                        if dims[2] < 2 or dims[0] < 10:
                            skipped += 1
                            continue
                    except:
                        continue

                    safe_name = (comp_name + '_' + bname).replace(' ', '_').replace('/', '_')

                    if fmt == 'step':
                        ok = _export_step(body, folder, safe_name)
                    else:
                        ok = _export_stl(body, folder, safe_name)

                    if ok:
                        exported += 1
                    else:
                        skipped += 1

            if exported > 0:
                tip = ('In bSuite: File > Import > STEP\n'
                       'Geometria completa cu gauri si chamfer.' if fmt == 'step'
                       else 'Mesh 3D — importabil in orice program.')
                ui.messageBox(
                    'Exportate {} fisiere {} in:\n{}\n'
                    'Skip: {} (feronerie/mici)\n\n{}'.format(
                        exported, fmt.upper(), folder, skipped, tip),
                    'MOBIA - Export CNC')
            else:
                ui.messageBox('Nu s-au gasit panouri de exportat.', 'MOBIA')

        except Exception as e:
            ui.messageBox('Eroare:\n' + str(e) + '\n' + traceback.format_exc()[-500:])


def _export_step(body, folder, name):
    """Exporta un body ca STEP."""
    try:
        filepath = os.path.join(folder, name + '.step')

        # Cream o componenta temporara cu doar acest body
        app = adsk.core.Application.get()
        design = adsk.fusion.Design.cast(app.activeProduct)
        em = design.exportManager

        # Folosim direct body export via temporar
        # Fusion nu exporta direct un body — trebuie sa-l izolam
        # Ascundem toate body-urile in afara de cel curent
        comp = body.parentComponent
        hidden_bodies = []
        for b in comp.bRepBodies:
            if b != body and b.isVisible:
                b.isVisible = False
                hidden_bodies.append(b)

        # Export STEP la nivel de componenta (cu un singur body vizibil)
        opts = em.createSTEPExportOptions(filepath, comp)
        em.execute(opts)

        # Restaureaza vizibilitatea
        for b in hidden_bodies:
            try: b.isVisible = True
            except: pass

        return True
    except:
        # Restaureaza in caz de eroare
        try:
            for b in hidden_bodies:
                b.isVisible = True
        except: pass
        return False


def _export_stl(body, folder, name):
    """Exporta un body ca STL."""
    try:
        filepath = os.path.join(folder, name + '.stl')

        app = adsk.core.Application.get()
        design = adsk.fusion.Design.cast(app.activeProduct)
        em = design.exportManager

        opts = em.createSTLExportOptions(body, filepath)
        opts.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementMedium
        em.execute(opts)
        return True
    except:
        return False
