"""0.31.7: working without a connection in the desktop app (a train, a plane, a phone hotspot that keeps dropping).

The desktop app keeps an offline copy of your documents — LaTeX, presentations, posters and abstracts, CAD parts,
boards, astrophotos — on this computer, fresh while the server can be reached. Without the server it opens a Mona
of its own on that copy, so you keep writing, compiling and editing; as soon as the server answers again the
changes go both ways, file by file. A file changed on both sides is kept twice (nothing is lost), and a deleted file
goes to a trash folder, never straight away.

* :mod:`.rules` — what is copied (and what never is: build files, raw planet videos …), shared with the server.
* :mod:`.mirror` — the files of a folder with their hashes, and the plan between this side, the server and the last
  sync.
* :mod:`.agent` — the background sync: is the server there, what to do, progress for the window."""
