---
title: Install
---

# Install

This page is the install procedure: one stage, run at the factory console,
with no intermediate reboots. Read [Installation](index.md) for what you
need, and [Regulatory and legal](index.md#regulatory-and-legal) before you begin.

!!! danger "Read the Safety page first"

    ForgeFIRM is not the manufacturer's firmware. Read
    [Safety](../safety/index.md) before you install, and before you run a
    job.

!!! warning "Beta"

    ForgeFIRM is in beta: It's stable, but you may still hit the occasional bug, and expect there to be frequent updates
    Upgrade whenever a newer release is available ([Updating](updating.md)).

!!! warning "Install the gantry stops first"

    We recommend the [gantry stops](gantry-stops.md) for every machine.
    Install them before you install ForgeFIRM. They stop the gantry from
    overtraveling in every direction, which protects the head and the head
    cable. They do not get in the way in cloud mode, so you can leave them on.

## Connect the machine to WiFi

The installer downloads from GitHub, so the machine needs a WiFi network
that reaches the internet. A machine set up with the Glowforge app is
already on one. To check, run this at the factory console
([Serial access](serial-access/index.md); login `root`, no password):

```sh
ip -4 addr show wlan0_sta
```

A line that starts with `inet` shows the machine's address on your network:
go on to [Run the installer](#run-the-installer). With no such line, join a
network with the factory firmware's own WiFi tool. It needs no Glowforge
account. Put your network's name and passphrase in single quotes:

```sh
PYTHONPATH=/glowforge/python python -m glowforge.devicesetup.wifi_creds 'Network name' 'passphrase'
```

Then run `ip -4 addr show wlan0_sta` again. If no `inet` line appears,
check the name and the passphrase and run the tool again.

- The machine joins a 2.4 GHz network secured with WPA2 or WPA, or an open
  network: for an open network, leave out the passphrase.
- With no WiFi network nearby, a phone's hotspot works. Set it to 2.4 GHz
  (on an iPhone, turn on Maximize Compatibility).
- A single quote inside the name or the passphrase is typed as `'\''`.
- The machine keeps the network after a restart.
- The machine sets its clock once it reaches the internet, within seconds
  on the bench reference.
- On a machine that had no network, the factory firmware's own setup
  network (named `Glowforge` and the machine's name) can stay on while you
  install. Leave it.

## Run the installer

Log in at the factory console ([Serial access](serial-access/index.md); login
`root`, no password) and run:

```sh
curl -fL https://github.com/openglow-org/forgefirm/releases/latest/download/install-forgefirm.sh --output /tmp/install-forgefirm.sh
sh /tmp/install-forgefirm.sh
```

If you receive a certificate error, wait a few moments and try again. Your device hasn't set its clock yet.

Each release carries its own installer, `install-forgefirm.sh`. That
installer downloads that release's `forgefirm.fw` and refuses a download of
any other version. The command above takes the latest release's installer. To install
a given release, put `download/v<version>` in place of `latest/download`.

The installer comes from GitHub, so a first install trusts GitHub for the
installer itself. What it installs, it checks: the installer carries the
release public key and applies only a `forgefirm.fw` that key signed. When
it starts, it prints the key:

```text
Release key: 7c7c3f37 91ffe6db 81c63441 4b6fabed 1465fb29 25b6b163 b21d38cb fb859175
```

Each release's notes print the same key. If the key the installer prints is
any other, stop: answer anything but `y` at its prompt, and nothing is
written. You can also check the key before you run the installer:

```sh
grep '^PUBKEY=' /tmp/install-forgefirm.sh
```

It must print this line, the same key byte by byte:

```text
PUBKEY='\x7c\x7c\x3f\x37\x91\xff\xe6\xdb\x81\xc6\x34\x41\x4b\x6f\xab\xed\x14\x65\xfb\x29\x25\xb6\xb1\x63\xb2\x1d\x38\xcb\xfb\x85\x91\x75'
```

On a ForgeFIRM machine, `/etc/forgefirm/keys/forgefirm-release.pub` holds
the same key in base64: `fHw/N5H/5tuBxjRBS2+r7RRl+ykltrFjsh04y/uFkXU=`.

For an offline install, place both files on `/data` beforehand: the
release's `install-forgefirm.sh` and its `forgefirm.fw`. Then run the
installer with the archive's path:

```sh
sh /data/install-forgefirm.sh /data/forgefirm.fw
```

The installer checks that the image carries the device tree for your
board's revision. It does not check the model (Basic, Plus or Pro). The
camera path for the 8 MP camera has not run on a factory 8 MP machine
([The cameras](../technical/machine/cameras.md#status-of-8-mp-hd-machines)).

## What the installer does

One stage, no intermediate reboots. The installer:

1. Confirms it is running on factory firmware, from a factory eMMC slot,
   with the factory partition layout, reads the board's revision, and reads
   the saved boot environment.
   An environment that names no eMMC slot, or a mixed one, stops the
   install before anything is written. When the slot it is about to write
   is already selected for the next boot (a factory update that has not
   restarted yet), it points the next boot back at the running slot first.
2. Stops the Glowforge services (including the updater). A factory update
   that is still writing stops the install: wait for it to finish, then run
   the installer again.
3. Archives every factory slot version and the recovery boot partitions to
   `/data/forgefirm/archive/` (manifest with checksums; a few minutes each,
   with progress).
4. Downloads its release's `forgefirm.fw` (or uses the local file you
   passed) and **verifies its signature**. This comes after the services
   are stopped and the archives are written, and before the slot is
   written. A download that fails is resumed and tried again: five tries in
   all.
5. Writes ForgeFIRM to the inactive slot with the factory's own `fwup`,
   then verifies the written filesystem and checks that it carries the
   device tree for your board. The slot is marked incomplete from before
   the write until it verifies, and `ffboot` never selects a marked slot.
6. Installs `/data/ffboot` (the boot-slot tool) and switches the saved
   U-Boot environment to the new slot, in one transaction that is read back.
7. Reboots into ForgeFIRM.

If the installer stops, it says why, and nothing about the boot has changed
unless it says otherwise. A stop before the slot write starts the Glowforge
services again; after it, they stay stopped until the machine restarts. If
the environment write does not read back, the installer prints what the
environment holds: if the machine then does not start, hold its button at
power-on until it turns purple, then let go, for the factory recovery
([Recovery](recovery.md#the-factory-recovery-mode)). Fix the cause and run it again: the archives are
kept, so a second run goes straight to the step that failed. Every run is
recorded in the install log, and the panel's log export carries it
([The slot installer](../technical/forgefirm/install-and-update.md#the-slot-installer)),
so an issue report from a machine that did install still shows the run that
did not.

## After the first boot

The machine boots into ForgeFIRM, and the serial console prints the panel's
addresses. Open `https://<ip>/` in a browser and accept the browser's
certificate warning once. To check the certificate
first, open `http://<ip>/cert`: it shows the fingerprint with no warning to
accept ([The control panel](../usage/control-panel.md#the-address)). The
setup then runs ([Setup](../usage/setup.md)). No controller runs for a
Grbl sender until its first steps are done
([The gate](../usage/setup.md#the-gate)); the rest is recommended. The
setup's laser burns need the crumb tray in
([Setup](../usage/setup.md#the-laser-burns)).

Root has no password and logs in at the serial console; SSH refuses root.
SSH is off at every boot until you turn it on from the panel's System tab.
It opens with your account's name and password
([The control panel](../usage/control-panel.md#login)), and that account
reaches root with `su`, without a password
([The control panel](../usage/control-panel.md#system)). A development image
keeps SSH on ([Build](../developers/building.md)); it is for the bench,
never for a machine in use.

The factory firmware is in the archive on `/data`
([Back to the factory firmware](factory-restore.md)). Routine updates do not
use the installer; they run from the panel's System tab
([Updating](updating.md)). Rerunning the installer is only for recovering a
broken ForgeFIRM install ([Recovery](recovery.md)).
