# The Workshop: models, printers, prints

## Models

Ask for a model in a chat ("a phone stand, 12 degrees, with a slot for the cable"): it opens beside the chat with sliders.
Two kinds live side by side on the Models page and in `<default folder>/CAD/`:

* **Shape models** (`model.scad`): scripts in the OpenSCAD language with sliders, in several colours. Best for things to print.
  Mona checks them on the engine computer with Node.js; without it, the page that shows the model builds it for her.
* **Exact parts** (`model.json`, the CAD editor): sketches and features, STEP export. Best for parts that must fit.

## Connecting printers

Workshop › Printers › *Connect a printer*.

| | On your network | Through a Bambu Lab account |
|---|---|---|
| You give | its address and access code (on the printer: Settings › Network) | your e-mail address, then the code Bambu Lab sends you (or an access token) |
| Works from | wherever Mona runs, when that computer reaches the printer | anywhere |
| Status, filaments, alerts | ✓ | ✓ |
| Camera | ✓ | — |
| Light, speed, pause, stop, start | ✓ with *Developer mode* (or older firmware) | — |

*Developer mode* is on the printer's network page, once *LAN only mode* is on. While *LAN only mode* is on, the maker's
phone app and cloud do not reach that printer; Mona still does, also from your phone. Several accounts can be added one
after the other. A printer of someone else's account can be watched like your own; to control it, Mona must reach it on its
network (for example through Tailscale) with its access code.

Access codes and account tokens stay in the keyring or the vault of the computer where Mona runs, and are never sent to a page.

## Slicing and printing

The slicer is **OrcaSlicer 2.4.2** (free, open source). The Docker image has it, and `install.sh` installs it on a server
without Docker, so a print can be prepared and started from the phone or the iPad. Elsewhere Workshop › Printers ›
*Install the slicer* does it: Mona downloads it, slices a small cube to be sure, and says why when it cannot work. It needs
Ubuntu 24.04, Debian 13 or newer. A desktop app connected to a server can also slice for it while its window is open. Your own
copy (OrcaSlicer up to 2.4, or Bambu Studio) can be named in Settings › General › 3D printing; later versions of OrcaSlicer
keep their printer settings in a form that Mona cannot read. On the server: `agent-hub slicer status`, `install` or `test`.

*Print…* on a model asks for the printer, the quality and a loaded filament for each colour, slices, shows the time and the
grams, and starts when you press *Start*. Or tell Mona "slice it for the A1 and print it": she shows a card first and waits
for your tap. Files sliced elsewhere (`.gcode.3mf`) can be added under Print files.

Printers with several nozzles (H2D, H2C, X2D …) can be watched and controlled; slice for them in their own slicer.

## Drawing: boards and sketches with a pencil

On a board and in the sketch of a part, a pencil draws while your hand rests on the glass; once it was used, a finger only
moves the sheet, and two fingers zoom. Without a pencil a finger draws. Two taps on a text open it. In a sketch a stroke makes
a line, a rectangle, a slot or a circle; taps in *Select* add up, a tap beside them clears; *Stop the line* and *Close the
shape* are buttons at the bottom.

Mona draws on boards as well: "draw the setup on the board", "correct my circuit". It appears beside the chat, *Undo* takes it
back, and every stroke can be moved, recoloured or erased.
