# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH)
db_settings = root / "db.env"
if not db_settings.is_file():
    raise SystemExit("Create db.env before building the executable.")

a = Analysis(
    [str(root / "MPMDesktop.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(db_settings), "."), (str(root / "MPMDesktop.png"), ".")],
    hiddenimports=["sqlalchemy.dialects.mssql.pymssql"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MPMDesktop",
    icon=str(root / "MPMDesktop.ico"),
    console=False,
)
