# Known limits

What doesn't work, works only partly, or hasn't been checked. Whoever finds or mentions a limit adds it here, with the date.
A limit that is solved moves to the end. Limits of the simulation itself are in [decisions.md](decisions.md) under "Known gaps".

Last updated: 2026-12-31.

## Window and feedback

- **Opening a file shows no percentage.** The file readers can't tell how far they are, so the bar only moves. Most of the waiting for a RAW is in this step: 1.8 of 2.3 s for a 26 MP RAF on an M5.
- **The progress bar can move unevenly.** The steps' costs were measured on one computer, another may be quicker at one step and slower at the next.
- **No progress yet** for saving an image's settings, and for the thumbnails in Shoot.
- **Long names are cut off** in the caption. Its second line shows the whole text when the mouse is over it.
- **A photo that still has the wrong development from before** films chose their own (2026-12-31) keeps it, also with the next film: it can't be told from one that was chosen by hand. Choose the development once, then it follows the film again.
- **Edits to the development are dropped** when a film brings another one. The status bar says so, and it can be undone.
- **The small previews in the film list** show colour and tone, not grain. They are made for the films in view only, in about 0.1 to 0.3 s each, and up to 1.5 s for Autochrome. An edit to a photo makes them again.
- **A film that can't be rendered** has an empty place in the list, without a reason.
- **Not built yet** from `reports/Interface redesign.md`: a filter by process in the film list, maker groups that fold, and the output settings below the other adjustments: they have their own tab.
- **An unreadable photo** is tried again after every edit, and with *Refresh preview*. There is no message when the file is back.
- **Below about 1150 pixels** the window can't be made narrower in Photo unless a panel is closed.
- **Numbers on the axes of the curves** have a contrast of 3 to 4:1, less than the other text.
- **An arrangement of the panels saved before the modes** is not used, the panels start in their new places.
- **Images can be added to a running batch** from the thumbnails or by dropping them, but only the next export includes them.

## macOS

- **Without OpenMP, parallel work takes turns.** numba's scheduler can't run two such loops at once there. Previews still work, but a 40 MP TIFF opens in 1.8 s instead of 1.3 s (M5). `install.md` says how to add OpenMP.
- **Previews wait during a Monte Carlo export without the graphics card**, for a whole film layer, which can take many minutes. Only without OpenMP. With the card, the slowest preview during such an export took 3.6 s.
- **Unpacking RAWs uses one processor core** with the usual `rawpy` package. Bayer RAWs, from most other cameras, are decoded on one core altogether.
- **Three tests fail without OpenMP**, all about threads. Two of them expect threads that aren't used then. In the third, 0.003% of the values differ by one ten-millionth, which can't be seen.

## X-Trans RAWs

- **Our decoder and LibRaw's don't give identical pictures.** On two real 26 MP files, 1.1 to 1.2% of the pixels differ, nearly all along the edges of LibRaw's tiles, where LibRaw is the less exact one.
  Fewer than 2 pixels in a million are off by more than 1% of white. At the worst spot no difference can be seen.
- **The last digit depends on the processor.** ARM processors round differently, so a RAW decoded on a Mac and on a Windows PC should differ in up to a few pixels per thousand. Worked out on a Mac, not compared with a PC.
- **LibRaw's own decode** is not the same twice when it uses several threads.

## Presets and settings

- **An image whose settings name a film that doesn't exist** runs into an endless loop of calls and an error. Seen in a script only, the window offers only films that exist. Not checked: a settings file edited by hand.

## Not checked

- Real X-Trans files other than one from an X-T3 and one from an X-T4, such as the 40 MP ones from an X-T5 or X-H2.
- The changes of 2026-12-31 (feedback, turns on macOS, rounding on ARM, the new look and modes, the film list, folds, start page and thumbnails in Shoot) on Windows and Linux. Some Linux desktops open and use things with a single click, the film list then follows that.
- The new look in the packaged program, which now also needs Qt's SVG library.
- The colours following the system while the program runs, with the theme "Follow system".
- The window with a screen reader.

## Solved

- **A file that can't be read was replaced by the test chart** (2026-12-31): now the place of the picture is empty and says why.
- **The film list showed file names and coloured padlocks, and exposure was below white balance** (2026-12-31).
- **Return didn't open the selected thumbnail** on macOS (2026-12-31).
- **The program was killed** when a preview ran during a Monte Carlo export on macOS (2026-12-31, `parallel.one_at_a_time`).
- **Six X-Trans tests failed on macOS** (2026-12-31): LibRaw's ARM build rounds once where a product is added. Our decoder now does the same there.
- **The new feedback was only tried with TIFFs** (2026-12-31): now with RAFs too.
