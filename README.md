# filmsim

filmsim makes photos from camera RAW files look like they were shot on film. It simulates the film itself: light exposes the layers, the film is then developed, then scanned or printed. The grain and colours come from that.

| | |
|---|---|
| ![Velvia 100, E-6](docs/images/velvia-100.jpg)<br>Velvia 100, E-6 | ![Ektachrome 100D, E-6, underexposed](docs/images/ektachrome-100d.jpg)<br>Ektachrome 100D, E-6, underexposed |
| ![Kodachrome 25, K-14](docs/images/kodachrome-25.jpg)<br>Kodachrome 25, K-14 | ![Ferrania P30, XTOL](docs/images/ferrania-p30.jpg)<br>Ferrania P30, XTOL |
| ![Agfapan APX 25, Rodinal 1+25](docs/images/agfapan-apx-25.jpg)<br>Agfapan APX 25, Rodinal 1+25 | ![Daguerreotype, mercury vapour](docs/images/daguerreotype.jpg)<br>Daguerreotype, mercury vapour |

For more example photographs at 40MP, see [https://photo.dumpster.studio/album/_filmsim](https://photo.dumpster.studio/album/_filmsim)

- Over 100 colour negative, slide, B&W, instant and infrared films, most of them made from the makers' datasheets
- Scans, or prints on colour and B&W paper
- Push and cross-processing, and older processes such as tintype, cyanotype and Autochrome
- Small previews of your own photo on each film
- Every part of a film can be edited, and saved as your own
- Opens camera RAW files, TIFF, PNG and JPEG
- Batch export to JPEG, PNG and TIFF
- Windows, macOS and Linux, with a dark and a light theme

The film presets are unofficial approximations. Film names belong to their makers, who have nothing to do with this project.

## The window

The photos in these screenshots are the examples above, opened as JPEGs.

**Photo** is for one picture. Films are on the left, adjustments on the right.

![The Photo page: film list with small previews, a picture on Portra 400, histogram and adjustments](docs/images/window-photo.jpg)

*Before/after* puts a divider on the picture, here with Tri-X 400 on the right of it.

![The same picture with the before/after divider, in colour on the left and on Tri-X 400 on the right](docs/images/window-before-after.jpg)

**Shoot** gives many photos a preset and exports them, each with its own settings.

![The Shoot page: a list of five exported photos, with the preset and export settings beside it](docs/images/window-shoot.jpg)

**Stock** changes the film itself, layer by layer.

![The Stock page: the layers of Portra 400 in the order that light meets them, and the settings of one layer](docs/images/window-stock.jpg)

## Install

**Windows:** Download the latest version from [Releases](https://github.com/Jordach/filmsim/releases), unzip it and start `filmsim-gui.exe`. If Windows SmartScreen warns about an unknown publisher, choose *More info*, then *Run anyway*. Version 0.3.1 still has the older window. For the one shown above, use one of the ways below.

**macOS and Linux:** There is no download under Releases yet. Run filmsim from source, or build the program yourself.

### Run from source

This needs Python 3.11 to 3.15, for example from [python.org](https://www.python.org/downloads/). Macs with an Intel processor need 3.11 to 3.13. Download the source with *Code › Download ZIP* on the project's GitHub page and unzip it, or clone the repository. Then open a terminal in its folder.

Windows:

```sh
py -3.15 -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\filmsim-gui
```

macOS and Linux, with the version of Python that you have:

```sh
python3.15 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/filmsim-gui
```

The first pictures take up to a minute, because parts of the program are compiled for your processor. This happens once.

A graphics card makes filmsim faster, but isn't needed. NVIDIA, AMD and Apple cards have been tried so far. [docs/install.md](docs/install.md) has more on graphics cards, and on what to do if something goes wrong.

## Build the program yourself

One script builds a program that runs without Python. It builds for the system that it runs on, so run it on Windows for Windows, and so on. You need the same Python and source folder as above, and an internet connection. You don't need to install filmsim first.

The build takes a few minutes. The script then renders a picture with the new program and opens its window unseen, to check that it works. The result is in a new folder inside `dist`, ready to use in `filmsim` and packed to pass on.

### Windows

1. Install Python 3.15 (64-bit) from [python.org](https://www.python.org/downloads/windows/).
2. Open the source folder, click in its address bar, type `cmd` and press Enter.
3. Run:

   ```sh
   py -3.15 tools\package.py
   ```

4. Open the new folder in `dist`, then `filmsim`, and start `filmsim-gui.exe`.

To pass it on, use `filmsim-<version>-windows.zip`.

### macOS

1. Install Python 3.15 from [python.org](https://www.python.org/downloads/macos/). On a Mac with an Intel processor, take 3.13.
2. Open Terminal, type `cd` and a space, drag the source folder into the window and press Return.
3. Run this, with `python3.13` on an Intel Mac:

   ```sh
   python3.15 tools/package.py
   ```

4. Open the new folder in `dist`, then `filmsim`, and drag `filmsim.app` into Applications.

To pass it on, use `filmsim-<version>-macos-arm64.zip`, or `…-x86_64.zip` from an Intel Mac. It needs macOS 14 or newer. The program isn't signed, so a Mac that downloads it stops it the first time. To allow it, open *System Settings › Privacy & Security* and click *Open Anyway*.

### Linux

1. Install what the build needs. On Ubuntu 24.04 or newer:

   ```sh
   sudo apt install python3-venv python3-dev binutils libglib2.0-0 libegl1 libgl1 libopengl0 \
     libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 \
     libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1
   ```

   Other distributions have the same packages under similar names.

2. Open a terminal in the source folder and run:

   ```sh
   python3 tools/package.py
   ```

3. Open the new folder in `dist`, then `filmsim`, and start `filmsim-gui`. *Help › Add to the menu of programs* puts it in the menu.

To pass it on, use `filmsim-<version>-linux-<processor>.tar.gz`. It runs on systems with the same glibc as yours or a newer one.

[docs/install.md](docs/install.md#making-a-package-for-windows-macos-or-linux) has the details, such as signing, licences and building for Intel on an Apple processor.

## Use

1. Click *Open folder…* in the middle of the window, which shows the RAW files in it. Then double-click a photo at the bottom.
2. Double-click a film on the left. Its usual development is chosen with it. You can change that under *Film process* on the right.
3. Adjust exposure and tone in the panel on the right.
4. Click *Export* at the top right.

filmsim never changes your photos. It saves the settings in a sidecar file beside each photo, as darktable does: those of `photo.RAF` are in `photo.RAF.rdv`.

There is also a command line program, `filmsim`. `filmsim --help` lists its commands.

## More

- [Where each preset's data comes from](docs/preset-sources.md)
- [Working on the code](docs/development.md)
- [Design decisions](docs/decisions.md)
- [Known limits](docs/limits.md)

## Licence

[MIT](LICENSE)
