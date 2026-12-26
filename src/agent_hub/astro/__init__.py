"""Astrophoto (0.29): a library of sky pictures and an editor for them, used by the Astrophoto page, beside a chat,
and by Mona's tools.

* ``imageio`` — reading and writing the pictures: 16-bit TIFF, FITS, PNG and JPEG (numpy, tifffile, Pillow)
* ``process`` — the editing steps, in a fixed order: framing, background gradient, colour calibration, stretch,
  noise, stars, sharpening, colour, curves (numpy only)
* ``library`` — the pictures of the user (``<default folder>/Astrophoto``), their settings, previews, history and export

A picture is never changed: its settings (``astro.json``) say how it is shown and exported, so every change can be
undone, on every device.
"""
