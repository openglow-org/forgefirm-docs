---
title: Install and update
---

# Install and update system

ForgeFIRM installs, updates, and restores through the factory's own A/B slot
scheme, with signed `.fw` packages applied by `fwup`. This page is the
design: the decisions, the invariants every flash path obeys, the slot
installer, the legacy migration, the release pipeline, the update manager
in forgectrl, the recovery design, and the contracts.

The operator procedures are on [Install](../../install/install.md),
[Updating](../../install/updating.md),
[Back to the factory firmware](../../install/factory-restore.md),
[Recovery](../../install/recovery.md), and
[Legacy migration](../../install/legacy-migration.md). The factory eMMC
layout, the boot0 and boot1 maps, the U-Boot environment, the factory
recovery, and the `.fw` format are on
[Boot and storage](../machine/boot-and-storage.md). The release procedure
is on [Release flow](../../developers/release-flow.md); the acceptance gate
is on [Acceptance](../../developers/acceptance.md).

## Design decisions

- **Factory partition scheme, unmodified.** ForgeFIRM lives in the two
  200 MiB rootfs slots (`mmcblk2p1` and `p2`); `/data` (p3) keeps its full
  factory size. No repartitioning at install, ever.
- **A replacement, not a dual boot.** ForgeFIRM replaces the factory
  firmware; the way back is a factory restore from the archive. The slot the
  factory firmware ran from is reused by the first ForgeFIRM update, so the
  two are never operated side by side, and the factory updater's behavior
  toward foreign slot contents is irrelevant.
- **fwup is the universal package and apply format** (the factory's own
  mechanism). ForgeFIRM upgrades, factory restore, and provisioning all use
  signed `.fw` archives applied to the inactive slot, followed by a U-Boot
  env flip: exactly the factory update flow.
- **Factory firmware is archived to `/data` before any factory slot is
  overwritten.** Restore-to-factory never depends on Glowforge's servers;
  the cloud path (`GET /update/current`, implemented in gfutilities) is the
  optional "restore to *latest*" upgrade.
- **Release artifacts are built and signed locally** and uploaded as GitHub
  releases. The Ed25519 private key lives on removable media, off the build
  host except while the release's sign step runs, and only that step reads
  it; GitHub is untrusted
  hosting: machines verify signatures before applying. CI runs host tests
  and builds no artifact.
- **Reinstalling ForgeFIRM from factory = run the installer again.** The
  planned recovery refresh subsumes this.
