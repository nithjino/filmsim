# Used by tools/package.py: two programs, filmsim-gui and filmsim, that share one folder.  On macOS that becomes filmsim.app.
import subprocess
import sys
import sysconfig
from importlib.metadata import version
from pathlib import Path

from PIL import Image
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

from filmsim.gui.theme import app_image

here = Path(SPECPATH)
work = Path(workpath)
work.mkdir(parents=True, exist_ok=True)
if sys.platform == "darwin":
    pictures = work / "filmsim.iconset"
    pictures.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 128, 256, 512):
        app_image(size).save(str(pictures / f"icon_{size}x{size}.png"))
        app_image(2 * size).save(str(pictures / f"icon_{size}x{size}@2x.png"))
    icon = str(work / "filmsim.icns")
    subprocess.run(["iconutil", "-c", "icns", "-o", icon, str(pictures)], check=True)
elif sys.platform == "win32":
    sizes = [16, 24, 32, 48, 64, 128, 256]
    for size in sizes:
        app_image(size).save(str(work / f"{size}.png"))
    icon = str(work / "filmsim.ico")
    Image.open(work / "256.png").save(icon, sizes=[(n, n) for n in sizes], append_images=[Image.open(work / f"{n}.png") for n in sizes[:-1]])
else:
    icon = None  # the window has it
commit = Path(DISTPATH) / "commit.txt"  # from package.py, shown with the version
common = dict(
    datas=[(str(here.parent / "presets"), "presets"), (str(here.parent / "LICENSE"), "."), *([(str(commit), ".")] if commit.is_file() else []),
           *copy_metadata("filmsim"), *collect_data_files("filmsim", includes=["**/*.csv", "**/*.cl", "**/*.svg"])],
    hiddenimports=collect_submodules("filmsim"),
    hookspath=[str(here / "hooks")],
    runtime_hooks=[str(here / "cache_outside.py")] if sys.platform == "darwin" else [],
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "numba_cuda", "PyQt5", "PyQt6"],
)
parts = []
for name, script, console in (("filmsim-gui", "gui.py", False), ("filmsim", "cli.py", True)):
    a = Analysis([str(here / script)], **common)
    a.datas = [d for d in a.datas if Path(d[0]).name != "direct_url.json"]  # pip's note of the folder it was built in, with the user's name
    if sys.platform == "linux":  # the system's own are as new or newer, and graphics drivers need them that new
        a.binaries = [b for b in a.binaries if not b[0].startswith(("libstdc++.so", "libgcc_s.so"))]
    exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=name, console=console, icon=icon, upx=False)
    parts += [exe, a.binaries, a.datas]
folder = COLLECT(*parts, name="filmsim", upx=False)
if sys.platform == "darwin":
    oldest = max("14.0", str(sysconfig.get_config_var("MACOSX_DEPLOYMENT_TARGET")), key=lambda v: [int(n) for n in v.split(".")])  # Qt needs 14
    BUNDLE(folder, name="filmsim.app", icon=icon, bundle_identifier="io.github.filmsim", version=version("filmsim"),
           info_plist={"CFBundleExecutable": "filmsim-gui", "LSBackgroundOnly": False,  # else it is the command line program, the first by name
                       "NSHighResolutionCapable": True, "LSMinimumSystemVersion": oldest, "LSApplicationCategoryType": "public.app-category.photography",
                       # photos and folders can be dropped on its icon, and it is listed under Open With, but doesn't become what opens them
                       "CFBundleDocumentTypes": [{"CFBundleTypeName": "Photo", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
                                                  "LSItemContentTypes": ["public.camera-raw-image", "public.jpeg", "public.tiff", "public.png", "public.folder"]}]})
