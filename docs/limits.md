# Known limits

What doesn't work, works only partly, or hasn't been checked. Whoever finds or mentions a limit adds it here, with the date.
A limit that is solved moves to the end. Limits of the simulation itself are in [decisions.md](decisions.md) under "Known gaps".

Last updated: 2027-01-01.

## Not checked

- **Working with the window on Windows.** It opens and looks right on a screen (2027-01-01, a picture from the workflow on GitHub), and the tests pass, but nobody has used it there by hand since the new layout.
- **Linux desktops other than GNOME,** such as KDE. On GNOME 50 with Wayland and an AMD card the window was used by mouse and keyboard (2027-01-01), on a virtual screen.
  Some Linux desktops open and use things with a single click, the film list then follows that.
- **VoiceOver on macOS and Narrator on Windows.** Orca on Linux reads the window (2027-01-01).
- **What macOS says when a downloaded package is opened.** macOS's own check refuses it, as expected for a program that isn't signed. The steps in *If filmsim does not start.txt* are described from what is known of it.
- **The Mac packages on older versions of macOS,** and using the one for Intel by hand on a real Intel Mac. The workflow on GitHub makes it on one with macOS 15, renders a picture with it and opens its window unseen (2027-01-01).
  PySide's own files say that they are made for macOS 26, but need nothing newer than macOS 14 as far as can be seen.
- **Building on Linux distributions other than Ubuntu.** The list of packages in the README was tried on a bare Ubuntu 24.04 with an ARM processor (2027-01-01), and the program's window opened on a virtual screen.
  The workflow on GitHub builds on Ubuntu 22.04 with an Intel or AMD processor and a Python of its own.
- **The second round of speed gains on Windows** (2027-01-01). It was measured on macOS and Linux.

## Packages

- **The downloads under Releases** are for Windows only, and the latest, 0.3.1, has the window from before *Photo*, *Shoot* and *Stock* (2027-01-01).
- **Linux on ARM processors** needs glibc 2.39, which Ubuntu 24.04 has, since PySide6 6.12 is made for that (2027-01-01). On Debian 12 the installation fails there. On Intel and AMD processors PySide6 needs glibc 2.34.
- **None is signed.** macOS stops the program the first time and has to be told to allow it, Windows warns. Signing needs paid certificates from Apple and for Windows.
- **Macs with an Intel processor** get the last versions of numba (0.62) and rawpy (0.25) that were made for them, with Python up to 3.13. Newer cameras that only later versions of rawpy read can't be opened there.
- **The package for Intel doesn't open on a Mac with an Apple processor** from macOS 28 on, macOS 27 says so when it runs (2027-01-01). These Macs need the arm64 package, which has no parts for Intel.

## Window and feedback

- **The narrowest Photo window** is about 860 pixels wide with all its panels (2027-01-01, on a Mac), and wider with larger fonts. Closing a panel makes more room.
  Near that width the size of the preview isn't shown above the picture, buttons above it may be behind an arrow, and the last tab of the preset list needs a click on the arrows. Each panel then has the least room its text needs.
- **Screen readers read a slider as a percentage** of its length (2027-01-01). The number field before it has the same name and says the value.

## Accepted

These stay as they are, for the reason given.

- **The preview only follows a moving slider where it takes less than a second** (2027-01-01). Elsewhere it waits until the slider rests, as before. Where it follows, the last picture can come up to a second later than without.
- **The percentage while a file opens is an estimate.** The file readers can't tell how far they are, so it goes by how long files of that kind and size took before. The first file of a kind shows a moving bar only.
- **Edits to the development are dropped** when a film brings another one. They belong to the old development. The status bar says so, and it can be undone.
- **The small previews in the film list** show colour and tone, not grain, which can't be seen at that size. They are made for the films in view only, in about 0.1 to 0.3 s each, and up to 1.5 s for Autochrome. An edit to a photo makes them again.
- **The output settings** have a tab of their own instead of a place below the other adjustments, as in `reports/Interface redesign.md`. They would make the *Basic* tab much longer.
- **An arrangement of the panels saved before the modes** is not used, the panels start in their new places.
- **Our X-Trans decoder and LibRaw's don't give identical pictures.** On 2 files of 26 MP and 14 from an X100VI, 1.0 to 1.2% of the pixels differ, nearly all along the edges of LibRaw's tiles, where LibRaw is the less exact one.
  Up to 30 pixels in a million are off by more than 1% of white, up to 290 in pictures at high ISO. At the worst spots looked at, no difference can be seen.
