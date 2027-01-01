# Installing filmsim

## Windows, with the package

1. Unzip `filmsim-…-windows.zip` into a folder of your own, for example `C:\Users\you\filmsim`. Nothing else needs to be installed.
2. Start `filmsim-gui.exe`. Windows may warn that the publisher is unknown, because the program isn't signed: *More info*, then *Run anyway*.
3. The first pictures take a while (up to a minute), because parts of the program are compiled for your processor. This happens once.

`filmsim.exe` in the same folder is the command line program, for example `filmsim.exe batch export photos\ -o exported\`.

To update, unzip the new version into a new folder. Your presets are kept elsewhere (*Presets → Open my presets folder*), and the settings of your photos lie beside them as `.rdv` files.

If the programs don't work on your computer, the package also has the source code, and *If filmsim does not start.txt* says how to run it manually with Python.

## Windows, from source

Needs Python 3.11 to 3.15 (not 3.16 or newer) from python.org; 3.15 is the one it is tested with. In the project's folder:

```sh
py -3.15 -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\filmsim-gui
```

`-e` is needed: the built-in presets are read from the project's folder. For working on the program, install `-e ".[dev]"`, which adds the tests.

## Linux and macOS, from source

Tried on Linux with an AMD Radeon RX 6800 XT, and on macOS 27 with an M4 Pro. Needs Python 3.11 to 3.15 here too.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/filmsim render session-example --input photo.RAF -o out.png
```

- **Without a screen**, the command line program works by itself. The window's tests need `QT_QPA_PLATFORM=offscreen`, which the tests set, and
  some system libraries: on Debian and Ubuntu `libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1`.
- **Graphics card on Linux:** the driver's OpenCL part has to be installed. Its `.icd` file must be in `/etc/OpenCL/vendors`; `clinfo -l` shows what is found.
  NVIDIA's comes with the driver, on Debian and Ubuntu perhaps as a package of its own (`nvidia-opencl-icd`). Intel: `intel-opencl-icd`. AMD: ROCm's OpenCL, on Fedora `rocm-opencl`.
  Mesa's (`mesa-libOpenCL` on Fedora) works as well and is as fast, but only finds an AMD card with the environment variable `RUSTICL_ENABLE=radeonsi`.
- **In the menu of programs:** *Help › Add to the menu of programs* on Linux. Do it again if you move the program.
- **Macs with an Intel processor** need Python 3.11 to 3.13, the last that numba was made for there.
- To see whether everything works: `.venv/bin/python -m pytest tests/test_gpu.py tests/test_gpu_film.py`. These compare the card with the CPU, and are
  skipped if no card is found.

### macOS: opening RAWs faster

The `rawpy` package for macOS works on one processor core only. For Fujifilm X-Trans RAWs filmsim does the slowest part itself, on all cores.
*Edit › Preferences… › Performance* can switch that off.

What is left, unpacking the file, and RAWs from other cameras can be made faster too. This is optional: build `rawpy` with Homebrew's LibRaw, which uses all cores, after installing filmsim as above:

```sh
brew install libraw pkgconf
RAWPY_USE_SYSTEM_LIBRAW=1 .venv/bin/python -m pip install --force-reinstall --no-deps --no-cache-dir --no-binary rawpy rawpy
```

This hasn't been tried on a Mac yet. To see whether it worked, this should print a line with `libraw_r`, in Homebrew's folder:

```sh
otool -L .venv/lib/python3*/site-packages/rawpy/_rawpy*.so | grep -i "opt/libraw"
```

- Sigma's `.x3f` files can't be opened with Homebrew's LibRaw.
- If RAWs stop opening after `brew upgrade`, run the second command again.
- To go back: `.venv/bin/python -m pip install --force-reinstall --no-deps --only-binary rawpy rawpy`

## If something goes wrong

*DLL load failed while importing QtCore*, when run from source: the Python is an older one from Anaconda, whose Microsoft runtime is too old for Qt.
Make `.venv` again with Python from python.org.

*Help › Open log folder* shows `filmsim.log`, which holds errors and crashes. Send it with a report. It can contain the names and folders of your photos.
*Help › About filmsim* shows the version, and so do `filmsim-gui --version` and `filmsim --version`.

## The graphics card

Nothing to set up on Windows: OpenCL comes with the normal driver. *Edit › Preferences…* shows which card was found, and can switch it off.

- Before a card is used, it has to draw a few pixels like the CPU does. If it doesn't, the CPU takes over.
- With more than one card, the environment variable `FILMSIM_GPU_DEVICE` picks one by a part of its name, e.g. `FILMSIM_GPU_DEVICE=Radeon`.
- Tried so far: NVIDIA RTX 3090, AMD Radeon RX 6800 XT and RX 7800 XT (Linux) and Apple M4 Pro (macOS 27). Not yet: Intel.

## Making a package for Windows, macOS or Linux

```sh
python tools/package.py
```

It makes the package for the system it runs on, from the files as they are, committed or not, in about two minutes. It needs Python 3.11 to 3.15 and the internet.
On Linux it also needs `objdump`, Python's shared library and the libraries of Qt, see the [README](../README.md#linux) for the packages.
A package for another system can't be made. The workflow on GitHub makes all of them with every push, as `filmsim-Windows`, `filmsim-macOS`, `filmsim-macOS-Intel` and `filmsim-Linux` at the end of the run's page.

| System | Package | Start | Runs on |
|---|---|---|---|
| Windows | `filmsim-<version>-windows.zip` | `filmsim-gui.exe` | 64-bit Windows 10 and 11 |
| macOS | `filmsim-<version>-macos-arm64.zip`, for Intel `…-x86_64.zip` | `filmsim.app` | the macOS of the Python used, 14 at least |
| Linux | `filmsim-<version>-linux-x86_64.tar.gz` | `filmsim-gui` | the glibc of the computer it was made on, or newer |

- It renders a picture with the package and opens its window unseen, and stops if that fails. The package is put into a new folder in `dist/`.
- **None is signed.** macOS stops the program the first time, *If filmsim does not start.txt* in the package says how to allow it. Windows warns.
- **To pass a Mac package on,** it has to be made with a Python for older versions of macOS. Homebrew's is made for yours only. The script then gets another one through [uv](https://docs.astral.sh/uv/), if that is installed. Python from python.org works too.
- **For Macs with an Intel processor,** run it there, or on an Apple one with a Python for Intel, up to 3.13: `uv run --no-project --python cpython-3.13-macos-x86_64 python tools/package.py`
- The licences of all libraries in it are copied to `licenses/`. If a library from pip comes without one, it stops: add the text to `packaging/licenses` and to `OWN_TEXTS` in `tools/package.py`,
  or to `CONDA_TEXTS` if it comes with Anaconda's Python. On macOS and Linux it names libraries of the system whose licence it didn't find.

## Making a Windows release

Double-click `do-windows-release.cmd` in the project's folder, or run it in a terminal. It needs the installation from source with `.[dev]`, see above.

1. It stops if there are changes that aren't committed, or if the version in `pyproject.toml` is already released (it has a tag, here or on GitHub).
2. It runs ruff and all tests, and stops if one fails. `--skip-tests` leaves this out.
3. It makes the package from a clean copy of the commit, as above.

The zip, `filmsim-<version>-<commit>-windows.zip`, is put into a new folder in `dist/`. Nothing is uploaded or tagged. The version is in `pyproject.toml`.
The internet is needed for the parts the package is made of.
