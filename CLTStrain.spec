# PyInstaller spec - build with:  pyinstaller --noconfirm --clean CLTStrain.spec
# Result: dist/CLTStrain.exe (Windows) or dist/CLTStrain (Linux), one file.
# Put it in a folder together with data/; settings/ and output/ are created
# next to it on first start. backgrounds/ is packed inside (a backgrounds/
# folder next to the exe overrides files with the same name).

a = Analysis(
    ["main.py"],
    pathex=["."],
    datas=[("backgrounds", "backgrounds")],
    hiddenimports=["xlsxwriter", "openpyxl"],      # chosen at run time by pandas
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtPdf", "matplotlib.backends.backend_qtagg",
              "IPython", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="CLTStrain",
          console=False, upx=False, onefile=True)
