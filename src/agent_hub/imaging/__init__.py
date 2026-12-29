"""0.32: the picture editor's documents — a picture opened from a LaTeX project, a presentation, a poster, a chat or
any file, kept as layers (pixels, vector shapes, sketches for Mona) beside the file it came from, and written back into
that file each time it changes. Qt-free; the drawing itself happens in the web page (``web/src/js/imageedit.js``),
Mona's changes here (``ops``).

* ``library.Images`` — the documents: open, save (and write back), undo Mona's changes, the picture Mona looks at.
* ``ops`` — what Mona can do to a document: shapes and text (SVG), adjustments, filters, crop, rotate, resize, heal
  (fill a region from what is around it), fill, place a picture she made, hide the sketches.
"""
