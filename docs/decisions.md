# Decisions log

## Start here (state on 2026-12-24)

This section is the current picture: update it when something here changes. The rest of
the file is the history, by phase. Where they disagree, this section wins.

### Where the project is

- **Phases 1–3 are done** against the brief and merged: presets and GUI, B&W film, colour
  negative. D7 (published development curves), D9 (batch) and D10 (white balance) are built. The colour
  pass (D8 with D1–D3) is built. Made from datasheets: twelve B&W stocks with seven developers, and
  six colour negatives (Portra 400 and 160, Ektar 100, Gold 200, Superia X-TRA 400, Pro 400H).
- **Phase 4 is built** (2026-12-22): colour reversal (`e6-standard`, Velvia 50 and 100, Provia 100F), then printing: RA-4 paper
  (Endura Premier) and variable-contrast B&W paper (Multigrade IV RC), both from datasheets.
- **Tungsten film** (2026-12-22): Vision3 500T with `ecn2-standard`, and CineStill 800T made from it. Vision3 250D (daylight) since 2026-12-23.
- **Vintage processes and experimental stocks** (2026-12-23): daguerreotype, tintype, cyanotype, salt print; five experiments.
- **Preset groups, passthrough and Kodachrome 25, 64 and 200** (2026-12-23), see below.
- **Phase 5 is complete** (2026-12-23): batch export (D9), tiled full-size rendering, Monte Carlo grain on the GPU; see below. Plugin or host
  integration was optional and nobody has asked for it.
- **Phase 6 is built** (2026-12-23): cross-processing, slides printed straight onto paper, paper negatives, Crystal Archive, three more upsampling methods, the masked Kodachrome; see below.
  Closed by the user: what is left waits for data and goes to the correctness phase (To do).
- **Portra 800, Astia 100F, FP4 Plus and six Polaroid presets** (2026-12-23), see below.
- **The rest of the library: 26 more stock presets** (2026-12-23), see below.
- **Four intermediate films from Kodak** (2026-12-25), see below.
- **Eight more experimental stocks** (2026-12-25), B&W Ektachrome and B&W Kodachrome among them, see below.
- **Autochrome** (2026-12-25): the engine can simulate a colour screen (`Stock.screen`), see below. The user sees it as the last of the vintage and experimental stocks.
- **Ferrania P30, P33 and Orto** (2026-12-25), from two private tests, see below.
- **Six more Fujifilm films** (2026-12-26): Fujicolor 100 (Industrial 100), Natura 1600, Nexia 400, Nexia Zoom Master 800, Fujichrome 100ix and Neopan Ortho, see below.
- **Tags on the films, and a filter for them** (user, 2026-12-26), see below.
- **Three neutral films** (user, 2026-12-26): `generic-pan-debias-100`, `generic-debias-100` and `generic-debias-slide-100`, see below.
- **Wolfen NC500** (user, 2026-12-26), from a sheet that has only tone curves, see below.
- **21 films from Agfa's sheets** (user, 2026-12-26): Agfacolor, Vista, Ultra, RSX II, Agfapan APX, Scala and three Rollei films, see below.
- **Seven more Wolfen films** (user, 2026-12-27): UN54 (also as a slide), NP100, P400, DN21, DP31, TF12 and NC400, see below.
- **Kentmere Pan 100, 200 and 400, Kentmere VC Select paper and Harman Phoenix II** (user, 2026-12-30), from sheets that have hardly a chart, see below.
- **The test chart has a ColorChecker** (user, 2026-12-31): 3240 × 2160 px instead of 2160 × 1440, still 36 × 24 mm. The 24 patches are the nominal sRGB values; the step wedge, hue sweep, ramp and five stronger colours are around it.
- **Phase 7, first part, is built** (2026-12-24): paper editor on the Output tab, thumbnails, problems window, preset search, shortcuts, film and development variation; see below.
- **Phase 8, simulation correctness, is built, infrared film included** (2026-12-24): a research log, then the engine corrected against it; see "Phase 8" at the end of this section.
- **This file wins over the brief** where they differ. The brief is the original plan and is
  not updated.

### How to work on it

- Work in a new git worktree on a branch from `master`. The user merges into `master`
  themselves; there is no remote.
- Use the main checkout's `.venv`, with `PYTHONPATH=src` set in the worktree: the installed
  package points at the main checkout, so without it the wrong code is tested.
- After a schema change run `python -m filmsim.cli schema export` (a test checks it). After
  changing a built-in preset, change `tools/make_builtin_presets.py` too if it is made there.
- The tests take about 35 s when these groups run at the same time: `tests/test_sim.py`;
  `tests/test_gui.py`; `tests/test_window.py`; `tests/test_colour.py tests/test_input_optics.py`;
  `tests/test_sidecar.py`; `tests/test_batch.py tests/test_white_balance.py tests/test_published.py`; `tests/test_film_stocks.py`; `tests/test_reversal.py`; `tests/test_printing.py`; `tests/test_gpu.py tests/test_gpu_film.py`; everything else. Then `ruff check src tests tools`.
- Test RAFs are in the folder named in `CLAUDE.md`. Opening an image writes a sidecar beside
  it, so copy a RAF to a temporary folder first.

### Rules the user has set

- **No fake softness.** No Gaussian "retro" blur and no invented scanner flaws. Softness
  that comes from the film itself (dye clouds, layer MTF, halation) is wanted.
- **Images stand alone.** An `.rdv` sidecar holds every setting and copies of its presets.
  Anything new that affects the result must be stored in it.
- **Opening an image never asks anything.** The usual job is a batch under one preset,
  then exposure and contrast per image.
- **"Before" shows only the exposure offset.**
- **Factory presets are read-only.**
- When physics is unclear, leave a TODO and ask. Never show placeholder output as simulation.

### To do

- **JPEG exports should keep the RAW's metadata** (user, 2026-12-27), for a later release: camera, lens, exposure and date. Now they have none.
- **After the release** (user, 2026-12-27): a guide to each tab (Input, Stock, Development, Output, Render), filled out over time, and a Claude skill for other people.
  The long README had notes on the window to start from: `git show 5042675:README.md`.
- **Faster previews and exports**: ranked list in `reports/Render and export speed options.md`. Built: the quick gains, faster Monte Carlo grain as a preference, and keeping the developed film, see below.
  Most people edit at 0.5 with the picture fitted to the window (user, 2026-12-24), so rendering only the visible part is not a priority. Colour development is compiled now. No quick draft while
  a slider moves: not needed since the analytic render is on the card (user, 2026-12-24). Whole renders do follow it, if they are quick (user, 2027-01-01).
- **Phase 7, UI and UX polish**: the first part is built, see below. More as the user finds it.
- **B&W films of ISO 400 stay as grainy as they are** (user, 2026-12-24): HP5+ is naturally chunky however well it is exposed and developed.
- **Infrared, what is left** (skipped for now, user, 2026-12-24)**:** a brush to mark what is
  foliage, and a test against real pairs of colour and infrared pictures. RAWs from converted cameras do hold infrared: mixed into R, G and B, or nearly alone behind a 720 or
  850 nm filter. Such a RAW could expose the infrared films directly, instead of the estimate.
- **Ilford's spectrograms:** SFX 200's only fits its own filter factors when it is *not* divided by the 2850 K lamp. HP5 Plus, FP4 Plus, Pan F Plus and Delta 3200 are divided.
  A No. 25 filter then costs 3.5 to 4.3 stops, undivided 2.1 to 2.9; Kodak's absolute charts give 3.4. Neither is clearly right, so they were left alone.
