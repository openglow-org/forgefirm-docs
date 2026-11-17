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

## Run the installer

Log in at the factory console ([Serial access](serial-access/index.md); login
`root`, no password) and run:

```sh
curl -fL https://raw.githubusercontent.com/openglow-org/forgefirm/master/scripts/install-forgefirm.sh --output /tmp/install-forgefirm.sh
sh /tmp/install-forgefirm.sh
```

If you receive a certificate error, wait a few moments and try again. Your device hasn't set its clock yet.

The installer comes from GitHub as it stands, so a first install trusts
GitHub for the installer itself. What it installs, it checks: the installer
carries the release public key and applies only a `forgefirm.fw` that key
signed. You can check that the installer you downloaded carries the release
key before you run it:

```sh
grep '^PUBKEY=' /tmp/install-forgefirm.sh
```

It must print this line, the release key byte by byte:

```text
PUBKEY='\x7c\x7c\x3f\x37\x91\xff\xe6\xdb\x81\xc6\x34\x41\x4b\x6f\xab\xed\x14\x65\xfb\x29\x25\xb6\xb1\x63\xb2\x1d\x38\xcb\xfb\x85\x91\x75'
```

On a ForgeFIRM machine, `/etc/forgefirm/keys/forgefirm-release.pub` holds
the same key in base64: `fHw/N5H/5tuBxjRBS2+r7RRl+ykltrFjsh04y/uFkXU=`.

For an offline install, place a `forgefirm.fw` on `/data` beforehand and
pass its path:

```sh
sh /tmp/install-forgefirm.sh /data/forgefirm.fw
```

## What the installer does

One stage, no intermediate reboots. The installer:

1. Confirms it is running on factory firmware, from a factory eMMC slot,
   with the factory partition layout.
2. Stops the Glowforge services (including the updater).
3. Archives every factory slot version and the recovery boot partitions to
   `/data/forgefirm/archive/` (manifest with checksums; a few minutes each,
   with progress).
4. Downloads the latest `forgefirm.fw` release (or uses the local file you
   passed) and **verifies its signature** before touching anything. A
   download that fails is resumed and tried again, up to five times.
5. Writes ForgeFIRM to the inactive slot with the factory's own `fwup`,
   then verifies the written filesystem.
6. Installs `/data/ffboot` (the boot-slot tool) and switches the saved
   U-Boot environment to the new slot. The switch is read-back verified; on
   any failure the machine keeps booting factory firmware.
7. Reboots into ForgeFIRM.

If the installer stops, it says why, and nothing about the boot has changed
unless it says otherwise. Fix the cause and run it again: the archives are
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