- **The last digit of a decoded RAW depends on the processor.** ARM processors round differently, so a RAW decoded on a Mac and on a Windows PC should differ in up to a few pixels per thousand. Worked out on a Mac, not compared with a PC.
- **LibRaw's own decode** is not the same twice when it uses several threads.
- **The `.json` or `.rdv` file of a *Target* curve made before 2027-01-01** has its exposures in daylight, so that the film stays the same. The editor shows them in the light the film is balanced for.
  That is exact as long as all grains of a layer see the same colours, otherwise it is their mean.
- **The finished film differs from the curve drawn for a layer in *Target*.** The curve is for standard development without couplers and without a developer that runs out. On purpose, see [decisions.md](decisions.md).
- **A curve file outside the presets folder** that an older preset names still ties it to this computer. The list of problems says so, and *Embed* puts the values into the preset. Files chosen now are embedded at once.
- **Unpacking RAWs uses one processor core** with the usual `rawpy` package on macOS, and Bayer RAWs, from most other cameras, are decoded on one core altogether. LibRaw does both.
  On an M5 a Bayer RAW of 10 to 36 MP takes 0.3 to 1.3 s, 0.1 s at half size, so a decoder of our own would save too little. Unpacking takes up to 0.8 s. [install.md](install.md) has a faster `rawpy`.
- **The progress bar of the first export on a computer** goes by times measured on another one, so it can move unevenly. After that it goes by the times of the last exports.
- **TIFFs with decimal numbers and a colour profile that is a table** are cut off at white, since such a profile has nothing above it. The line below the picture says so.
  On Intel and AMD processors these profiles are converted with a precision of 12 bits (found 2027-01-01), which is Qt's.
- **On a Mac with an Intel processor,** the last digits of a picture may depend on whether another render runs beside it. On Linux this was up to 0.00004 of the range before it was solved there. Not seen, as no such Mac was at hand.
- **All tests in one go need about 6 GB of memory** on Linux (2027-01-01), since each test of the window opens a new one. With less, run `tests/test_gui.py` and the others in parts.
- **Images without settings that are added during an export** are marked "Not in this export". The others join it.

## Solved

On 2026-12-31, unless another date is given.

- **The program could freeze when a RAW was opened** (2027-01-01), on any system: about one time in ten in a test on Linux, once in some thirty on macOS. A thumbnail was read by Qt from a buffer made in Python.
  Qt then waited for Python while it held a lock, and the window waited for that lock while it held Python. Now Pillow reads them. The same test on Linux froze in 2 of 22 runs before, and in none of 90 after.
- **Found on a Linux computer with GNOME, Wayland and an AMD card** (all 2027-01-01):
  - The file dialogs hid photos whose ending is in capitals, as cameras write them, and on all systems eight kinds of RAW that can be opened.
  - With a dark system the window started light, and then didn't notice a change to light. Qt's GTK theme tells it so. Now Qt's portal theme is used on GNOME, which also brings its current file dialogs.
  - Choice lists had a black edge beside the arrow, on all systems.
  - A closed window kept its photo in memory. Only the tests close more than one: all of them together took 8 GB, now 6.
