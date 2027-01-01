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

## The window

This branch keeps the window as it was before the redesign. The screenshots are from macOS, with the dark theme. The photos in them are the examples above, opened as JPEGs.

**Input** has the white balance, exposure, noise and lens settings. Presets, the histogram and the images stay in view on every tab.

![The Input tab: preset list and histogram on the left, a picture on Portra 400 in the middle, input settings on the right](docs/images/window-input.jpg)

**Stock** changes the film itself, layer by layer.

![The Stock tab: the layers of Portra 400 in the order that light meets them, and the settings of one layer](docs/images/window-stock.jpg)

**Development**

![The Development tab: push and pull, time, contrast, developer and settings for each layer](docs/images/window-development.jpg)

**Output**

![The Output tab: scan or print, with the black, white and gamma of each channel](docs/images/window-output.jpg)

**Render**

![The Render tab: preview scale, grain, seed and export](docs/images/window-render.jpg)

*Before/after* puts a divider on the picture, here with Tri-X 400 on the right of it.

![The same picture with the before/after divider, in colour on the left and on Tri-X 400 on the right](docs/images/window-before-after.jpg)

*File > Batch…* opens a window of its own.

![The batch window: a list of six images, a preset to give them and the export settings](docs/images/window-batch.jpg)

## Install

**Windows:** Go to [Releases](https://github.com/Jordach/filmsim/releases) and download the latest version, then unzip the package and start `filmsim-gui.exe`. Windows SmartScreen might complain, so just tell it to continue.

**From source**, with Python 3.11 to 3.15 from python.org:

Windows:

```sh
py -3.15 -m venv .venv
.venv\bin\python -m pip install -e .
.venv\bin\filmsim-gui
```

Linux, macOS:

```sh
py -3.15 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/filmsim-gui
```

[docs/install.md](docs/install.md) has more, also for Linux and macOS.

A graphics card makes it faster, but isn't needed. NVIDIA, AMD and Apple cards have been tried so far.

## Use

1. *File > Open folder...* or, then double-click a photo at the bottom.
2. Double-click a film stock on the left, and switch to the developer tab of the picker that matches the stock.
3. Adjust film stock and developer settings on the right panel, exposure control is on the Input tab of the right hand panel.
4. *File > Export*, or *File > Batch…* for many photos.

The filmsim editor makes non destructive based edits using sidecar files, the same way as darktable. The settings of an example, `photo.RAW` are saved beside it, as `photo.RAW.rdv`.

There is also a command line program, see `filmsim --help`.

## More

- [Where each preset's data comes from](docs/preset-sources.md)
- [Working on the code](docs/development.md)
- [Design decisions](docs/decisions.md)

## Licence

[MIT](LICENSE)
