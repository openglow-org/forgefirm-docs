---
title: The control panel
---

# The control panel

The web control panel is the machine's local user interface, served by the
machine-services daemon `forgectrl` over HTTPS. This page describes its
address, the login, its tabs, and the HTTP routes an operator uses.

!!! danger "Read the Safety page first"

    ForgeFIRM is not the manufacturer's firmware. Read [Safety](../safety/index.md)
    before you run a job.

## The address

Open `https://<ip>/`. The serial console prints the addresses at its login
banner, and your router lists the machine by the name it sends with its
DHCP request: `forgefirm-<xxxx>`, where `xxxx` is the last four hex digits
of its WiFi MAC address.

A network that publishes DHCP names in its own DNS also answers
`https://forgefirm-<xxxx>/`. Use the bare name. The panel refuses a name
that carries your network's domain, because a name with a domain on it can
be registered by anyone, and refusing it is what stops a DNS-rebinding
attack ([Access](#access)).

The panel is served over HTTPS with a certificate the machine makes at its
first start. The browser warns once; accept the warning. The certificate's
SHA-256 fingerprint is on the System tab's Setup card. Compare it
with what the browser shows. To check
it before you accept the warning, open `http://<ip>/cert` (plain HTTP, no
login, no redirect): the page shows the fingerprint, the names on the
certificate, and its validity, and offers the certificate itself at
`http://<ip>/cert.pem` for a browser or a device that should trust it. The
certificate lives under the machine's data directory and survives
updates.

Plain HTTP on port 80 serves only the read-only routes, for a Grbl
sender's camera view and other readers ([Access](#access)).

## Login

The first run of the panel creates one account, a name and a password
([Setup](setup.md)). After that the panel asks for a login.
The session is a cookie, sent over HTTPS only. It lasts 12 hours from
the login, even while you use the panel, and then the panel asks you to
log in again. It belongs to the address you logged in from: a computer
that changes its network address logs in again. Five wrong attempts from
one address lock the login for 30 s.
The **Sign out** button in the header ends the session. The same name and
password open SSH ([System](#system)).

Forgot the password? The button held through the machine's start resets
the account, and the setup then asks for a new one
([Setup](setup.md#a-forgotten-password)).

## The page

The panel is a self-contained single page
(no external assets) on Bootstrap, carrying the OpenGlow visual identity in a
light and a dark theme (the header toggle: light, dark, or the system
preference). Every settings field on every tab shares one save bar: it appears
while anything is unsaved, posts every change in one request, and leaving a tab
or the page with unsaved changes asks first. Each card and field has a "?" that
opens its help, with a link into this documentation site.

On a development image, a red **DEVELOPMENT IMAGE** bar sits at the top of
every page, the login, the setup, the certificate page, the licenses page,
and the printable setup record included, and stays in view while the page
scrolls. It says that root can log in over SSH with no password; a script
on the network can also make changes with the panel token alone
([Access](#access)). Its second line says where this boot's settings,
extensions, and logs are: the eMMC's, from an eMMC slot or from an SD card
with no data partition; the SD card's, when the card's data partition is in
use; or, from an SD card whose data partition is there but not in use,
"SD card failed - nothing is saved this boot (see logs); controllers
held"; or, when the boot left no record of it, "UNKNOWN (error - see
logs); controllers held"
([The bench](../developers/bench.md#the-sd-card)). A release image shows no
bar.

**When firing is blocked** by something you need to look at (a flame, a
bump or a crash, a fan, a coolant sensor, the critical coolant line), a red
banner at the top of every tab says why and since when, and the machine's
button flashes red ([The button](index.md#the-button)). Some failures stay
after their cause has gone: a fire, a crash, a fan failure, the critical
line, and anything still wrong when its job ended. The banner then offers
**Acknowledge**, and firing stays blocked until you press it or the machine
restarts
([The button flashes red](troubleshooting.md#the-button-flashes-red)). An
Acknowledge the machine refuses (the failure still stands) says so in the
banner itself. Another fault
meanwhile shows as the Status tab's cooling verdict; the banner keeps
asking about the first. A fault that
clears on its own leaves a notice in a second banner, with when it started
and cleared and how many times it happened. A warning that blocks nothing,
such as the crash watch being off for a job or the laser supply reporting
a fault, shows there too, with when it happened. A notice blocks nothing;
**Dismiss** takes the notices away
([The cooling engine](../technical/forgefirm/cooling-engine.md#the-operators-attention)).

When a job is held and waits on something other than a press of the button
(the lid, the Grbl sender, the cooling, a package's command, the cooling
service), or the controller is in an alarm, a banner over every tab says
what the job waits for and what the button shows
([The button](index.md#the-button)).

When the machine stops answering (the network dropped, the machine
restarts, or a read is refused), a banner over every tab says since when,
and the cards gray: what they show is old until the machine answers
again. A tab in the background stops asking the machine and asks again
the moment it shows.

All settings controls disable, with a banner, while the machine is not idle or
while a diagnostic, a setup wizard, the dose-curve recorder, an update job, or
an extension package has the machine; the banner names it. While an extension
package keeps the Grbl sender out, a banner on every tab names it, with **Let
the sender back in** to end that at once. If the package stops while it keeps
the sender out, a notice names it until you dismiss it: the head may not be
where a job expects it, so check before you start one
([A package keeps the Grbl sender out](../technical/forgefirm/extensions.md#a-package-keeps-the-grbl-sender-out)). The header identifies the machine by its factory
identity (the factory hostname derived from the serial in the fuses), whatever
cloud identity override is set.

Once the guided run of the setup has ended, a **Setup not finished**
banner above every tab names each step the setup still recommends, with a
link to continue the setup
([What the setup recommends](setup.md#what-the-setup-recommends)). You can
dismiss it. This browser keeps the dismissal for the recommendations the
banner showed, each one a step and its reason. The banner comes back when
a step is recommended anew, or for a new reason, for example after a part
change.

**Units** are a display-only preference (`ui_units`): the machine stores and
exchanges metric values, and the panel converts at its edge.

## The tabs

### Status

The live controller-mode selector (it switches through the supervisor, and the
setting persists for boot; see [Modes](modes.md)), live operational status
(motion state and position, coolant temperatures and fan tachometers,
safety-switch states, system summary), plus a scaled lid-camera snapshot that
switches to the live stream on demand ([Cameras](cameras.md)).

Position always shows. It is painted red while the machine is unreferenced and
shown normally once a homing cycle anchors it ([Homing](homing.md)). The laser
latch row is labeled *commanded*, with the sensed emission row beside it: the
latch is the commanded state of the kernel lock, and the emission line shows
whether the laser output was on in the last second. The switch card shows the safety-chain readbacks; HV
enable is the readback of the chain's HV_ENABLE output, on only while a run
feeds the charge-pump watchdog with the lid closed
([The safing chain](../technical/machine/safing-chain.md)).

**The Jog card.** While the GRBL controller runs, the Status tab carries a
Jog card: four arrows, Z up and down for the lens, a square that stops a jog
in progress, a step size, a speed, and the position, which reads out live
while a jog runs. Each press moves the head one step. The steps are round
numbers in the unit on display (0.1, 1, 10, 50 mm, or 0.005, 0.05, 0.5, 2
in), and the speeds are 600, 3000, and 6000 mm/min. The arrows are as you
stand at the front of the machine: up is toward the back (Y-), down is toward
the front (Y+). The long steps are not offered to the lens, whose whole travel
is a few millimeters. The page does not lock, and shows no busy banner, for
a jog of its own; once the controller is in anything but the jog or idle (a
sender's job, a hold, an alarm), or the jog's own time is past, the page
locks and says so as for any other busy machine.

The jog goes through the controller beside your Grbl sender, so the sender
stays connected and **goes first**: a line from it stops a jog in progress,
and right after one a jog is refused. Its status polling does neither. A jog
never fires the laser, whatever the sender last commanded.
The controller refuses a jog during a program, in an alarm, while the motors
are released, past the soft limits once the machine is homed, and while the
laser is armed (from a job's laser-on until its window closes: its end with
`M2`, or its idle time, 60 s by default, after a job that did not end with
`M2`); the panel
shows the reason beside the pad for a few seconds. While the X and Y motors are released the Motion card says so in red,
with what ends the release
([Homing](homing.md#manual-homing)).

The Status tab shows a standing banner while any cooling gate is turned off
([Cooling and fans](cooling-and-fans.md)), and a compatibility warning when the
Glowforge service reports a firmware version other than the one cloud mode
is tested against ([Cloud mode](cloud-mode.md)). While the setup's gate holds the
controllers (a required step of the setup is not done), the tab shows a
banner that says which, with a link to the setup
([Setup](setup.md#the-gate)). While the motion check waits
for the lid or the interlock to close, the tab shows a banner that says so,
and the button blinks amber ([Modes](modes.md#what-the-supervisor-does-for-you)).

### Machine

Shared settings: display units, the homing method and the post-homing position
calibration, the X and Y motor release with the manual home beside it
([Homing](homing.md#manual-homing); both shown while the GRBL controller
runs), the lens, the crumb tray, the stepper drive (the X and Y microstep mode,
[Settings](settings.md#settings-that-affect-motion)), and the cooling
tunables. The cooling cards are the coolant loop and the airflow gates
([Cooling and fans](cooling-and-fans.md)).

**The crumb tray.** While the GRBL controller runs, the Lens card says
whether the tray is in or out, with a button that switches it. Take the
tray out for taller work: Z is then the height above the floor of the
machine instead of above the tray. Switching moves nothing. Floor below the
tray is how far that is (1.35 in by default); change it with the tray in.
The setup's laser burns need the tray in. The Status tab shows the mode
beside the lens reach.

### GF Cloud

The tab exists only while cloud mode is turned on (`cloud_enabled`,
[Setup](setup.md#cloud-mode)). Glowforge web-service
overrides: machine identity (serial and password; blank
means the factory fuse identity), the homing-session timeout, the print-pause
counts, and the job-size guards ([Cloud mode](cloud-mode.md)).

### GRBL

Controller connection information and the GRBL-mode tunables the controller
reads from the shared settings: the laser arm window (button wait, disarm
grace), the laser dose and the dose-curve recorder, the lid and interlock
policy, the motor-rail settle time, the lid lamp, the lid camera's
orientation (**Lid camera**, `lid_cam_mirror` and `lid_cam_flip`), and the
speaker's volume (**Speaker**, `sound_volume`)
([GRBL mode](grbl-mode.md), [Settings](settings.md)).

### Extensions {#the-extensions-tab}

The tab exists only while extensions are on
([Extension packages](#extension-packages)). It holds a card for each
package that is turned on and has a page of its own. The card's heading is
the panel's: the package's name, its trust tier, and its id. The page
follows the panel's light or dark theme. The pages run only while the tab
is open, except one you let keep running
([A package's own page](extensions/index.md#a-packages-own-page)).

### Setup

Every step of the setup, with the version it completed at, what the
machine recommends and why (not run yet, this release asks for it again,
or the reason the machine gives), and a link to run each step but the
advisories and the account
([What the setup recommends](setup.md#what-the-setup-recommends)). The
**What changed?** menu names a replaced part or a service, and the steps
that depend on it are recommended again
([What changed](setup.md#what-changed)). Below them, the cooling
tool that takes the hardware over (the active controller is suspended
through the supervisor for the duration): the coolant offset calibration
([Diagnostics](diagnostics.md)).

### Logs

Per-logger disk and remote log levels (applied at the next reboot), the remote
syslog target, a live log viewer, and the log export (sanitized by default) for
issue reports ([Logging](logging.md)).

### System

Firmware slots (A/B boot selection), ForgeFIRM updates, image install and
restore, the WiFi regulatory region (power save is kept off), and reboot.
A newer ForgeFIRM release shows an alert above every tab, with the release
dialog behind it. [Updating](../install/updating.md),
[Back to the factory firmware](../install/factory-restore.md), and
[Recovery](../install/recovery.md) describe the update and restore tools.

Five more cards. **Remote access** turns SSH on until the next reboot: SSH
is off at every boot, and a development image keeps it on. It opens with
the panel account's name and password. Root has no password and cannot log
in over SSH, but `su` from the panel account gives root without one: that
account can change anything in the machine's software, so keep its
password to people you would trust with the machine itself. The laser
still fires only after a person presses the machine's button
([Image and BSP](../technical/forgefirm/image-and-bsp.md#the-images)). The
machine's SSH host keys are made at the first
start and kept on `/data`, so its fingerprint stays the same across
updates. **Extensions** and **API tokens** are described below
([Extensions](#extensions), [Extension packages](#extension-packages),
[API tokens](#api-tokens)). **Setup** shows the state of the setup (in
progress, set aside with steps still recommended, or complete) and the
certificate fingerprint, with a link to run a step again, the printable
summary of the record, and the record itself as a download
([Setup](setup.md#the-record)). **Reset all settings** puts ForgeFIRM back
as it was just after the install: the machine restarts, and early in the
next boot your account, every setting, the setup record, the API tokens,
the camera key, and every extension package are removed. The setup then
runs again, and the page opens it by itself when the machine is back. The factory firmware archive, the logs, the SSH host keys, and
the certificate stay, so a factory restore still works and your browser
and SSH client still know the machine. The machine must be idle, and you
press the machine button once while the dialog asks for it, then OK. The
dialog first makes sure no job can take the press, and asks for the button
only then: until it does, OK is off ([Access](#access)). It stays open until
the machine takes the reset, says so when the button was not pressed, and
**Cancel** leaves it with nothing reset. A job that waits for its button
press, runs, or is paused must be finished or canceled first, or the press
could count as its own; the dialog names it. The reset
is also refused while
the next boot is set to another slot than the one the machine started from,
an SD card included: set it back first. Once the reset is taken, the
dialog tells you to let go of the button: the machine restarts 5 s later,
and a button still held as it starts may ask for the factory recovery. Booted from an SD card with its own data partition, the reset
clears the card's settings and leaves the eMMC's alone
([The bench](../developers/bench.md#the-sd-card)).

#### Extensions

An extension is a part of the machine you turn on. It has settings of its
own, a place in the panel, and things it provides, such as a way to home or
a controller mode. The card lists the ones that are part of the image, with
whether each is on and which of the things it provides is selected.

Glowforge cloud mode is one. It is turned on and off in the cloud step of
the setup ([Setup](setup.md)), with the step's typed acknowledgment. While
it is off, its tab is not shown and nothing it provides can be selected.
Turning it off takes the homing method and the controller mode back to the
machine's own.

#### Extension packages

The card below it is for packages, which are not part of the image: whether
extensions are on at all, what is installed, and the upload that installs
one. Each package shows who signed it, what it says it does, what it may do
(and which of that you granted), and how it is doing right now: running,
frozen while a job is armed, turned off, or set aside after it kept ending.
The buttons turn one package off or on and remove it, and where a package
has a hold, a menu says whether that hold is dropped or stands when the
package cannot speak for itself. A package with a page of its own links to
it on the [Extensions tab](#the-extensions-tab).

Turning extensions on shows you the Extensions advisory and takes the typed
phrase. Installing takes the consent of the package's tier: the login for
an official package, the typed phrase for a community one, and the
machine's button pressed for it for an unverified one. [Extensions](extensions/index.md) is
the page for all of it.

#### Keys you trust

Below it, the keys this machine trusts besides OpenGlow's own. A package
signed with one of them reads as Community instead of Unverified. Adding a
key takes the machine's button pressed for it, because what you add is what the
machine will trust from then on ([Extensions](extensions/index.md#keys-you-trust)).

#### API tokens

A token is a password for one program that is not a browser, such as a script
that tells you when a job ends. It reaches only what you tick when
you make it (read the status, follow the events, see a camera, jog the head
with the laser off, run jobs) and never the settings, the controller mode, an
update, or another token. A job it runs still waits for the button on the
machine, like any job.

Name the token after what will use it, tick what it needs, and press **Create
token**. The token is shown once: copy it into the program then. The machine
keeps only a fingerprint of it and cannot show it again. **Revoke** stops a
token at once. Give each program its own, so one can be revoked without the
others; the list shows when each was last used. A machine holds sixteen.

The program sends the token over HTTPS. A token sent over plain HTTP is
refused, and should be revoked: it has crossed the network in the clear. A
camera viewer that cannot send a header takes a token in its URL instead, and
that token must hold cameras and nothing else: make it one of its own.
[The remote API](../technical/forgefirm/remote-api.md) is the page for
whoever writes the program.

The WiFi region (`wifi_country`) sets the radio's allowed channels and
transmit power. Automatic follows the country the access point advertises,
else the world rules; a selected country pins it. The setting applies
immediately and at every boot.

Every machine tunable, shared, cloud-override, and GRBL-mode, has a home in
one of these tabs, with three exceptions: `cool_aa_offset_counts` is written
by the air-assist offset diagnostic's Apply button, and
`cool_temp_offset_c` and `panel_open_reads` have no field: write them with
`POST /settings` ([Settings](settings.md)).

## The routes an operator uses

| Endpoint | Purpose |
|---|---|
| `GET /status` | Machine operational status as JSON (state, position whenever the step counters read, whether the machine is homed, fans, coolant, switches, `gates_off`, the `grbl` state block while a GRBL controller runs, the `diag` flag) |
| `GET /settings` | Current settings as JSON (plus `machine_id`, the fuse-derived identity, the firmware version, `tls_fingerprint`, and the `gates` table: range, recommended band, off end and state per gate setting) |
| `POST /settings?key=value&...` | Set any subset of known keys ([Settings](settings.md)) |
| `GET /mode` | Supervisor state: mode, controller (`running`, `stopped`, `standby`, `waiting` with `why` naming what is open, `motion-fault`, or `gated` with `why`), pid, motion verdict, `stepper_fault` (a motion fault stands and the kernel reads `fault`: retried through `POST /controller/start`) |
| `POST /mode?controller=grbl\|cloud` | Live idle-gated mode switch; also the retry lever after a motion fault |
| `GET /extensions` | The built-in extensions (cloud mode among them) as JSON: each one's state, settings and roles; the packages are `GET /ext/status` |
| `GET /ext/status` | What is installed, what is running, and the keys you trust ([Extensions](extensions/index.md)) |
| `POST /ext/package` | Enable, disable, remove, remove and keep data, or mark one package's hold required or advisory |
| `POST /ext/upload` | Stage an archive and read back what it is: its tier, what it asks for, and what consent it takes |
| `POST /ext/install` | Install the staged archive, named by the digest the upload answered with, with the grants and the consent its tier takes |
| `POST /ext/upload/discard` | Throw the staged archive away |
| `GET /ext/catalog`, `POST /ext/catalog/refresh`, `POST /ext/catalog/get` | The catalog this machine keeps, fetching a fresh one, and fetching the version of one listed package that this firmware runs, to stage it as an upload ([Extensions](extensions/index.md#the-catalog)) |
| `POST /ext/key`, `POST /ext/key/remove` | Add or remove a key you trust; adding one takes the machine's button pressed for it |
| `POST /controller/stop`, `POST /controller/start` | The manual emergency lever: stop halts the active controller and holds supervision suspended; start resumes it ([Modes](modes.md)) |
| `POST /motion/jog?x=&y=&z=&feed=`, `POST /motion/cancel`, `GET /motion/state` | A bounded jog beside the Grbl sender, its cancel, and the controller's own state; `POST /motion/release`, `/motion/energize`, and `/motion/home` are the panel's motor release and manual home, and `POST /motion/tray?tray=in\|out` its crumb tray switch ([forgectrl](../technical/forgefirm/forgectrl.md#http-api)) |
| `GET /events` | The machine's events as a server-sent event stream, for a script: the lid, a job's arm, pause, and end, alarms, the cooling verdict ([forgectrl](../technical/forgefirm/forgectrl.md#the-event-stream)) |
| `GET /cool/status` | Cooling-engine state: phase, verdict, temps, report age, `gates_off`, the effective `limits`, `fan_gates`, the `attention` that blocks firing and the `notices` |
| `POST /cool/attention/ack`, `POST /cool/notices/dismiss` | The banners' **Acknowledge** and **Dismiss** ([The cooling engine](../technical/forgefirm/cooling-engine.md#the-operators-attention)) |
| `GET /grbl/settings` | The GRBL controller's `$$` view, while a GRBL controller runs |
| `GET /login`, `POST /login`, `POST /logout` | The login page, the login (`name`, `password`), and the sign-out |
| `GET /setup`, `GET /wiz`, `GET /wiz/record`, `GET /wiz/record.html`, `GET /advisories/<id>`, `POST /wiz/...` | The setup, its record (as JSON, a download, or the printable summary), and the what-changed menu ([Setup](setup.md#the-routes)) |
| `GET /system/ssh`, `POST /system/ssh?enable=0\|1` | SSH state, and the switch that turns it on until the next reboot |
| `GET /system/camera-key`, `POST /system/camera-key?rotate=1` | The camera key with the URLs that carry it, and a new key ([Cameras](cameras.md#watching-it)) |
| `GET /cert`, `GET /cert.pem` | The certificate page (fingerprint, names, validity) and the certificate in PEM form; on plain HTTP too, no login, no redirect, so the fingerprint can be checked before the browser's warning is accepted |
| `GET /licenses` | The Licenses page every panel page links in its footer: the manifest of every installed package with its license, and the bundle download |
| `GET /system/licenses`, `GET /system/licenses/manifest` | The image's license bundle (`tar.gz`: the manifest and the full license texts), and the manifest alone as text |
| `POST /restore/factory-return?confirm=1` | The setup's factory-return exit ([Setup](setup.md#go-back-to-the-factory-firmware)) |

`POST /cool/state` is the active controller's job-state report to the cooling
engine, not an operator route; it answers the running controller and nothing
else ([The cooling engine](../technical/forgefirm/cooling-engine.md#job-state-reports)).

Position in `/status` comes from the kernel step counters anchored at the last
completed homing. The Grbl TCP socket is never queried, because a connection
there would take the session from an idle sender.

Other route families have their own pages: the camera routes
([Cameras](cameras.md)), the log routes ([Logging](logging.md)), the
diagnostics routes ([Diagnostics](diagnostics.md)), and the update and slot
routes ([Updating](../install/updating.md)).

### Access

The panel has two listeners. HTTPS on port 443 serves everything. HTTP on
port 80 serves only the read-only routes to your network: among them
`GET /status`, the machine's event stream (`/events`), the camera routes,
the setup checks' status and the cameras check's last picture
(`/wiz/dark`, `/wiz/shot`), and
`/settings` ([forgectrl](../technical/forgefirm/forgectrl.md#http-api)
lists every one).
A request over HTTP that changes state is answered only from the machine
itself; every other client is redirected to HTTPS.

Every route that changes machine state needs a login session, and a browser
request must not be cross-site. That is what stops a hostile page in
another tab from reaching your machine. The panel also answers only to its
own addresses and to its own bare name (`forgefirm-<xxxx>`), never to a
name with a domain on it: a hostile page that points its own domain at your
machine gets nothing back. The read-only routes answer any
client on your network by default, so a Grbl sender or a stream viewer can
read the camera without a login. The setting `panel_open_reads=0` closes them to logged-in sessions
and to the machine itself ([Settings](settings.md)).

A script that runs on the machine can use the panel token instead of a
session. It reads `/data/forgefirm/panel.token` and sends it in the
`X-ForgeFIRM-Token` header. A script on the network needs a login session
too, except on a development image.

Some things need a press of the physical button as well as the login:
reading the fuse identity (`GET /fuse-identity`, which returns the serial,
the derived hostname, and the password), installing an unsigned firmware
image or one that is not newer than the installed version, **Reset all
settings**, going back to the factory firmware from the setup, and, for
extension packages, adding a signing key or installing a package that no
key the machine trusts has signed. Each of these asks for the button in one
dialog, and the press counts for that dialog's one action alone, once.
While it is on screen, the dialog reserves the machine's button for itself:
no laser job arms, resumes, or fires on that press. It asks you to press
the button only once the reservation is in force, 1 to 3 s after it opens;
until then OK is off, and a job that waits for its press is named. Press it
once (a short press is enough); the dialog says when the machine has read
it, and OK then takes the action. A button already held down when the
dialog asks is not a press: let go and press again. If another browser asks
for the button at the same time, both dialogs are refused: close yours and
start again.
A laser job that is running when
you open the dialog is held while the dialog stands. When you close it, a
job from your Grbl sender resumes by itself, lit, unless you paused it from
your sender while it was held; a print in cloud mode
waits for a press of the button. A print in cloud mode in its warm-up or
at its last look before it cuts is canceled while the dialog stands, and
a job your Grbl sender starts meanwhile is refused and ends in alarm 3. A
press counts for one of these only while its dialog asks for it. While a job waits for its
button press, runs, or is paused, the machine refuses the
fuse identity, an unsigned or older firmware install, the reset, going
back to the factory firmware, a new signing key, and a package install: finish or cancel the job first, or the press could
count as its own
([forgectrl](../technical/forgefirm/forgectrl.md#http-api)).