- **The second round** (all 2027-01-01):
  - TIFFs packed with LZW, JPEG or the methods of fax machines couldn't be opened at all. LZW is what many programs use. This wasn't known before. Now these, Zstandard, WebP and others open.
  - TIFFs in LogLuv, in LogL and in the Lab of fax machines are read. 16-bit CMYK keeps its 16 bits.
  - 16-bit pictures with a colour profile that is a table were converted with 8 bits and lost the colours that sRGB doesn't have, and those with decimal numbers were taken as linear sRGB. Now the profile is used for both.
  - On Linux, our X-Trans decoder differed from LibRaw in 2 to 3 times as many pixels as elsewhere. It was our fault: NumPy's cube root there is less exact on processors with AVX-512.
  - The messages in the problem list, the undo steps and the texts that say where a value comes from showed names from the files. Now they show those of the window. The names in the files are in the tooltips.
  - Choice lists told screen readers only their value on macOS and Linux, not what they are for. Found by listening with Orca. The cells of the crystal table had no text.
  - The narrowest Photo window was about 950 pixels wide.
  - Opening a file showed no percentage, and how long exports take was forgotten when the program closed.
  - There was no package for Macs with an Intel processor.
  - A package made with Homebrew's Python only ran on the same version of macOS. Now `tools/package.py` gets another Python through uv, if that is installed.
  - On Linux, *Help › Add to the menu of programs* does that, and desktops then show the icon.
  - Photos and folders can be dropped on the Mac app's icon or opened with *Open with*, also while it runs.
  - The Linux package and the Windows one from the new script had not been tried. The workflow on GitHub made and tried both. On Linux the package was also used by mouse.
  - Spectra from a camera's own measurements (*Camera SSF*) were only tried with made-up ones. See "Settled or built since" in [decisions.md](decisions.md).
- **Everything that could be solved of this list before** (all 2027-01-01):
  - Parallel work took turns on macOS without OpenMP, and previews waited for a whole film layer during a Monte Carlo export on the processor. Now nothing waits: the slowest preview during such an export took 0.15 s instead of 31 s (M5).
    A 40 MP TIFF opens in 0.64 s instead of 0.88 s, with OpenMP in 0.61 s. So OpenMP isn't needed any more, and all tests run without it.
  - DNGs from cameras that LibRaw doesn't know, such as phones and drones, got wrong colours from a custom white balance or *Reconstruct highlights*, or an error. Now the matrix in the DNG is used. Found while trying 28 Bayer RAWs of 12 makers, which all open now.
  - X-Trans files of other cameras were not checked. Now an X-E1, an X-E2 and two newer 26 MP ones pass `tests/test_xtrans.py` too.
  - TIFFs: a colour profile other than sRGB wasn't used, 16-bit ones with a profile that is a table neither. CMYK, a palette or white as zero gave wrong colours. Lab wasn't read.
  - 16-bit colour PNGs were read with 8 bits.
  - A curve file chosen from outside the presets folder tied the preset to this computer. Now its values go into the preset.
  - The film list had no numbers of films beside its groups, and no filter by developer.
  - Photos with the wrong development from before films chose their own had to be changed one by one. Now Shoot has a button for all selected.
  - Giving thousands of photos a preset blocked the window. Now it shows its progress and can be cancelled.
  - Settings files written before 2027-01-01 stayed readable for your own user account only. Now they get the usual rights with the next change, if the photo has them.
  - Images added in Shoot during an export had to wait for the next one.
  - A photo's settings named the file of a curve that was chosen for it, now they hold its values. Changes to the paper couldn't be saved as a preset.
  - The progress bar didn't know how fast this computer is.
  - The picture, the histogram and the curves had no description for screen readers.
  - The narrowest Photo window was 1040 pixels wide.
  - Texts named the Ctrl key on macOS, where it is ⌘.
  - The corrected tests had not run again on Windows and Linux. They pass on both.
  - The packaged program on Windows was not checked. The workflow on GitHub now builds it with every push, makes a picture with it and opens its window.
