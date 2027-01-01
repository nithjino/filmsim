# One window for three jobs

Keep one document. Change the tools around it. Put the name of the photo above the picture and the state of the render directly below it. Saving edits and exporting a file each get their own status.

**Decided by the owner on 2026-12-31.** The look is "The usual": dark grey panels with blue for the selection and progress (sketch: `.impeccable/mocks/decision/canon.html`). darktable sets the bar for finish. Built: the feedback below the picture, the look, the three modes, the film list with small previews, the folded adjustments, the start page, and thumbnails and counts in Shoot. `docs/limits.md` lists what is missing.

Written against version 0.3.0 and checked again against 0.3.1. The screenshots are of 0.3.0. They and the sketches are not in the repository.

## Where photographers lose time

1. In `05-switching-image-busy.png`, the strip shows a station while the canvas and histogram still describe flowers. A photographer can correct the wrong exposure. Even during the delay before a new render, `render_controller.py:506` still forwards the old result.
2. A film change took 0.9 seconds on this Mac. The only cue sits in the bottom corner and says nothing about the step or film. See `main_window.py:138` and `render_controller.py:379`. It invites another click.
3. `01-launch-busy.png` warns of placeholder output before there is a picture. Then `02-launch-done.png` shows a chart. The invitation to open a photo sits below both.
4. The inspector requires 560 pixels even for Export. See `main_window.py:106` and `04-tab-render.png`. At 1280 pixels that leaves little room to judge grain. Lens distortion comes before contrast in `panels/input.py:43`.
5. In `04-tab-input.png`, long preset identifiers compete with developer names. Activating the same film twice can reset edits, a shortcut explained in a tooltip at `preset_browser.py:127`.
6. The toolbar asks where edits go even when changing exposure. Only some fields follow that choice. See `document.py:302`. A photographer can mistake a photo edit for a reusable preset.
7. Batch opens a separate window at `main_window.py:626`. Correcting one frame requires tracking both windows and remembering which photos the batch will replace.

## How to work

**Photo.** Today, switch between two sets of tabs to match film, development and exposure. Instead, open a file or drop it, browse maker groups or filter by tags or process, then double-click a film or press Enter. The new process filter uses each stock's developer list. Show its preferred development first in the chooser. Keep the current development until changed so cross-processing stays intentional. Adjust exposure beside the histogram. Compare, then Export.

**Shoot.** Today, assemble a batch in another window. Instead, add a RAW folder or individual files to the table. Adding opens nothing. Choose a session preset. Review counts by state, then confirm Apply with Cancel selected by default. Protect adjusted photos unless explicitly included. Never replace unreadable sidecars. Double-click a row to correct it in Photo. Return to the same row in Shoot. Export the list using each photo's saved settings. Skip missing settings, protect originals and camera JPEGs, and show each failure beside its file.

**Stock.** Today, choose a film, find Stock and scroll past the layer stack. Instead, choose Edit in Stock. Keep the photo or explicitly open the test chart. Select a layer, edit its curve, grain or dye, and check the result at 100%. Use Save as preset to save overrides as a new preset, or duplicate a factory film and edit the copy. Factory files stay read-only.

| Current place | Proposed place |
|---|---|
| Main toolbar, menus | Open, undo, redo, mode tabs, save state, Save menu with both preset saves, and the mode's main action. Retain menus, preferences, help, session commands and shortcuts. |
| Presets | Left chooser for Film, Development, Output, Paper and Sessions. Keep groups, search across types, tags and all context actions. Show names and ISO. Keep full names and identifiers in search and details. Separate Reset from Use and retain undo. |
| Preview, histogram, Images | Centre zoom, pan, split, clipping, refresh, scale and render details. Before shows only the exposure offset. Histogram above adjustments. Bottom strip retains selection, open frame, adjusted mark, navigation, copy excluding Input, and batch actions. |
| Input | Exposure, tone and spot pickers first. Expand More tone, White balance or Lens and input for remaining fields, including noise, reconstruction, infrared and spectral settings. |
| Development | Film process settings include variation, published curves, developer and layer overrides. |
| Output | Output settings retain scan, print, paper choice and Paper layers. Choosing paper starts a print in one undo step. |
| Stock | Wider editor replaces the film list. Keep variation, exposure time, Layers with all editors and ordering, Spectral, Couplers, Stock and base. |
| Render | Scale beside zoom. Export holds size, format, grain, seed, New seed and effective preference overrides. Previews always use analytic grain. |
| Batch, Problems, status | Shoot table and settings. Keep detachable views. Footer holds position, preview type and Problems with field navigation. |

Show the effective edit target beside preset controls. Default to This photo or This session. Expose preset file editing explicitly. Changing modes never changes the target.

## Feedback

