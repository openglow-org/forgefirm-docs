---
title: Recovery
---

# Recovery

This page tells you what to do when the machine does not start ForgeFIRM.
Every step works with what the machine already holds: its two slots and the
factory firmware archive on `/data`
([Installation](index.md#the-factory-firmware-is-archived-first)). None of
them needs a download or a Glowforge account.

## What to do

| What you see | What to do |
|---|---|
| ForgeFIRM runs, but an update brought a problem | Select the slot you came from with the panel's [boot selector](updating.md#boot-selector). |
| The button is purple | The machine is in the [factory recovery mode](#the-factory-recovery-mode). Turn it off and on again. |
| ForgeFIRM does not start, or the button turns purple at every start | [Start the other slot](#start-the-other-slot) from the factory recovery mode. |
| Neither slot starts | [Write the factory firmware from the archive](#write-the-factory-firmware-from-the-archive), then install ForgeFIRM again. |
| You want the factory firmware back | [Back to the factory firmware](factory-restore.md). |

An update never writes the slot that is running, and the boot selection
moves to a written slot only once the write verifies, so the slot you came
from is intact.

## The factory recovery mode

The factory recovery mode is a small system of the factory's own, kept in
the eMMC's boot partitions apart from both slots. ForgeFIRM never writes
it; the installer archives it. The button is purple while it runs. Three
things start it:

- **The button at power-on.** Hold the button while you turn the machine
  on: it turns purple. Let go within 5 s and the machine starts the
  recovery mode. Held longer, the button goes dark and the machine starts
  normally.
- **A hang.** A hardware watchdog resets a machine whose kernel hangs, and
  that reset starts the recovery mode
  ([Boot and storage](../technical/machine/boot-and-storage.md) gives the
  timing). Up to about two minutes pass from the hang until the machine
  answers ping again, and the console shows nothing in that time.
- **A boot selection that cannot be read.** The machine starts the
  recovery mode in place of no system at all.

Turning the machine off and on starts the selected slot again. When the
button turns purple at every start, that slot does not start: use the
console.

**The console.** Log in at the serial console
([Serial access](serial-access/index.md)) as `root`, with no password. The
steps below run there.

**The setup network and its upload page.** The recovery mode also runs the
factory setup network, with a web page that takes a firmware upload. It
takes only firmware that Glowforge signed, and it writes it to slot 1,
whatever slot 1 holds, ForgeFIRM included. On a ForgeFIRM machine, use the
console steps below.

## Start the other slot

Start the factory recovery mode with the button
([above](#the-factory-recovery-mode)), log in at its console, and list the
slots:

```sh
sh /data/ffboot -l
```

`slot.a` is slot 1 and `slot.b` is slot 2. The `type` (`forgefirm` or
`factory`) and the `version` of each say what it holds, and `env.mmcroot`
names the slot the machine starts: `/dev/mmcblk2p1` is slot 1 and
`/dev/mmcblk2p2` is slot 2. Select the other slot, here slot 1:

```sh
sh /data/ffboot -e1
```

The machine restarts into it. A slot that holds ForgeFIRM brings the panel
back. A slot that holds the factory firmware starts it: run the installer
again from its console ([Install](install.md)). The installer writes
ForgeFIRM over the slot that did not start once you type `ERASE`, which it
asks for before it writes over anything but the factory firmware.

`ffboot` refuses a slot that does not look bootable, and a slot an update
left half-written (`slot.<name>.incomplete=yes` in the list). When it
refuses the other slot, or that slot does not start either, write the
factory firmware from the archive.

## Write the factory firmware from the archive

The archive holds the factory firmware the machine ran before ForgeFIRM.
Write it into a slot from the factory recovery mode's console, where
neither slot is in use. List the archive:

```sh
ls /data/forgefirm/archive/
```

It holds a `factory-rootfs-<build>.img.gz` for each factory version the
machine had, named by its build date and time
(`factory-rootfs-20240612194245.img.gz` on the bench reference): take the
newest. Check it against the archive's manifest. The
first command prints a checksum, and the line the second prints must end
with the same one:

```sh
md5sum /data/forgefirm/archive/factory-rootfs-<build>.img.gz
grep factory-rootfs-<build> /data/forgefirm/archive/manifest
```

Write a slot the list shows with no `incomplete=yes`, then select it. For
slot 1:

!!! danger "Type the device exactly"

    The slots are `/dev/mmcblk2p1` (slot 1) and `/dev/mmcblk2p2` (slot 2).
    A write to any other device destroys what it holds, the archive
    included.

```sh
gunzip -c /data/forgefirm/archive/factory-rootfs-<build>.img.gz | dd of=/dev/mmcblk2p1 bs=1M
sync
sh /data/ffboot -e1
```

The write takes about 15 s on the bench reference. The machine then starts
the factory firmware from that slot. Install ForgeFIRM again from its
console ([Install](install.md)); the installer asks for `ERASE` before it
writes over the slot that did not start. To stay on the factory firmware,
stop here ([Back to the factory firmware](factory-restore.md#what-happens-next)).

## `ffboot`

`ffboot` is the boot-slot tool. It is on the `PATH` in ForgeFIRM. The
installer places a copy at `/data/ffboot` for the factory firmware and the
factory recovery mode, which run it as `sh /data/ffboot`:

```sh
ffboot -l      # list what each slot holds and which one starts next
ffboot -e2 -n  # select slot 2 for the next start (-e1 for slot 1)
```

`ffboot -e2` selects slot 2 and restarts the machine at once; add `-n` to
select it without restarting. `ffboot -e` alone selects the factory slot
with the newest firmware. It does not check for a job: never run it while
one runs. It refuses a slot that does not look bootable (`-f` skips that
check) and a slot an update left half-written (`-f` or not).
[Install and update](../technical/forgefirm/install-and-update.md#slot-agnostic-images-and-ffboot)
has the list's format and how the switch is made.