- **Found in an audit of the code** (all 2027-01-01):
  - Importing a preset could overwrite another `.json` file, since the id inside the file became part of the path.
  - One damaged preset file stopped the program from starting. Now it is listed as a problem, and a new preset can't take its place by accident.
  - Turned JPEGs and TIFFs opened on their side, and 16-bit grey PNGs opened white.
  - TIFFs with several pages, with one plane per colour, or grey with transparency opened wrong. Now the first page opens.
  - The colour profile of JPEGs and PNGs was ignored.
  - The `._` files that macOS puts on memory cards counted as photos.
  - Deleting a preset didn't say which others use it. Renaming one in a folder that can't be written changed the list but not the file.
  - An export with an unknown ending, such as "Berlin 2.5", failed after the render. Now the chosen format is added.
  - Lists of thousands of photos in Shoot took seconds to fill: 2,000 thumbnails 2.2 s, now 0.06 s.
  - A setting that a message pointed to, and that was gone a second later, caused an error.
  - Changing a layer's response from *Emergent* to *Target* changed the film, Aerochrome, Autochrome and redscale films by 2 to 4 stops. The curve didn't count the layers above, the film's white balance or its lens filter. Now no layer of 146 films changes by more than 0.05 in density.
  - Layers and couplers could only be chosen with the mouse. Now the arrow keys and Return do it too.
  - "nan" typed into the table of a curve stopped the photo's edits from being saved. Now it isn't accepted, in files neither. Points can't go below a density of 0 any more, and a comma works as the decimal sign.
  - An export of a print could fail when a preview looked for its paper's filters at the same moment. Only seen in an exaggerated test.
  - `tools/make_debias_stocks.py` made other presets than the ones that come with the program. Now it uses a stored fit as the other tools do.
  - A settings file with a byte order mark, as some Windows editors write it, counted as unreadable.
- **Some RAFs opened slowly** (2027-01-01): for those that LibRaw opens with the camera's own crop, 153 of 530 from an X100VI, it tells a wrong colour pattern, and our decoder left them to LibRaw. Now the pattern is read from the RAF. A 40 MP file is decoded in 1.8 s instead of 11 s (M5). The pictures were right before too.
- **40 MP X-Trans files were not checked** (2027-01-01): now 14 from an X100VI were, at ISO 125 to 12800.

- **Settings that name a film that doesn't exist** ran into an endless loop, in scripts and in settings files edited by hand. Now it is reported as a problem.
- **A damaged TIFF, PNG or JPEG** was reported as a failed render, with the message meant for errors in the program. Now it says that the photo can't be read, as for RAWs.
- **An unreadable photo was only tried again after an edit** or with *Refresh preview*. Now also when you come back to the window.
- **No progress for thumbnails in Shoot.** The list now says how many are still being read. Saving an image's settings needs none: it takes 5 ms.
- **Long names were cut off without a sign** in the caption, now they end in "…". The mouse over the second line shows all of it.
- **A film that can't be rendered** had an empty place in the film list, now it says "No preview".
- **The film list had no filter by process, and its groups didn't close.**
- **The Photo window couldn't be narrower than about 1150 pixels**, now about 1040.
- **Numbers on the axes of the curves** had too little contrast, now it is that of the other quiet text, above 4.5:1.
- **Three tests failed without OpenMP.** Now all pass, one allows for rounding.
- **The colours following the system** were not checked. A change of the system's look was imitated for the open program on macOS, and it followed.
- **The packaged program might have lacked Qt's SVG library.** A package built on a Mac has it.
- **A file that can't be read was replaced by the test chart**: now the place of the picture is empty and says why.
- **The film list showed file names and coloured padlocks, and exposure was below white balance**.
- **Return didn't open the selected thumbnail** on macOS.
- **The program was killed** when a preview ran during a Monte Carlo export on macOS.
- **Six X-Trans tests failed on macOS**: LibRaw's ARM build rounds once where a product is added. Our decoder now does the same there.
- **The new feedback was only tried with TIFFs**: now with RAFs too.
