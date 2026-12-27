# Astrophoto › Telescope (0.31)

Point a motorised mount, follow the sky, record through the telescope with a phone or a USB camera, add planet runs up,
take mosaics, and let Mona help, from any device.

> **Tested on a simulated mount and a filmed planet, not yet on a real telescope.** Make the first connection by
> daylight (away from the Sun), nothing near the tube, with a hand on the mount's power switch.

## What you need

| Part | How |
|---|---|
| Mount | A Celestron NexStar 8SE (or another NexStar alt-azimuth mount with a hand controller), powered on. Mini-USB cable from the **bottom of the hand controller** to a computer; older controllers have a small serial socket and need an RS-232 cable with a USB adapter. |
| The computer at the cable | One of: a computer running the **Mona app**; a Chromium browser (Chrome, Edge) with Mona open; any Linux or macOS computer with Python 3.8 (a Raspberry Pi) running `mona-bridge.py`; the Mona server itself. |
| Camera | An iPhone, iPad or other phone behind the eyepiece (a holder makes all the difference), or a USB camera that works as a **webcam** on the computer it is plugged into. |
| Your hands | Any other device with Mona open: iPad, laptop, second phone. |

**iPhone and iPad cannot use the USB cable themselves.** Safari has neither Web Serial nor WebUSB. The cable goes to a
computer; the phone and the tablet do everything else over the network.

## Set up

1. **Connect the mount.** Astrophoto › Telescope › Set up. Computers that can lend their USB port are listed by name:
   press Connect.
   - *Mona app*: nothing to do, its ports appear by themselves.
   - *Browser on this computer*: **This computer's USB**, choose the port in the browser's window. Keep the tab open.
   - *Another computer*: **Another computer… › Save the file**, then there `python3 mona-bridge.py https://your-mona`.
     It asks once for a pairing code (Settings › Devices).
   - *A serial-to-network adapter*: **More › Network adapter…**, `address:port` on your own network.
   - *No telescope at hand*: **More › Try it without a telescope**.
2. **Where you are.** This device's location (asked once, then kept in Mona), a town or address, or coordinates.
3. **Point it north and level**, with the arrows, then **Done**. A few degrees off is fine.
4. **Go to a bright object**, bring it to the middle with the arrows, press **It is centred**. A second one in another
   part of the sky corrects a base that is not level: then the error is a few arcminutes everywhere.
5. **Start the camera** on the device that looks through the telescope.

No GoTo, no tracking and no mosaic before step 3 is done. The hand controller's own alignment is not needed; when it was
done, Mona takes it as a first sight.

### Permissions

| Where | What |
|---|---|
| Linux, USB port | `sudo usermod -aG dialout $USER`, then log out and in. On some systems ModemManager grabs new serial ports for some seconds: wait, or remove it. |
| Mona in Docker, mount plugged into the server | Uncomment `devices` and `group_add` in `docker-compose.yml` (group: `stat -c %g /dev/ttyUSB0`). Not needed when the cable goes to another computer. |
| Browser | Camera, location and serial port need Mona's **https** address (Tailscale gives one), and are asked once each. |
| iPhone, iPad | Camera: Settings › Apps › Safari › Camera. Location: Settings › Privacy › Location Services › Safari Websites. Add Mona to the Home Screen: iOS may delete what a website stored after some days without a visit, not what a Home Screen app stored. |

## The Sun

Without a certified solar filter over the **front** of the telescope, sunlight blinds at once and burns cameras. Mona:

- refuses the Sun, and anything closer than 15° to it;
- chooses a way around it, or refuses when there is none;
- stops the arrows before they reach it, once the telescope is north-aligned. **Before the alignment she cannot know
  where it looks**: by day, keep the front cap on until step 3 is done;
- allows it only after you confirm the filter on the page. That holds until you disconnect. Mona the assistant cannot
  confirm it for you.

## Recording

- **Record** first waits (3 s by default: *Rest before recording*), so the shake of your finger is gone. From another
  device nothing touches the telescope at all.
- **Video, the whole picture**: small files. **Lossless, a square around the planet** (SER): every frame as the camera
  gave it, best for planets; about 0.2 to 1 GB a minute.
- **Automatic** sets exposure, gain and focus from the live picture, where the camera lets a page set them. The focus
  bar shows how sharp the object is compared with the best so far.
- **What an iPhone allows**: Safari gives web pages zoom and white balance, not exposure, ISO or focus. The page says
  which ones the phone keeps for itself. For full manual control, film with a camera app and use *Stack a planet video*.
- **USB cameras** must show up as a webcam (UVC). Astronomy cameras that only work with their maker's driver do not:
  record with their software and stack the file here.

**Recordings stay on the device that made them.** They are never sent to Mona. To stack one, that device picks the
sharpest frames, cuts the planet out and sends only those (at most about 140 MB). Mona also gets the figures: length,
frames, settings, direction.

### Projects

