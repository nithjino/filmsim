# filmsim

filmsim makes photos from camera RAW files look like they were shot on film. It simulates the film itself: light exposes the layers, the film is then developed, then scanned or printed. The grain and colours come from that.

| | |
|---|---|
| ![Velvia 100, E-6](docs/images/velvia-100.jpg)<br>Velvia 100, E-6 | ![Ektachrome 100D, E-6, underexposed](docs/images/ektachrome-100d.jpg)<br>Ektachrome 100D, E-6, underexposed |
| ![Kodachrome 25, K-14](docs/images/kodachrome-25.jpg)<br>Kodachrome 25, K-14 | ![Ferrania P30, XTOL](docs/images/ferrania-p30.jpg)<br>Ferrania P30, XTOL |
| ![Agfapan APX 25, Rodinal 1+25](docs/images/agfapan-apx-25.jpg)<br>Agfapan APX 25, Rodinal 1+25 | ![Daguerreotype, mercury vapour](docs/images/daguerreotype.jpg)<br>Daguerreotype, mercury vapour |

For more example photographs at 40MP, see [https://photo.dumpster.studio/album/_filmsim](https://photo.dumpster.studio/album/_filmsim)

- Over 100 colour negative, slide and B&W films, most of them made from the makers' datasheets
- Scans, or prints on colour and B&W paper
- Push and cross-processing, and older processes such as tintype and cyanotype
- Every part of a film can be edited, and saved as your own
- Batch export to JPEG, PNG and TIFF

The film presets are unofficial approximations. Film names belong to their makers, who have nothing to do with this project.

## Install

**Windows:** Go to [Releases](https://github.com/Jordach/filmsim/releases) and download the latest version, then unzip the package and start `filmsim-gui.exe`. Windows SmartScreen might complain, so just tell it to continue.

**From source**, with Python 3.11 to 3.15 from python.org:

Windows:

```sh
py -3.15 -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\filmsim-gui
```

Linux, macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/filmsim-gui
```

[docs/install.md](docs/install.md) has more, also for Linux and macOS.

**As a program of its own** for Windows, macOS or Linux: `python tools/package.py` makes one for the system it runs on, see [docs/install.md](docs/install.md).

A graphics card makes it faster, but isn't needed. NVIDIA, AMD and Apple cards have been tried so far.

## Use

1. *Open folder…* in the middle of the window, then double-click a photo at the bottom.
2. Double-click a film on the left. The small previews show your photo on each film. The matching development is chosen with it, and can be changed at the top right.
3. Adjust exposure and tone in the panel on the right.
4. *Export*, at the top right.

The buttons at the top change what you work on: *Photo* for one picture, *Shoot* to give many photos a preset and export them, *Stock* to change the film itself, layer by layer.

The filmsim editor makes non destructive based edits using sidecar files, the same way as darktable. The settings of an example, `photo.RAW` are saved beside it, as `photo.RAW.rdv`.

There is also a command line program, see `filmsim --help`.

## More

- [Where each preset's data comes from](docs/preset-sources.md)
- [Working on the code](docs/development.md)
- [Design decisions](docs/decisions.md)
- [Known limits](docs/limits.md)

## Licence

[MIT](LICENSE)