- **The recovery refresh is squashfs-only** in its first version: the
  factory U-Boot, DTB, and the 3.14.28 recovery kernel stay in place; only
  the recovery userspace is replaced ([Recovery](#recovery)).

## Invariants (every flash path)

1. Never write the active (running) slot, nor the slot selected for the
   next boot (a write there has no revert behind it).
2. No job: the kernel idle, no job waiting for its press, armed, running or
   paused (a cloud print paused past its grace among them: its controller
   still reports it running), no Grbl sender connected, and no restart
   already scheduled (forgectrl's `machine_job_free`), for an update job's
   start, a boot selection, a reboot, the reset of every setting, a
   downgrade's or an unsigned install's button, and the factory return's
   write, selection and reboot. A cloud print is a job from its arm or its
   warm-up on: before that (its download, the priming of the ring, its
   verdict wait) it reports idle with nothing armed, so these are taken
   there and the print is lost. One flash operation at a time (the update
   lock, which `ffboot` takes for a switch too).
3. Archive factory content before the write that would destroy the last
   copy of it (rootfs slots; boot0 and boot1 before a recovery refresh).
4. Env flips are atomic: one `fw_setenv -s` transaction setting all four of
   `mmcdev`, `mmchwpart`, `mmcpart`, `mmcroot`, read back. There is no
   variable-by-variable fallback, in the installer or in `ffboot`. The
   factory `fw_setenv` reads no `-c` with `-s`
   ([Boot and storage](../machine/boot-and-storage.md#facts-about-the-factory-firmware)),
   so on the factory firmware both apply the script with the per-device
   configuration bound over `/etc/fw_env.config` for that one call, and
   unmount it after.
5. The automatic path (the release updater) requires ForgeFIRM's
   signature. A manual upload may be unsigned, installed only with a
   press of the machine's button made for it.
6. The image must fit the 200 MiB slot; the build fails past the size gate
   rather than producing an unflashable release.
7. Boot selection refuses targets that fail the content probe (no kernel,
   no recognizable rootfs), and, `-f` or not, a slot marked incomplete.
8. A slot write is marked incomplete before its first byte
   (`/data/forgefirm/slot-<name>.incomplete`, fsynced) and the mark is
   removed only once the written filesystem verified from the media
   (flushed, its cache dropped, mounted read-only with no journal replay,
   its version file and kernel present). Boot never flips to an
   unverified slot.
9. **The version.** A release download is the release's tag (the archive's
   `meta-version` equals it) and newer than the installed version; a
   reinstall or an older release takes `downgrade=1`, and its install a
   press of the machine's button made for it. A manual upload that is not newer says so, and
   installs on the same terms. Versions are compared parsed
   (`v<major>.<minor>.<patch>[-suffix]`): a suffix marks a prerelease of
   its number, the development archives' `v<release>-dev-<stamp>` and
   `v<version>-dev` among them, and an installed version that is not one
   is older than every release.
10. **The product gate.** A signature says who made an archive, never what it
   is, and `fwup -a` applies whatever task it finds. Firmware and
   [extension packages](extensions.md#the-archive) are the same container,
   so every firmware path (the upload, the release download, and the apply,
   before `fwup -a` runs) reads the archive's `meta-product` and takes
   firmware only: `ForgeFIRM firmware` under the release key or unsigned,
   `Glowforge firmware` under a factory key or unsigned. An extension
   package is refused in words that say what it is ("this archive is an
   extension package, not firmware") and is not kept. The extension host
   holds the other door the same way. forgectrl's `fwproduct_test` holds
   every product class, and `tests/host_update.sh` the upload route over a
   stand-in fwup: nothing refused is staged.

## Slot-agnostic images and ffboot

One image boots unmodified from p1, p2, or SD, steered only by the saved
U-Boot environment: `/boot/uEnv.txt` carries one entry, `mmcargs`, which
takes `root=${mmcroot}` from the env, so nothing in the image names a slot;
the device tree is the one the bootloader picks by the board's revision
([Image and BSP](image-and-bsp.md#the-machine)). No flash path mounts the
slot to edit it.

`ffboot` performs the atomic env flip (invariant 4) and the slot inventory:
`ffboot -l` lists every candidate (eMMC p1 and p2, legacy p4, SD) by
read-only mount with no journal replay, reading the factory `/etc/version`
or `/etc/forgefirm-version` (its first line only, printable ASCII, at most
64 characters, so a version file can never add a line) and the kernel
presence, a slot's incomplete-write mark (`slot.<name>.incomplete=yes`),
plus the current env selection, in machine-parsable output. The panel runs
it for its inventory; the installer, which runs before any `ffboot` is on
the machine, has its own probe that reads the same files the same way. A
switch takes the update lock without waiting (an update holding it refuses
the switch), and refuses a slot marked incomplete whatever `-f` says; `-f`
skips only the content probe. Without `-n` a switch reboots at once.
`ffboot` also ships `fw_env.config` and the boot step `ffboot-sync`, which
keeps `/data/ffboot`, the copy the factory firmware's console runs, the same
as the running slot's `/usr/sbin/ffboot`. It runs in rcS at S05, after
`mountall` has mounted `/data`, and acts only on a boot from an eMMC slot: a
card boot leaves the eMMC's copy as it is. A copy that differs is replaced
by writing the new one beside it, syncing, and renaming it over the old, so
a power loss leaves one whole copy or the other. Every update therefore
reaches `/data/ffboot` at the first boot of the slot it wrote, whichever
route wrote it. `ffboot`'s and `ffboot-sync`'s host test is
`forgetest/tests/test_ffboot.py` (the `forgefirm` repository). The
operator's use of `ffboot` is on
[Recovery](../../install/recovery.md#ffboot).

## The slot installer

`install-forgefirm.sh` is a single-stage script run from factory firmware
(the procedure is on [Install](../../install/install.md)):

Each release publishes its installer as the asset `install-forgefirm.sh`,
stamped by `release.sh` with the release's tag (`RELEASE_TAG`): it
downloads `releases/download/<tag>/forgefirm.fw` and refuses a download
whose `meta-version` is not that tag. The copy in the source tree carries
no tag and downloads `releases/latest`. At its start the installer prints
the release key it carries, in hex in groups of eight; each release's notes
print the same, as does [Install](../../install/install.md).

1. **Sanity.** Factory firmware running, the booted slot from `root=` on
   the kernel command line (p1 or p2), both slots 200 MiB, enough `/data`
   space, and the board's revision read from its fuse (step 6 holds the
   new image to it); an unreadable fuse stops the install with nothing
   written. The saved environment is read before anything is written:
   `mmcroot` must name an eMMC slot (or, with no `mmcroot`, `mmcpart` with
   `mmcdev` 1), and `mmcdev`, `mmcpart` and `mmcroot` must agree. When it
   names the target slot (a factory update that has not restarted, an
   earlier `ffboot -n`), the next boot is pointed back at the running slot
   before anything else is written.
2. **Stop the Glowforge services**, then refuse while an `fwup` process
   runs (found by its name in `/proc`, which needs no tool) or the target
   is open (`fuser`, where the factory firmware has it): a factory update's
   `fwup` outlives its service's stop. The target is probed again, and must
   hold what the operator was shown, and the saved environment is read
   again, the next boot pointed back once more if an update moved it onto
   the target meanwhile. From here until the slot write begins, a failure
   starts the services again.
3. **Archive.** Every factory slot version not already archived:
   `dd | gzip` to `/data/forgefirm/archive/factory-rootfs-<ver>.img.gz`
   with a manifest line (slot, version, date, md5; a line that cannot be
   written stops the install); also boot0 and boot1 (32 MiB) into
   `recovery-boot0.img.gz` and `recovery-boot1.img.gz`, ahead of the
   recovery refresh. The archives are synced before the slot is written.
   With both slots archived, any later overwrite needs no second archive
   step.
4. **Fetch** `forgefirm.fw` from GitHub releases (fixed asset name; the
   version lives in the fwup metadata and the release tag), or take a local
   file argument for offline and dev installs. The download makes five
   tries in all, spaced 5, 15, 30 and 60 seconds apart; each try resumes
   the partial file (`curl -C -`) and is bounded (20 s to connect, and a
   stall below 1 KB/s for 30 s ends the try). A full disk and a missing
   release (HTTP 404) end the tries at once. The file takes its name only
   when curl finished. Verify the signature against the ForgeFIRM public
   key embedded in the installer (raw 32-byte form for the factory's fwup),
   then the product (`ForgeFIRM firmware`), the platform (`glowforge`),
   the tag, and the version: an archive older than the ForgeFIRM in either
   slot installs only on an explicit `y`.
5. **Apply** to the **inactive** slot (fwup plus the ForgeFIRM public key),
   the slot marked incomplete before the write. The booted factory install
   is not written; the first ForgeFIRM update reuses its slot.
6. **Verify** the written slot (mounted read-only with no journal replay):
   its version file, its kernel, and the device tree this board's U-Boot
   loads, `boot/imx6dl-glowforge-v<major><minor>.dtb` or `-v<major>.dtb`,
   from the board revision in the fuse word `HW_OCOTP_GP1` (read at
   `/sys/fsl_otp/`; a zero word reads as revision 12.0 with a serial number
   fused, 13.0 without, as U-Boot reads it). A slot that fails stays marked
   and the boot selection does not move. `/data/ffboot` is copied out of the
   verified slot and put in place, each step checked, and the mark removed.
7. **Atomic env flip** (the flip logic is embedded, because the factory
   rootfs has no ffboot), read back, then the downloaded `.fw` is removed
   and the machine reboots. A flip that does not read back prints what the
   environment holds, which may be mixed, and names the button-hold
   recovery.

The installer runs on the factory firmware, where no forgectrl runs, and
takes no update lock.

Every run appends its steps to `/data/log/forgefirm/install/install.log`:
the factory version and the slots, the operator's answers, each archive,
each download try with curl's exit code and the reason in words, the state
of the network after a failed try (address, default route, resolver,
whether the release host resolves), the signature and identity checks, the
write, the boot selection, and the reason for any failure. The line carries
the installer's own md5, which names the revision that ran. Logging never
fails the install: with no writable log the lines go nowhere. The file's
place in the log tree and in the export is on
[Logging](logging.md#loggers-and-the-tree).

No repartitioning, no `/data` backup and restore, no second stage, and
`/data` (factory state, credentials, logs) is untouched. ForgeFIRM replaces
the factory firmware: the way back is the factory restore from the archive
([Back to the factory firmware](../../install/factory-restore.md)). A rerun
of the installer needs the factory firmware booted, and a target slot that
does not hold factory firmware stops it until the operator types `ERASE`.

## Legacy p4 migration

`slotmigrate` is a boot-time init script that runs before `/data` mounts. It
is gated on: booted from `mmcblk2p1` or `p2` (never SD, never p4) AND the
legacy geometry present (p4 exists, or p3 ends short of the disk). Actions:
delete p4, extend p3's end to the disk (its start unchanged), `resize2fs`.
It is idempotent and power-safe: every step is keyed off actual disk state
and re-runnable after interruption.

A machine on the legacy p4 layout reaches the slot scheme by switching to
the factory firmware and running the installer there (the installer runs
only on factory firmware booted from p1 or p2; the same flow as above, with
both factory slots intact and archived), and the boot-time check reclaims
p4 into p3 on the first slot boot. `/data`
contents stay intact and grow to full size; a further boot is a no-op. The
operator procedure is on
[Legacy migration](../../install/legacy-migration.md).

## The release pipeline

`scripts/release.sh` runs on the build host: its gates, the kas build, the
rootfs gates (among them the **release acceptance gate**:
`releases/v<version>/acceptance.json`, exported and signed by forgetest on
the bench, must authorize the built rootfs), and the unsigned release staged
for signing. It reads no private key. `scripts/release-sign.sh`, the sign
step, runs with the keys at hand: it checks each staged rootfs against the
hash the gates recorded, packs and signs `forgefirm.fw` and the dev image's
`forgefirm-dev.fw`, verifies `forgefirm.fw` with the factory-era fwup
0.14.2, and signs `sha256sums.txt` with the sums key. The release also
carries the acceptance artifact, the dev image's SD card image, the dev
key's public half, and the source of every recipe of both images. The
gates, the procedure, and the variables are on
[Release flow](../../developers/release-flow.md); the gate's contract is on
[Acceptance](../../developers/acceptance.md).

One version source: `FORGEFIRM_RELEASE` = git tag = `/etc/forgefirm-version`
= `.fw` meta-version; the script enforces agreement. A component's version
is its pin file's `PV` (it moves with every `SRCREV` bump); version strings
inside the component sources are informational.

`release.sh --dev` packs `forgefirm-dev.fw` from the **dev image** (forgetest
and the bench tools included), signed with the dev key so it is never an
unsigned file in transit; each release publishes the dev key's public half
(`forgefirm-dev.pub`) under its signed checksums, so anyone can check it. The machine holds the release key and the Glowforge
keyring only, so a dev archive classifies as unsigned there and takes the
operator-present path: the unsigned confirmation with the machine button
held. Of the gates, only the slot size gate and the dev key gate (a dev key
that is not the release key) run on it.

**The dev image on the bench.** The dev rootfs is sized and capped like the
release rootfs ([Image and BSP](image-and-bsp.md)), so it fits a slot as
well. The bench runs it from an SD card, which the boot selector carries as a
first-class location: write `forgefirm-image-dev-glowforge.rootfs.wic.gz` to
the card, or point `fwup` at the card rather than a slot. Each release
publishes the dev image beside the release image
([Release flow](../../developers/release-flow.md)).

**Cloud-mode compatibility baseline.** The cloud client's connect-time probe
records `{latest_gf_version, tested_against_gf}` to
`/data/forgefirm/gf-latest.json`, and forgectrl's panel warns when the live
Glowforge service publishes a version other than the tested one (cloud mode may break).
`tested_against_gf` is the cloud client's configured firmware version
(`FACTORY_FIRMWARE.FW_VERSION`, the same value it advertises to the
service). It is **not** release metadata: neither `release.sh` nor the `.fw`
meta carries such a field ([Cloud mode](cloud-mode.md)).

GitHub Actions run each repository's host tests on every push, with no
Yocto build ([Test](../../developers/testing.md)).

## The update manager

The endpoints are in forgectrl's `src/update.c`, driven from the panel's
System tab. Trust anchors live in `/etc/forgefirm/keys` (the
`forgefirm-keys` recipe: the release public key plus the Glowforge keyring).
The release check reads the latest published release from the GitHub
releases API (`GET /repos/openglow-org/forgefirm/releases/latest`, one
unauthenticated read, allowed 60 times an hour per address): the tag, the
notes, the assets and their sizes. It never requests the firmware file's
URL, which GitHub counts as a download. The daemon checks two minutes after
it starts, then every 24 hours; a check that got no answer is retried after
an hour. The download requests
`.../releases/download/<tag>/forgefirm.fw` once, for the tag the check
found. A probe download (`probe=1`) runs the same job on the release's
`acceptance.json` instead, into a file of its own: the signature check
refuses it, the job ends with the file discarded, and a download already
staged is left as it was. It is how a test drives the download without
adding to the firmware file's count, which counts installs. `new` in the check's answer is the version order of
`v<major>.<minor>.<patch>` tags (invariant 9); an installed version that is
not one (a development build's stamp) is older than every release. The
dismissed release is the settings key `update_dismissed`. Both curl calls
take HTTPS alone, redirects included.

A download fetches the release only when it is newer than the installed
version, unless the request carries `downgrade=1`, so a refused download is
never counted. The file arrives as `download.fw.part` and takes the name
`download.fw` only once its signature (the release key alone), its product
and its version (the release's tag) all passed; a cut or refused download
never stands as a staged archive, and a start removes a `.part` a power
loss left.

All slot writes run on one background job (polled through
`GET /update/status`, whose `job` number the start's answer names, so a
page acts only on the job it started), take `/data/forgefirm/update.lock`
exclusively, require the machine free of every job (invariant 2) plus no
diagnostic, refuse the booted root slot and the slot selected for the next
boot, verify the signature before writing, mark the slot incomplete, and
re-verify the written filesystem from the media. The slot guards are asked
in the request's answer and again in the job, under the lock and the
job's lease. The write runs in a process group of its own: forgectrl's
stop ends it (TERM, then KILL after 2 s), and its slot keeps the mark. The
inventory's `ffboot -l` takes the lock shared and never waits: while a
write or a switch holds it, `GET /slots` answers from its last probe. The
apply takes the staged archive named by `sha256=` (the SHA-256 the
inventory and the upload's answer show), and refuses any other: the
dialog's consent is to that archive.

| Route | Purpose |
|---|---|
| `GET /slots` | The slot inventory (the ffboot probe), each slot's `incomplete` mark, and each staged archive's `version`, `newer`, `signature` and `sha256` |
| `POST /boot` | Set the boot target; probe-gated, refuses unprobeable targets, a slot marked incomplete, and a held update lock; no `force` |
| `GET /update/release` | The last answer of the release check: `available`, `version`, `current`, `new`, `published`, `bytes`, `notes`, `detail`, `checked`, `dismissed` |
| `POST /update/check` | Check the latest release now; answers as `GET /update/release` |
| `POST /update/dismiss?version=<tag>` | Dismiss the alert for that release (an empty version undoes it) |
| `POST /update/download` | Download the `.fw` to `/data`, newer than the installed version unless `downgrade=1`; `probe=1` fetches the release's acceptance record instead, which is refused and discarded |
| `POST /update/apply` | Verify and apply to the inactive slot, verify the written slot; `sha256=` names the archive, `downgrade=1` and `confirm_unsigned=1` take the press made for that install (`consent=`) |
| `POST /update/upload` | Streamed multipart upload to `/data`; the answer names the archive's version, whether it is `newer`, its signature and its SHA-256 |
| `GET /update/status` | The background job's state |
| `POST /restore/factory` | Factory restore from the archive (md5 checked); `source=cloud` answers 501 until it ships |
| `POST /restore/factory-return?confirm=1` | The setup's factory-return exit (below); the press made for it (`consent=`); `slot=a\|b` names the slot on a card boot |
| `POST /system/reboot` | Reboot, 1 s after the answer; refused while a job runs (invariant 2) |

Every state-changing call is behind forgectrl's auth layer (a login
session, the panel token, and origin checks); unsigned and downgrade
installs and the factory return additionally require a press of the
physical button made for their own dialog (`consent=<id>`: an install's
for its file, slot, archive and what it skips, the factory return's for
its slot), and are refused while a job could take that press
([forgectrl](forgectrl.md#http-api)). `POST /update/apply` answers in this
order: the `slot` and `file` parameters (400), a `sha256` that is not one
(400), the staged archive (404), then, for an unsigned or downgrade install
(`confirm_unsigned=1`, `downgrade=1`), the job (409), a `sha256` (400) and
the press (403 before it is made, 409 for a consent that is not this
install's), then the slot guards (409: the booted root slot, the slot
selected for the next boot, a slot that is not the factory geometry), then
the job's start (409 while a job runs on the machine). The job refuses, in
this order: an archive that is not the one `sha256` named, one fwup cannot
read, a download not signed with the release key, an archive not signed
with it without `confirm_unsigned=1`, the product gate, a download whose
version is not its release's tag, and an archive not newer than the
installed version without `downgrade=1`.

**The record in the log.** Every forgectrl start logs the version that
runs, its slot, and its root device as the kernel command line names it
(`update: running <version> from slot <slot> (root=<device>)`), so the
forgectrl log shows each change of firmware, whatever route it took: the
panel, or `fwup` and `ffboot` at the console. Each update job logs what it
sets out to do and how it ended: `update: the apply finished: slot b,
version …`, or `update: the apply failed: …` with the reason. A boot
selection, a reboot, and an upload log a line of their own. The log and
its export are on [Logging](logging.md).

**The factory return.** Every screen of the first-run setup carries a
footer link, "Go back to the factory firmware"
([Setup](../../usage/setup.md#go-back-to-the-factory-firmware)).
On a press of the machine's button made for the page's own dialog
([forgectrl](forgectrl.md#http-api)), `POST /restore/factory-return?confirm=1`
runs: the factory firmware it boots may update itself over the other slot,
which ends ForgeFIRM on the machine until a console reinstall. It restores
the archived factory image into the other slot, when that slot no longer
holds one; when that slot is already the next boot, the next boot is
pointed back at the running slot before the restore. Booted from an SD
card, the slot is the one holding the factory image, or the one the
request names when neither does. Then it moves the boot selection and
reboots 5 s after the job's end, so a press still held is let go first
(U-Boot may read a button held at power-on as a request for the factory
recovery). A job
that starts during the restore or the selection keeps the machine: the
return asks again before the restore, before the selection and after it,
and stops with the next boot on the running slot. It runs as the update
manager's background job, under the same lock and interlocks. Reinstalling
ForgeFIRM afterward is the installer again from the console.

**What `/data/forgefirm/` holds.** Beside the archive and the update lock:

- the settings file (`forgefirm.conf`);
- the setup record (`setup.json`);
- the sheet salt (`sheet.salt`);
- the TLS key and certificate;
- the account record (`users`) and the home directories (`home/`);
- the panel token (`panel.token`), the camera key (`camera.key`), and the
  API tokens (`tokens`);
- the extension packages, their keys and the required holds (`ext/`)
  ([Extensions](extensions.md));
- the settings store of the GRBL controller (`EEPROM-glowforge.DAT`, the
  `$` settings);
- the sshd host keys (`ssh/`), the boot timestamp (`timestamp`), and the
  random seed (`random-seed`): the state a read-only rootfs cannot hold
  ([Image and BSP](image-and-bsp.md#the-read-only-root-filesystem)).

They live on `/data`, outside both slots, so every update and the factory
return leave them in place.

Functions of the panel page:

- **Inventory:** slot contents (the probe), current and next boot
  selection, archive presence and version.
- **Update check** against the GitHub releases API (daily, plus a manual
  button; offline-tolerant), with an alert on every tab for a newer
  release, dismissable per release.
- **Apply release:** one dialog with the release notes and one button:
  download the `.fw` to `/data`, verify the signature, apply to the
  inactive slot, verify, select that slot for the next boot, and restart;
  the page reloads when the machine is back.
- **Upload:** streamed multipart to `/data` through the framework's
  upload sink; the framework's own copy of a request body is capped at
  64 KiB. Accepts a `.fw` (verified; warns if unsigned) and nothing else.
- **Boot selector** including SD, with warnings, most prominently on
  switch-to-factory: the factory updater may auto-update and overwrite the
  other slot. Refuses unprobeable targets and a slot marked incomplete,
  which the inventory shows as such.
- **Factory restore:** from the `/data` archive (offline, md5 checked), to
  the inactive slot, then flip. A restore from the cloud latest and a
  cleanup of ForgeFIRM's files in `/data` are open items.
- Interlocks throughout: no job (invariant 2), the update lock, never the
  active slot, never the slot already selected for the next boot (a write
  there has no revert behind it), the incomplete mark, and rollback = flip
  back to the previous slot.

The operator's view is on [Updating](../../install/updating.md).

## Recovery

Recovery runs from what the machine holds: the previous slot, selected
with the panel's boot selector or from the factory recovery mode's console
with `/data/ffboot`, and the factory archive on `/data`, written into a
slot from that console ([Recovery](../../install/recovery.md)). The factory recovery userspace in
boot0 is what the button-hold path runs
([Boot and storage](../machine/boot-and-storage.md)).

A **recovery refresh** is planned. Its design:

- Replace only the boot0 recovery squashfs (boot1 `/usr` only if needed).
  Never write below offset 0xC0000 in boot0; U-Boot is physically
  untouchable by the refresh tool. The factory DTB and kernel 3.14.28 stay.
- Userspace: static busybox, fwup, a small C web app (ulfius), hostapd and
  wpa_supplicant. No Python. It must carry 3.14.28-matched WiFi modules
  (an open decision: lift from the factory recovery, or rebuild from
  Glowforge's published GPL kernel source).
- Functions: button-hold starts an AP and a web UI (the factory UX): upload
  a `.fw` (verified against the ForgeFIRM **and** the Glowforge public keys,
  so either firmware is installable), install from the `/data` archive, set
  the boot target, export logs.
- Flash tool: boot0 and boot1 archived first (the installer already does),
  `force_ro` unlock, write high regions only, readback verify; if both
  partitions are written, boot1 first, boot0 last.
- First flashes are bench-gated on an attached serial console.
- A `complete` full-provisioning task joins the `.fw` with this work.

The refresh is independent of the update manager and builds on the stable
slot scheme.

## Contracts

- **Artifacts** (consumers: the installer, the update manager, recovery):
  `forgefirm.fw` (fixed asset name; signed; the version in the fwup
  metadata = the release tag `v<semver>`; tasks `upgrade.a` and
  `upgrade.b`, `complete` with the recovery refresh), `install-forgefirm.sh`
  (stamped with the release's tag), `sha256sums.txt`,
  `forgefirm-image-glowforge.rootfs.wic.gz` (SD burns).
- **The incomplete-write mark:** `/data/forgefirm/slot-<name>.incomplete`
  (`a` for p1, `b` for p2), written and synced before a slot write by
  forgectrl and the installer, removed once the written slot verified;
  `ffboot` refuses to select a marked slot and lists the mark. A console
  `fwup` writes no mark.
- **Env:** SD = `0/0/1//dev/mmcblk1p1`; slot N = `1/0/N//dev/mmcblk2pN`
  (`mmcdev/mmchwpart/mmcpart/mmcroot`, always one transaction).
- **Archive layout:** `/data/forgefirm/archive/` holds
  `factory-rootfs-<ver>.img.gz`, `recovery-boot0.img.gz`,
  `recovery-boot1.img.gz`, and `manifest`
  (slot versions, dates, checksums).

## Decisions

- `uEnv.txt` keeps its `mmcargs` override with `root=${mmcroot}`; the image
  is slot-agnostic, steered only by the saved env.
- Modern-fwup-packed signed archives apply with the factory 0.14.2 binary
  (raw 32-byte public key form); no shipped fwup is needed on the factory
  side.
- Size gates live in two layers: bitbake fails past the 200 MiB slot;
  `release.sh` warns at 170 MiB and fails at 195 MiB.
- Dev archives (`release.sh --dev`) carry the dev key's signature, which no
  machine holds: they take the button-held unsigned path. The dev rootfs
  fits a slot and passes the same slot size gate as the release rootfs; the
  bench runs it from an SD card ([above](#the-release-pipeline)).
- Production signing key: held offline by the operator (never in the repo,
  CI, or cloud-synced plaintext): on removable media, off the build host
  except while the sign step runs, read only by that step, never by the build and the
  third-party code it runs. Public key embedded in the installer.
  Production-signed archives verify with fwup 1.16 and the factory's 0.14.2
  (raw public key form); a dev-signed archive verifies against no key the
  machine has and takes the button-held path. Custody optimizes
  against compromise over loss: loss means users re-run a fresh installer;
  compromise means attacker-signed firmware on fielded machines.
- U-Boot bootcount and auto-revert are out of scope; a bad flip is undone
  from the factory recovery mode's console
  ([Recovery](../../install/recovery.md#start-the-other-slot)).

## Open items

- Recovery kernel modules: carried from the factory image, or rebuilt from
  the GPL source (a recovery-refresh decision).