After a capture: a new project, or another run of an existing one. Each run keeps its settings, frame counts and
sharpness. All runs in use are lined up, turned as the sky was turned (an alt-azimuth mount turns the picture slowly)
and averaged by their number of frames into a new version. Switch a run off, or stack it again with other settings,
at any time. Mona warns when the planet itself turned too far between the runs (Jupiter 3 min, Saturn 6, Mars 10) and
leaves out runs with another magnification.

### Mosaics

The size of the picture comes from the telescope, the eyepiece and the camera, or is **measured** by *Centre it*.
Choose the overlap (15–30 % is usual), how long to record and to rest. Panels that would show only sky are left out.
Pause, continue, or touch a panel to take it again. **Join into one picture** lines the panels up on what they share;
**Save the panels** gives a ZIP with the sharpest pictures of each for other software. While a mosaic of the Moon or Sun
is taken, the telescope follows the Moon or the Sun, not the stars.

## When something goes wrong

| What | What Mona does | What you do |
|---|---|---|
| USB cable or computer lost | The computer at the cable stops the motors by itself: 2 s after Mona goes silent during a move, 30 s while following. Mona reconnects, and goes on following if the mount is where it was. | Check the cable. |
| Power cut, mount restarted | Its position starts from zero: Mona notices, stops, forgets the alignment. | Align again. |
| The device with the arrows goes silent | The move ends after about a second. | |
| The phone locks, or another app opens | iOS stops the camera. The page says so; a mosaic pauses. | Keep Mona in front. The screen stays on by itself. |
| The phone gets hot | It gives fewer pictures; the page warns. | Take the case off, lower the brightness, pause. |
| Battery | Shown on every device from 20 % down, where the browser tells it (not on iPhone). | A power bank on the tripod. |
| Storage full | Below 200 MB no recording starts; a running one is ended and kept. | Save or delete captures. |
| Slack in the gears | Every move ends from the side it will follow to. *Limits › Slack in the gears*. | Raise it if the object lands off to one side. |
| The cable winds up | The base never turns more than 300° from where it was connected; the way back is chosen. | Connect with the cable free. |
| Straight up | An alt-azimuth mount cannot follow there, and a phone at the back can hit the base: nothing above 80°. | *Limits*. |
| The live picture is slow | It goes straight between the devices when they can reach each other, else through Mona at a few pictures a second. Recording is not affected. | Same Wi-Fi. |

## How it is built

```
 iPhone (camera)            iPad / laptop (control)          computer at the mount
 telecam.js  <--- WebRTC ---> telescope.js                    bridge.py | Mona app | Web Serial
     |  orders, state, signalling  |                                   | bytes only
     +------------ HTTPS ----------+---------- engine ------- HTTPS ---+--- USB --- hand controller --- motors
                                              rig.py
                 sky.py  align.py  mount.py  pipe.py  |  astro/projects.py  astro/mosaic.py
```

- `telescope/sky.py` + `catalogue.json`: sidereal time, Sun, Moon, planets, 149 deep-sky objects, 101 stars, refraction,
  rise and set. No network. Checked against an ephemeris library: at most 5′ (Moon), 2′ (planets).
- `telescope/mount.py`: the hand controller's serial protocol (9600 8N1). Only motor positions and motor rates are used,
  so the controller's menus and alignment do not matter. `Simulator` answers like one.
- `telescope/align.py`: from motor angles to the sky (a zero and a lean, by least squares).
- `telescope/rig.py`: the one session. A loop reads the motors 5 times a second and sets their rates.
- `telescope/bridge.py`: carries bytes from a USB port, by asking Mona what to do (so nothing listens on that computer),
  and stops the motors if she goes silent. `pipe.py` is its other end. The Mona app and `telecam.js` (`usb`) speak it too.
- `web/src/js/telecam.js`: camera, recording (IndexedDB), choosing frames, remote picture. `telescope.js`: the page.
- `astro/projects.py`: `<Astrophoto>/.projects/<id>/`. `astro/mosaic.py`: joining. Panels: `<Astrophoto>/.mosaics/<id>/`.

```
link        off -> connecting -> on <-> lost (10 min, then off)
alignment   none -> rough (north, level) -> one (an object centred) -> good (two or more)
mount       idle -> moving (held) -> idle | slewing -> tracking -> idle      Stop: idle, from anywhere
camera      off -> live -> settling -> recording -> live -> choosing (frames to stack) -> live
mosaic      running (moving -> taking, panel by panel) <-> paused -> done
```

State goes to the pages by a request that waits until something changed (`GET …/telescope?rev=`), not through the event
log. Routes: docs/API.md.

## Data from others

- Deep-sky objects: from OpenNGC by Mattia Verga, CC BY-SA 4.0 (`catalogue.json`, reduced to 149 objects).
- Address search: © OpenStreetMap contributors (ODbL), asked only when you press Search; only the text you typed is sent.
