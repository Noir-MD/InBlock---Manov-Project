# PyInstaller build definition for the Windows desktop launcher.

from pathlib import Path

project_root = Path(SPECPATH)
datas = [
    (str(project_root / "apps" / "web" / "src"), "apps/web/src"),
    (
        str(project_root / "services" / "api" / "app" / "modules" / "ai" / "prompts"),
        "services/api/app/modules/ai/prompts",
    ),
]

a = Analysis(
    [str(project_root / "apps" / "desktop-agent" / "inblock_agent" / "main.py")],
    pathex=[
        str(project_root),
        str(project_root / "apps" / "desktop-agent"),
    ],
    binaries=[],
    datas=datas,
    hiddenimports=[],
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
    name="InBlock",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
