# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

<!-- The schema has no desktop value. filmsim is a desktop app for macOS, Windows and Linux, built with PySide6 (Qt widgets) and pyqtgraph. -->

## Users

Photographers who know cameras and film names, but not emulsion chemistry. The project's owner is one of them.

They do three jobs, all equally often:

- Find a film look: open photos, try several films, adjust exposure and a few settings, export.
- Process a whole shoot: choose one look for a folder, correct single photos, batch export.
- Build film stocks: edit layers, grain, dyes and curves, with a photo to check the result.

## Product Purpose

filmsim makes camera RAW files look as if they were shot on film. It simulates the film: light exposes the layers, the film is developed, then scanned or printed.

## Positioning

The simulation is the interface. Every layer of a film is an object that can be edited. Grain and tone come from the same model, not from a filter over the picture.

## Operating Context

- Input is a folder of RAW files, often 40 MP. TIFF, PNG and JPEG also open.
- Each photo's settings are saved by themselves in a sidecar file beside it.
- A preview takes from under a second to several seconds. A Monte Carlo export takes minutes, or hours without a graphics card.

## Capabilities and Constraints

- Over 100 films, plus developments, outputs (scan or print), papers and session presets.
- The simulation, the file formats and the keyboard shortcuts stay as they are.
- Layout, navigation and names in the interface may change, including the choices logged in `docs/decisions.md` (owner, 2026-12-31).
- Factory presets are read-only.
- Opening an image never asks anything.
- Placeholder output is never shown as simulation.

## Evidence on Hand

- Sample photographs in `docs/images/`.
- Where each preset's data comes from: `docs/preset-sources.md`.

## Product Principles

- The app always says what it is doing, and which photo and settings the picture on screen belongs to.
- The common controls come first. The emulsion controls stay complete, one step further in.
- Each of the three jobs has a clear place in the window.
