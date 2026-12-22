"""3D printers (0.26): several printers and accounts, supervised and controlled from Mona, and slicing for them.

* ``mqtt``     — a small MQTT 3.1.1 client over TLS (standard library only)
* ``protocol`` — what the printers say and understand: models, status, commands
* ``cloud``    — an account (sign in with the code sent by e-mail) and its printers
* ``link``     — files (FTPS), camera, and finding printers on the network
* ``slicer``   — the slicer installed on this computer, driven from its command line
* ``service``  — the printers of the user, used by the engine's routes and by Mona's tools
"""