- **Archive of datasheets** (found by the user, 2026-12-23): [juneleung/filmdoc](https://github.com/juneleung/juneleung.github.io/tree/master/filmdoc), 154 PDFs, Kodak motion picture, Fujifilm and Polaroid.
  The sheets are the makers' copyright: trace points, never commit the PDFs. These were opened by a script, which looked for the charts' names and vector drawing; nobody has looked at the charts yet.
  - *Used* (2026-12-23): the films in "The rest of the library" below.
  - *Cinema print film Vision 2383* (`Kodak/Print/2383_ti2397.pdf`), vector, all charts: would give the look of a projected cinema print from Vision3 stocks. A new kind of output, not only a preset.
  - *For checking what we have:* Vision3 200T is the film in ECN-2 Module 8 (density against time and temperature), so the push model can be checked with it.
  - *Not made, because a close relative is in the library:* EXR 50D (5245), Vision2 500T (5218), 5230 500T, 5274 (a scan), Plus-X 5231, Provia 400F, and most Polaroids (72, 59, 559, 809, P100, Studio, 804).
    None of the Polaroid sheets has dye spectra. SX-70 Time-Zero, 611 and 689 have no charts.
  - *Not in it:* Portra, infrared films, Ilfochrome, still-photo papers.
- **Agfa, what is left:** CP30, a print film (its sheet is there; it needs a kind of output that the app doesn't have, like Kodak 2383), and Agfaortho 25 (its sheet isn't in `datasheets/`; [a copy](https://www.bonavolta.ch/hobby/files/AgfaOrtho25.pdf)).
- **XP2 Super**: its sheet has a tone curve and a spectrogram, but it is a B&W film whose image is dye. The engine takes any film with dye for a colour film, so this needs a change there first.
- **Left from Phase 6**, for the correctness phase, each waiting for data that we don't have:
  - *Print optics:* halation in the paper, a paper MTF from a sheet and the enlarger's lens are left out, because no sheet has figures and invented
    softness is against the rules. (The paper's `optics.mtf` switch works, with the derived curve.)
  - *CineStill 800T in C-41* uses the tones Kodak published for ECN-2; there are no measurements of the difference.
    Kodak's ECN-2 Modules 7 and 7A (added by the user) confirm the process (3 min at 41.1 °C) and the layer order, but have no curves.
    Module 8 (added by the user) charts densities against developer time (2:20 to 3:40) and temperature (102 to 110 °F),
    but only for Vision3 200T (5213) and two intermediate films, and calls itself "qualitative, not quantitative". 40 s more gives about +0.25 D in the high,
    +0.18 in the middle and +0.07 in the low densities. Good for checking how pushing behaves; it says nothing about C-41. 7A covers newer Vision3 without remjet, with an antihalation undercoat.
  - *Ilfochrome* and *a fibre paper* would need their sheets, *Crystal Archive's own contrast* a tone curve.
- Films that need sheets or models we don't have: see the table of planned stocks.

### Settled or built since

- **Speed and memory, second round** (user, 2027-01-01). 40 MP RAF, M5, seconds before → after. The pictures are the same bit for bit, except that denoise moves a pixel by at most 0.0000005 of the range.
  - *A RAW is unpacked once* (`RawSource._opened`): opening it read the file for its metadata, and again to decode it. Opening 2.7 → 1.9.
  - *Denoise, tone and highlight reconstruction* use all threads, and the numbers of a whole picture are no longer held several times over.
    At full size: denoise 4.7 → 1.0 and 6.7 → 2.6 GB at most, "extend" 4.2 → 1.5 and 9.7 → 3.3 GB, tone 0.46 → 0.16. With denoise on, an exposure edit shows after 0.7 instead of 1.7.
  - *The reconstruction works on lists of the clipped pixels.* `fill` returns values for those alone, as the rest of the picture stays as it is.
  - *The preset lists are only filled again when something in them changed* (`refresh_if_changed`). That was 8 of the 12 ms that the window stood still for each step of a slider, now 4.
    It notices an edit by the new data object an entry gets, so code that changes a listed preset's data in place has to call `refresh` itself.
  - *The preview keeps only its 8-bit picture* for the clipping overlay, 120 MB less.
  - *The preview follows a slider while it moves* (user, 2027-01-01), with whole renders, no drafts. A render that is running is finished and shown, then the next one starts from the latest settings.
    Only if the last preview took less than a second (`LIVE_S`): the last picture can come later by as much. Slower ones still wait until the slider rests for 150 ms.
    Dragging for 3 s on the M5's card at 0.5 shows 4 pictures with Portra 400 and 11 with Tri-X.
  - *PNGs are packed on all threads* (user, 2027-01-01; `export._png`, `fast.png_rows`), in pieces of 1 MB that refer to the one before. 40 MP at the usual compression on the M5: in colour 1.6 → 0.5, in B&W 1.1 → 0.75, and the files are a little smaller. The pixels are the same.
  - *Linux,* Ryzen 7 5800X with 16 threads and a Radeon RX 7700/7800 XT, busy with a video conversion meanwhile: denoise at half size 2.4 → 0.6, "extend" 2.5 → 0.7, tone 0.3 → 0.15, opening 2.9 → 2.8
    (LibRaw unpacks on all threads there, so unpacking twice cost little), PNG in colour 3.5 → 0.6, in B&W 2.6 → 0.9. With 10 GB of memory free, denoise and "extend" at full size took about 50 s, now 3.
    A step of a slider holds the window up for 11 ms instead of 23, and dragging shows 4 to 5 pictures a second with Tri-X. While the computer was busier, previews took over a second and only came after the drag.
  - *Thumbnails are read by Pillow, not by Qt,* see "The program could freeze" in `docs/limits.md`. No Qt class that reads from a buffer made in Python may be used outside the main thread.
- **Fixes after an audit of the code** (user, 2027-01-01). What was wrong is in `docs/limits.md` under "Solved".
  - The placeholder renderer and its red badge are gone. The checks of the presets already stop everything that it was for: `select_renderer` raises an error if one gets past them.
  - JPEGs and PNGs are converted to sRGB by their colour profile. Pillow can only convert 8 bits per colour, so TIFFs with more are converted by Qt (since 2027-01-01, see "The limits, second round").
  - Nothing in a preset file may stop the program. What can't be read is listed as broken, and a value of the wrong kind is an error of that preset alone.
  - GitHub Actions runs the tests on macOS too.
- **Work on the known limits** (user, 2026-12-31). What stays open is in `docs/limits.md`.
  - The groups of the preset lists close with a click on their heading or with the left and right arrow keys, and all at once from the right-click menu. All are open at first, and the program remembers the closed ones.
    A search or a filter lists every match, also those in closed groups. A closed group says "In use" if what is in use is in it.
  - The film list's *Tags* menu also has the processes that come with a film (`tags.PROCESSES`). They aren't tags, so they don't appear in the menu that gives a film its tags.
  - If the development isn't one of the film's own, *Basic* shows a button with the film's own. Crossing film and development stays possible, so nothing changes by itself.
  - An unreadable photo is tried again when the window becomes the active one.
  - Every control has a name for screen readers, and a test checks that. A field is called by its label and unit, since Qt calls a list by its value otherwise.
- **Dark look and three modes** (user, 2026-12-31), the second part of `reports/Interface redesign.md`. The look is the sketch called "The usual".
  - *Photo*: presets, picture, histogram above the adjustments, thumbnails. *Shoot*: the former batch window as a page of the main window. *Stock*: the film's layers in a wide panel, without the preset list.
    Each mode keeps its own arrangement of the panels, and the program starts in Photo. Changing modes changes neither the settings nor where edits go.
  - Whatever needs a field or a picture brings its mode: a problem in a layer opens Stock, opening an image leaves Shoot. Images dropped on Shoot join its list.
    *Next image*, *Previous image* and *Export* are off in Shoot, which shows no picture. A running batch shows its progress in the status bar in every mode.
  - The choice of where edits go moved from the toolbar to below the settings it applies to. It isn't shown on the Input and Render tabs, as those settings always belong to the image.
  - Qt's Fusion style draws the controls on every system, with the colours in `theme.py`. Widgets take theirs from the palette (`theme.QUIET`, `ERROR`, `WARNING`), so they follow a change of theme. A test checks that all text has a contrast of 4.5:1.
  - The panel on the right needs 364 pixels instead of 560, and 560 only for layers. At 1280 pixels the picture gets 590 instead of 380.
  - The buttons above the picture have shorter names, *100%*, *200%* and *Clipping*. Their menu entries keep the long ones.
  - Return opens the selected thumbnail on macOS too.
- **The limits, second round** (user, 2027-01-01). What was solved is listed in [limits.md](limits.md). The choices:
  - *`imagecodecs` is a new dependency*, for packed TIFFs: `tifffile` needs it for LZW, JPEG and others, and Pillow reads 16-bit colour with 8 bits. The package only takes the kinds that TIFFs have (`packaging/hooks/hook-imagecodecs.py`).
  - *Profiles that are tables* go through Qt, which keeps decimal numbers and colours outside sRGB. Against the true colours of made-up profiles it is off by 0.0001 on average and 0.006 at most, on the 0 to 1 scale of sRGB.
    16-bit CMYK is worked out between the nodes of a table that Qt fills, as Qt only takes 8 bits there.
  - *LogLuv* (`io/logluv.py`) is our own, with the colour table from libtiff. Checked against files that libtiff wrote, which are in `tests/data`.
  - *Camera SSF with real cameras:* the measurements of six (Canon 5D Mark II, Nikon D700, D90 and D7000, Pentax K-5, Sony NEX-5N) and 24 measured colour patches. The spectra gave the camera's colours back, but for
    strong colours they went below zero and left layers of Portra 400 without light. Now they are fitted as those of Jakob and Hanika are, which can't happen: a layer's exposure is off by 0.16 stops on average and at most 0.64,
    Jakob and Hanika without the camera 0.15 and 1.04. So it helps with the worst colours only. Images that use it render differently now. No photo from one of these cameras was at hand. The data may not be bundled (CC BY-NC-SA).
  - *How long steps take* is kept in `config.json` (`pace`).
- **Labels that misled** (user, 2027-01-01), found by comparing the app's text with what the code does.
  - Passthrough's label says "the picture as it came in" only if no adjustment or scan setting changes it, otherwise "no film, your adjustments only".
  - With passthrough, the development can't be chosen and isn't named below the picture, as it has no effect.
  - A fold says "In use" only for values that have an effect: a colour temperature counts only with the white balance mode *Temperature*.
  - The undo list names a setting by its label ("Set Brightness"), with its layer or colour channel, not by its name in the files.
  - *Shoot* is the only name of that page, *Save as preset* the only one of saving changes as presets. *Reset film* says that it leaves the photo's adjustments alone.
- **All known limits are written down in `docs/limits.md`** (user, 2026-12-31), also those only mentioned in a conversation.
- **Nothing waits for another loop on macOS** (user, 2027-01-01; `parallel.njit`). Without OpenMP or TBB, numba uses a scheduler that ends the program when two threads run parallel loops at once, for example a preview during an export.
  So each loop is compiled twice, for all threads and for one. The second is used there when another loop is running, and inside the threads of `parallel.each`. On Macs with Apple's processors both give the same picture, tests compare them.
  On Linux with an x86 processor they differed by up to 0.00004, so where two loops can run at once only the first is used.
  Monte Carlo grain is shared out tile by tile over threads of its own, which can take minutes, and the system divides the processor between them and a preview. Until then loops took turns, and OpenMP from Homebrew was faster.
- **A film brings its own development** (user, 2026-12-31), the first of its `developers`, in the same undo step. The present one stays if the new film lists it too, or if it was chosen by hand, which is when the previous film doesn't list it:
  push processing and cross-processing stay. It was left alone before, so a slide film came out cross-processed after a negative film. The small previews show the same. Files and session presets are not changed.
- **Film list, folds, start page and Shoot's thumbnails** (user, 2026-12-31), the rest of `reports/Interface redesign.md`.
  - *The preset list shows names,* with the speed at the right and a check mark for what is in use. Ids stay in the tooltip and the search, and files still refer to presets by id. The same names are in the drop-down lists.
    Below the list is what is known of the selected preset, with *Use* or *Reset* and *Edit in Stock*. This replaces the padlocks and the developers behind each name.
  - *Using a film again no longer resets it.* A double click too many dropped edits. *Reset* does it now, in the same place as *Use*. Picking the same entry in a drop-down list still resets.
  - *Small previews* (`gui/film_pictures.py`): the open photo on each film in view, 144 pixels wide, made one by one while the preview is idle. They use the settings that choosing the film would give (`Document.with_film`), with its
    own development. They are kept by everything that decides them, up to 1000 pictures, so going back to a photo or a film shows them at once. *Previews* above the list turns them off, which also gives low rows.
  - *The Input tab is called Basic.* Film process, exposure and tone are always in view, the three pickers are together below them. More tone, white balance, lens, noise and spectrum fold away; a closed one says "In use" if something in it isn't as in a new session.
    This replaces the picker beside the exposure offset. Development and output can also be chosen here, which repeats the first line of their tabs.
  - *Labels start with a capital* and choices are words: "As shot", not `as_shot`. The files keep their names.
  - *A start page* instead of the test chart, which is one of its buttons. The chart is still rendered behind it, so that the first photo finds the film ready. Stock shows the chart when no photo is open.
  - *An unreadable photo* leaves the picture empty, with the reason. The chart in its place passed for the photo.
  - *Shoot* has thumbnails and counts: photos, adjusted, done, skipped, failed. The thumbnail strip says how many it has read.
- **Feedback below the picture** (user, 2026-12-31), the first part of `reports/Interface redesign.md`, in the old layout. This replaces the preview state in the status bar.
  - A caption says what the picture is: "Up to date" with image, film, development and output, or during a render the film still on screen and the one that is coming. *Refresh preview* is there too.
  - Previews report their steps like exports (`CancelToken`), with a progress bar after a quarter of a second. Opening a file can't tell how far it is, so the bar only moves there.
  - Opening another image takes the last picture and its histogram away at once and stops its render. Changing settings of the same image keeps the picture until the next one is ready.
  - The red placeholder badge needs a picture: it used to show in the empty window at launch.
- **Edit as temperature is always visible** (user, 2026-12-30), and greyed out while there is no filter to convert, so that the panel doesn't move.
- **Low rows in the preset list** (user, 2026-12-30): Qt 6.12 makes them 30 pixels high, a delegate keeps the 18 they had.
- **Python 3.15 and PySide6 6.12** (user, 2026-12-30). Python 3.11 to 3.15 are allowed, 3.15 from python.org is the one used and tested. PySide6 is `>=6.12,<6.13`.
  Anaconda's Python 3.13.5 no longer works: its Microsoft runtime (14.42) is too old for PySide6 6.10 and newer. This replaces the Phase 1 decisions on Anaconda and on PySide6 below 6.10.
- **Show Clipping Pixels** (user, 2026-12-29), the new name of the button *Clipped* and its menu entry. Red (full white) and blue (full black) come only from
  the film picture, magenta only from the RAW's photosites. The before side of the split view used to mark what the exposure offset alone clipped, in the same red and blue; now it shows only magenta.
- **The README is short** (user, 2026-12-27): what it is, install, use. Since 2027-01-01 also screenshots of the window and how to build the program on each system (user). Not a manual. What developers need is in `docs/development.md`.
- **Release preparation** (user, 2026-12-27): the Windows package has the licence of every library in `licenses/`; `filmsim.log` in the user's data folder holds errors and crashes (`log.py`);
  `--version` in both programs, a Help menu with the log folder and the version, which in the package includes the commit.
  The package also has the source code, the library versions it was tested with and a guide to run it with Python, as a last resort. Python has to be below 3.16, because of the PySide6 cap.
- **The exposure offset slider goes to ±10 EV** (user, 2026-12-26), it was ±5: some films take a great deal of light, 5 stops are too few for an underexposed RAW, and gamma flattens fine contrast.
  Typing a number still goes to ±12.
- **Highlights and shadows sliders** (user, 2026-12-26), under tone on the Input tab (`input.tone.highlights`, `input.tone.shadows`), as on Fujifilm cameras: -2 to +4 in steps of 0.5, 0 = unchanged,
  plus is harder (brighter highlights, darker shadows), minus is softer. They act before the film, after exposure, contrast and gamma, each on its own side of mid-grey, which stays fixed.
  Fujifilm publishes no curves, so the strength is our choice (`SIDE_STEP` in `sim/tone.py`): white moves -0.5 stop at -2 and +1.1 stops at +4. The camera bends a finished picture between fixed
  black and white; here the scene is changed and the film's own shoulder and toe follow, so the numbers don't match a camera JPEG exactly.
- **Pick darkest, middle and brightest** (user, 2026-12-28), three buttons on the Input tab: *Pick middle exposure* above the exposure offset, the other two in the tone box, as they set tone (user, 2026-12-29). Click a spot in the picture:
  - *Middle* sets the exposure offset so that the spot becomes mid-grey (0.18), *brightest* sets highlights so that it becomes white (1.0), *darkest* sets shadows so that it lands 6 stops under mid-grey.
    Highlights and shadows leave mid-grey alone, so the pickers don't undo each other. Which setting each one uses, and the 6 stops (`BLACK_STOPS` in `sim/tone.py`), are Claude's choice.
  - They measure the input, as the neutral picker does, after white balance and lens correction. Contrast, gamma and brightness are allowed for. The film's own curve is not: a slide shows mid-grey darker.
  - While one of the three or *Pick neutral* waits for a click, the preview shows the image without exposure offset, tone and film (user, 2026-12-29). Lens correction stays, so that nothing moves.
    Darkest, middle and brightest keep the white balance changes, *Pick neutral* shows the RAW without them (user, 2026-12-29).
    After the click, or when cancelled, the film picture is back.
  - Picking the middle moves everything, so darkest and brightest spots picked before on the same image are set again, unless the slider was changed since. The spots are not stored in the sidecar, only the settings are.
  - Highlights and shadows only go from -2 to +4. If that is not enough, the slider stops at its end and the status bar says so.
- **Neutral ("debias") films** (user's request, built 2026-12-26, `tools/make_debias_stocks.py`): ordinary grain and development, with the RAW's own colours and tones.
  `generic-pan-debias-100` for any B&W negative developer, `generic-debias-100` for C-41, `generic-debias-slide-100` for E-6.

  | Film | Tones, stops off the input | Mean ΔE: ColorChecker / two RAFs | RMS granularity |
  |---|---|---|---|
  | `generic-pan-debias-100` | 0.06, from 6 under to 3 over mid-grey | 0.6 / 0.1–0.2 (against luminance) | 7.5 (D-76) |
  | `generic-debias-100` | 0.04, from 6 under to 3 over | 1.2 / 0.3–0.6 | 5.0 |
  | `generic-debias-slide-100` | 0.05, from 5 under to 2 over, then white | 1.9 / 0.5–1.0 | 8.0 |

  For comparison, Portra 400: 6.6 / 7–8. The RAF figures leave out tones above the scan's shoulder, which rolls off highlights on negatives as with every film (display 243 comes out as 233).
  - *Colours:* layers that see red, green or blue alone would need negative sensitivities. The best single bands gave a mean ΔE of 4 and 14 on yellow. So the layers see mixtures, and a matrix on *light* separates them, as in a
    digital camera: new field `scan_profile.acts_on` (`density` as before, or `light`), in the CPU and OpenCL scans. The result hardly depends on the upsampling method, but `smooth` clamps vivid colours and is a little off there.
  - *The price* is grain in colour: the matrix makes red's noise about 1.8 times stronger, green's and blue's 1.1 to 1.2. A fifth of each sensitivity's negative part is cut off to keep it that low.
  - *Prints:* an enlarger has no such matrix, so `auto` prints these films from a scan. They then come within ΔE 1–1.5 of a passthrough print; what is left is the paper's look. `print.source: film` gives wrong colours.
  - *Rated 100, but not by the ISO rule:* straight shadows need a toe far below mid-grey, so `calibrate` reports ISO 2000 to 3000 for the negatives. They are metered at 100.
  - *Limits:* pushing gives C-41's usual colour cast. B&W reversal gives a flat, weak slide, because the pan film has a negative's contrast. Silver grain scans up to 6/255 too bright at full resolution, as with Acros.
  - The grain (granularity, sizes) is chosen, not measured.
- **Upsampling methods `smits`, `jakob_hanika` and `camera_ssf`** (built 2026-12-23, `sim/upsample.py`). `smooth` was the default until Phase 8. No field is marked "no preview" any more.
  - *The same for all:* greys are flat, so metering and neutral tones don't change, and exposure is proportional to the light, so exposure never shifts a colour. All are flat beyond 400 and 700 nm.
  - *Smits:* the seven spectra are solved for our light and observer, not taken from the paper's table, which is for other primaries.
  - *Jakob and Hanika:* fitted with the brightest channel at ½ and scaled, because their spectra depend on brightness. A table over the colours, within 0.0003 of a direct fit; about 1 s when first used.
  - *Seen on a RAF with a leaf against the light:* foliage is clearly greener with `jakob_hanika` than with `smooth`, which leans to yellow. Which one is right is for the correctness phase.
  - *Camera SSF:* a CSV with wavelength, red, green, blue, per unit of energy, in any scale. The curves are copied into the sidecar (`camera_ssf_curves`), so the image stands alone. RAWs only; otherwise
    `smooth` is used and the render and the checks say so. No camera data is bundled, and none was found for the user's Fujifilm cameras. Since tried with real measurements, see "The limits, second round".
    Colours outside sRGB are clipped at decoding, before this step, which limits what it can gain.
- **Polaroid films** (2026-12-23, `tools/make_instant_stocks.py`): 600, 669, 690, 667 and 55 (print and negative), from Polaroid's sheets. Prints are reversal film on paper: the dye that developed grains
  don't hold back moves to the paper.
  - *Assumed:* mid-grey at the box speed has a density of 0.75; Endura's dyes, because no sheet has any; granularity.
  - *A check:* the 55 negative, placed by the print's exposure, comes out at about ISO 20, close to its reputation.
  - The MTF is for the real print size, so there are three new film formats. Choosing one of these stocks sets its format (`film_format` in the stock, asked for by the user, 2026-12-25),
    in the same undo step. The next stock without a format of its own goes back to 135, unless the format was changed by hand. Sidecars made before keep their format.
    The vintage plates set their most usual size (user, 2026-12-25): sixth plate for the daguerreotype, carte-de-visite (new, 89 × 64 mm) for the tintype. See `reports/Standard sizes of vintage plates.md`.
  - **More film formats** (user, 2026-12-25): XPan, APS, 126, 127, 6×8, 6×12, 6×17, 5×7, cine, Instax, and the ninth, sixteenth and bon-ton plates. Sizes are the image area, not the nominal size.
    - *Half plate* was 140 × 114 and is now 140 × 108 mm (4¼ × 5½ in). Images saved before keep the old size, which shows as Custom.
    - *APS-H, -C and -P* are the frames of APS film, not the sensors. *Bon-ton* is 2⅜ × 3½ in, the smallest of the range sold under that name; the tintype stays at carte-de-visite.
    - *Sources differ* by up to 0.5 mm for the cine frames (IMAX by 4 mm in height) and by 4 mm for 6×17, depending on the camera. 5×7 is worked out from the diagonal of measured film holders.
    - Two formats may not have the same size: the list finds the format by its size.
- **Intermediate films** (2026-12-25, sheets added by the user): Kodak 2234, 2366, Vision 2242 and Vision3 2254, films for copying or for recorders, used as if loaded in a camera. All charts are bitmaps, traced with points on the ink.
  - *Speed:* none of the sheets has one. The B&W films' curves are for tungsten light and are moved to daylight with their own spectral sensitivity (`in_daylight`), which gives ISO 4 and 2. 2242 is ISO 1.2 by its curves. 2254's curves are
    a laser recorder's; it gets 2242's speed and the 1½ stops that Kodak says it is faster.
  - *Colour:* both colour films are only neutral behind the filters of a printer or recorder. The presets assume a filter that makes daylight neutral; without one daylight is very blue. How much is in `docs/preset-sources.md`.
  - *A mistake in the sheet of 2242:* its second dye chart is 2254's, the same picture to the pixel. The first is used.
  - *Another in the sheet of 2254:* its dye curves have 35 to 50% of D-min in them. With the printed curves the scan could not tell the dyes apart. It is taken out (`D_MIN_IN_DYES`).
  - *Not done:* copying a negative onto these films, which is what they are for. It would need a second film in the chain, as for *Cinema print film Vision 2383* under To do.
- **The rest of the library** (2026-12-23, asked for by the user): 25 films, 26 presets, from sheets in the archive and the user's folder.
  - *Colour negative:* Royal Gold 400, Superia 100, 200, X-TRA 800 and 1600, Reala, Pro 160S, 160C and 800Z, Vision3 50D and 200T. *Slides:* Provia 400X, Velvia 100F, Sensia 100, T64, Ektachrome E100, 100D (5285) and 64T.
    *B&W:* Double-X, Neopan 400 and 1600, Tri-X Reversal. *Polaroid:* 64T, 664, 665 (print and negative).
  - New developments: `d96-standard` for Double-X, `bw-reversal` for Tri-X Reversal. The slide tool can now make tungsten films and fit a granularity per colour (Ektachrome).
  - Superia 100 and 200, Sensia and the Neopans are scans: points set by hand, moved onto the ink. E100 is read by colour from the sheet of its cine version, 5294.
  - Where a sheet disagrees with itself: T64's chart says daylight, but is read as 3200 K, because its curves lie on top of each other, and is moved by 0.41 to the box speed (as printed it gives ISO 164).
    X-TRA 800's dye chart is read with a scale of 0 to 2 instead of 0 to 3. Ektachrome 100D's blue curve is cut off while it rises; its end at 3.8 is assumed. Fujifilm's two charts often differ in D-min, by up to 0.28 in green;
    this hardly shows, as a scan starts from clear film.
  - Fujifilm's negative charts all cover the same exposures, so by the printed scale Superia 100 is ISO 465 and Pro 800Z ISO 133. The eight new ones are placed at box speed. X-TRA 400 (ISO 607 by its chart) and Pro 400H (206) followed
    on 2026-12-24 (user: 400 is in the name); LomoChrome Purple is made from X-TRA 400 and moved with it.
  - *Daylight on tungsten film* (user, 2026-12-24, `input.daylight_filter`): a switch with the white balance, off by default. It is an orange filter in front of the film, after all other input settings, on the linear sRGB scene.
    The amount is in the stock (`daylight_filter_ev`, red and blue), found by rendering grey patches: +0.9 and −1.5 for both Vision3 and CineStill 800T, +1.4 and −2.1 for Ektachrome 64T, whose own curves are a little blue. Daylight films ignore it.
    It isn't done with the red and blue sliders, because these act on a RAW's own channels, where the same numbers do too much, and keep blown highlights neutral before the film, which turned sunlit stone yellow-green.
  - Fixed on the way: the slide and Polaroid fits ignored the film's balance, and the search could get stuck with a population of no grains. It now also starts afresh on two turns and keeps the best of the last ones.
    Films fitted before this were not refitted.
- **Grey on the light box** (fixed 2026-12-23): the correction that makes neutrals grey is applied to the eye's receptors instead of sRGB. In dense blacks red goes through zero, so the old way made red blotches in the
  deep shadows of Velvia 100. Velvia 50, Provia, Kodachrome and the Polaroids change by less than 1 of 255 on average.
- **Masked Kodachrome** (`experimental-masked-kodachrome`, 2026-12-23): Kodachrome 64 with masks that cancel all unwanted absorption of its own magenta and cyan dyes, and Portra 400's DIR couplers on top of its own
  inhibition. Speed is kept at mid-grey. In C-41 the masks do their job; in K-14 the scan takes clear film for white, so the orange is taken out of the highlights and everything darker turns blue.
- **Paper negative** stays among the films (user, 2026-12-23); its note says that it is loaded like a 135 or 120 roll.
- **Plain text** (user, 2026-12-23): text in the app is short and plain, mostly without a closing full stop, in the user's own wording. Rewrite it through `text/app-text.csv` and
  `tools/text_sheet.py`. Preset notes are in `tools/preset_text.json`; what was measured and assumed is in `docs/preset-sources.md`, no longer in the notes. Stocks have a field
  `developers`, which the preset list shows.
- **Phase 6** (built 2026-12-23).
  - *Slide film in C-41* (`by_rate` in `sim/develop.py`). The cause suspected before was right: the slides' couplers were fitted to slow down E-6's first developer, and as inhibition
    of the dye per grain they were so strong that density even fell again in the highlights. Now C-41 develops the grains that the first developer would have, so the negative is the
    slide's curve turned around: average gradients of 1.5 to 2.3 instead of 0.3 to 1.0. No strength had to be made up.
    *Assumed:* C-41 develops as far as the first developer, and gives the film's own dyes. No measurements were found, only reports of high contrast, strong colours and casts.
    Preset `c41-cross-process`; `c41-standard` gives the same. Time acts as in E-6. Monte Carlo on the CPU and the GPU draws the same grains.
  - *Scanner:* new `scan.set_up_for` (`auto`, `film`, `c41`). `c41` keeps the gradients and the colour matrix of ordinary C-41 film (means of the six datasheet films), so the contrast and the
    colour drift between shadows and highlights show. The scanner is still balanced on the film's metered grey: at fixed C-41 densities the cast would be more than a factor of 10. `auto` does this
    for slide film developed as a negative only; `film` is what was done before.
  - *Bug fixed: coloured highlights on slides.* Since the dye tables (f2fe053), the brightest highlights of a slide in a neutral scan could turn green, cyan or yellow, because the tables stopped
    at a dye amount of 0 and the light box's solver needs values below it. Slides with bright highlights therefore look different from before, and right.
  - *Slides straight onto paper:* the development `ra4-reversal` and the output `print-ra4-reversal`. Ordinary RA-4 paper, processed as a positive, as people do at home; so no reversal
    paper's sheet is needed. Its curves are the paper's own, turned around (assumed). Very contrasty. The printer took unexposed paper for white, also in reversal; fixed.
  - *Paper negatives:* paper as film is simulated now. The film `paper-negative-multigrade` is Multigrade in the camera, in the *film* list on purpose: it is for taking pictures, while papers
    stay out of that list. ISO 6 and the metering are assumed. Prints from it always go through a scan, since an enlarger can't shine through paper.
    Only film or paper without an emulsion layer can't be simulated.
  - *Crystal Archive* (`crystal-archive-style`): dyes and sensitivities from the sheet, read by colour (`colours` in `tools/trace_datasheet.py`). Tones and the paper's speed are Endura's, and the notes say so.
    The sensitivity axis is read as logarithmic: same footnote as Fujifilm's film bulletins, and the layers' heights lie closer to Endura's; the curves' shapes don't settle it. Read as linear, the
    pictures look nearly the same. Foliage leans a little redder than on Endura.
- **Tiled full-size rendering** (built 2026-12-23, `render/tiles.py`). Frames are developed, scanned and printed in tiles that overlap as far as
  each step looks. Identical to one piece (tests: scans, prints, slides, auto balance, both kinds of grain). 40 MP, Portra 400, peak memory: 7.0 → 1.8 GB; with halation and MTF
  7.5 → 3.4 GB. The time stayed the same (20 and 30 s) until the threads below.
  - *Exposure and light spread stay whole:* halation has a faint tail far beyond any overlap, and cutting it off could show as seams in deep shadows.
  - *Auto balance* measures the whole frame first.
  - *Monte Carlo's layout* (cell size, sub-samples) used to follow the brightest and the median part of the region rendered, so a crop could get other grains than the frame. It now follows
    mid-grey. The same seed therefore gives another, equally valid, arrangement than before.
- **Monte Carlo on the GPU** (now through OpenCL, see "OpenCL instead of CUDA"; built 2026-12-23, `sim/gpu.py`, `sim/gpu_kernels.py`; optional extra `gpu`, numba-cuda). 40 MP, Portra 400, RTX 3090: 2 min 24 s, against about 2¾ hours
  estimated for the CPU.
  - *Why numba-cuda:* the kernels call the CPU's own random number functions, so they draw the same grains. Sizes and discs are in single precision, which moves a few grains that are on the edge of
    developing: mean difference about 0.00001 to 0.00005 of the picture's range, at most 0.02 in a pixel. Repeats are bit for bit the same.
  - *Used whenever it is there*, and named in the preview's badge. Not stored with the image, since it isn't part of the look. It can be switched off in the preferences, or with `FILMSIM_GPU=0`. If the card fails, the CPU takes over.
  - *Launches are short,* because Windows resets a card that is busy for 2 s. Each thread gets at most 64 grains, and only the ends of each row of a disc are written; without those two it was hardly faster than the CPU.
  - numba-cuda 0.30 needs `np.row_stack`, which NumPy 2.5 dropped; `gpu.py` lends it the name while loading.
  - *Analytic grain stays on the CPU,* see the next point.
- **Faster previews and exports with analytic grain** (user's question, 2026-12-23; `parallel.py`). 40 MP RAF, Portra 400, Ryzen 9800X3D, seconds per preview after an edit
  to the film, before → after: scan 1.7 → 0.35 at scale 0.25, 5.8 → 1.2 at 0.5, 21 → 5.7 at 1; with halation and MTF 2.3 → 0.6, 8.0 → 1.9, 30 → 8.1; print 2.3 → 0.8, 6.8 → 1.9, 24 → 7.1.
  - *Threads:* tiles of 256 px, a thread each; exposure, FFTs and the display curve in strips. Threads and not processes: NumPy and numba let others run meanwhile, and nothing has to be copied.
    Limited by memory more than by cores: big temporary arrays are slow to allocate side by side, hence the small tiles. The result doesn't depend on the number of threads.
  - *Dye tables* (`dye.light_through`): a layer's transmittance at each wavelength depends on its dye amount alone, so it is looked up and multiplied instead of worked out with an exponential
    per pixel and wavelength. That was over half the work. Film scans and paper share it. At most 0.000007 of the picture's range off.
  - *The input is kept* (lens, denoise, tone; up to 12 MP) while only film, development or output change.
  - *Not on the GPU* (it is now, see "OpenCL instead of CUDA"): it wasn't needed for this, and this way it works on every computer. Monte Carlo keeps its larger tiles, one by one, since each already uses every core or the card.
- **Preferences** (user, 2026-12-23; *Edit › Preferences…*, `gui/preferences.py`). For what belongs to the computer and isn't part of a picture's look; kept in `config.json` in the user's data
  folder, never in presets or sidecars. *Performance*: number of CPU threads (default all; 1 is no threading) and the GPU for Monte Carlo grain, with the card's name or
  why it can't be used. They count at once, also for exports, batches and the command line. `FILMSIM_GPU` goes before the preference. LibRaw's own threads can't be limited.
  - *Export* (user, 2026-12-23): format and folder that the export and batch windows start with, JPEG quality (95) and PNG compression (6), as before. The last two also count for the
    command line; its format is still given by the file name or `--format`. The colour space stays in the output preset, since it belongs to the picture. Measured on a grainy 40 MP picture: JPEG 90, 95 and 100
    take 15, 26 and 67 MB; PNG 0, 6 and 9 take 120, 65 and 61 MB in 0.8, 2.5 and 8.6 s.
  - *Grain for exports* (user, 2026-12-23): as set for each image (default), always analytic or always Monte Carlo, for the export and batch windows. The command line has `--grain` instead, also for
    `batch export`. The Render tab has the export button and says which grain it will use. The app shows `analytic_preview` as "Analytic", since exports use it too; files keep the old name.
- **Export size 1x or 2x** (user, 2026-12-26): on the Render tab and in the batch window, default in the preferences (`Export.size`), `--scale 2` on the command line. Previews stay at 1 or less.
  - The film is scanned at half the µm per pixel: finer grain, no more detail of the scene. Same grains as at 1x with Monte Carlo.
  - The batch window has size and grain choices that start from the preferences and hold for its exports only (user, 2026-12-26). The images' own settings stay.
  - *Enlarging the light:* Catmull-Rom (`imageops.resize`), kept within the four pixels around each point, or a highlight would get a black edge. It was a box filter, which repeats pixels. The sensor's noise is taken out before.
  - *Measured,* 40 MP RAF, Monte Carlo, RTX 3090, 1x → 2x: Velvia 50 51 → 72 s, HP5+ 87 → 99 s; peak memory 1.8 → 5.0 GB and 1.3 → 3.6 GB; JPEG 35 → 125 MB and 26 → 133 MB.
  - *Expected of a perfect scanner:* a B&W negative is inverted pixel by pixel, so stronger grain per pixel moves the mean. HP5+ mid-grey at scale 0.25, 0.5, 1, 2: 118, 119, 123, 134 of 255, the same with both kinds of grain. Velvia 50 moves by 1. Not changed.
- **Default preview scale 0.5** (user, 2026-12-23), was 0.125: 1.0 to 1.4 s for a 40 MP RAF with analytic grain, and the largest that uses the quick half-size decode. For new images; sidecars and the user's own
  presets keep the scale they have.
- **The next and previous image are kept in memory** (user, 2026-12-28; `ImageCache` in `gui/render_controller.py`): decoded in the background once the preview is up to date, each for the white balance,
  highlights and preview scale of its own sidecar, or of the preset in use without one. Reading ahead writes no sidecar. Stepping to a neighbour at 0.5: 3.1 → 0.4 to 0.6 s (40 MP RAF).
  Per image 115 MB at half size, 460 MB at full size (preview scale above 0.5), up to three times that with a white-balance filter. All other images are forgotten.
  An edit stops what hasn't begun; a decode that has can't be stopped, so an image opened meanwhile waits for it instead of starting again, and quitting takes up to 3 s after the window is gone.
  - *A single export uses the open image's decode* (user, 2026-12-28) if it is large enough: always for TIFF, PNG and JPEG, for RAWs when the preview scale is above 0.5. A half-size decode lacks the pixels, so then the file is read again (2.5 s).
- **Nothing of the last image reaches the next one's sidecar** (fixed 2026-12-28; `tests/test_switching.py`). Between opening an image and its first preview, *Use … mm*, a custom white balance and *Pick neutral*
  still worked with the last image, and wrote its focal length or filter into the new sidecar. They now wait for the preview. The files themselves were never damaged: fast switching through 27 images, with and without edits, changed nothing else.
- **Cancelling and quitting** (fixed 2026-12-23). A preview could still start just after the window closed, and Monte Carlo on the CPU looked for a cancel only between large steps (up to a
  minute with the test chart), so the program could go on running out of sight and a changed setting had to wait. Closing now stops everything, and the grain loop itself watches for a cancel.
- **RAW decoding isn't quite repeatable:** decoding the same X-Trans file twice differs in some 3000 of 40 million pixels, by up to 0.012 (seen 2026-12-23, older than the changes above; LibRaw's own threads are suspected). Compare renders from one decode.
- **Finer zoom** (user, 2026-12-31): 9% per wheel notch (eight notches double the size), was 25%. It follows the scroll amount, so trackpads zoom smoothly, and a trackpad pinch zooms on macOS and Linux too.
  Changing the image goes back to fit (user, 2026-12-31). Another preset or new settings for the same image keep the zoom.
- **Phase 7, first part** (built 2026-12-24 from the user's answers to a list of suggestions).
  - *Paper editor:* Output › *Paper layers*, only there for a print. It is a second `StockPanel` for `paper_stock`; the Stock tab has no paper mode any more.
  - *Thumbnails* (`gui/widgets/image_strip.py`) in place of the validation panel. The camera's previews, read in the background. Opening an image shows its folder.
    Opening a folder opens no image, because that would write a sidecar, and a batch then left images with a sidecar alone (now only the adjusted ones).
  - *Problems:* a notice in the status bar opens the list in a window of its own.
  - *Exposure and contrast* are only on the Input tab (user, 2026-12-24). A copy above the tabs was built and taken out again: contrast showed twice.
  - *No open buttons, path or file details on the Input tab* (user, 2026-12-24): the File menu, its shortcuts, dropping and the thumbnails do that. The size and decode are in the tooltip of the preview's state in the status bar,
    a file that can't be read says so on the picture. The field for an image path in a session preset is gone too.
  - *No name and notes fields* (user, 2026-12-24) on any tab. The files keep both. A preset's notes show when hovering it in the list. New and renamed presets take the typed id as name; *group* stays, it makes the headings.
  - *Presets:* one search over all tabs (id, name, group, developer), and a right-click menu in place of the buttons.
  - *Labels:* the unit is no longer repeated in the label, and r, g, b, c, m, y are written out. Terms that cameras use stay (user). Files keep their names.
  - *Inherited values* have a dimmed label only: with the value dimmed too they looked disabled.
  - *Window layout* is kept in `config.json`. After a change to the panels, raise `LAYOUT_VERSION`.
  - *Quicker edits:* each edit blocked the window for 0.2 to 0.4 s, because every preset was written out as text to see if it had changed. Now 0.01 to 0.05 s (`PresetEntry.dirty`).
- **Manufacturing and development variation** (user's idea and design, built 2026-12-24; `sim/variation.py`). Off unless ticked; a checkbox and a seed on the Stock tab and on the Development tab.
  - *Draws* (user): Gaussian, a number from 0 to 1 mapped to the smallest and largest change. 0.5 is no change, the ends are 3 standard deviations. Each value draws from the seed and its own name.
  - *Film, ±2%:* layer thickness, grain size, grain count, maximum density, coupler strength. Not the sensitivities and dye colours, which are traced from datasheets. Papers don't vary.
  - *Development:* time ±30 s, but at most 15% of the time (chosen, for C-41's 3:15 and instant film), exhaustion and fog ±2%. The normal time comes from the film's published curves, else from the process;
    8 min is assumed where neither says.
  - *Kept* in the session (`film.stock_variation`, `film.development_variation`), so choosing another film keeps the seed and a batch under one preset shares it, like one roll.
  - *Set up for the film as specified:* the scanner's reference curve, the enlarger's filters, target curves and published curves all use the film without the differences. Otherwise each would take them out again.
  - *Size,* mean over the test chart, 12 seeds, of 255 levels: Portra 400's film seed shifts the colours by 4 on average (9 at most), the development seed the brightness by 3 (6 at most). Velvia 50 about half of that.
- **Films from datasheets have MTF, halation and the accurate light path on** (user, 2026-12-24): 66 presets with the experiments made from them. Off for generic films, plates without a datasheet, and papers,
  whose sheets have no MTF or halation (see *Print optics* under To do). Images made before keep their own copies.
  - *Halation:* 0.1 / 0.7 / 0.8% (blue, green, red) with a dyed base, about 0 with remjet. B&W films get 4.5%; it was 1.8% without the light path, which took 30% of the light to reach the base. Now it follows
    from the layer's absorption, 40% assumed. No sheet gives either, nor the strength of the antihalation (0.7 and 0.9): for the correctness phase.
  - *MTF without a chart on the sheet,* so derived from the thickness (10 um, 50% at 49 cycles/mm): Acros II, Delta 3200, FP4 Plus, HP5 Plus, Pan F Plus, Neopan 400 and 1600, the T-55 and T-665 negatives, Gold 200, Royal Gold 400.
    Probably too soft for the fine-grained ones (Pan F Plus, Acros).
  - *Polaroid prints* use the geometry of a film on its base, which isn't theirs.
  - *Size:* mean levels of the test chart move by up to 0.2 of 255, Polaroid 669 by 1.8. About 0.45 s more for a preview at 0.5 from a 40 MP RAF.
- **A batch leaves only adjusted images alone** (user, 2026-12-24), the ones with a dot; before, every image that was ever opened. So one that only has a preset is switched to the new one.
  Applying a preset and copying settings always ask first, with how many images change, by state, and *Cancel* as the default: only the open image has undo. The command line doesn't ask.
- **Saving waits for readers:** Windows can't replace a file that is open elsewhere, and the thumbnails' marks are read in the background, so a save could fail. It now tries again for up to 1 s (`library.patiently`).
- **Thumbnails work as in a file manager** (user, 2026-12-24): a click selects, a double click or Enter opens. A frame shows which image is open, because the selection no longer does.
- **Copy settings between images** (user, 2026-12-24): the right-click menu of the thumbnails gives the selected images all settings of the open image, except those on the Input tab. Variation and render seeds
  are copied too. An image that was never opened gets the Input settings of the preset the open image started from. It asks first.
- **Exports are named after the image** (user, 2026-12-24): `DSCF0437.RAF` gives `DSCF0437.jpg`, in batches and as the suggestion of the single export.
  A batch never replaces the camera's own JPEG of the same name (it has the camera's maker in its EXIF data, exports don't), and nothing replaces the image itself.
- **Thumbnails mark adjusted images** (user, 2026-12-24) with a dot; names in bold for any image with a sidecar said little, because opening writes one.
  A sidecar keeps a fingerprint of the settings as copied from the preset (`start`), so later changes to the preset don't count. Names and the preview scale don't count either, and undoing everything takes the dot away.
  Sidecars from before that are compared with their preset, without the copies of film, development and output.
- **The open dialogs start in the last folder used** (user, 2026-12-24), also after a restart and for adding to a batch. Kept in `config.json` (`last_folder`).
- **Shortcuts** (user, 2026-12-24): Ctrl+O image, Ctrl+Shift+O folder, Space next, Shift+Space previous. In a text field Space is typed; in a number field it steps, and what was typed is kept with the image it was typed for.
- **Preset groups** (built 2026-12-23; `presets/groups.py`, `tools/preset_groups.py`). A free text field `group` in every preset is its heading in the lists; it never
  affects the picture. Order: the user's own presets (whatever their group), No simulation, Generic, Experimental, the makers by name, Vintage.
  A new built-in preset needs an entry in `tools/preset_groups.py`; the tools stop without one.
- **Tags** (user, 2026-12-26; `presets/tags.py`, `gui/widgets/tag_filter.py`). A list `tags` in every film, e.g. Portraits, Architecture, Moody. *Tags* above the film list ticks them; a film must have all of the ticked ones.
  They never affect the picture. Papers have none. The search doesn't look at tags: "portra" would find everything tagged Portraits.
  - *Built-in films*: the tags are in `tools/preset_text.json`; a test wants Colour or B&W on each and no unknown ones. *Own films*: right-click > Tags, any text can be a tag, and a derived film has its parent's until changed.
  - *Subject tags, Moody, Cinematic, Vintage and Unusual colours* are Claude's choice, not from a source. The user hasn't judged them.
  - *Vivid, Muted, High contrast, Fine and Coarse grain* follow this app's own pictures, not the films' reputation: the test chart through each film with `scan-neutral` and the daylight filter.
    C = mean chroma of the hue sweep, L = its mean lightness. Vivid: C at least 60 or C/L at least 1.46. Muted: C/L below 0.92, and the Ektachrome with a black layer.
    High contrast: at least 42 L* between one stop under and one over grey. q = RMS granularity (x1000) / average gradient. Fine: q at most 13.2 and ISO at most 200. Coarse: RMS at least 13, q at least 19, and ISO at least 250 or q at least 25.
    So Ektar 100 isn't Vivid: it comes out like Portra 400 (C 55 and 53).
  - *No Warm or Cool*: the neutral scan balances nearly every film to the same grey.
- **Papers have their own tab** in the preset browser (user: papers among the film stocks were confusing). Choosing one sets the print's paper, never the film.
  From a scan, that changes the output to a print, in one undo step. The tabs follow the inspector's order: Film, Development, Output, Paper, Sessions (user).
- **The Stock tab is the film's** (user, 2026-12-23: with passthrough there is no need for a paper mode there). Papers are chosen on the Output tab only, where *Print* starts on
  Multigrade for B&W film and on Endura for the rest. *Edit paper stock* there still opens the paper in the Stock tab's layer editor, with a heading and *Back to film*;
  leaving the tab also goes back. (Phase 7 moved that editor to the Output tab.)
- **Passthrough** (user's idea, built 2026-12-23; `sim/passthrough.py`): the film `passthrough` and the development `passthrough-development` (ids are unique across types).
  - *Scanned*, the picture is what came in, bit for bit, plus the scan's own levels, blur and sharpening.
  - *Printed*, the paper gets a perfect negative of the picture, because a positive on negative paper would print as a negative. Gradient 0.6 (chosen, typical for a colour
    negative), straight line down to clear film at 1% of white (mid-grey is then 0.75 D above it, as in real negatives; at first it was 0.01%, which printed leaves red), no grain, three dyes without overlap. B&W and one-colour papers get a neutral negative of the luminance.
  - The passthrough film ignores its development. With a real film, `passthrough-development` means no exhaustion, solvent or DIR couplers.
- **Any film prints on paper** (user's idea, built 2026-12-23): `print.source`, on the Output tab.
  - `film`: the enlarger shines through the film, as before. A slide gives a negative print.
  - `scan`: the film is scanned as with `scan-neutral`, and the paper gets passthrough's perfect negative of that picture. The film's grain and colours stay in it.
  - `auto` (default): `scan` for a slide on ordinary paper, otherwise `film`. So prints from slides changed from negative to positive; other prints are unchanged.
  - A slide's mid-grey is about a stop under 18% on the light box, and its print is as dark. `enlarger.exposure_stops` below 0 lightens it.
- **Kodachrome 25, 64 and 200** (built 2026-12-23, `tools/make_reversal_stocks.py`) from Kodak's E-55, all vector charts, with `k14-standard`. K-14 is E-6's model: the couplers come
  with the colour developers, but the picture forms the same way.

  | Stock | Error, Status A | Speed: sheet's curve / filmsim | RMS granularity: sheet / filmsim | Edge effect, as on the sheet |
  |---|---|---|---|---|
  | `kodachrome-25-style` | 0.042 D | 23 / 24 | 9 / 9.0 | 0.58 |
  | `kodachrome-64-style` | 0.039 D | 59 / 63 | 10 / 10.0 | 0.39 |
  | `kodachrome-200-style` | 0.025 D | 191 / 218 | 16 / 16.0 | 0.39 |

  - *What is grey:* equal Status A densities aren't, for this film. The sheet shows a visual neutral, which reads 1.08 : 1 : 0.96 (R : G : B). New field `scan_profile.neutral`.
  - *Greys come out cool* on the light box (red about 20% under green at mid-grey), because the sheet's tone curves have more red density than its neutral. Kept as the film's character.
    The neutral is for 3200 K light, and it is used for the 5000 K light box as it is.
  - The dyes are charted from 410 or 420 nm; below that the first value is used. The granularity is for a gross density of 1.0 and is fitted there.

- **Print colours of the negatives stay as they are** (user, 2026-12-23). Prints from the colour negatives lean orange in foliage and yellows; the
  default neutral scan shows them normally, so nothing is changed. Don't bring it up again.
- **Five more films from datasheets** (2026-12-23):

  | Stock | Curve error (matching off / on) | ISO, sheet's curve / filmsim | Granularity, target / fit |
  |---|---|---|---|
  | `velvia-100-style` | 0.033 D | box 100 / 94 | 8 / 8.0 |
  | `vision3-250d-style` | 0.013 D | box 250 / 511 by the ISO 5800 rule | 5.4, 6.3, 13.3 (R, G, B) / the same |
  | `acros-100-ii-style` | 0.012 / 0.005 D | 141 / 140 (D-76) | 7 / 7.0 |
  | `delta-3200-style` | 0.018 / 0.002 D | 1000 (assumed) / 991 | 18 (assumed) / 17.6 |
  | `pan-f-plus-style` | 0.013 / 0.001 D | 50 (assumed) / 50 | 8 (assumed) / 8.1 |

  - Ilford's sheets have only relative exposures, no granularity and no MTF. Delta 3200's ISO of 1000 is the sheet's figure for ID-11, used here for DD-X.
    It is metered at 3200, like the box. A granularity of 18 is often quoted for T-MAX P3200, but was not found in a Kodak document.
  - Velvia 100's sheet gives its granularity at a gross density of 1.0; taken as net. 250D's blue layer has an edge effect of 0.07 on the sheet and
    0.125 here: that much comes from the developer's exhaustion alone, with the coupler at its smallest.
  - New developers `ilfotec-ddx-standard` and `microfine-standard`, with the same assumed chemistry as the others.
- **Vintage processes** (user's wish; built 2026-12-23, `tools/make_vintage_stocks.py`). Illustrations, not measured: no sheets exist.
  - *Plates* (`daguerreotype-plate`, `tintype-plate`): a new scan profile `plate`. Pale silver covers part of a dark plate, so the picture is a positive seen by
    reflected light: backing + (image − backing) × (1 − T). Scan `invert: always` shows the plate as a negative on glass.
  - *Papers* (`cyanotype-paper`, `salt-paper`) with the outputs `print-cyanotype` and `print-salt`: printed from any film, best B&W. A paper that forms
    fewer than three dyes gets no automatic filters.
  - *From the literature:* collodion about ISO 0.5–1 and blind beyond about 530 nm (a paper from the University of the West of England lists the halides);
    daguerreotype exposure index about 0.05 (an RIT thesis); cyanotype density up to about 1.5 (Mike Ware). *Assumed:* contrast, colours, grain sizes.
  - Not simulated: ultraviolet below 380 nm, mirror reversal, long-exposure failure, paper texture, pour marks.
  - Film formats gained sixth, quarter, half and whole plate.
- **Experimental stocks** (built 2026-12-23, `tools/make_experimental_stocks.py`): `experimental-redscale-gold`, `-portra-no-antihalation`, `-tri-x-colour`,
  `-swapped-dyes`, `-ortho-colour`. Run the tool again after refitting Portra 400, Gold 200 or Tri-X.
  - *Redscale* is a switch for any colour film: `optics.through_base`. The layers are met in reverse, with the masking couplers in the way, and the scanner stays set up for
    normally loaded film, so the cast shows. It comes out yellow-orange; real redscale is often described as redder. The filter density (0.4) and the absorptances are assumed.
  - *Tri-X grain* makes the green layer's granularity only 20% higher than Portra's, because dye clouds stand in for the silver.
- **Ferrania P30, P33 and Orto** (2026-12-25; `tools/make_film_stocks.py`), from files the user supplied: an Italian sheet with nearly unlabelled axes, Nick Mazur's P30 test in XTOL, and Ferrania's processing guide.
  - *What the axes are*: the tone curves bend only at whole numbers, so 1 to 20 are wedge steps; 0.15 log H each gives P33 a gradient of 0.65, and 0.1 would give 0.97. The bands of the spectrogram photos are 0.3 each (the author's own marks come to 0.28). P30's D-76 and XTOL curves have the same shape for 0.14 to 0.2 per step, less so for 0.1: support, not proof.
  - *Speed*: P30 measures 28, not the 80 on its box. The Italian sheet exposed each film "at its nominal speed"; with P30 at 28 there, P33 comes to about 150 and Orto to 47, near their boxes (160 and 50). So P30 is metered at 80 and develops as 28, as Delta 3200 does with its own numbers.
  - *Spectrograms from a photo* (`trace_strip`): the photo's tone curve and the sensitivities are solved together from all bands. The lamp isn't named; 2850 K is assumed, as for Ilford and Foma. If the lamp was bluer than that, the films are less sensitive to blue than the presets.
  - *Left out*: step 20, where the wedge ends, and the older P30, of which there is only a tone curve.
  - New development `xtol-standard`.
- **Six more Fujifilm films** (2026-12-26), from Japanese sheets the user added (`datasheets/datasheet_*_01.pdf`). Four have vector charts; 100ix and Neopan Ortho are scans.
  - *Fujicolor 100* also stands for Industrial 100, so there is one preset with both names. Shops and reviewers say it is the same film; Fujifilm doesn't, as far as was found.
  - *100ix is a slide film*, Fujichrome, so it is made by the slide tool. Its own curves give ISO 97.
  - *APS films* (both Nexias and 100ix) set the format APS-H when chosen, and Neopan Ortho sets 4×5, as they were sold in nothing else. Their PEN base is on the sheets; its 90 µm are assumed.
  - *Nexia dye charts:* D-min is an even 0.3 above the tone charts. Read as printed and shifted to the tone chart. X-TRA 800's trick (a scale of 0 to 2) makes the difference uneven, so it is not used.
  - *Neopan Ortho in D-76:* the sheet has curves for Artdol and Copinal, and for D-76 only average gradient against time. D-76's curves are Artdol's of the same gradient; they give ISO 18 at the sheet's 12 min, which says 20.
    Its filter factors for SC-48 and SC-52 seem to be swapped.
- **Wolfen NC500** (user's request, built 2026-12-26, `wolfen-nc500-style`, `tools/make_colour_stocks.py`).
  - *From its sheet* (`datasheets/Datenblatt-Wolfen-NC500.pdf`, InovisCoat): the C-41 tone curves with their D-min, a 125 µm grey triacetate base, no remjet, ISO 400. That is all the sheet has. Error 0.015 D, ISO 411.
  - *From Agfacolor Portrait 160* (`film_data/portrait-160.json`): colour sensitivities, dyes and MTF. The sheet, Agfa F-PF-E4 (August 2004; its page footers still say F-PF-E3), is on [Tate's site](https://www.tate.org.uk/documents/598/page_6_7_agfa_stocks_0.pdf), all charts vector. The setting is `colours_from`.
    NC500 is reported to come from Agfa's cinema film XT320 (1985 to 1995); the makers' sheets don't say so, and no XT320 sheet is public. Of Agfa's C-41 films with charts, Portrait 160 is the one with the older red sensitivity (peak 650 nm).
    Its layers' speeds stand in the same relation as NC500's in daylight, within 0.05 log H. It is now a stock of its own too, `agfacolor-portrait-160-style`.
  - *Mask:* reviewers say it has none, but the sheet's D-min is 0.33, 0.56 and 0.98 (R, G, B), nearly as orange as other films'. The sheet is followed: Portrait 160's masks and base are scaled to that D-min.
  - *Speed:* read as printed, the curves give ISO 990, so it is placed at its box speed. Users recommend one or two stops more light.
  - *Grain:* no figure. A visual RMS of 7 is assumed, as for Superia 1600 and Natura 1600, because reviewers find it very grainy. Its RMS per layer is 10.8, but the film is flat, so after the scan it looks as grainy as those; hence the tag Coarse grain, against the rule under Tags.
  - *Layer thickness:* 20 µm in all, from Agfa's films of ISO 400 (19 µm) and 800 (22 µm), for the 500 in the name (user, 2026-12-26). The other colour films here have an assumed 15. It changes nothing in the picture: sharpness comes from the MTF chart, and halation only asks for the layers' proportions.
  - *Halation:* the grey base is the only protection the sheet names, so the strength is the B&W films' 0.62 and not C-41 films' 0.9. Not measured by anyone, as far as was found.
  - *Colours:* greens are strong, skies greyish and highlights yellowish, as in reviews. They also call it muted; here it is about as colourful as Portra 400 (C 56 and 53), so it has no Muted tag. Not tuned by eye.
  - *ECN-2* gives lower contrast, says the sheet, without curves.
- **Agfa's films** (user, built 2026-12-26). Sources and assumptions for each are in `docs/preset-sources.md`, why these and not others in `reports/Agfa film stocks to add.md`.
  - *C-41:* Portrait 160, Ultra 50, Optima II 100, 200 and 400, Vista 100, 200, 400 and 800, Ultra 100. *E-6:* RSX II 50, 100 and 200. *B&W:* APX 25, 100, 400 and 200 S, Scala 200x (slides). *Rollei:* Infrared 400, Retro 80S, Superpan 200, from the Aviphot aerial films.
  - *Speed:* the negatives' curves, read as printed, give 1.1 to 3.3 times the box speed, so all are placed at box speed. RSX II's are kept as printed (ISO 41, 76 and 161).
  - *Refinal and Rodinal* are new developers (Claude's choice; the user hasn't answered). The APX sheets have one tone curve each. It is taken as Refinal at the normal time; other times and Rodinal 1+25 and 1+50 are that curve, scaled to the sheet's contrast chart. The three Rodinal curves are therefore estimates.
  - *G 74 c* is Agfa's developer for aerial film, the only one with curves for the Rollei films. They are sold for ordinary developers, so toe and shoulder may differ.
  - *Rollei Infrared 400 = Aviphot Pan 400S* is inferred. Against it: by Agfa's chart the 89B filter costs 6.2 stops, and Rollei says 4. It is in the group Experimental, like the other infrared films.
  - *Ultra 100's tone curves* on the sheet are Optima 100's, so its contrast may be wrong.
  - *RSX II 200's edge effect* is RSX II 50's (0.37); fitted freely it ran to the end of its range.
  - *Farthest from their curves:* RSX II 200 (0.053 D), Vista 800 (0.036), Rollei Infrared 400 (0.052, with its toe weighted for the speed).
  - *Not built, as duplicates:* CTprecisa (RSX II), APS star (Vista), XPS 160 (Portrait 160), and the Optima of 2003 (close to Vista).
- **More Wolfen films** (user, built 2026-12-27), from Filmotec's and InovisCoat's sheets. Sources and assumptions for each are in `docs/preset-sources.md`.
  - *Films:* UN54, NP100 and P400 for cameras; DN21, DP31 (copying) and TF12 (sound), as Kodak 2234 and 2366; NC400 for C-41. UN54 has a second preset for its slide process, Vorschrift 4185.
  - *Developers:* the Verarbeitungsvorschriften are mostly Kodak's: 1182 is D-96, 1102 is D-76, 2182 is D-97. New here are `orwo-1183-standard` and `d97-standard`. 1183 has no curves; it is D-96's curve at ISO 100 and not 64.
  - *Speeds:* all of Filmotec's exposures are relative. UN54, NP100 and P400 (ISO 250) have a speed on the sheet. DN21 (13), DP31 (3) and TF12 (50) don't, theirs are from shops and reviews. TF12's mid-grey is at the density of 1.30 that its sheet aims at.
  - *UN54 and NP100* have the same sensitivity chart and nearly the same curve. NP100 has a layer against halation, UN54 only a grey base.
  - *P400* has nothing against halation, so it glows a little around highlights.
  - *NC400's colours* are Agfacolor Optima II 400's, as its sheet has only tone curves. Its curves are steeper than NC500's, and it comes out more colourful (C 61 and 56).
  - *Not used:* Vorschrift 4186 (UN54 as a slide with Tetenal's kit), it has no curve.
- **Kentmere and Harman** (user, built 2026-12-30). Sources and assumptions are in `docs/preset-sources.md`. None of the user's five sheets has a tone curve, only Phoenix II's has a chart (sensitivities). What stands in comes from other sheets found online, which are not in `datasheets/`:
  - *VC Select:* [Harman's own sheet of 2009](http://www.fotofachversand.at/pdfs/Datenblatt_KENTMERE_VC_SELECT_technical_data_sheet.pdf) has all the charts, for a paper with the same speeds and filter settings. Fitted with Multigrade IV's filter strengths, all seven filters come out within 0.1 D.
  - *Pan 100 and 400:* granularity and sensitivity from Maco's sheets for Rollei RPX [100](https://www.macodirect.de/media/pdf/50/e5/6f/RPX100_Datenblatt_e.pdf) and [400](https://www.macodirect.de/media/pdf/70/23/22/RPX400_Datenblatt_e.pdf), which are reported to be the same films. The tone curve of all three is HP5 Plus's, brought to the contrast that the ISO speed is defined for. Pan 200 is between the other two, with a little more contrast.
    Harman's staff say that Kentmere is not HP5 Plus or FP4 Plus, so measured curves would be better. Every developer has the same curve at the time on the sheet.
  - *Phoenix II:* tone curves from [the first Phoenix's sheet](https://www.harmanphoto.co.uk/amfile/file/download/file/1963/product/2143/), at 0.6 of their slope; dyes and MTF from Vista 200. No masks: the dyes' unwanted absorption stays in, and the base is purple (a filter layer, `base_tint`). The scan profile `dyes` undoes most of that, as for the other films.
    By the rules under Tags it is Vivid (C 71) and High contrast (44 L*). Reviewers disagree about its contrast. Not judged by the user yet.
  - *Not used:* "Black and white paper developers" (2010): recipes and times only. Paper is always fully developed here.
- **Autochrome** (`autochrome-style`, 2026-12-25; `sim/screen.py`, made by `tools/make_vintage_stocks.py`). A mosaic of orange, green and violet starch grains over a B&W emulsion, reversed and seen through the same mosaic.
  - *How*: the emulsion is developed once per grain colour, with that colour as a filter in front. Each pixel then adds up the three, by the share of it that grains of each colour cover. This is the same sum at every scale, and it reuses the CPU and OpenCL code as it is. Only the mosaic is new; it runs on the CPU (1.7 s for 26 MP).
  - *The mosaic*: discs at hashed places, cut straight where they meet, black where none lies. Colours are drawn at random, so they clump, as on real plates. With 15 µm and 6200 per mm² the black comes out as 11%, it isn't set.
  - *From sources*: the density of unfaded dyed grains, 380 to 780 nm (Lavédrine and Gandolfo, traced from Ciortan et al. 2025, CC BY 4.0, credit in `tools/film_data/autochrome-screen.json`); 32% orange, 41% green, 27% violet; grain size and number; 1 s at f/8 in summer sun, read as ISO 0.25.
  - *Chosen*: the emulsion's sensitivity and the yellow filter (worked out so that all three colours give the same grey, which is what the real filter was for), the tone curve, the maximum density.
  - *White* is the clear plate, with the eye adapted to it. The real one lets through under a tenth of the light.
  - *Known limits*: no light spreads behind the mosaic from one grain to the next, which would mute colours a little more. When single grains are visible (under about 40 µm per pixel), a bright grain is brighter than a display can show and is clipped, so light tones get darker: 0.90 grey shows as 0.63 at 37 µm per pixel, against 0.69 further out. Prints are made from a scan.
  - New formats: 9×12 cm and 13×18 cm plate.
- **Eight more experiments** (user's request, built 2026-12-25, same tool). Run it again after refitting Ektachrome E100, Kodachrome 64, Aerochrome, Portra 400 or Ektar 100.
  - *B&W Ektachrome* (`experimental-ektachrome-bw`, E-6): E100 with a black dye in all three layers. *B&W Kodachrome* (`experimental-kodachrome-bw`): K64 with a silver image. K-14 brings the dyes in its colour developers, so a film
    can't be B&W in it; hence the development `k14-bw`, the same model with another name. How much of the black each layer makes decides how dark colours come out: 0.3, 0.5, 0.2 (R, G, B) and 0.5, 0.3, 0.2, both chosen.
  - *Black layer* (`experimental-ektachrome-black-layer`): 70% of E100's dye and a fourth, black layer. For it the light box now accepts layers besides the three with cyan, magenta and yellow: it reads their density as if the three dyes had made it. So the black is mixed from those dyes; silver there would look slightly yellow. With the accurate light path the black is still up to 0.1 D weaker in blue at a density of 1.
  - *Two-colour slide* and *split-tone slide*: two layers each, with dyes mixed from E100's. Two dyes can't go through the light box's solver, so they carry a matrix fitted to E100's light box.
    The two-colour film's is also fitted to its own greys. It is a matrix and not a table, so saturated colours are approximate.
  - *Blue Aerochrome*: infrared forms yellow dye, green light magenta, red light cyan. The infrared layer is about a stop faster than Aerochrome's, or greys would be olive. Skies turn green, because the film doesn't see blue.
  - *Giant grain*: diameters and clouds × 4, number and quantum efficiency ÷ 16, which keeps speed and tones. *Strong couplers*: Ektar's inhibition between layers × 4, reaching 60 µm instead of 30; bright tones are flatter.
  - *Thought of, not built:* Autochrome and other mosaic screens (the engine has no colour screen), a slide with a negative's latitude, solarisation (one layer negative, the next positive: reversal belongs to the development).
- **LomoChrome Purple** (user's request, built 2026-12-23, `lomochrome-purple-style`, same tool). There is no datasheet, and Lomography doesn't say how it works. The stock is Superia X-TRA 400
  with the dyes of the blue- and green-sensitive layers exchanged, no yellow filter, no orange mask, and a greenish base.
  - *Fitted to a colour chart* (same day; the user found Lomography's picture of a ColorChecker on the film, ISO 100). `tools/film_data/lomochrome-purple-chart.json` has the patches. Lomography: "blue becomes green, green
    becomes purple and yellow becomes pink". The chart confirms the exchange: red and cyan stay, magenta turns yellow.
  - *What was fitted:* how much each layer sees of the other two colours, and one strength for all couplers (0.6 of Superia's). The grey patches set a tone curve per channel first, which takes out the scan. Mean error over
    the 18 colours 0.05 of full scale; it was 0.13 for the earlier version and 0.14 for an exchange alone. With a third of the patches left out, those came out at 0.04 to 0.07. A yellow filter makes no difference to the fit.
  - *Then moved by eye* (user, 2026-12-24: purples and pinks are more saturated in scans, and greens nearer turquoise, with a landscape scan as the example). In that scan foliage has a hue of about 330° and rock and sky about 170°.
    The green-sensitive layer sees more blue, the blue-sensitive one less of the rest, and the stock carries a scan profile that puts the channels 1.5 times further apart. Leaf: hue 300 → 320°, saturation 0.31 → 0.51. Sky: 162 → 170°,
    0.24 → 0.36. The error against the chart rises from 0.05 to 0.10. More contrast in the film itself does nothing, because the scan evens it out; couplers alone gave little.
  - *Sky:* the first version let all layers see much blue so that skies went grey, chosen by eye. The chart shows turquoise. At ISO 400 a blue sky is now turquoise; one stop over, as people expose this film, it is pale, and two stops over nearly white.
  - *Not infrared or ultraviolet:* Lomography calls it a take on Aerochrome, but that is the look. The chart is explained by visible light alone. (C-41 itself says nothing about which light a film sees.)
  - *Limits:* one picture, a screenshot, under unknown light, and scanned and perhaps edited by Lomography. Tones, grain and sharpness are still Superia's, and the base is from reviews.

- **D8 and D1–D3: the colour pass** (built 2026-12-22). Colour character belongs to the film stock.
  Every new field defaults to the old behaviour, and old stocks render bit for bit as before.
  - *D8, exposing:* with `optics.light_path` each emulsion absorbs `absorptance` × its own sensitivity, so
    the layers below get less. *Scanning:* transmittance is averaged between and through the dye clouds. At
    the default cloud sizes that changes almost nothing; it matters for very small, dense clouds.
  - *D3 halation colour:* with `light_path` it follows from what the layers absorb. Without it the 30% stays.
  - *D2 scan profile:* `scan_profile` in the stock (`dyes`: worked out from its dyes and masks; or an own
    `matrix`), and `scan.film_profile` to switch it off. Rows add up to 1, so greys don't change.
  - *D1 couplers:* each datasheet stock has its own strengths (below). The generic stocks keep theirs, so
    that existing images don't change.
- **Colour stocks from datasheets** (`tools/make_colour_stocks.py`; its docstring says what is measured
  and what is assumed). With `c41-standard`, greatest error against the maker's Status M curves, above D-min:

| Stock | Error | Speed: sheet's curve / filmsim | Granularity (relative to Portra 400) | Edge effect R / G / B, as on the sheet |
|---|---|---|---|---|
| `portra-400-style` | 0.008 D | 400 / 406 | 9.0 (assumed) | 0.31 / 0.35 / 0.34 |
| `portra-160-style` | 0.010 D | 146 / 152 | 7.1 | 0.23 / 0.27 / 0.27 |
| `ektar-100-style` | 0.012 D | 100 / 99 | 4.9 | 0.40 / 0.39 / 0.42 |
| `gold-200-style` | 0.023 D | 196 / 190 | 11.2 | Portra 400's (no MTF chart) |
| `superia-xtra-400-style` | 0.010 D | 400 (607 as printed) / 408 | 6.3 | 0.24 (one curve for the film) |
| `pro-400h-style` | 0.009 D | 400 (206 as printed) / 401 | 6.3 | 0.13 (one curve for the film) |

  - *Fuji's sheets* (2026-12-22). Speeds first followed the printed tone curves, which don't agree with the box (400) for either
    film. Since 2026-12-24 both are placed at the box speed. Sensitivities have only a relative scale. Superia's D-min is an even 0.12 D
    higher in the dye chart than in the tone chart; the tone chart is used.
  - *Fuji's granularity (4)* is taken as a visual reading through all layers (`visual_rms`), an interpretation. Read that way
    Portra 400 has 4.8, Portra 160 3.8, Ektar 2.9 and Gold 5.8, so the scales fit together. Kodak's still-film sheets
    give no RMS. Vision3 500T's chart shows about 5 / 7–8 / 18–20 (R / G / B, read by eye) at 1.0 above D-min: Portra 400's
    assumed 9 in every layer is about right on average, but the blue layer should probably be grainier than the others.
  - *Pro 400H's fourth layer* is a real layer with the sheet's sensitivity (peak near 520 nm, 0.9 log below green). Assumed: it makes 15%
    as much magenta as the green layer, and gives half of the green layer's inhibition of red. Its effect on colour is
    tiny (chroma 0.357 with it, 0.355 without), because the sheet's MTF leaves this film little inhibition to share.

  - *Couplers that run out* (user, 2026-12-22). `couplers.dir[].runs_out_at` F₀: the inhibitor released is
    1 − e^(−F/F₀) of the developed share F, instead of F itself. Empty = as before. Without it the edge effect
    had a ceiling of about 0.23: inhibition that keeps growing works against a curve that has to keep climbing.
  - *Strength per layer* comes from splitting each MTF curve into a blur and an edge effect, with 100% at coarse
    detail. If that level is left free, the films' ranking doesn't hold.
  - *Assumed:* F₀ is the share developed at a mid-grey, and all films share one pattern of which layer
    inhibits which. The MTF can't tell inhibition within a layer from inhibition between layers, and only the
    latter makes colour. So saturation is still an estimate, but the films now differ by their own data: on
    eight test colours Ektar is 9% more colourful than Portra 400 (4% before) and 24% more than Portra 160 (14%).
  - *Yellow filter:* density 0.4, assumed. The first version had 1.0, which made the green layers' own sensitivity
    peak at 405 nm once the filter was divided out, so they absorbed violet instead of green (found by the user in
    the Spectral tab). Sensitivities now keep the sheet's relative heights, and the tab has a logarithmic view to
    compare with a datasheet, whose axis is log10: 1.84 against 2.15 is a factor of 0.49, or 0.42 per photon.
  - Checks inside the sheets: D-min agrees between the dye and tone charts to 0.08 D, and the layers' speeds
    between the sensitivity and tone charts to 0.35 log H.
  - The Status M weights in the tool were written down from memory, not copied from the standard; the D-min
    check supports them. Compared with the standard since (ANSI/NAPM IT2.18-1996, table 4): blue and green are right, but
    **red starts at 610 nm where the standard has 620**, so it reads 10 nm too short. Corrected, the cyan dye amounts of the six
    colour negatives would change by up to 0.2–0.3 D (about 10%) at their largest. **Decided by the user (2026-12-22): leave it.** The red and
    blue balance sliders can correct the tint; the long README said so.
- **Printing** (built 2026-12-22; `sim/printing.py`, `tools/make_paper_stocks.py`). The paper is developed by the same engine as film; each of
  its grain populations is exposed through the negative's whole spectrum. Nothing is inverted afterwards. `schema`: `enlarger` and `viewing`.
  - *Exposure* is always set for the negative: a metered mid-grey prints as mid-grey; `exposure_stops` works from there.
  - *Filters:* `balance: auto` finds the pack that prints that grey neutral on normally developed film, and adds `filtration_cc`
    (which may be negative). `manual` takes the pack as set. Portra 400 on Endura gets 26M 34Y. The note under the preview names the pack.
  - *Papers from datasheets*, greatest error: `endura-premier-style` 0.06 D; `multigrade-iv-rc-style` 0.1 D for filters 00–4 and 0.17 D for
    filter 5, whose curve climbs 1.8 D within 0.4 log H. Its filter strengths (`CONTRAST_FILTERS`) come from the same fit. Ilford describes three
    emulsions; the model needs four for even tones with the soft filters.
  - *Endura is steep:* its curve goes from white to black in about 1 log H, so a print holds about five stops of scene. That is the sheet, not a bug.
    Dark pictures need more exposure offset for a print than for a scan.
  - *Condenser* (`diffusion` 0) prints silver negatives 1.2 × harder (Callier effect, assumed value); dye negatives don't change.
  - *Not simulated:* halation in the paper, the enlarger's lens, a paper MTF (neither sheet has one). The paper's grain is always analytic.
  - *Flare* is 0 by default, because the screen adds its own.
  - **Finding: foliage and yellows lean orange in prints from the colour negatives**, most with Kodak's. The yellow dye also absorbs some
    green (true for the measured dyes of Vision3 too). Real film makes up for it with inhibition between layers, which no sheet gives and which is an estimate here
    (see D1 above). In a scan the film profile hides it. `dir_scale` 3 helps only a little.
    *Corrected 2026-12-23:* most of it is the paper. A perfect negative (passthrough) prints a green leaf orange too: by its sheet, Endura's green-sensitive layer also sees blue light,
    and foliage, having little blue, lets much of it through. That raises the leaf's magenta from 0.47 to 0.73; the overlap of the paper's dyes adds to it. **Decided: leave it** (user, 2026-12-23).
- **HP5 Plus** (built 2026-12-22): one curve in ILFOTEC HC (error 0.011 D, or 0.001 D with published curves on), placed at ISO 400 because the sheet's
  exposures are relative. No granularity (17 assumed, as Tri-X) and no MTF on the sheet.
- **Vision3 500T and CineStill 800T** (built 2026-12-22). The new stock field `balance: tungsten` makes 3200 K light the neutral one for the
  scanner, the enlarger and `calibrate`, so daylight turns blue. Daylight on tungsten film under Input corrects that. With white balance `none` a picture in lamplight comes out neutral.
  - 500T: tone error 0.011 D; granularity 6.3 / 7.2 / 19.3 (R / G / B) as on the sheet; edge effect 0.18 / 0.16 / 0.16 (sheet 0.17 / 0.15 / 0.15).
  - By the ISO 5800 rule its curve reads 908; metering stays at 500.
  - 800T has no datasheet: it is 500T without the remjet, with halation, at 800. What C-41 does to its contrast and colours is not modelled.
- **Colour reversal** (built 2026-12-22; `sim/develop.py`, `sim/positive.py`, `tools/make_reversal_stocks.py`).
  - *Two developers.* The first develops the exposed grains; its activity a leaves the share U^a of the grains that
    would have been left at normal activity U. Time, exhaustion and DIR inhibition act there. The colour developer then turns
    everything left into dye and always runs to completion. Activity is counted from a fully developed area.
  - *B&W reversal changed with it:* inhibition used to act on the final image, it now acts on the first developer. Images
    with a reversal-processed B&W film look different from before. Negatives render bit for bit as before.
  - *Time:* activity is time^3.5, chosen so that the usual push times give about the usual speeds: 8 min instead of 6 gives
    +0.8 stop and 11½ min +1.6 to 1.7. The sheets have no pushed curves, so this and the shape of pushed curves are the model's own.
  - *Light box:* a slide is the finished picture, so with `scan.film_profile` it is shown as the eye sees it on a 5000 K light
    box, worked out from its dyes. Equal Status A densities above clear film are shown as grey (assumed: makers balance
    slide film that way). Without the switch, or without a `scan_profile`, the scanner's channels are shown as they are.
    A mid-grey comes out about a stop darker than from a negative, as on a real slide.
  - *Speed* in `calibrate` follows ISO 2240: 10 / H, H midway between 0.2 and 2.0 above D-min. The formula's constant is from memory;
    it gives both sheets' box speeds.
  - *`generic-colour-reversal-100`* has new grains, because the old ones were several stops too fast and had never been rendered.

| Stock (`e6-standard`) | Error, Status A | Speed | RMS granularity: sheet / filmsim | Edge effect, as on the sheet |
|---|---|---|---|---|
| `velvia-50-style` | 0.034 D | 49 | 9 / 9.0 | 0.45 |
| `provia-100f-style` | 0.019 D | 98 | 8 / 8.0 | 0.35 |

  - *Assumed:* the couplers' pattern (as for the negatives) and that they don't run out, a neutral D-min, the first
    developer's fog, the yellow filter, layer thicknesses, grain and dye cloud sizes. Coupler strengths come out much higher than
    in the negatives (about 1.7 to 2.1 against under 0.6), because they act on the first developer's activity and not on density.
  - *Provia's MTF* starts at 116% and is flat to 10 cycles/mm; the couplers' effect only builds up by then, so below 10 cycles/mm
    the model is up to 0.2 under the sheet.
- **Small film sizes export at normal speed** (reported by the user, 2026-12-22). Below about 10 mm an export looked
  stuck: the inhibitor blur grows in pixels as the film shrinks, ran on one core, and was repeated per coupler.
  It now runs on all cores, once per layer and reach (above σ = 48 px on a reduced image), and the dye clouds are convolved in
  tiles. A 40 MP frame takes about 30 s with the analytic grain at any film size, and needs about 8 GB of memory.
- **Same curves, same chemistry** (user, 2026-12-22). D-76, T-MAX, Microphen and HC-110 keep identical
  exhaustion and solvent values: no invented differences between developers.
- **Gaps in a sheet are filled with the standard window curves** (user, 2026-12-22): a missing spectral
  sensitivity gets the generic stock's peaks and widths (FWHM), and the notes say so. First used for
  `plus-x-2002-style`, whose curves are met to 0.016 D.
- **Preview status** (user, 2026-12-22). The status bar says whether the preview is up to date, being
  rendered, blocked or failed. F5 or "Refresh preview" renders again without caches. The missed update the
  user saw could not be reproduced: every inspector field tried did schedule a render.

- **D4: `auto_balance` stays off by default** (user, 2026-12-22).
- **D6: `contrast_scale` stays density per grain** (user, 2026-12-22). Narrowing the spread of
  grain thresholds instead would equal the input's `contrast` for greys. So input contrast
  changes the scene and keeps the grain, and development contrast is the darkroom way: the
  same steepening with coarser grain. Measured at 1.3 on `generic-bw-pan-400`:

| | Now (1.0) | A: density per grain (as built) | A with D5 on | B: spread of grain thresholds |
|---|---|---|---|---|
| What happens in the film | | every developed grain leaves 30% more silver | same negative as A | grains start developing over a narrower range of light |
| Negative density at −3 / 0 / +3 stops | 0.23 / 0.76 / 1.35 | 0.27 / 0.97 / 1.72 | as A | 0.15 / 0.76 / 1.53 |
| Maximum density | 2.71 | 3.48 | 3.48 | 2.71 |
| Scan at −2 / 0 / +1 stops | 0.19 / 0.46 / 0.66 | 0.24 / 0.67 / 0.94 | 0.15 / 0.46 / 0.72 | 0.13 / 0.46 / 0.73 |
| Grain in mid-grey (relative) | 1.0 | 1.8 | 1.3 | 1.0 |

- **D5: `scan.hold_mid_grey`** (user, 2026-12-22). A mid-grey metered for the film's rated,
  pushed speed keeps its brightness whatever the time, contrast, fog or push. All channels
  shift together, so a layer developed differently still gives a cast, and the input's
  exposure offset still shows. On in `scan-neutral` and new output presets; the schema default
  is off, so existing sidecars and output presets render as before. Normal development is
  identical either way.

- **D7: development that follows published curves** (built 2026-12-22, `sim/published.py`). A
  "match published curves" checkbox at the top of the Development tab (`development.match_published`).
  - The curves are in the stock (`published_development`: developer, source, normal time, and a curve
    per time), so a sidecar carries them. They are found by the development's `developer.name`, which
    includes the dilution. Without a match the
    film's first set (the developer it was fitted to) stands in, and the panel and render notes say so: any
    developer may be tried on any film (user, 2026-12-22). The checkbox is disabled only for a film without
    curves, which uses the general model.
  - At a published time the tone curve is met to 0.003 D (Fomapan 400: 0.007), and speed and fog with it, to the end of that curve. Times in
    between are interpolated in log time. Outside them the general model continues from the nearest
    curve. How: threshold, silver per grain and fog are fitted to the curve, and a factor on the silver
    per grain takes up the rest, so the grain changes with the tone.
  - On Tri-X in D-76 the general model was off by 0.10 / 0.02 / 0.12 / 0.26 D at 6 / 8 / 10 / 12 min.
    Granularity now runs from 15.9 at 6 min to 20.5 at 12 min. Kodak gives no figures per time, so
    that part is the model's.
  - By Kodak's own D-76 curve, 0.8 / H gives ISO 350 at the normal time, not 400; so does the
    matched film. The general model's fit gives 392, from less than 0.01 D difference in the toe.
  - Claude's choices: the schema default is off (old sidecars keep their look), but `d76-standard`
    has it on. Contrast and fog scale work on top of the curves. The solvent value then does nothing,
    and exhaustion makes only edge effects, because the measured curves contain both.
  - Only for B&W negatives with one emulsion layer. Colour would need a curve per layer.
  - *To add a film:* add its sheet to `tools/trace_datasheet.py` and a `Film` to
    `tools/make_film_stocks.py`, then run both (`--fit <film>`). A sheet with a single curve works too.
- **`d76-standard`** (added 2026-12-22, the user missed it): the development `tri-x-400-style` is fitted
  with. Its chemistry values equal `bw-standard`'s and are assumptions. Changing them needs a new
  `make_film_stocks.py --fit`.
- **B&W stocks from datasheets** (built 2026-12-22, `tools/make_film_stocks.py`). Each stock is fitted
  to one developer at its normal time; all published curves are met to 0.007 D with matching on. Each preset's
  notes say what is measured and what is assumed.

  | Stock | Fitted to | Curve error, matching off / on | Sheet's ISO | Matched ISO | Granularity, sheet / fit | Also has |
  |---|---|---|---|---|---|---|
  | `tri-x-400-style` | D-76, 7¾ min | 0.007 / 0.002 D | 350 | 348 | 17 / 16.8 | T-MAX |
  | `tmax-400-style` | D-76, 7½ min | 0.009 / 0.002 D | 348 | 346 | 10 / 9.4 | T-MAX |
  | `tmax-100-style` | D-76, 6½ min | 0.009 / 0.002 D | 92 | 91 | 8 / 8.5 | T-MAX |
  | `tri-x-pan-1999-style` | D-76, 9 min | 0.010 / 0.002 D | 376 | 374 | 17 / 16.0 | T-MAX |
  | `fomapan-100-style` | Microphen, 6 min | 0.031 / 0.002 D | 103 | 103 | 13.5 / 13.5 | D-76 |
  | `fomapan-200-style` | Microphen, 5½ min | 0.017 / 0.004 D | 174 | 172 | 14 / 13.7 | none |
  | `fomapan-400-style` | Microphen, 8½ min | 0.040 / 0.007 D | 312 | 310 | 17.5 / 17.8 | D-76 (ISO 203) |

  - The ISO is 0.8 / H on the sheet's own curve at the normal time, so it is often not the box speed.
  - Kodak: the sensitivity legends are swapped (the lower density must be the more sensitive curve).
    MTF is capped at 100%: the part above is the developer's edge effect, which the development model adds.
    Sensitivities are divided by the wavelength.
  - The maximum density is not in the sheets. The fit keeps it near a plausible value (2.8 to 3.2), because
    without that it stopped at the end of the chart and flattened highlights.
  - `tri-x-400-style` was refitted this way, so it changed slightly from its first version (ISO 390 before).
  - T-Max 100's D-76 times are unreadable in the PDF. 6, 7½ and 10 min were deduced from the widths of the
    missing digits and the contrast index chart.
  - The 1999 Tri-X sheet gives no development time for its sensitivity chart; it fits the 11 min curve best.
  - **Foma's leaflets** need more assumptions:
    - The spectral chart was measured with a 2850 K lamp, which is divided out once, when the stock is made. It is not
      a property of the film, so the RAW's white balance stays untouched. The 400 leaflet doesn't name its lamp.
    - That chart has no numbers on its vertical axis. A height of 2 decades is **assumed**
      (`SPECTROGRAM_DECADES`). At 1.5 or 2.5, blue against green changes by about 0.1 log.
    - Exposures are relative; the speed comes from the speed-time chart.
    - The leaflets for 100 and 400 print **the same drawing of tone curves** with different times. It fits the 400's
      contrast chart better, so the 100 uses only its shape, scaled to the 100's own contrast, speed and fog.
      The D-76 curves of both are rebuilt the same way, because Foma prints none.
    - Fomapan 200's D-76 contrast chart looks wrong (a straight line into the speed curve), so it has no D-76.
- **`tmax-standard` and `microphen-standard`** (built 2026-12-22): like `d76-standard`, with assumed chemistry values.
  T-MAX is at 20 or 24 °C, whichever the film's sheet uses.
- **Not as easy as they looked:** Plus-X has no D-76 curves and no spectral sensitivity on its sheet. HP5+ and SFX have one
  curve at one time, with relative exposure. The FP4 file is for respooled cine film and has only a table of times.
  Acros 100 II (D-76, Microfine) and Delta 3200 (DD-X, Microphen) have curves, but as images.
- **D9: batch work, with a sidecar per image** (built 2026-12-22). `batch.py` does the work;
  `filmsim batch apply` / `batch export` and *File → Shoot* use it.
  - Applying a session preset writes each image its own complete `.rdv`. Existing ones stay
    unless replacing is asked for; one that can't be read is never replaced.
  - Export renders each image with its own sidecar, as `<image>.jpg` (user, 2026-12-24; it was `<image>_<stock>.jpg`). An image without
    a sidecar is skipped, not given a default look. Existing pictures stay unless asked.
  - A failing image doesn't stop the rest; failures are listed.
  - A folder counts only its RAW files, because its TIFFs and JPEGs are often exports.
  - The window stays open beside the main one: double-click an image to open and correct it.
    A filmstrip with thumbnails was suggested, but not confirmed or built.
- **D10: white balance** (built 2026-12-22). A filter in front of the film
  (`sim/white_balance.py`); the default stays `none`, which is the same decode as before.
  - Controls: neutral picker, light sources, temperature and tint, multipliers, as shot, and
    red and blue sliders (`wb_red_ev`, `wb_blue_ev`) that work on top of any mode.
  - The picker measures the *input* at the spot (camera RGB, following the lens correction),
    not the scan. It sets `custom` and returns the red and blue sliders to 0.
  - Temperatures are blackbodies; 6500 K with tint 0 is no filter. Tint is Duv × 3000, positive
    for greenish light. The light-source values are typical ones, not measured lamps.
  - A RAW is decoded once to camera RGB with nothing clipped, and the filter is applied after
    it (`Source` / `RawSource` in `io/raw.py`): about 10 ms a change instead of a 4 s decode.
    Against decoding with the filtered multipliers, on four RAFs: no bias (up to 1e-4, or 7e-4 with
    much clipping and a strong filter), mean difference 1e-4 to 3e-3. Single pixels on hard
    edges differ more, because the demosaic sees other values. So sidecars that already use
    `as_shot` or `custom` are not bit-identical to before.
  - `as_shot` and `custom` keep LibRaw's rule that the smallest multiplier is 1; `temperature`
    and the sliders hold green. Clipped areas stay neutral under any filter, except with
    highlight reconstruction, which gives them their surroundings' colour.

### Planned stock presets (user's wish list, 2026-12-22; for later)

The built-in stocks should become films people know and like, plus some experiments that only
this software can make. **Bold** = asked for by the user; the rest are Claude's additions.

| Group | Stocks | Needs first |
|---|---|---|
| B&W negative | **Kodak Tri-X 400**, **Ilford HP5+**, **Fomapan** (100, 200, 400), Ilford FP4+, Pan F+ and Delta 3200, Kodak T-Max 100, 400 and P3200, Kodak Plus-X, Fuji Neopan Acros 100 | Nothing: works today. Made: Double-X, Neopan 400 and 1600, Tri-X, HP5+, FP4+, Fomapan, T-Max 100 and 400, Plus-X, Pan F+, Delta 3200, Acros 100 II |
| Colour negative | **Kodak Portra** (160, 400, 800), **Kodak Gold 200**, **Kodak Ektar 100**, **Fuji Superia X-TRA 400**, **Fuji Pro 400H**, Kodak Ultramax 400, Agfa Vista 200 | Nothing. Made: Royal Gold 400, Superia 100 to 1600, Reala, Pro 160S, 160C and 800Z, Portra 160, 400 and 800, Gold 200, Ektar 100, Superia, Pro 400H. Pro 400H has a fourth, cyan-sensitive layer that acts through inhibition; Superia's sheet shows only three. |
| Tungsten and cinema | **CineStill 800T**, Kodak Vision3 500T and 250D | Made: all three, Vision3 50D and 200T, and the intermediate films Vision 2242, Vision3 2254, Kodak 2234 and 2366. |
| False colour | **LomoChrome Purple**, Kodak Aerochrome | Purple: made, as a reconstruction fitted to a colour chart. Aerochrome: made, with estimated infrared. |
| Reversal | **Fuji Velvia 50**, **Kodachrome 64**, Fuji Provia 100F and Astia 100F, Kodak Ektachrome E100 | Made: Velvia 50 and 100, Provia 100F, Astia 100F, Kodachrome 25, 64 and 200, Ektachrome E100, 100D and 64T, Provia 400X, Velvia 100F, Sensia 100, T64, Tri-X Reversal. |
| Instant | **Polaroid** (asked for 2026-12-23) | Made: 600, 669, 690, 667, 64T, 664, and 55 and 665 as print and as negative. |
| Infrared B&W | Kodak HIE, Ilford SFX 200, Rollei Infrared | Made: HIE, SFX 200 and Rollei Infrared 400, with estimated infrared. |

**Experiments** (all made: masked Kodachrome, redscale, Tri-X in colour, no antihalation, swapped dyes, orthochromatic)

- The existing `impossible-no-yellow-filter`.
- **Tri-X in colour:** Tri-X's grain in the colour layers of Portra or Gold. (Assumption: the
  layer order, sensitivities and dyes come from the colour film, the grain from Tri-X.)
- Redscale: colour film exposed through its base, so the layer order is reversed.
- Kodachrome with an orange mask and DIR couplers, which it never had.
- Portra without antihalation, for a CineStill-like glow on daylight film.
- Swapped dyes: each layer forms another layer's colour.
- Orthochromatic colour film: no red-sensitive layer.
- Cross-processing: slide film in C-41, as a development preset. Made: `c41-cross-process`.

**Rules for making them**

- A preset must not claim to be a real film on made-up numbers. Until a stock is matched to
  published data (usable licence, §2.5), its name and notes say it is an approximation, for
  example "Tri-X 400 style".
- Each stock is checked with `filmsim calibrate` (speed, contrast, grain) against the figures
  it aims for, and the notes say where those came from.
- The `generic-*` stocks stay, because sessions and tests refer to them.
- Tungsten films set `balance: tungsten` in the stock (built 2026-12-22).

### Still open: questions for the user

The user pointed to spektrafilm's profiles (2026-12-22). They are studied in
`reports/Spektrafilm profile format mapping.md`. Its
recommendations, **not confirmed by the user yet:** an importer that converts a user's own copy
into local presets (Portra 400 first), nothing derived from spektrafilm bundled, and bundled
stocks digitised from the makers' datasheets, starting with Tri-X 400 in D-76 (Kodak F-4017).
Datasheet sensitivities are per unit of energy, and filmsim counts photons: divide by the
wavelength when importing any.

**Datasheets (2026-12-22).** The user collected 31 PDFs (35 since 2026-12-23) in `datasheets/` of the main checkout. They are
copyrighted: the folder is git-ignored, and only points we trace ourselves are committed. Tri-X 400
itself comes from Kodak's F-4017 (2016), downloaded from Kodak; the two Tri-X files in the folder are
one and the same 1999 sheet.
- *Vector charts, readable exactly with `tools/trace_datasheet.py` (add an entry per sheet):* Portra 160
  and 400, Ektar 100, Gold 200, Royal Gold 400, T-Max 100 and 400, Plus-X, the 1999 Tri-X, Fomapan
  100–400, and the chart pages of Pro 400H, Superia X-TRA 400 and Velvia 100, and Provia 100F's sensitivities.
  Traced and checked: the B&W ones, Portra 160 and 400, Ektar 100, Gold 200, Superia, Pro 400H and Velvia 100. Royal Gold 400 is only
  judged from the PDF's contents.
- *Bitmap charts, traced by snapping hand-set points to the ink (same tool, `images`), and checked by eye:* all of Velvia 50, and
  Provia 100F's tone, dye and MTF charts. This section used to call them vector charts.
- *Mostly pictures, to be traced by hand or from pixels:* SFX, XP2, Neopan 400, 2443 (Aerochrome).
  Traced: HP5+, 500T, 250D, Pan F+, Delta 3200 and Acros II.
- *Papers* (not in the folder; downloaded 2026-12-22): Kodak Alaris E-4070 (Endura Premier) and Ilford's Multigrade IV RC fact sheet, both vector.
- *Unclear:* `ILFORD-FP4-TYPE517.pdf` is one page without a chart that could be found; the older Acros 100
  has unreadable text; Ektachrome 100D 5294 has outlined text.

### Faster development of colour film (user, 2026-12-24)

Portra 400, analytic grain, 40 MP RAF, Ryzen 9800X3D: development 1.3 → 0.7 s at 0.5 and 5.2 → 2.8 s at full size; a whole film edit at 0.5 1.8 → 1.2 s, a whole render at full size 7.4 → 5.0 s.
Pictures stay within 0.00004 of the range, and tiles still give exactly the whole picture.

- **There was no lock-up.** Half the time went into `np.interp`, 21 calls per tile. `fast.interp` does the same for many pixels at once, in single precision; curves and single values still go to NumPy.
- **Then the threads did hold each other up**: 16 threads did 164 tiles a second, 16 processes 359. Reusing memory instead of handing it back to Windows gave 200, in a test only: such an allocator is too risky to ship.
  Releasing Python's lock in the compiled loops made no difference. The rest is probably the many small NumPy steps. The cure for both is fewer, larger steps: `picture_coverage`, `dye_statistics` and
  `dye_grain` in `grain.py` do a dye layer in a few passes. Now 8 threads do 290.
- `amount_variance`, `third_moment` and `far_share` stay as the exact formulas, for calibration and wherever `picture_statistics` doesn't apply (slide film, large clumps). A test compares the two.
- For the compiler: a loop that reads all over a table does only that, and sums get a loop of their own, or the last pixels of a strip are rounded differently.
- B&W film gained nothing here: it takes other formulas (`silver_grain`), which could be merged in the same way.

### The preview is always analytic (user, 2026-12-24)

- Monte Carlo grain is for exports only (window, batch and command line). The grain setting stays with the image; the preview ignores it, so it can't hang for minutes. This replaces what older entries say about Monte Carlo previews.

### Progress of exports (user, 2026-12-24)

- The export and batch windows show how far an export is, and what it is doing, and about how long is left. `CancelToken` carries it, since it goes along with a render anyway: `plan` (steps and
  their rough cost, in `batch.render_file`), `begin` and `advance`. Since 2026-12-31 previews have a plan too, without opening and saving.
- Development counts finished tiles. Monte Carlo grain counts finished blocks within each layer, on the card and on the CPU, where a tile alone can take many minutes.
- Opening a RAW and saving can't tell how far they are, so the bar stands still for up to 3.5 s there. The costs were measured on one computer: elsewhere the bar may move unevenly.
- **Exporting doesn't block the main window** (user, 2026-12-30; `gui/export_window.py`): export an image, then open another folder and go on editing there. An export started meanwhile waits for those before it.
  Each one keeps the settings it was started with, so later edits don't reach it. This replaces the blocking progress window of 2026-12-25.
  - The window doesn't take the focus, and closing it doesn't stop anything: the status bar shows the progress, and a click there opens it again. *Cancel* stops the running export only.
  - A failed export is told in that window, not in a box that has to be answered. The same file can't be chosen while it is still being exported. Quitting asks first.
- **The batch window shows the time left too** (user, 2026-12-25), for the whole batch: the average time per exported image so far, times the images to go, counting down in between. The average is taken over the
  batch as a whole, because images overlap; skipped and failed ones don't count as exported. Until the first image is exported it goes by that image's own progress.

### OpenCL instead of CUDA (user, 2026-12-24)

Decided by the user: the graphics card is used through OpenCL only, so that NVIDIA, AMD, Intel and Apple cards can work. Measurements: `reports/OpenCL viability.md`.

- **Built: Monte Carlo grain** (`sim/gpu.py`, `sim/grains.cl`). It replaces numba-cuda. `pyopencl` is a normal dependency (2.3 MB, the driver brings the rest) and the extra `gpu` is gone. 40 MP, Portra 400,
  RTX 3090: 56 s for the whole render, it was 2 min 24 s.
- **The CPU code stays**, as the reference that tests compare with and for computers without a usable card.
- **Rules for kernels:** OpenCL C 1.2 and no double precision, since Apple has nothing newer and its cards, like some of Intel's, have no doubles. What needs doubles (counting grains, tables) is done on the CPU.
- **"Faster Monte Carlo grain" is gone.** Random numbers are the first 32 bits of the CPU's, not 23: as fast, and hardly a grain moves. An old `fast_grain` in `config.json` is ignored.
- **Self-test:** a card is used only if it draws twelve known pixels of silver and twelve of dye as the CPU does. Then launches grow until they take 0.2 s, so slow cards stay below Windows' limit of 2 s.
- **Which card:** one with memory of its own before one that shares the computer's, then the one with the most memory. `FILMSIM_GPU_DEVICE` picks another by name.
- **Tested on** an RTX 3090 and with Intel's OpenCL on the CPU. Not on an Intel graphics card.
  The user tried two more on 2026-12-31, and both work as expected, OpenCL included: an AMD 6800 XT on Linux (Monte Carlo takes about a minute at 5456 × 3632),
  and an M4 Pro on macOS 27 (about a minute at 40 MP). On macOS, the `pip` package may not find Apple's driver: PyOpenCL's documentation names the conda
  package `ocl_icd_wrapper_apple` for that. Apple has called OpenCL deprecated since macOS 10.14.
- **Built: the analytic render** (`sim/gpu_film.py`, `sim/film.cl`; 2026-12-24): exposure, light spread, development with grain, clumps, scan and print, for negatives, slides, cross-processing, B&W and paper.
  Everything per film (tables, kernels, scanner and enlarger settings) comes from the CPU's own functions; only the work per pixel is written twice. So a change to a formula per pixel has to be made in both,
  and `tests/test_gpu_film.py` compares them: 80 renders, at pixels of 1, 5 and 60 µm.
  - Seconds after an edit, 40 MP RAF, RTX 3090, CPU → card: at 0.5 Portra 400 1.21 → 0.21, Velvia 50 1.44 → 0.22, Tri-X 0.62 → 0.07, a print of Portra 2.2 → 0.6; at 1 Portra 5.3 → 0.83, Tri-X 2.6 → 0.37.
    The pictures differ by 0.0000002 of the range on average, by 0.0003 at most.
  - *On the CPU still:* opening and saving, lens, denoise and tone, and the exposure of films that see infrared (all else of those is on the card).
  - *Each step takes pictures from either memory.* What doesn't fit on the card is done in strips, the light spread on the CPU. If the card fails, the step or the whole render goes to the CPU.
    The first render checks a small wedge against the CPU; if that is off, the card only does Monte Carlo.
  - Monte Carlo exports use the card for exposure and scan too.
- **The enlarger's neutral filters are kept** per film, paper and light: the search took half a second per print.
- **Batches overlap** (user, 2026-12-24; `batch.export`): one picture renders while the next is opened and the last one saved; with a card two RAWs are opened and two PNGs packed side by side. Results are still
  told in order. Seconds per 40 MP picture with the user's own settings: JPEG 7.3 on the CPU before, 3.9 with the card one by one, 2.2 overlapped; PNG 6.3 → 2.9. Opening RAWs is now what takes longest.
- **RAWs open slowly on macOS** (about 10 s for a 40 MP X-Trans RAF; user, 2026-12-31): the macOS package of rawpy 0.28.0 is built without OpenMP, so LibRaw decodes on one thread.
  The Windows and Linux packages have it. Measured on Windows with 16 threads, for one 40 MP RAF: 2.1 s with all threads, 13.8 s with one. A single demosaic pass instead of three takes 7.5 s with one thread.
- **An X-Trans demosaic of our own** (`io/xtrans.py`; user, 2026-12-31, after first deciding against one): on by default on macOS, a choice in the preferences elsewhere (*Performance*, `own_demosaic`).
  The condition was that tests show the same quality as LibRaw: `tests/test_xtrans.py`.
  - The method is the same, Markesteijn in three passes, written after dcraw 9.28, whose X-Trans code is "free for all uses". LibRaw's own source (LGPL) was only looked at for its constants and to compare.
  - *Quality:* on made-up RAWs that fit into one of LibRaw's tiles, 99.98% of the pixels are identical (99.8% on a smooth clipped gradient); the rest is rounding. The distance to the true picture is the same as LibRaw's.
  - *LibRaw's tiles* overwrite margins that their neighbours still read, and 16 shared pixels are too few. So along their edges its picture differs a little, about 1% of all pixels, and with several threads on every decode.
    Here nothing is overwritten and tiles share 32 pixels: the result is always the same, whatever the tile size or number of threads.
  - *Speed,* 40 MP on Windows with 16 threads: 0.9 to 1.2 s, LibRaw 2.0 s. Unpacking a compressed RAF stays with LibRaw: 0.2 s, with one thread 1.3 s.
    26 MP on a Mac with an M5: 1.3 s with unpacking, LibRaw on its one thread 7 to 8 s.
  - *ARM processors* (2026-12-31): LibRaw's builds for them round once where a product is added (`fastmath` "contract"), others round twice. `_tile` and `_to_srgb` follow the processor, else 0.35% of the pixels
    of the finest test picture differ instead of 0.01%. Neither is closer to the true picture. Two real RAFs (X-T3, X-T4) pass `test_real_raws`; away from LibRaw's tile edges 0.02 and 0.03% of their pixels differ.
  - *The camera's own crop* (2027-01-01): LibRaw 0.22 opens some RAFs of 40 MP cameras with the crop that the file names. It decodes them rightly, but the colour pattern it tells is nonsense, so our decoder left them to LibRaw.
    The pattern is now read from the RAF then (`raf.xtrans_pattern`). 14 files from an X100VI pass `test_real_raws`, which now also fails if LibRaw took over.
  - It works with numba's simplest scheduler too, which Macs get. LibRaw takes over for patterns it doesn't know. Bayer RAWs always go to LibRaw.
  - `SRGB_TO_XYZ` now has the digits of LibRaw 0.22, before those of an older version. White balance filters change by about 1 part in 1000 at most.
  - Building `rawpy` with Homebrew's LibRaw, the earlier decision, is still described in `docs/install.md`. Its macOS 27 build (0.22.3) was checked: demosaic and Fuji's decompression run in parallel. Not tried on a Mac yet.
- **LibRaw's X-Trans decode isn't repeatable:** two decodes of one RAF differ in about 1 pixel in 3000, by up to 0.06 in a few. So two exports of a RAF are not the same file. The render itself repeats exactly.
- **Packages for macOS and Linux too** (user, 2027-01-01; `tools/package.py`, before `package_windows.py`): one script that makes the package of the system it runs on, as PyInstaller can't make others. Not signed for now.
  - *macOS:* `filmsim.app` with both programs inside. numba keeps its compiled loops in `~/Library/Caches/filmsim`, since a file added to the app would break its seal.
  - *Icon* (user, 2027-01-01; made by GPT-Astra-6.3): three curled sheets of film, blue, green and red, for the layers. `gui/icon.svg`, and `gui/icon-small.svg` up to 24 pixels, without perforation, as four holes looked like a face.
    The files that Windows and macOS want are made from these while packaging.
  - *Linux:* a folder in a tar.gz. It leaves out libstdc++ and libgcc, which graphics drivers need as new as the system has them.
- **Windows package** (user, 2026-12-24; `tools/package.py`, `packaging/`): PyInstaller, one folder with `filmsim-gui.exe` and `filmsim.exe`, 128 MB as a zip, not signed. The app's code is in it as `.py` files, since numba
  only keeps compiled loops for those; the first render on a computer compiles them (17 s here). Instructions: `docs/install.md`. The user tests Linux on a machine without a screen.
- **Releases** (user, 2026-12-26): `do-windows-release.cmd` runs `tools/release_windows.py`: everything committed, ruff, all tests, then the package from a clean copy of the commit, with the commit in the zip's name.
  `filmsim-gui.exe --check` opens the packaged window unseen and waits for its first render. It doesn't tag or upload.
- The old CUDA code, `tools/opencl_prototype/`, is in the git history, last in commit 41ac73e.

### Faster Monte Carlo grain, and the developed film is kept (user, 2026-12-24)

- (Replaced, see "OpenCL instead of CUDA".) **Faster Monte Carlo grain** is a preference (Performance page, off by default) with a note that a few grains change. It counts for the graphics card only, and the badge says "GPU, faster".
  Portra 400 at 40 MP on an RTX 3090: 158 → 69 s. The random numbers are the first 23 bits of the usual ones, so no double precision is needed.
  The change is 0.1 to 0.5% of the grain's own strength (another seed: 141%); mean, strength, skewness and neighbour correlation stay. On a 40 MP photo 99.95% of the 8-bit values are the same,
  0.0024% differ by more than 5 levels, the largest by 65. Like the card itself it is not stored with the image.
- **The developed film is kept** with the image for previews up to 12 MP, so changing the scan or print settings doesn't develop it again. At 0.5: a scan edit 1.9 → 0.05 s (Portra 400) and
  0.6 → 0.04 s (Tri-X), a print edit 3.2 → 1.3 s and 1.0 → 0.4 s. The key is every input, film, stock and development setting, so anything else develops it again. Nothing after `_develop` may write to its arrays.

### Quick speed gains (user, 2026-12-24)

40 MP RAF, Ryzen 9800X3D, seconds before → after: Portra 400 at 0.5 2.2 → 1.8, at 1 9.6 → 7.8; Tri-X at 0.5 1.1 → 0.6, at 1 4.4 → 2.6; opening a RAW with a filter 4.7 → 2.4;
saving a JPEG 0.7 → 0.3, in Display P3 2.5 → 0.8; the window waited 0.43 for each new preview, now 0.002.

- **`fast.py`**: compiled loops in single precision, with polynomials for log and exp, since numba has no vector version of those. Used for the scan, the sRGB curve, the dye tables, the light spread's
  transfer, the grain tables, the noise field and saving. Pictures differ from before by at most 0.00004 of the range (14 films, scans and prints), and a seed keeps its grain.
- **Tiles and thread counts still give exactly the same picture.** Two rules for that: never choose between two ways of working something out by the size of the piece, and no `reassoc` for the compiler.
- **One decode for the before view**: it is made from the camera decode, so its edges differ a little from the plain decode. The film picture doesn't change.
- **The halation table is kept** between renders, the screen picture is made in the render thread, and the clipping overlay only when it is shown.
- **Development hardly gained** (5.8 → 5.6 at full size). The explanation first given here (threads blocked by temporary arrays) was mostly wrong, see "Faster development of colour film" above.

### Dark theme (user request, 2026-12-24)
- *View › Theme*: follow system (default), light or dark. It applies at once and is kept in `config.json` (`theme`), for the computer and not the image.
- Qt draws it (`setColorScheme`). New widgets should take their colours from the palette, or use ones that can be read on both, such as `ERROR` and `WARNING` in `gui/theme.py`.

### Histogram (user request, 2026-12-24)
- A panel below the presets, which can be moved to the right-hand column. It counts the 8-bit values of the picture on screen, after film, scan or print, in the render thread.
- Full black and full white don't set its height, so clipped areas may run off the top instead of flattening the rest.
- `LAYOUT_VERSION` is now 2, so a saved window layout is reset once.

### Phase 8, simulation correctness (2026-12-24)

Research: `reports/Film simulation physics correctness.md`. Existing images render differently after this, because
sidecars store settings, not the engine.

- **A faster way to grain than Monte Carlo.** Analytic grain now also has Monte Carlo's skewness and its correlation between neighbouring pixels, both worked out from the grains' sizes, not tuned.
  Tests compare the two (`tests/test_grain_shape.py`). Other published methods were read and are slower or draw the same thing. Monte Carlo stays as the reference.
  - *Big grains have big clouds.* One mean cloud size made the noise of single pixels 15 to 20% too strong. Reach now follows the grains that make the noise, tone by tone.
- **Colour negative grain falls with density.** Kodak's charts for 500T and 250D show the most grain in the shadows, ours had the most in the highlights. The couplers around the fast grains run out:
  each population has a `dye_limit`. Films without such a chart get the middle of those two. In Monte Carlo the couplers run out with the *expected* dye, or tones would depend on the pixel size.
- **Dye clouds are smaller**: 1.4 to 1.8 µm in radius on Portra 400, it was 3 to 4. Measured in C-41 magenta layers: 1.1 to 1.75. Grain is sharper.
- **Density of dye in clouds.** Dye in clouds takes less light than the same dye spread evenly. The renderer knew this, the fits and their tests didn't, so slides rendered 0.1 to 0.8 D too light in the blacks (by the older estimate, 0.6 by the present one)
  (worst: Ektachrome 64T and 100D). `film_spectrum` in the tools now includes it, and all colour films were fitted again.
- **Light:** the scene is CIE daylight D65, the light box D50, the sheets' daylight D55, instead of blackbodies.
- **Reciprocity failure:** `stock.reciprocity` from the makers' tables, used when the image has an "exposure time on film". Empty means no loss. It isn't taken from the RAW: that is the camera's time, not the film's.
- **Development time:** contrast grows as published, per kind of image (`GROWTH` in `sim/develop.py`). C-41 push 1 is 3:45, as Kodak says; it was 4:13.
- **Halation** by Fresnel's formula for each base, with thickness and antihalation from the sheets. **Light scatter** of films without an MTF chart comes from a relative or a published figure (`scatter_um`).
- **Condenser enlarger:** Kodak's curve of 1926 (Tuttle) in place of the factor 1.2.
- **Spectra from RGB:** `jakob_hanika` is the default for new images. It comes closest to measured leaves. Sidecars keep their own value.
- **Clumps in the B&W stocks** are 1.25 µm in radius with 45 grains each, they were 4 µm with 450 (decided by the user). Measured spectra of four films leave no room for larger ones. All B&W films were fitted
  again, now also to how grain changes with tone: with the root of the density, as the BBC measured. Granularity over 48 µm stays that of the sheets, so finer grain means *more* noise in single
  pixels (Tri-X's mid-grey at 4.7 µm per pixel: 0.125 D, it was 0.094) and about the same once pixels are averaged. Less noise in the mid-tones is only possible with a lower granularity than the sheets give.
- **Infrared film** (`sim/infrared.py`, group Experimental): Aerochrome, HIE and SFX 200 from their sheets. A camera records no infrared, so it is estimated from colour: slopes go on past red, green plants
  jump, blue skies go dark. Only films with `sensitivity.infrared` use it. Off by about 0.6 stops on natural things; dyes, paint and dark cloth can be quite wrong.
  - *Filters on the lens:* `stock.lens_filter` is the one the film was measured with, `input.infrared.lens_filter` changes it. They work with every film. Exposure is raised for the filter, so a grey stays as bright.
  - *Aerochrome* is Kodak's 1443, at the sheet's speed of 40 (its sister EIR was sold for EI 100 to 200). The curves are for AR-5, a gentler process than E-6. Greys come out blue-green, as the sheet says; they are not corrected.
  - *HIE's glow:* no antihalation layer. The base returns a quarter of the exposure, set so that the MTF starts at 80% as Kodak's chart does.
- **Before distributing:** US patent 12705810 B2 covers a similar kind of analytic grain. A legal question, not looked into.

### Known gaps

- The scanner's colour bands (660/545/450 nm) are plausible values, not a measured scanner. A Frontier's are near 630/537/464, in the notes, not used.
- Halation follows from the base's refraction and thickness, but nobody has published measurements to compare with. The strength of colour film's antihalation layer (0.9) is assumed.
- The native blue sensitivity is an approximate curve that reaches too far (half at 485 nm, a measured film has it at 447). Stocks made from datasheets don't use it.
- Dye clouds were measured only in C-41 film. Those of slides are assumed.
- No reciprocity data beyond 1 s for today's Portra, Ektar, Gold and Vision3.
- `camera_ssf` has been tried with real cameras' measurements, but not with a photo from one of them.
- Settings files hold the values of all curves, but not the simulation: fixing the engine can change how old settings render.

### Settled questions that older entries still mention

- *Semi-transparent silver* (Phase 2 Q): added as `dye.grain_transmittance`.
- *Granularity and long latitude together* (Phase 2 finding): solved with tabular grains
  and three populations.
- *Dye clouds blurring the image:* allowed, see the rules above.

## Confirmed before Phase 1

Confirmed with the user on 2026-12-21 (brief §2), before Phase 1 started.

| § | Decision |
|---|----------|
| 2.1 GUI toolkit | **PySide6 + pyqtgraph** |
| 2.2 Environment | **Python 3.15 from python.org + plain `venv`/pip** (not uv; Anaconda's Python 3.13 until 2026-12-30). `pyproject.toml` is standard, so uv can be adopted later. Tooling: ruff, pytest, pytest-qt. |
| 2.3 Preset syntax | **Strict JSON on save**, `notes` on every preset; **JSONC accepted on load** (comments and trailing commas stripped). |
| 2.4 Curve files | **Inline arrays and CSV references** (relative path), plus an **Embed** action that inlines a referenced curve as `sampled`. |
| 2.5 Licence | **MIT**. Consequence: GPL-licensed data (e.g. agx-emulsion/darktable curves) must **not** be bundled. (Since 28 May 2026 spektrafilm's profiles, formerly agx-emulsion, are CC BY-SA 4.0 and its code GPLv3. Neither can become MIT, so this still holds.) Check every data source's licence before importing. |
| 2.6 White balance into film | **None** by default; `as_shot` / `custom` behave like a conversion filter on the lens. |

## Implementation decisions taken during Phase 1

- **PySide6 pinned `<6.10`** (until 2026-12-30, see *Settled or built since*). Anaconda's `python.exe` ships `msvcp140.dll`
  14.42; PySide6 6.10+ needs a newer runtime and fails with "DLL load failed
  while importing QtCore". 6.8/6.9 work.
- **Per-population `sensitivity` (schema extension).** A grain population may
  carry its own optional `sensitivity`, overriding the layer's. This expresses
  variable-contrast paper (the §4.4 generality test) as one mixed-emulsion layer
  whose blue-sensitive, narrow-spread population gives high contrast and whose
  green-sensitive, wide-spread population gives low contrast. That is how such
  papers are made, and contrast then emerges from the populations. The
  two-layer form is also expressible.
- **Discriminator change replaces wholesale.** When a child changes the
  discriminator of a nested union object (`model` of a spectral curve, `mode`
  of a response/MTF/halation/mask removal, or `role` of a layer), the child's
  object replaces the parent's instead of deep-merging. Otherwise fields of the
  old variant would leak into the new one. The top-level `mode` of an output
  preset still merges normally.
- **Sampled curves must match the app grid exactly** (`start_nm`, `step_nm` and
  length). That's the §4.9 "length doesn't match the grid" error.
- **`hits_to_develop` is an integer ≥ 0.** A value of 0 triggers the `< 1`
  warning.
- (Removed 2027-01-01, with the placeholder renderer.) **Placeholder exposure mapping.** The placeholder maps linear scene value
  `v` to `log10 H = log10(v / 0.18) + log10(8 / box_iso)`. Mid-grey sits about
  one decade above the ISO speed point. This is only so that target curves are
  drawn in plausible logH units. It is not physics.

## Phase 2 (B&W pipeline): implementation decisions

Started 2026-12-21. These are first-model choices. Later decisions and open questions are D1–D10
under "Start here".

### Engine and scope

- **The engine lives in `src/filmsim/sim/`** (headless). `render/physical.py`
  renders pictures with it.
- **The physical renderer handles film stocks whose emulsion layers all form
  `silver`, with `scan` output.** That covers single- and multi-layer B&W,
  negative or reversal-processed. Colour dyes (Phase 3), paper stocks and print
  output (Phase 4) still go to the placeholder, which keeps its red
  PLACEHOLDER badge and names the reason. Simulation output shows a neutral
  badge with the engine, grain mode and µm per pixel.
- **CPU first: numpy plus numba** (`numba` added as a dependency). The Monte
  Carlo kernel is written as plain loops, so it can move to numba.cuda or Warp
  in Phase 5. Torch is not used yet: the spectral integration collapses to a
  3-vector per population (see below), so the spectral stage needs no FFTs or
  GPU yet.

### Exposure

- **Spectral upsampling `smooth`** (new default; `placeholder` is kept as an
  alias): the smoothest reflectance (minimum second-difference energy) that
  reproduces the RGB exactly through the CIE 1931 observer, times the
  illuminant. It is linear, so exposure per population is `rgb · w`, which is
  exact and cheap. Saturated colours get small negative lobes, and exposure is
  clamped at 0. (`smits`, `jakob_hanika` and `camera_ssf` were built later, see above.)
- **Spectral tails (added after review).** Below 400 nm and above 700 nm the
  observer is nearly blind, so the colour data doesn't constrain the
  spectrum there. Minimum curvature alone kept ramping: pure red peaked at
  780 nm with reflectance 2.3, and blue at 380 nm with 1.8. Now the basis is
  flat beyond those edges (built into the solve, so greys still round-trip
  exactly), and each pixel's tail reflectance is clamped to [0, max(rgb)].
  Saturated primaries are off by less than 0.005 in RGB after the round
  trip. An RGB image holds no real information beyond about 700 nm (and the
  sensor's IR-cut filter removed it anyway), so infrared stocks will need an
  explicit IR model or `camera_ssf` data.
- **CIE 1931 CMFs come from the Wyman–Sloan–Shirley (2013) analytic fit**, so
  no CIE tables are bundled. **The illuminant is a 6504 K blackbody** standing
  in for D65. (TODO: real D65 from the CIE daylight basis.)
- **Metering:** the film is exposed as if metered at its box speed. Scene
  mid-grey (0.18) gets `8 / box_iso` lux·s, which is the Phase 1 convention.
  The session exposure offset and `push_pull_stops` (rated at
  `box_iso · 2^push`) scale this. Film speed itself emerges from the grains;
  `filmsim calibrate` measures it.
- **Exposure never depends on the picture** (user, 2026-12-25): 1.0 is always the sensor's
  white level. LibRaw's `adjust_maximum_thr` is off; it took the brightest value for white
  when that was a little lower, which made some pictures up to 0.4 EV brighter (0.08 EV at
  most in 8 test RAFs). Those now come out that much darker.
- **`white_balance: none` now uses the camera's daylight multipliers** for
  RAWs. In Phase 1 it used unit multipliers, which left LibRaw's camera → sRGB
  matrix applied to non-white-balanced data (a green cast). `custom` WB is now
  relative to daylight for RAWs, as it already was for TIFF/PNG.

### Grain and tone (§3.1, §3.2)

- **Boolean model with opaque developed grains.** A developed grain is an
  opaque disc of area `c · a`. The crystal's projected area `a` sets its photon
  catch, and the covering factor `c` (developed silver vs. crystal) is
  normalised so that full development gives the dye's `max_density`.
  Consequence: `max_density` sets the density scale, the populations set the
  shape of the curve, speed and grain, and at a fixed D-max, granularity
  depends mainly on grain count and size dispersion, not on mean size.
  (Per-grain opacity was added later: `dye.grain_transmittance`.)
- **Development probability** = regularised incomplete gamma `P(k, qe·a·φ)`.
  This is exact for integer `hits_to_develop` and continuous for the
  fractional thresholds that development time produces. Fog:
  `f + (1 − f)·P`. Reversal: the complement.
- **The analytic preview** uses the exact mean `E[T] = exp(−Λ)` and the
  Boolean-model covariance integrated over the pixel (scanner aperture). That
  is Selwyn's law for large pixels, with an exact multi-size correction table
  κ(Λ) per layer, and log-normal pixel noise with matched mean and variance.
  The noise is correlated over the grain size when pixels approach it.
- **Monte Carlo** generates every grain from hashed cells (counter-based RNG),
  fixed in film coordinates. Grains are rasterised on a sub-pixel grid at
  about 0.7 × the smallest developed radius, then box-averaged. When the pixel
  is too large for that (more than 128 × 128 sub-samples per pixel), the render says
  it is under-resolved.
- **Validation:** analytic and Monte Carlo agree to within about 0.01 D in
  mean density and a few percent in RMS granularity (tests).
- **Response target mode:** the populations' diameter, log σ and count are
  fitted by Nelder–Mead to the points. Points are `[log H (lux·s), D above
  base]` under standard development, before adjacency effects. QE and
  `hits_to_develop` are kept. H is in the light the film is balanced for,
  through its lens filter, if the response has `"light": "balanced"`, as the
  editor writes since 2027-01-01. Without it H is in daylight, as in all curves
  made before, so that films made with them stay the same. The editor shows
  those on the film's own scale (`render/estimate.py`, `daylight_shift`).

### Development (all constants in `sim/develop.py`; D7 replaces them where a stock has published curves)

- `time_scale` t: threshold × t^−0.3 (speed), covering × t^0.5 (density,
  contrast, coarser grain), fog × t^1.5.
- `contrast_scale`: covering multiplier (covering power, not the threshold
  distribution; see D6).
- `solvent_action` s: developed area × (1 − 0.4 s) (finer grain), threshold ×
  (1 + 0.5 s) (speed loss).
- **Exhaustion and DIR couplers** are a single inhibition mechanism. A layer
  releases inhibitor in proportion to the fraction of its grains developed,
  Gaussian-spread over `spread_um`, and the covering factor is multiplied by
  `exp(−Σ strength · spread fraction)`. That gives border and fringe effects
  and compensation. `max_density` is the D-max of the *developed* film, so
  `c` also cancels the same-layer inhibition of a uniform, fully developed
  area.

### Scan (§3.9)

- **Inversion uses the stock's own large-area curve.** `L = (D − D_mid)/|γ̄|`,
  with γ̄ the average gradient from mid − 0.9 to mid + 0.6 log H. The black
  point is clear film (base + fog, or the manual base), mid-grey stays 0.18,
  and a display shoulder follows (linear to 0.6, then an exponential roll-off to 1). Push and exposure offset are
  *not* compensated (a fixed lab scan).
- **The scanner's reference is normal development** (user report, 2026-12-22): this
  stock and process with time, contrast and fog at 1 and no per-layer changes. It used
  to be the curve of the film as actually developed, which cancelled those controls,
  overall and per layer, almost completely. Now they show as on real film: pushing adds
  contrast and density, fog veils the blacks, and developing one layer differently
  gives a colour cast. Standard development renders as before. Solvent, exhaustion and
  DIR strength stay in the reference, so they change grain, edges and colour separation
  but not overall contrast. Mid-grey is re-metered only with `hold_mid_grey` (D5).
- `invert: auto` inverts negatives and leaves reversal-processed film as a
  positive (viewed `T / T_clear`).

### Presets

- **`generic-bw-pan-400` was re-fitted with the harness** to a smooth target
  curve. It now has **three populations** with staggered quantum efficiency
  and measures ISO 395, average gradient 0.69, D-max 2.62 and σ_D×1000 ≈ 38
  (analytic and Monte Carlo agree). The other starter stocks are unchanged
  until their phases.
- **Finding (solved later with tabular grains):** in this model a grain's sensitivity comes only from its
  area × QE. Long latitude then needs either very broad size distributions,
  which gives coarse grain, or several populations staggered in efficiency.
  Two populations could not give both γ ≈ 0.6 over four decades *and*
  σ_D ≈ 0.02. Options for later: a per-population spread of sensitivity
  (efficiency) independent of size, and/or semi-transparent developed grains
  (see above). Both would be schema additions.

### Field limits and GUI (added after review)

- **Hard limits** (validation errors; spinbox range) and **soft limits**
  (slider span) were tightened to sane ranges on every spectral, grain,
  development, scan and input scalar. Examples: band peak and filter-edge cut
  380–780 nm (the spectral grid; a peak outside it would put most of the band
  off-grid), band FWHM 5–400 nm (5 nm = the grid step, 400 nm = the grid span), gain ≤ 10, diameter 0.01–10 µm,
  log σ ≤ 1.5, push ±6 stops, exposure offset ±12 EV. All built-in presets
  are inside the limits.
- **`PreciseSpinBox`**: Qt's double spin box rounds values to its decimals,
  so the calibrated QE 0.0000552 displayed as 0, and an edit wrote 0 back. The
  forms, the population table and the band table now keep full precision and
  show up to 6 significant digits. A typed value outside the limits is
  clamped to the nearest limit. Qt's default silently reverted it, which
  looked like the limit wasn't applied.

### Preview resolution (added after review)

- `render.preview_scale` is now relative to the **full-resolution RAW**
  (1 = every sensor pixel). It used to be relative to LibRaw's half-size
  decode, which capped previews at 50% of the sensor.
- At scale ≤ 0.5 the RAW is still decoded at half size: LibRaw bins 2×2
  photosites, which is fast and has no demosaic artefacts. Above 0.5 it is
  demosaiced at full size. `LinearImage.scale` records which decode was used,
  so film µm per pixel (from the full sensor size) and output size are the
  same either way.
- The default and the built-in sessions went from 0.25 to 0.125, which keeps
  the same preview size. A session saved earlier with 0.25 now previews at
  twice the width; halve it to get the old size back.

### Film format and grain scale (added after review)

- The format (session `film.format`) sets film µm per pixel, so it sets
  how large the grain looks. Its width and height were wrongly marked as not
  affecting the preview; that flag is gone.
- The stock panel's format group has presets for common image areas (135,
  half frame, 110, 120 6×4.5/6×6/6×7/6×9, 4×5, 8×10). It also shows a
  grain-scale readout: film µm per pixel at full size and in the preview,
  the largest grains in pixels, the print size at 300 dpi with its
  enlargement, and a note when the image and frame aspects differ (long
  edges are matched).
- The render badge names the format, e.g. "135 film (36×24 mm) · 8.9 µm/px".

### Grain clumping and the no-blur rule (added after review)

- **No blurring, anywhere.** (Later narrowed by the user: softness that comes from the film
  itself, such as dye clouds, is fine. See Phase 3.) Scans are treated as perfect digital negatives:
  no scanner aperture or MTF is modelled, and noise is never low-pass
  filtered. The analytic preview's old Gaussian blur of the noise field (for
  grains larger than ~0.6 px) is gone. Input downscaling averages pixel areas,
  which is sampling, not blur. RAW denoise is now off by default (it was 0.25)
  and stays available as an opt-in. The inhibitor spread in `covering()` is
  development chemistry (adjacency effects, in µm of film), so it stays.
  `scan.blur_px` and `scan.sharpen` remain user options and default to off.
- **Clumping** (`grain.clumping`: `radius_um`, `grains_per_clump`, `fraction`)
  is a Matérn cluster process. A fraction f of the grains sits in hard-edged
  discs of radius R around Poisson clump centres; the rest are spread at
  random. Exact large-area statistics (`sim/clump.py`), with m the mean number
  of clumps covering a point:
  E[T] = exp(−(1−f)Λ − m(1 − e^{−fΛ/m})). The pixel variance is the grain-level
  variance averaged over the clump cover, plus a clump term from the overlap
  area of two clump discs, integrated over the square pixel. Clumped grains
  overlap more, so the covering factor is re-solved through this to keep
  `max_density`. If every grain is clumped (f = 1), D-max is capped at
  m/ln 10 and a note says so.
- **Rendering.** Clumps with R ≥ px/3 (px/8 until Phase 8: with 1.25 µm clumps that took 8 s instead of 1 s at 0.5×, for the same grain) are placed one by one at hashed film
  positions, shared with Monte Carlo (the same clump sits at the same place
  in both modes, at every scale and ROI). They are rasterised by area at a
  third of R, and the grains inside them are handled statistically. Smaller
  clumps enter the per-pixel statistics. Monte Carlo draws every clumped grain
  inside its clump.
- **Effective clump radius.** Grains of radius r centred uniformly in a disc
  of radius R spread its coverage slightly beyond R. The analytic model uses
  the disc with the same participation area, R_eff = R·√(1 + 0.576 r/R).
  Monte Carlo and analytic means then agree to under 1% up to D 1.5.
- **Finite pixels.** The grain-level variance is now corrected for grains
  straddling pixel edges, using the square pixel's isotropic covariogram and
  the first two moments of the grain covariance. Pixel noise matches Monte
  Carlo within 1% at 8–16 µm and within 3% at 4 µm (it used to be 6–15% high).
  What remains is the neighbour correlation from single grains crossing pixel
  edges (lag-1 r about 0.05 at 8 µm). That is sub-pixel structure, which only
  Monte Carlo renders: approximating it would mean correlating noise across
  pixels.
- **Starter stock.** generic-bw-pan-400 has R = 4 µm, 500 grains per clump and
  20% of grains clumped: ISO 418, gradient 0.71, granularity 47 (analytic) /
  49 (MC), with clumps 28% of the variance. Granularity was already about 2×
  a real ISO 400 film, and clumping raises it further. The single-grain part
  needs Q1 (semi-transparent silver, or finer grains at the same speed: scaling
  diameter by s, density by 1/s² and QE by 1/s² keeps the curve exactly and
  scales grain-level granularity by s).

### Semi-transparent grains, and what sets granularity (added after review)

- `dye.grain_transmittance` (τ, default 0 = opaque). T = τ^N with N the
  number of developed grains covering a point, so E[T] = exp(−(1−τ)Λ) and
  C(r) = E[T]²(exp((1−τ)²E(r)) − 1). Clumping takes (1−τ)Λ. Monte Carlo
  counts the grains covering each sub-sample. Analytic and Monte Carlo agree:
  granularity 47.9 vs 47.9 at τ = 0.6, mean density within ~1%.
- **Correction to the earlier Q1 estimate.** At a fixed max density, fainter
  grains must spread their silver over 1/(1−τ) times the area, so each
  developed grain still adds the same density. Granularity in thin areas is
  essentially Poisson count noise of developed grains times that per-grain
  density, so τ only removes the extra noise from opaque grains hiding each
  other. On the B&W stock: τ 0 / 0.5 / 0.75 / 0.9 gives granularity
  47.3 / 43.2 / 41.5 / 40.0. τ is physically right and needed for dye clouds
  (Phase 3), but it is a weak lever for granularity. The preset stays at
  τ = 0 until a value is chosen.
- **What does set granularity** at a given density, max density and speed:
  σ_D² ∝ D · (Σ nPw²)/(Σ nPw), where w is the density one developed grain
  adds. The variance is dominated by the populations with the largest w,
  here the fast 1.14 µm grains. Lowering it while keeping speed means
  decoupling the light-catching area (speed) from w (silver per grain).
  Ways to do that: finer grains with higher QE (option B), a sensitivity
  spread independent of size, or tabular grains (large catching area, thin,
  so little silver: the T-grain principle, with `grain.shape` and
  `aspect_ratio` already in the schema). Clump noise is separate (about 25 of
  the 47 here) and is set by the clumping parameters.

### Tabular grains: speed from area, silver from volume (added after review)

- A grain's **speed** follows its projected area (it catches light). Its
  **silver**, and so the density it adds (constant covering power), follows
  its volume: projected area × thickness. Cubic grains are as thick as they
  are wide (silver ∝ d³). A tabular population shares one thickness, mean
  diameter ÷ aspect ratio, whatever each grain's diameter: real tabular
  emulsions grow to a fairly uniform thickness.
- `grain.shape` / `grain.aspect_ratio` (layer, default 8 when tabular) and a
  new `Population.aspect_ratio` (blank = the layer's shape) control it. The
  population table has an "AR" column; 0 means "layer". A tabular layer with
  no aspect ratio is now a warning (default 8), not an error.
- **Exact re-tuning rule:** multiplying one population's aspect ratio and its
  grain count by a keeps each grain's speed and the population's density
  share, so the characteristic curve and ISO are identical, while its grain
  noise drops by a (tested). Giving every population the same thickness
  reproduces the old area-based model exactly.
- **Starter stock re-tuned** (generic-bw-pan-400, now tabular): fast
  1.14 µm × 0.062 µm (AR 18.5, 21.6 /µm²), medium 0.4 µm × 0.185 µm (AR 2.16,
  58.4 /µm²), slow 0.37 µm (AR 1, 27.2 /µm²); clumping 8 µm, 10% of grains.
  The result is ISO 401, gradient 0.69, D-max 2.62, and RMS granularity 20.8
  analytic / 21.4 Monte Carlo (it was 47), with clumps 42% of the variance.
  The fast grains' thickness (0.06 µm) is at the thin end of published
  high-aspect-ratio emulsions. Keeping the curve fixes the relative
  thicknesses (fast : medium : slow = 1/6 : 1/2 : 1), not the absolute ones.
- Colour stocks with tabular layers and no aspect ratio now use 8. They are
  still placeholder-rendered in Phase 2, so only their estimated curves
  change.
- Monte Carlo cost rises with the grain count: 107 /µm² against 60 before.

### B&W stock re-tuned for a straight curve (added after review)

- **Problem found:** tones above about 0.5 looked grainier than 0.25–0.5.
  Three causes stack there:
  1. The scanner's inversion is exponential in density, so equal density
     noise becomes larger output noise in bright tones (normal for scanned
     negatives; the display shoulder compresses it again near white).
  2. Density noise grows with density (more developed grains).
  3. A tuning flaw: the fast population made 93–98% of the density up to +2
     stops and saturated before the medium one took over, so the local
     gradient sagged from 0.84 to 0.52 at +2 stops. The scanner inverts with
     the average gradient, so those tones were squeezed but their grain was
     not: grain relative to scene detail roughly doubled there.
- **Fix:** the grain counts and efficiencies were re-fitted (Nelder–Mead on
  the developed reference curve) for a local gradient of 0.65 from −2 to +6
  stops at ISO 400: fast 21.6 /µm² QE 0.0178, medium 65.5 /µm² QE 0.00752,
  slow 59.6 /µm² QE 0.000423 (sizes and aspect ratios unchanged).
- **Result:** local gradient 0.63–0.69 from −1.5 to +6 stops (a test
  checks it stays within ±0.1 of 0.65), ISO 405, average gradient 0.59 from
  the speed point (it includes the toe), D-max 2.71, granularity 17.1
  analytic / 17.5 Monte Carlo, clumps 47% of the variance. Grain relative to
  scene detail now rises 0.07 → 0.13 from shadows to highlights, where it
  went 0.08 → 0.19. Causes 1 and 2 remain, as on real film.

### Remaining "no preview" flags, light spread, input controls (2026-12-22)

- **Flags.** Population `log_sigma`, `quantum_efficiency` and `sensitivity`,
  masking-coupler density curve and manual mask removal already worked; their
  flags were out of date. Names, notes, labels, process and base material are
  descriptive and no longer flagged, so the marker always means "not built
  yet". Still flagged since Phase 3: camera SSF and the other upsampling methods, and
  everything under Print (Phase 4).
- **Halation and MTF were brought forward from Phase 3**, at the user's
  request, as options. The stock has `optics.halation` and `optics.mtf`, both
  **off by default**, so existing stocks render as before. The no-blur rule
  stands: they spread the *light* before development, and never touch grain
  or scanned pixels.
- **Presets set the switches.** Applying a stock preset sets halation and MTF. (Since
  Phase 3, choosing a preset drops all edits to the previous one.)
- **Derived MTF** (`sim/optics.py`): Frieser's curve with K = 1.5 × the depth of
  the layer's lower face, so layer, filter and spacer thickness now matter.
  A 10 µm emulsion has 50% at 49 cycles/mm.
- **Derived halation:** Lambertian light in the base, total reflection beyond
  the critical angle (the ring at 1.8 × base thickness), Fresnel
  `back_reflectance` below it. A dyed base absorbs along the path; remjet also
  removes the total reflection. 30% of the light is assumed to reach the base.
  Total: 17% without antihalation, 1.8% for generic-bw-pan-400 (dyed base, 0.7).
  That 30% and the 1.5 above are plausible constants, not measurements.
- **Uniform areas keep their exposure** with halation on: box speed is measured
  on film that has its halation.
- **`removed_in_processing: false`** adds the filter's visual density to the
  base. Automatic mask removal cancels it in the scan, as a lab scanner would;
  it shows with manual mask removal and in `filmsim calibrate`.
- **Highlight reconstruction** runs in camera RGB on an unclipped decode.
  `inpaint` takes colour from the surroundings and brightness from the channels
  that did not clip. `extend` also continues the brightness slope into fully
  clipped areas (at most 2 stops, invented).
- **Lens distortion** (`input.lens`): `embedded` uses the profile Fujifilm
  cameras store in the RAF, `manual` is k1 and k2. Checked against the camera
  JPEGs of X-T5 files with −10% to +4% distortion: what remains is a uniform
  0.3% scale (the JPEG's own crop). It is one Catmull–Rom resampling before scaling down.
- **Focal length for manual correction (user's choice, 2026-12-22).** With
  `focal_length_mm` set, k1 and k2 are OpenCV-style calibration coefficients:
  the radius is in focal lengths, on a sensor `sensor_width_mm` wide (default
  23.5, Fujifilm X). Blank keeps the corner-relative radius, so older sessions
  render the same. The file's focal length is offered, never applied by itself, except with an embedded profile (below).
  Its *Use* button also changes the correction if it is `none` (user's choice, 2026-12-24): to `embedded` if the
  file has a usable profile, otherwise to `manual`. A correction already chosen stays.
- **The embedded lens profile is used by itself** (user, 2026-12-25) wherever an image gets its settings from a preset: when it is first opened, in a batch, when
  settings are copied to an unopened image, when a session preset is chosen, and in `filmsim render`. Only if the correction is `none` and the file has a usable profile;
  the focal length is filled in too. Files without one, such as with manual lenses, are left as they are. So are images that already have a sidecar, until a preset is applied to them.
  - It doesn't count as an adjustment. *Save as session preset* stores `embedded` as `none`, since every image gets its own lens.
  The hard limits on k1 and k2 are wider, because long lenses need large values
  in these units; above 30% at the corner the render says to check them. Not
  supported: k3, tangential terms (p1, p2) and an off-centre optical axis.
  - *The k1 and k2 sliders follow the focal length and sensor width* (2026-12-26): their ends are always 12% and 5% at the corner. With fixed ends,
    k1 reached only 1.4% at 42 mm on APS-C and k2 nothing visible. Only the slider's range changes, never the stored values.
  - The tab says how much is corrected at the corner, and that nothing is while k1 and k2 are 0: a focal length and a sensor width alone
    don't tell a lens's distortion, so none is made up.
- **Lens profiles from Lensfun** (`correction: lensfun`, 2026-12-26), as in darktable, where the focal length slider works because a lens is chosen and
  the camera's crop factor is looked up. *Choose lens…* on the Input tab lists the Lensfun database on the computer (darktable installs one; or another folder).
  - The database is CC BY-SA and not bundled. *Download…* opens Lensfun's own zip on GitHub in the browser, *Folder…* takes the extracted folder (user, 2026-12-26). The chosen profile is copied into the sidecar, which stands alone.
  - *Sensor width* comes from the file (focal plane resolution in a RAF's EXIF data) when a lens is chosen or with *Use*, so nobody has to know it.
  - *Focal length:* interpolated linearly between the measured ones. Outside them, a speed booster or teleconverter is assumed: a 35 mm lens recorded
    as 25 mm uses the 35 mm profile, out to 35/25 of the radius.
  - Checked with the XF16-50 on the X-T5: at the corner −10.2% at 16 mm against −9.5% in the camera's own profile, 3.7% against 3.5% at 40.8 mm.
  - Only distortion. Lensfun's vignetting and colour fringing data is not used.
- **Contrast and gamma before the film** (`input.tone`) act on scene luminance
  after the exposure offset: contrast pivots on mid-grey, gamma on white.
- **Brightness, saturation and hue** (user request, 2026-12-22) follow in the same
  step, so they change the scene the film sees, not the scan. Brightness multiplies the
  light after contrast (the exposure offset does so before it; at contrast 1 they are
  the same). Saturation and hue scale and turn Oklab chroma, then restore each pixel's
  luminance. A colour that would leave sRGB moves towards grey until it fits.
- **"Before" shows only the exposure offset**: daylight decode, no
  white-balance choice, no reconstruction, lens correction, denoise or tone.
- **Output colour space** converts on export (GUI and CLI) and embeds an ICC
  profile generated from the published primaries. The preview stays sRGB.
- **Clipped overlay fixed.** The clip mask was measured after the decode; at
  half size it covered only the sensor's top-left quarter.

### X-Trans decode and the clipping overlay (2026-12-22)

- **X-Trans half size = 3-pass Markesteijn demosaic, averaged 2×2.** LibRaw's own
  half-size mode is noisy on X-Trans (3× the pixel-level colour noise) and a
  thread race made 9% of the green values differ by more than 1% between
  loads. Plain photosite binning isn't an option: some 2×2 blocks of the
  X-Trans pattern are all green. Previews now match exports, which already used
  three passes (LibRaw's default quality; one pass gives "sensor worms").
  Loading a 40 MP file takes about 2 s more. Bayer files decode as before.
- **What remains:** the 3-pass demosaic has a small race of its own at tile edges:
  at most 0.001% of preview pixels change by more than 1% between loads.
- **The clipping overlay follows the exposure offset.** (Changed on 2026-12-29: red and blue mark only the film picture, see *Settled or built since*.) Red marks full white (any
  channel) and blue full black (all channels) in the picture shown, at 8-bit
  precision; magenta still marks photosites clipped in the camera. In the
  split view each side marks its own picture: *before* shows what the exposure
  offset alone clips, *after* what the film and scan do with it.
- The sensor mask is now also right for rotated (portrait) files and odd sizes,
  where it used to be empty.

### Factory presets are read-only (2026-12-22)

- `Library.save` refuses any path inside the built-in preset folder, and any new
  preset that reuses a built-in id. The export dialog has the same check, and
  a file opened by hand from that folder counts as built-in. User presets
  always go to the user preset folder.
- This replaces the offer to "shadow" a built-in id. A shadowing file placed in
  the user folder by hand still loads, with its warning.

## Phase 3 (colour negative): implementation decisions

Started 2026-12-22. Later decisions and open questions are D1–D10 under "Start here".

- **Scope.** The physical renderer now also handles stocks that form dyes. Colour
  reversal (a `colour_reversal` stock, or `reversal` development of a dye
  stock), paper and print stay on the placeholder until Phase 4. B&W output is
  unchanged (checked against Phase 2: differences below 1e-6).
- **Dye amounts add** (`sim/dye.py`). The silver is bleached out, and each
  developed grain leaves a dye cloud. Dye doesn't hide dye, so a layer's density
  is the plain sum, without silver's opaque-grain overlap. `max_density` is the
  dye amount at full development. A dye's spectral density is used as written:
  peak near 1, plus weaker bands for unwanted absorption.
- **Clouds** are hard-edged discs of area π·R² + the grain's own. Monte Carlo
  draws every cloud.
- **Dye clouds may soften the image (user, 2026-12-22).** The no-blur rule is
  aimed at "retro" filters that fake film with a Gaussian blur; softness that
  comes from the film itself is wanted. So the analytic preview now has real
  cloud structure too (`dye.cloud_kernels`): each pixel's dye is spread over the
  cloud's disc, and grain noise has the exact covariance of overlapping discs
  seen through square pixels. Both follow from the geometry, with no tuned
  radius and no Gaussian. Analytic and Monte Carlo agree on noise strength,
  pixel-to-pixel correlation and edge softness (tests). This replaces the
  first version, whose analytic colour grain was independent per pixel.
  Silver grain is unchanged. One small difference remains: Monte Carlo
  interpolates exposure between pixel centres, so extreme edges (100:1) sit about
  a quarter pixel towards the dark side there.
- **Approximation:** the pixel's mean dye amount goes through the exponential,
  rather than averaging transmittance inside the pixel. It is small while many
  clouds overlap, and grows for cloud radii near 0.
- **Masking couplers** lose density in proportion to the dye formed:
  `density · (1 − q / max_density)`.
- **Scanner channels** average transmittance over Gaussian bands at 660, 545 and
  450 nm, 30 nm wide. These are plausible LED-like values, not a measured scanner.
- **Inversion is per channel**, each through its own neutral curve in normal development. That removes
  the mask, evens out the layers' contrasts and makes daylight greys neutral at
  every exposure. The three channels are shown directly as sRGB, with no
  colour matrix (see D2).
- **`auto_balance` is now off by default** (see D4) and in `scan-neutral` (the brief had
  it on). It is a grey-world correction: on real colour photos it turned snow
  cyan and took the green out of a leaf. The per-channel inversion already
  balances the film. It remains as an option for removing a cast from the light,
  and it now moves the black points too, so shadows no longer go blue.
- **Halation by layer.** Returning light has passed every filter once and passes
  those below a layer again. Emulsions absorb as well: the existing 30% that
  reaches the base is shared out by thickness. The red layer gets the most and
  the blue layer, above the yellow filter, almost none. A single B&W layer is
  unchanged. (Its preset, `generic-colour-neg-400-halation`, and the B&W one were removed on 2026-12-23: the switches do the same. They also had no antihalation layer, which is a setting under *Stock & base*.) The green layer still gets
  65% of red's share, so the glow is amber. Real film's is often redder,
  which would need stronger emulsion absorption than the 30% constant gives (see D3).
- **Not modelled (TODO):** how much light upper emulsion layers take from lower
  ones in the direct exposure. The schema has no field for it (see D8).
- **Calibration for colour** reports each scanner channel. Speed follows
  ISO 5800: √2 / H, from the green and the slowest channel at D-min + 0.15.
- **`generic-colour-neg-400` was re-fitted**: three tabular populations per layer,
  straight curves with the couplers on. ISO 400, gradients 0.54 / 0.58 / 0.63
  (R/G/B), granularity about 9. The brief's values were several stops too fast.
  Magenta and cyan got weak secondary absorptions (0.15 at 440 nm; 0.12 at
  535 nm and 0.08 at 440 nm); the brief's mask densities cancel the main ones.
- **DIR couplers work across layers**, but at the brief's strengths the effect is
  mild: a red object gains about 3% more cyan dye relative to grey
  (see D1).
- **Still flagged "no preview":** camera SSF and the other upsampling methods, and
  everything under Print (Phase 4).

- **Choosing a preset loads it cleanly (user report, 2026-12-22).** Session
  overrides of the previous stock, development or output preset are dropped when
  another one is chosen, in the same undo step, with a status-bar message. They
  used to stay on top, so edited fields never took the new preset's values, and
  an edit to a layer the new stock lacks made the session invalid. This replaces
  the earlier rule that dropped only `optics`. Choosing a preset never changes the
  inspector's tab (user, 2026-12-25; it used to). Choosing the preset already in use, from the sidebar or the
  dropdown, resets it: overrides and unsaved edits to the preset itself go, as one
  undo step. Resetting an open session preset asks first; applying one to an image doesn't.
- **Sidecar files (user's choice, 2026-12-22).** Each image has its own settings in
  `abc.RAF.rdv` beside it, as in darktable.
  - **They stand alone (user's correction).** A sidecar inherits nothing. It stores
    every setting, adjusted or not, and complete copies of the stock, development,
    output and paper presets (`presets`), with CSV curves written out as values.
    Changing, renaming or deleting a preset never changes an existing image.
    `based_on` records the session preset it started from, for information.
  - The file is a session (same schema). Image edits to a stock etc. are kept as
    `overrides` on the copy, so single fields can still be reset. Paper edits change
    the copy itself.
  - It is written as soon as an image is opened, then about a second after each
    change, even when the settings have errors.
  - The id and image path always come from the file name, so a sidecar can be
    copied onto another image. One that can't be read is never overwritten: the
    image is not opened.
  - An image without a sidecar starts from the session preset in use, or the one the
    previous image started from (never its edits), else `session-example`. Unsaved
    session edits made before opening the image move into its sidecar.
  - Opening an image never asks anything: it loads the sidecar if there is one. A
    warning when its stock, development or output differed from those in use was tried
    and removed (user: a pointless interruption). Only a sidecar that can't be read or
    written still stops to say so.
  - Choosing a session preset copies it into the open image and drops the image's
    edits in one undo step. Choosing any preset again takes its present version.
  - *The preset file* mode changes the preset, and the open image follows while its
    copy equals the preset. If they differ, edits go to the image, and the panel says so.
  - Not frozen: a CSV curve chosen as an edit on the image itself, and the renderer
    (a new version of the simulation can render old settings differently).
- **Session presets** still refer to stock, development and output presets by id. One
  made from an image also keeps the image's copies that differ from the library.
  Overrides inherited from a parent session apply only while the child uses the same
  stock, development or output. A session preset that already names an image still
  opens as before, without a sidecar.
