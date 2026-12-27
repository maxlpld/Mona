"""The telescope of Astrophoto (0.31): docs/TELESCOPE.md.

* ``sky``     where things are in the sky, from a place and a time
* ``mount``   the hand controller's serial protocol, the links that carry it (USB, network, another device) and a simulator
* ``align``   from the sky to the motors: north, level and tilt, from what the user centred
* ``rig``     the state of the session and the loop that moves the mount: safety, pointing, tracking, mosaics, the camera
* ``bridge``  the program that lends a computer's USB port to Mona (also inside the desktop app)
"""
