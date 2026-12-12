---
title: Usage
---

# Usage

This section tells you how to operate a Glowforge that runs ForgeFIRM: the
first boot, the web control panel, the two controller modes, and the machine
functions you use from day to day.

!!! danger "Read the Safety page first"

    ForgeFIRM is not the manufacturer's firmware. Read [Safety](../safety/index.md)
    before you run a job.

## The first boot

The installer reboots the machine into ForgeFIRM at the end of the install
([Install](../install/install.md)). The factory `/data` partition, with its
settings, credentials, and logs, is untouched, and the factory firmware is
kept in an archive on `/data`
([Back to the factory firmware](../install/factory-restore.md)).
A machine that came from the legacy dual-partition installer reclaims that
partition on its first ForgeFIRM boot
([Upgrading from a legacy install](../install/legacy-migration.md)).

The first visit to the control panel runs the setup: the advisories, your
account, the preferences, the machine facts, the cloud decision, the
intake fan count, the checks, and the focus
([Setup](setup.md)). No
controller runs for a Grbl sender until its first steps are done
([The gate](setup.md#the-gate)); the rest is recommended.

At boot the machine-services daemon, `forgectrl`, starts. It starts the one
controller that the `controller_mode` setting selects: the GRBL controller
(the default) or the cloud client ([Modes](modes.md)). Before the first
controller start of a session the machine makes a short test move and confirms
it with the accelerometer in the print head. If it sees no motion it reports a
motion fault instead of starting a controller, and the panel offers a retry
([Troubleshooting](troubleshooting.md)).

## Finding the machine on the network

The machine is reached at its network address, shown in this documentation
as `<machine-ip>`. The serial console prints the addresses at its login
banner, and your router lists the machine by the name it sends with its
DHCP request: `forgefirm-<xxxx>`, where `xxxx` is the last four hex digits
of its WiFi MAC address. Two machines on one network therefore take
different names. A network that publishes DHCP names in its own DNS also
answers that name; use the bare name, not the name with your network's
domain on it ([The control panel](control-panel.md#the-address)).

| Address | Service |
|---|---|
| `https://<machine-ip>/` | The web control panel, with the HTTP routes behind it |
| `http://<machine-ip>/` | The read-only routes over plain HTTP: status, settings, the cameras ([The control panel](control-panel.md#access)) |
| `<machine-ip>:23` | The Grbl 1.1 protocol, in GRBL mode ([GRBL mode](grbl-mode.md)) |

The panel's header names the machine by its factory identity: the factory
hostname, derived from the serial number burned into the board's fuses. That
name does not change when you set a cloud identity override.

## The control panel in brief

The panel is one self-contained page with a light and a dark theme. It has
up to eight tabs:

- **Status**: the controller-mode selector, live operational status (motion
  state and position, coolant temperatures and fan tachometers, safety-switch
  states, system summary), and the lid-camera view.
- **Machine**: shared settings: display units, the homing method and the
  post-homing position calibration, and the cooling tunables.
- **GF Cloud** (only while cloud mode is on): the Glowforge web-service
  overrides: machine identity and the homing-session timeout.
- **GRBL**: the controller connection information and the GRBL-mode tunables:
  the laser arm window, the laser dose, and the motor-rail settle time.
- **Extensions** (only while extensions are on): the pages of the packages
  that have one.
- **Setup**: every step of the setup and what the machine recommends, the
  **What changed?** menu, and the coolant offset calibration, a tool that
  takes the hardware over.
- **Logs**: log levels, the remote syslog target, a live log viewer, and the
  log export.
- **System**: firmware slots, ForgeFIRM updates, image install and restore,
  the WiFi regulatory region, remote access (SSH), extensions and API
  tokens, the setup card, **Reset all settings**, and reboot.

[The control panel](control-panel.md) describes each tab.

## The button

The big button on the machine is your consent: a job fires only after you
press it. Its light tells you what the machine wants:

| The light | What it means |
|---|---|
| Dark | Nothing is asked of you. |
| Solid white | The head is moving, and the laser is not armed. |
| Breathing green | The laser is not armed. Press the button to arm it and start the job, or to arm it again and carry on with a job paused for more than a minute. |
| Solid green | The laser is armed: your press was taken, and the job is running or about to. |
| Blinking green | The laser is armed and the job is paused. Press the button to carry on. |
| Solid amber | The job is stopped and waits on the machine, usually its cooling. It goes on by itself; pressing does nothing. |
| Blinking amber | Something away from the button needs you: close the lid, reconnect your Grbl sender, or look at the control panel, which says what. Pressing does nothing. |
| Solid sky blue | A job has ended and the fans are clearing the smoke, for about 15 seconds. Nothing is asked of you. |
| Blinking magenta | The X and Y motors are released, and the head moves freely by hand. Close the lid or press the button to energize them; after a manual `$H` that also sets the home ([Homing](homing.md#manual-homing)). |
| Red, flashing slowly | A fault. The control panel says what it is. A fault that has cleared can need your **Acknowledge** there ([The button flashes red](troubleshooting.md#the-button-flashes-red)). |
| Red, flashing fast | A dangerous fault, such as a fire or a crash, while it lasts. Once it is over, the flash turns slow until you press **Acknowledge** on the control panel. |
| Solid red | GRBL mode: the controller is in an alarm. Clear it from your Grbl sender. |

The red flash stands over every other light. The setup has a few colors of
its own: teal, amber, and green
([Setup](setup.md#what-the-button-says)). A warm-up, coolant that is too
warm or too cold, an extension's hold, and an open lid never flash red: the
machine waits those out by itself. How each mode uses the press is on
[GRBL mode](grbl-mode.md#arming-the-button-press-is-part-of-every-job) and
[Cloud mode](cloud-mode.md#pause-cancel-and-park). The full scheme is on
[The button's light](../technical/forgefirm/forgectrl.md#the-buttons-light).

**The sounds.** The machine also speaks:

| The sound | What it means |
|---|---|
| A siren, every 5 seconds | A dangerous fault (the fast red flash). It keeps sounding after the fault is over, until you press **Acknowledge** on the control panel. |
| A two-tone alarm, every 15 seconds | A fault that needs a look: a flame, a bump of the head, or a coolant sensor. |
| A low buzz | A motion fault, or GRBL mode's alarm. |
| Two short beeps, up to three times, a minute apart | A job is held and needs you (blinking amber, except for the lid), or a job that waited on the machine is ready for your press. |
| Two falling tones | A job has stopped to wait on the machine (solid amber). |

Press the button to silence the siren or the alarm for the rest of that
fault; the red flash stays. If that fault turns dangerous, or another
dangerous fault comes up, the siren sounds again. The **Speaker** setting on the control panel
sets the volume ([Settings](settings.md#general-keys)). At 0 the machine is
silent, except the siren, which always sounds at full volume.

## Where to go next

| Page | What it covers |
|---|---|
| [The control panel](control-panel.md) | The address, the login, every tab, and the HTTP routes an operator uses. |
| [Setup](setup.md) | The first run: the advisories, your account, the machine facts, the gate, and the way back. |
| [Modes](modes.md) | GRBL mode against cloud mode, and how to switch. |
| [GRBL mode](grbl-mode.md) | Connecting a sender, arming the laser, pausing, stopping, faults. |
| [LightBurn](lightburn.md) | Device setup, job start mode, a good first job. |
| [Cloud mode](cloud-mode.md) | The factory experience through the Glowforge app. |
| [Glowforge speed units](speed-units.md) | A calculator that turns a speed from the Glowforge app into mm/min, mm/s, in/min, and in/s. |
| [Homing](homing.md) | Camera-referenced homing, and running unhomed. |
| [Cameras](cameras.md) | The lid-closed rule, watching the stream, what you get. |
| [Cooling and fans](cooling-and-fans.md) | The gates as settings, and what the machine does when. |
| [Settings](settings.md) | The machine-settings reference. |
| [Logging](logging.md) | The Logs tab, the export, remote syslog. |
| [Diagnostics](diagnostics.md) | What a diagnostic does to the machine, and the coolant offset calibration. |
| [Troubleshooting](troubleshooting.md) | What to do when something looks wrong. |
