"""
Mobia.py — entry point MOBIA add-in

Rolul acestui fisier: DOAR ribbon + inregistrare comenzi.
Logica fiecarei comenzi este in commands/*.py

Pentru a adauga o comanda noua:
  1. Creaza commands/nume_comanda.py cu functiile register() si unregister()
  2. Importeaza modulul aici si adauga in COMENZI
  Atat. Acest fisier nu se mai modifica.
"""
import sys, os, traceback
import adsk.core

_ADDIN_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ADDIN_ROOT not in sys.path:
    sys.path.insert(0, _ADDIN_ROOT)

# Lista comenzilor
# Adauga fiecare comanda noua ca un import si in lista COMENZI

# Import fiecare modul de comandă din folderul commands/
from commands import create_corp   # Modul 1: Corp nou parametric
from commands import imbinari     # Modul 2: Construcție (3 tipuri îmbinări)
from commands import spate        # Modul 3: Panou spate HDF
from commands import conectori    # Modul 4: Asamblare (cepuri/confirmat)
from commands import fata          # Modul 5: Fronturi + feronerie Blum
from commands import export_bom   # Modul 6: Listă piese (BOM) + cantbandare
from commands import nesting      # Modul 7: Plan debitare (nesting)
from commands import export_dxf   # Modul 8: Export CNC (STEP/STL)
from commands import postproces   # Modul 9: Post-procesare CNC (G-code/BPP)
from commands import sync_atribute  # Modul 10: Sincronizare atribute cu geometria

COMENZI = [
    create_corp,
    imbinari,
    spate,
    conectori,
    fata,
    sync_atribute,
    export_bom,
    nesting,
    export_dxf,
    postproces,
]

# Constante ribbon
TAB_ID        = 'MOBIA_Tab'
PANEL_CORPURI = 'MOBIA_Corpuri'


# Run / Stop
def run(context):
    ui = None
    try:
        import importlib
        app = adsk.core.Application.get()
        ui  = app.userInterface

        # Tab MOBIA
        ws  = ui.workspaces.itemById('FusionSolidEnvironment')
        tab = ws.toolbarTabs.itemById(TAB_ID)
        if not tab:
            tab = ws.toolbarTabs.add(TAB_ID, 'MOBIA')
        tab.activate()

        # Panel Corpuri
        pan_corpuri = tab.toolbarPanels.itemById(PANEL_CORPURI)
        if not pan_corpuri:
            pan_corpuri = tab.toolbarPanels.add(PANEL_CORPURI, 'Corpuri')

        # Mapeaza fiecare comanda la panel-ul ei
        panel_map = {
            'create_corp' : pan_corpuri,
            'export_bom'  : pan_corpuri,
            'nesting'     : pan_corpuri,
            'export_dxf'  : pan_corpuri,
            'postproces'  : pan_corpuri,
            'conectori'   : pan_corpuri,
            'fata'        : pan_corpuri,
        }

        # Curata butoane din versiuni vechi
        for old_id in ['mobia_open_panel', 'mobia_cc', 'mobia_snap_perete', 'mobia_cam_fusion']:
            old_c = pan_corpuri.controls.itemById(old_id)
            if old_c: old_c.deleteMe()
            old_d = ui.commandDefinitions.itemById(old_id)
            if old_d: old_d.deleteMe()

        # Inregistreaza fiecare comanda
        for modul in COMENZI:
            importlib.reload(modul)   # forteaza reload la fiecare Run
            nume   = modul.__name__.split('.')[-1]
            panel  = panel_map.get(nume, pan_corpuri)
            modul.register(ui, panel, _ADDIN_ROOT)

    except:
        if ui: ui.messageBox(f'MOBIA eroare:\n{traceback.format_exc()}')


def stop(context):
    try:
        app = adsk.core.Application.get()
        ui  = app.userInterface
        for modul in COMENZI:
            try: modul.unregister(ui)
            except: pass
        # NU stergem tab-ul — ramane vizibil dupa stop
    except:
        pass
