# PyInstaller build definition for the Windows desktop launcher.

from pathlib import Path
import sys

project_root = Path(SPECPATH)
python_prefixes = []
for prefix in (Path(sys.prefix), Path(sys.base_prefix)):
    if prefix not in python_prefixes:
        python_prefixes.append(prefix)

runtime_dlls = []
for name in (
    "libexpat.dll",
    "sqlite3.dll",
    "ffi.dll",
    "libbz2.dll",
    "liblzma.dll",
    "tcl86t.dll",
    "tk86t.dll",
):
    candidates = [
        prefix.joinpath(*folder_parts, name)
        for prefix in python_prefixes
        for folder_parts in (("Library", "bin"), ("DLLs",))
    ]
    dll_path = next((path for path in candidates if path.is_file()), None)
    if dll_path is not None:
        runtime_dlls.append((str(dll_path), "."))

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
    binaries=runtime_dlls,
    datas=datas,
    hiddenimports=["pypdf", "pypdf.errors"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "IPython",
        "ipykernel",
        "ipywidgets",
        "jupyter_client",
        "jupyter_core",
        "matplotlib",
        "numpy",
        "sphinx",
    ],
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
    upx=False,
    console=False,
)
