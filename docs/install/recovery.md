---
title: Recovery
---

# Recovery

This page tells you what to do when a slot does not boot, and what the
factory recovery mode is. The eMMC layout and the boot sequence behind it
are in [Boot and storage](../technical/machine/boot-and-storage.md).

## The recovery ladder

Work down the ladder. Each step is more involved than the one before it.

1. **The previous slot.** After a bad update, roll back: select the previous
   slot with the panel's boot selector
   ([Updating](updating.md#boot-selector)) or with `ffboot` (below). No
   flash path ever writes the slot that is running, and a written slot is
   verified before the boot selection moves to it, so the slot you came
   from is intact.
2. **The factory recovery mode**, below.
3. **An SD card.** The bootloader can boot from an SD card that carries the
   release disk image (`forgefirm-image-glowforge.rootfs.wic.gz`). The boot
   selector and `ffboot` list the card as a target
   ([Build](../developers/building.md) for how the image is written). The
   machine boots a card with no check of its own, so check the image before
   you write it ([below](#check-a-downloaded-image)).
4. **The serial console.** Log in at the console
   ([Serial access](serial-access/index.md)). From the factory firmware,
   rerunning the installer recovers a broken ForgeFIRM install: it skips
   the archives it already has and rewrites the ForgeFIRM slot
   ([Install](install.md)). It runs only with the factory firmware booted,
   that is, after a factory restore
   ([Back to the factory firmware](factory-restore.md)), and a target
   slot that does not hold factory firmware stops it until you type
   `ERASE`.

## Check a downloaded image

A machine verifies `forgefirm.fw` before it applies it, but nothing checks
an SD card image: the factory boot loader boots what the card holds. Each
release carries `sha256sums.txt`, which lists every asset with its SHA-256,
and `sha256sums.txt.sig`, the signature of that list with the release's sums
key. The key's public half is the `forgefirm-sums` line of
`releases/allowed_signers` in the
[`forgefirm` repository](https://github.com/openglow-org/forgefirm/blob/master/releases/allowed_signers).
Put `sha256sums.txt`, `sha256sums.txt.sig`, `allowed_signers`, and the
image in one directory, and run:

```sh
ssh-keygen -Y verify -f allowed_signers -I forgefirm-sums -n forgefirm-sums \
    -s sha256sums.txt.sig < sha256sums.txt
sha256sum --ignore-missing -c sha256sums.txt
```

The first command prints `Good "forgefirm-sums" signature` when the list is
the one the sums key signed; the second prints `OK` beside each file of the
list that is in the directory. `ssh-keygen` comes with OpenSSH on Linux,
macOS, and Windows. Write the image only when both pass. The same list
checks `forgefirm-dev.fw` and the dev SD card image, and `forgefirm-dev.pub`,
the dev key's public half, which checks the dev archive's signature
(`fwup -V -p forgefirm-dev.pub -i forgefirm-dev.fw`).

## `ffboot`

`ffboot` is the boot-slot tool. It is on the `PATH` in ForgeFIRM, and the
installer places it at `/data/ffboot` on the factory firmware:

```sh
ffboot -l      # inventory: what is in each slot, what boots next
ffboot -e2 -n  # select slot 2 for the next boot (-e1 for slot 1)
```

`ffboot -e2` selects slot 2 and reboots at once; add `-n` to select it
without rebooting. It does not check for a job: never run it while one runs.

`ffboot -l` inventories every candidate (the eMMC slots, a legacy `p4`, and
an SD card) by a read-only mount: the version file of the system in it, and
the presence of a kernel, plus the current selection in the saved
environment. The output is machine-parsable; the control panel runs it.
The installer, which runs before `ffboot` is on the machine, reads the same
files with a probe of its own.

A target is probed first. `ffboot` refuses to select a slot that does not
look bootable (no kernel, or no recognizable rootfs); `-f` overrides that
probe. A slot an update left half-written carries a mark
(`slot.<name>.incomplete=yes` in the inventory), and `ffboot` never selects
it, `-f` or not: write it again first. While an update writes a slot, a
switch is refused. The switch is atomic: one transaction sets all four
environment variables (`mmcdev`, `mmchwpart`, `mmcpart`, `mmcroot`) and
reads them back. Rollback from a bad slot is
the same operation: select the previous slot. The eMMC has two 200 MiB rootfs
slots, `mmcblk2p1` (slot 1) and `mmcblk2p2` (slot 2); the saved U-Boot
environment selects the one that boots, and an SD card is a third boot
target.

## The factory recovery mode

The factory recovery is a small system in the eMMC hardware boot
partitions, separate from both rootfs slots. It is never updated in the
field, so every machine runs its as-manufactured recovery. The ForgeFIRM
installer never writes those partitions; it archives them
([Installation](index.md#the-factory-firmware-is-archived-first)). Three paths
lead into recovery mode:

- **The button at power-on.** Held at power-on, the button turns purple:
  let go within 5 s and U-Boot enters recovery. Held longer, the button
  goes dark and the machine starts normally.
- **A blank or corrupt boot environment.** The compiled-in default
  environment boots recovery, so a machine with no usable saved environment
  lands in recovery mode, not in a brick.
- **A hardware watchdog timeout.** U-Boot arms the SoC watchdog before
  Linux starts, and Linux keeps it fed. A kernel hard hang lets it reset
  the SoC ([Boot and storage](../technical/machine/boot-and-storage.md)
  gives the timing), and the bootloader reads the timeout flag and boots
  recovery. Power-cycle the machine to boot normally
  again; the flag clears on a power-on reset. The serial console shows
  nothing from the hang through the recovery boot: the purple button is the
  sign. The recovery image takes the machine's network lease and answers
  ping, with no SSH; up to about two minutes pass from the hang to that
  point.

The recovery boots the factory's recovery kernel (3.14.28) and device tree
from the boot partitions, and runs the factory setup application: WiFi
setup and an access point, a log export, the firmware version, and a `.fw`
upload. An uploaded archive goes through the factory updater: `fwup` checks
its signature, writes it to slot A, and switches the boot environment to
that slot. The check uses the Glowforge keys, so the factory recovery
installs Glowforge firmware.