These are proposed labels and delays in milliseconds. Times start at the action unless specified. Keep the caption height fixed. An eye marks the displayed film. Brackets mark the requested one. For other edits, show the changed field and old and new values in caption details. Store those settings with each result. Keep the old histogram labelled until both update together. Replace stale labels immediately. Delay the preview progress bar until 250 ms and skip it if finished. Never restart that delay during a drag. Show only reported steps. Use "Exposing film", "Developing grain", "Scanning" or "Printing". The percentage estimates total work. Keep it below 100% until completion. Use a moving stripe without a percentage while opening or saving.

| State | Where and exact text | When and source |
|---|---|---|
| Launch | Canvas "Open a photo" and "Open folder" | 0, main window setup |
| No image | Canvas "Drop photos here" and "Use test chart" | 0, no input path |
| Opening | Clear both images, clipping and histogram. Canvas "Opening {file}", caption "No preview yet" | 0, session switch and RenderJob |
| Edit | Caption "Showing Velvia 100" and "Rendering Provia 100F". For tone, "Showing previous settings". Then "Developing grain" and "{share}%" | 0, schedule. Start after 150, new token callback |
| Current | Caption "Up to date" with film, development and output | 0 on matching result |
| Placeholder | Persistent "Placeholder only. No simulation." with reason | 0, DisplayImage flag and export notes |
| Blocked | Caption "Preview blocked. Show problems" | 0 on validation errors, resolved session |
| Failed | Caption "Preview failed. Retry" with details | 0 on job exception, F5 |
| Unreadable | Empty canvas "Cannot read {file}. Retry" | 0 on ImageLoadError. Suppress chart fallback. |
| Thumbnails | Strip "Reading thumbnails" | 250, count worker completions including missing images |
| Picking | Canvas "Pick {spot}. Esc cancels." | 0 on activation. Enable clicks only on matching plain input. Keep lens correction and omit white balance for neutral. |
| Export | Built in 0.3.1: a separate window with file, step, time left, "{n} more waiting" and failures, and "Export: {share}%" in the status bar. The main window stays usable. Keep it and give it the new look | Status at 0, window at 300, `export_window.py` |
| Batch | Shoot "Exporting photo {n} of {total}", filename, step, counts and Cancel batch. Other modes "Batch running" | 0, started, step, progress and report |
| Monte Carlo | Export "Monte Carlo grain. Preview uses analytic grain." | 0 on effective grain selection |
| Sidecar | Beside Save "Unsaved changes", then "Saving {file}.rdv", then "Sidecar saved" | 0 dirty, 800 idle, successful write. Opening saves immediately. |
| Save failed | Persistent "Cannot save {file}.rdv. Retry" | 0 on write error. Keep dirty edits. Block unsafe switches without prompting and stop batch export on failed flush. |
| Cancelled | Built in 0.3.1 for single exports: "Cancelling…", then "Export of {file} cancelled." and the next one follows. Do the same for batches, with completed counts | 0 on request, then worker confirmation. Superseded previews stay silent. |

## Build order

1. Change `main_window.py`, `widgets/preview.py` and `render_controller.py`. Clear on switch, label stale results and reserve the caption. Invalidate generations when scheduling. Test late results during debounce.
2. Share weights in `batch.py` with preview jobs. Omit save, report opening separately, then use `CancelToken` in `render/interface.py`. Send generation and share by queued Qt signal. Ignore stale progress. Count failed thumbnails in `widgets/image_strip.py`. For slow sidecar writes, queue ordered snapshots. Mark saved only if the written revision still matches. Test save failures and rapid switching.
3. Reuse Qt docks, splitters and stacked pages in `main_window.py`, `panels/*.py`, `widgets/form.py`, `widgets/preset_browser.py` and `theme.py`. At 1280 use 228 and 296 pixel side panels. At 1500 use 256 and 326. Wrap deep fields. Keep neutral grey around photos, 4.5:1 text, visible focus and symbols with labels in both themes. Use two-pixel focus outlines and text beside state icons. Test shortcuts, layout restore and validation jumps.
4. Embed `batch_window.py` in Shoot. Reuse thumbnail workers and batch state counts. Disable changes to the running list. Test overwrite counts, cancellation during save and switching modes mid-export.

## Added after review

The sketches don't show these two points yet.

- **Show the look in the film list.** A row holds only a name and a speed, so finding a look still means trying films one by one. Render the open photo small in each film that is visible in the list, in the background, and show it in the row. Measured on this Mac with a 40 MP TIFF already open: 0.12 s per film at 232 x 155 pixels once warmed up, 0.4 s on average the first time, over ten films. A full list of twelve takes one to five seconds. The large preview always goes first. These pictures show colour and tone, not grain, and the list says so. This is new work: a low-priority render queue and a cache per photo and film. It fits after step 3.
- **Keep "style" in film names.** The presets are called "Velvia 100 style" because they are approximations, and `docs/decisions.md` requires the name to say so. The sketches leave the word out. Show the full name in the caption and the details box, and in the rows unless the list has a line that says all films are approximations.

A modal preview would interrupt every edit. Automatic developer changes would override deliberate combinations. The sketches use sample photos with illustrative filenames and progress values. Only the mode tabs in the state sketch work.

