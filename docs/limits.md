# Known limits

What doesn't work, works only partly, or hasn't been checked. Whoever finds or mentions a limit adds it here, with the date.
A limit that is solved moves to the end. Limits of the simulation itself are in [decisions.md](decisions.md) under "Known gaps".

Last updated: 2026-12-31.

## Window and feedback

- **Opening a file shows no percentage.** The file readers can't tell how far they are, so the bar only moves. Most of the waiting for a RAW is in this step: 1.8 of 2.3 s for a 26 MP RAF on an M5.
- **The progress bar can move unevenly.** The steps' costs were measured on one computer, another may be quicker at one step and slower at the next.
- **No progress yet** for reading thumbnails and for saving an image's settings.
- **A file that can't be read** is replaced by the test chart. The caption and the picture say so, but the chart still looks like a picture.
- **Long names are cut off** in the caption. Its second line shows the whole text when the mouse is over it.
- **Not built yet** from `reports/Interface redesign.md`: small film previews in the list, a start page instead of the test chart, the new look and the new layout.

## macOS

- **Without OpenMP, parallel work takes turns.** numba's scheduler can't run two such loops at once there. Previews still work, but a 40 MP TIFF opens in 1.8 s instead of 1.3 s (M5). `install.md` says how to add OpenMP.
- **Previews wait during a Monte Carlo export without the graphics card**, for a whole film layer, which can take many minutes. Only without OpenMP. With the card, the slowest preview during such an export took 3.6 s.
- **Return doesn't open the selected thumbnail.** Double-clicking does.
- **Unpacking RAWs uses one processor core** with the usual `rawpy` package. Bayer RAWs, from most other cameras, are decoded on one core altogether.
- **Four tests fail without OpenMP:** the thumbnail one above and three about threads. Two of those expect threads that aren't used then. In the third, 0.003% of the values differ by one ten-millionth, which can't be seen.

## X-Trans RAWs

- **Our decoder and LibRaw's don't give identical pictures.** On two real 26 MP files, 1.1 to 1.2% of the pixels differ, nearly all along the edges of LibRaw's tiles, where LibRaw is the less exact one.
  Fewer than 2 pixels in a million are off by more than 1% of white. At the worst spot no difference can be seen.
- **The last digit depends on the processor.** ARM processors round differently, so a RAW decoded on a Mac and on a Windows PC should differ in up to a few pixels per thousand. Worked out on a Mac, not compared with a PC.
- **LibRaw's own decode** is not the same twice when it uses several threads.

## Presets and settings

- **An image whose settings name a film that doesn't exist** runs into an endless loop of calls and an error. Seen in a script only, the window offers only films that exist. Not checked: a settings file edited by hand.

## Not checked

- Real X-Trans files other than one from an X-T3 and one from an X-T4, such as the 40 MP ones from an X-T5 or X-H2.
- The changes of 2026-12-31 (feedback, turns on macOS, rounding on ARM) on Windows and Linux.

## Solved

- **The program was killed** when a preview ran during a Monte Carlo export on macOS (2026-12-31, `parallel.one_at_a_time`).
- **Six X-Trans tests failed on macOS** (2026-12-31): LibRaw's ARM build rounds once where a product is added. Our decoder now does the same there.
- **The new feedback was only tried with TIFFs** (2026-12-31): now with RAFs too.
