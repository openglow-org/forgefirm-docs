---
title: The bench
---

# The bench

The bench is one stock machine with the dev image, and the discipline around
it. Almost every measured value on this site was obtained there, which is why
the machine has a name and a definition:
[the bench reference](../technical/machine/index.md#the-bench-reference).
This page is the runbook: the bench machine, its SD card, the clean-up
rule, the bench diagnostics page, the bench tools, and the bench actuator.

How a result was obtained is recorded in the commit that carried it.

!!! danger "Live fire"

    The bench tools that fire the laser say so. Before such a run, put on
    eye protection, keep a fire watch, keep an extinguisher in reach, and
    make sure that the exhaust runs. Each of these runs waits for the
    physical arm press of the operator. Never leave a live run unattended.

## The bench machine

- **The board.** The bench reference is one Glowforge Basic built in late
  2017; the control board is the same in the Basic, the Plus, and the Pro.
  The bench runs the dev image (`forgefirm-image-dev`) from an SD
  card. The dev image has a BusyBox userland, python3, gdb, and strace. Log
  in over SSH as root; the dev image permits a root login without a
  password. A serial console is available on `ttymxc0`
  ([serial access](../install/serial-access/index.md)).
- **Deploy a kernel.** Write the new dev image to the SD card again: its
  root filesystem alone, or the whole card ([The SD card](#the-sd-card)).
  This works because U-Boot (in the eMMC boot0 area)
  reads the saved environment at eMMC user-area offset 0x80000. That
  environment selects the boot device (on the bench, the SD card: `mmcdev=0`,
  `mmcroot=/dev/mmcblk1p1`). U-Boot then loads `/boot/uEnv.txt` and
  `/boot/zImage` from that rootfs partition. Thus the kernel always comes from
  the SD card that you wrote. The full eMMC map is on
  [Boot and storage](../technical/machine/boot-and-storage.md).
- **Hot-swap a module.** A change to the module alone can go on the board
  without a flash: copy `glowforge.ko` over
  `/lib/modules/<kver>/extras/glowforge.ko`, then `rmmod glowforge &&
  modprobe glowforge`. A module reload turns the lid LED off (turn it on
  again through `/sys/class/leds/lid_led*/target`) and resets the analog
  configuration. The first liveness probe after a reload can read NO MOTION
  until the ladder probes again.
- **Hot-swap against re-stamped kernels.** The hot-swap loads only if the
  module was built against the patch state of the kernel that is on the
  board. An edit under the overlay of the kernel recipe (for example
  `glowforge.dts`) re-stamps `CONFIG_LOCALVERSION_AUTO`. The stamp does not
  come back when you revert the edit, because each `do_patch` makes a fresh
  git commit of the kernel tree. Thus, after an edit under the overlay, the
  module ships only with a full image flash. **Kernel and BSP changes ride one
  image flash, in a batch.** A `.ko` or overlay change is validated on the
  image that ships it, never hot-swapped onto a board that you are about to
  flash.
- **Deploy a userspace program.** The controller and the daemon are
  userspace programs. Replace the binary on the board. A flash is not
  necessary. The rootfs is mounted read-only: remount it writable for the
  copy, set the execute bit, and put it back
  ([Image and BSP](../technical/forgefirm/image-and-bsp.md#the-read-only-root-filesystem)):

  ```sh
  /etc/init.d/forgectrl stop
  mount -o remount,rw /
  cp /tmp/forgectrl /usr/bin/forgectrl && chmod 755 /usr/bin/forgectrl
  mount -o remount,ro /
  /etc/init.d/forgectrl start
  ```

  Wait for the daemon's exit before the remount back: a daemon still
  exiting holds the rootfs open and the remount answers "busy". The same
  remount covers a module copy into `/lib/modules`, a script under
  `/usr/share/forgetest/bench`, and a hot copy of the acceptance suite into
  the Python site-packages (restart `forgetest` after that copy; a suite
  file that fails to import takes the daemon down). `/data` and `/tmp` need
  no remount. forgetest sees each of these, and a module loaded from
  anywhere else: an acceptance result recorded while a component's file or
  a boot file differs from the one the image was built with, while a
  program, a script, a library or a module runs that the image does not
  carry, or while the rootfs is writable, is never inherited and never
  authorizes a release ([Acceptance](acceptance.md#campaigns), which also
  says what the checks cannot see).
- **Read the state through forgectrl or sysfs, never through the Grbl port.**
  A second connection to TCP port 23 displaces the session that holds the
  port, whether a sender or a drill. Use the `/status` route of forgectrl, or
  the sysfs tree of the kernel module. They give the same state, without
  that effect.
- **Power-cycle before a campaign.** The acceptance tool takes a fresh-boot
  reference once for each boot. Take it after a power cycle, not after a
  warm `reboot`. The true fresh state of the machine is the powered-on one.
  That state is the lamp and sensor defaults of the PIC, with the start-up
  writes of forgectrl on top.

## The SD card

The dev image's SD card image (`forgefirm-image-dev-glowforge.rootfs.wic.gz`)
gives a card boot a configuration of its own. A campaign then runs on a
known configuration, and the settings, extensions, and logs of the machine's
everyday use stay as they are. The SD card slot is not fitted at the
factory; the card needs a board with the slot soldered on.

| Partition | Size | Holds |
|---|---|---|
| p1 | 200 MiB, the size of an eMMC slot | the root filesystem |
| p2 | 1 GiB | ForgeFIRM's settings (`forgefirm/`) and logs (`log/`) |

Booted from the card, the boot step `forgefirm-data` shows the card's
folders over the eMMC's:

| Path | From |
|---|---|
| `/data/forgefirm` | the card: the settings, the account, the setup record, the extension packages, the API tokens |
| `/data/log/forgefirm` | the card: every ForgeFIRM log |
| `/data/forgefirm/archive` | the eMMC, read-only: the factory firmware archive, so a factory restore still finds it |
| the rest of `/data` | the eMMC: the factory state, the WiFi configuration (`/data/etc`), the acceptance records (`/data/forgetest`), `/data/bench-scratch` |

The eMMC's own ForgeFIRM folders are never written from a card boot.
`/run/forgefirm-emmc` shows the eMMC's `/data` as it is under the card's
folders, read-only.

- **A newly written card** starts as a finished setup with ForgeFIRM's
  default settings and the account `forgefirm`, password `forgefirm`. The
  panel refuses a password equal to the name when an account is made there;
  this one is made with the image. The advisories are accepted, the required
  steps are recorded as done, and the intake fan count is the default, 2.
  The checks the setup recommends stay recommended. The printable record
  marks the press "(seeded, not pressed)". The seed is the dev image's
  alone: a release image ignores one and says so in the log
  ([forgectrl](../technical/forgefirm/forgectrl.md#setup-and-the-gate)).
- **The record keeps the machine it was made on**, by its sheet id. The
  seeded record takes the machine's facts at the first start. Moved to
  another machine, the card's setup asks the machine step again (the
  controllers wait for it, since the step is required), clears the lens
  window measured on the first machine, and recommends the steps a new head
  does.
- **At the card's first boot** it takes the machine's identity from the
  eMMC, once: the SSH host keys, the certificate, the WiFi region, and the
  last saved time (the clock starts from it when it is later than the
  board's clock,
  [Image and BSP](../technical/forgefirm/image-and-bsp.md#the-read-only-root-filesystem)).
  An SSH client and a browser then see the same
  machine from either boot.
- **A card whose data partition cannot be used fails closed.** The
  partition is there but did not mount, mounted read-only (a
  write-protected card, or a filesystem error), is not ForgeFIRM's (no
  `forgefirm/` and `log/`), or one of its folders could not be shown: the
  boot log says which. The eMMC's `/data/forgefirm` is then shown
  read-only (on an eMMC that never ran ForgeFIRM, this boot's folder is in
  RAM instead, writable and gone at the next boot), this boot's ForgeFIRM
  logs go to a 32 MB RAM filesystem and are lost at the reboot, and forgectrl holds the controllers: `GET /mode`
  reads `gated`, with the why
  `the SD card's data partition is not in use: nothing is saved this boot (see the boot log)`.
  Nothing of the boot lands in the eMMC's ForgeFIRM folders. A dev image
  whose boot left no record of where its settings are is held the same way
  ([forgectrl](../technical/forgefirm/forgectrl.md#setup-and-the-gate)).
- **The development bar** says on every boot where the settings,
  extensions, and logs are: the card's, with its data partition in use; the
  eMMC's, from an eMMC slot or from a card with no data partition; or "SD
  card failed - nothing is saved this boot (see logs); controllers held"
  from a card that fails closed; or "UNKNOWN (error - see logs);
  controllers held" when the boot left no record
  ([The control panel](../usage/control-panel.md#the-page)). A card boot
  that shows the eMMC's settings runs on the machine's everyday
  configuration: do not run a campaign on it.
- **Write the whole card** for a fresh known configuration. The card's
  settings, extensions, and logs start over:

  ```console
  sudo zcat forgefirm-image-dev-glowforge.rootfs.wic.gz | sudo dd of=/dev/sdX bs=1M
  ```

- **Write the root filesystem alone** to keep them. Any build that fits an eMMC slot fits p1. The build writes the
  raw ext4 beside the card image ([Build](building.md)):

  ```console
  sudo dd if=forgefirm-image-dev-glowforge.rootfs.ext4 of=/dev/sdX1 bs=1M
  ```

- **Select the card** with the panel's boot selector or `ffboot -s`
  ([Recovery](../install/recovery.md#ffboot)). From the factory firmware
  or the factory recovery mode, use `sh /data/ffboot -s -f`: the factory
  kernel does not see the card, and the recovery kernel sees it but cannot
  mount its root filesystem, so the check of the card fails there. The
  machine boots a card with no check of its own: check the image before
  you write it ([below](#check-a-downloaded-image)).

`forgefirm-dev.fw`, the same dev image for an eMMC slot, keeps the eMMC's
`/data`, as the release image does. So does a card written with the release
image's card image, which has no data partition, and a release root
filesystem written to a dev card's p1: the card's data partition is the
dev image's alone, and a release image booted from a card leaves `/data`
as `mountall` made it.

`forgefirm-dev.fw` is signed with the dev key. Each release carries the dev
key's public half as `forgefirm-dev.pub`, and the release's signed checksums
cover all three dev assets ([below](#check-a-downloaded-image)).

### Check a downloaded image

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
ssh-keygen -Y verify -f allowed_signers -I forgefirm-sums -n forgefirm-sums     -s sha256sums.txt.sig < sha256sums.txt
sha256sum --ignore-missing -c sha256sums.txt
```

The first command prints `Good "forgefirm-sums" signature` when the list is
the one the sums key signed; the second prints `OK` beside each file of the
list that is in the directory. `ssh-keygen` comes with OpenSSH on Linux,
macOS, and Windows. Write the image only when both pass. The same list
checks `forgefirm-dev.fw` and the dev SD card image, and `forgefirm-dev.pub`,
the dev key's public half, which checks the dev archive's signature
(`fwup -V -p forgefirm-dev.pub -i forgefirm-dev.fw`).

## Bench hygiene

Remove everything that you put on the board for a test, in the same
session. That includes scripts, helper binaries, sample logs, backups,
staged copies, temporary configurations, and `__pycache__`.

- Stage test files in `/tmp`. It is lost at reboot.
- If a file must survive a reboot, put it in the one scratch directory
  `/data/bench-scratch/`. Delete that directory as a whole when the session
  ends.
- Nothing goes loose in `/data`. It holds only the factory state and the
  files of ForgeFIRM: `forgefirm/`, `forgetest/`,
  `ffboot`, `etc/`, and `log/forgefirm/`. Every ForgeFIRM configuration
  file lives inside `forgefirm/`, the settings file included.
- A bench tool that is worth a second use goes in `forgefirm/scripts/bench/`
  in the repository. The dev image installs those tools under
  `/usr/share/forgetest/bench/`. Run them from there.
- Before the end of a bench session, list `/data` and remove what you added.

## The bench diagnostics page

The acceptance daemon on the dev image also serves `#bench`
(`http://127.0.0.1:8090/#bench`, through the SSH forward of
[Run a campaign](acceptance.md#run-a-campaign)). The page is the registry of the bench
tools. It shows, for each tool, its safety class, its argument form, and its
last run. The classes:

| Class | Meaning |
|---|---|
| `dry` | Reads or dry motion. forgectrl stays up. |
| `takeover` | forgectrl and the controller are stopped for the run, and the pulse device is free. This is the same wrapper that the takeover tests use. |
| `scope` | A takeover whose result has a meaning only with the named instrument on the bench. |
| `live` | Emission is possible. The page needs the acknowledgment of the operator and the physical arm press. |

A tool runs as a subprocess with its output on the page. On the board, the
machine is `GF_HOST=127.0.0.1`, the panel token is in `GF_TOKEN`, and the
data files of the tool are under `/data/forgetest/bench/`
(`FORGETEST_BENCH_DATA`). The same scripts run from a LAN host with `GF_HOST`
set, except the tools that write to forgectrl: forgectrl answers a write
only from loopback, so those run on the board. The page's Abort is a
SIGTERM; a tool whose row below says it puts a change back does so on that
exit too, and a second Abort waits for those steps. A job already queued
plays on after the Abort, so what can be written only at rest (a `$`
setting, the microstep mode, the head's return) waits for the machine to
stop and is not written when it does not. Each tool that can run on the
board is registered. Two kinds of entry
stay unported: the CI harnesses of the null-sink controller, and the decoder
of factory `.puls` files. They do not run against the machine at all. They
are listed so that the catalog of what exists is complete. Bench
runs are recorded in `/data/forgetest/bench.jsonl`. They never enter a
campaign.

The runner brackets each bench tool with a baseline pass, in the same way
as each test. Before the run, it examines the machine against the fresh-boot
idle state, and it restores what is off. After the run, on each exit path,
it restores again. A takeover run also records the kernel attributes
that the controller owns on entry, and it writes them back before forgectrl
restarts.

## The bench tools

The tools are in `forgefirm/scripts/bench/`. All of them run on the target
board (dev image, python3 present) unless the table says otherwise. The
tools that also run from a LAN host use `gfbench.py`:

- `GF_HOST` names the machine. sysfs goes through ssh (the `ssh` on `PATH`,
  or the client that `GF_SSH` names, for example
  `GF_SSH='wsl -d <distro> -- ssh'` from Windows). Grbl and forgectrl go over
  the LAN.
- With `GF_HOST` unset, the tools run on the board itself: sysfs directly,
  everything on 127.0.0.1. This is how the bench page runs them. Their data
  files are then under `/data/forgetest/bench/` (`FORGETEST_BENCH_DATA`,
  or that directory when it is unset), and the panel token is in
  `GF_TOKEN`. From a LAN host, the data files are next to the tool.

The tools that drive the thermal hardware directly run with forgectrl, the
owner of the thermal hardware, the controller and the cloud client stopped,
so nothing can arm a job while they hold the pump off. The takeover of the
page does that, and those tools refuse while any of the three runs or
anything else holds the pulse device. From a
shell on the board, stop forgectrl first. `critical_tier_drill.py` is the
exception: it tests the cooling engine's own verdict, so forgectrl stays
up.

The shell scripts (`fdscan.sh`, `netblip.sh`) and the `feeder` binary are
not on the image, which installs the Python tools only: copy them to `/tmp`
on the board and run them there.

| Tool | Purpose |
|---|---|
| `feeder.c` | The underrun proof. Streams NOP pulse bytes to `/dev/glowforge` with wall-clock pacing, a bounded queue depth, a dead-man flock, and `SCHED_FIFO`. Usage: `feeder <hz> <seconds> <depth_ms>`. Proven envelope: 100 kHz for 120 s under full load, 0.2 ms worst write latency. Cross-compile it with `build-feeder.sh` and copy the binary to `/tmp` on the board. The caller locks every axis (`motor_lock` 15) and the latch first. |
| `bench_phase2.py` | The end-of-data protocol bench: underrun detection and acknowledgment, the parked no-replay guard, `resume(0)`, continuous-feed stability, 20 run/underrun cycles. Motion-safe (motors locked, laser latched). |
| `check_pwm.py` | The laser PWM register check. Reads PWM2 `PWMCR` and `PWMPR` through `/dev/mem`. Expects divider 13 and about 127 counts, that is about 40 kHz. |
| `pwm_sweep.py` | The LASER_PWM scope test (on the board). `check` = read-only safety readbacks and a PWM2 dump. `sweep` = steps `PWMSAR` through 50, 25, 75, 6, and 100 percent duty with holds of 4 s, then puts back the value it found, on every exit. Locked state only (the controller and forgectrl stopped, the pulse device closed: the takeover of the page). The sweep relocks the latch itself. It refuses to write if FIRE reads driven or LASER_ON reads active. |
| `pwm_hold.py` | Holds one `PWMSAR` value for a scope-measurement window (`pwm_hold.py <sar> <seconds>`), then puts back the value it found, on every exit. The same locked-state rule and guard. |
| `fire_test.py` | The FIRE drop-timing scope test (on the board). A = latch locked (expects nothing on FIRE or LASER_ON). B = latch unlocked, normal end of data. U = a true underrun. Duty 0 throughout. B and U drive FIRE at duty 0 with HV up, because their own run feeds the charge pump. So they run only with the remote-interlock loop open (the interlock connector unplugged on a Pro, the J8 jumper pulled on a Basic or Plus), which sets the interlock latch and blocks LASER_ON whatever the button does. They start only while nothing else feeds the charge pump and the chain reads open by the guard `kernel.fire-line` itself uses before an unlock: the kernel drives the interlock latch's SET (`interlock_circuit` bit 4), and the switches read the loop open (EV_SW 5) and the interlock latch itself set (EV_SW 6). The guard is read before the pulse device is opened and again right before the unlock. The button latch must read set after the unlock, and every sample of the run is judged as `kernel.fire-line` judges one: the button latch set, the loop still read open from bit 4, and LASER_ON off (bit 0). A reading that says otherwise relocks the latch at once and fails the drill. The page's Abort, a lost terminal and a Ctrl-C relock the latch too and halt the run, and U ends with streaming off on every way out the tool sees. No later signal cuts that way out short, and a Ctrl-Z does not stop the drill. A signal that kills the interpreter (SIGKILL, SIGQUIT) falls to the kernel's close of the pulse device, which halts the run and locks the latch. Keep your hands off the button. Judged as the catalog test `kernel.fire-line` judges the same phases, any LASER_ON sample included: exit 0 = pass, 1 = fail, 2 = refused. Ends idle with the 40 V rail up. |
| `pwm_stream_test.py` | The LASER_PWM stream-path scope test (on the board, the controller and forgectrl stopped). Streams power bytes only (no step bytes, no FIRE bits, `motor_lock=15`, latch locked) through `/dev/glowforge`. Thus the scope verifies the real power path, with the run-start duty reset and the consecutive-power-byte drop. Compares the position counters before and after. Exit 0 = the counters did not move, idle at the end, no FIRE or emission read back. Ends idle with the 40 V rail up. |
| `gate_a_kernel_drills.py` | The kernel laser-safety drills (on the board, forgectrl stopped so that the pulse device is free). `K1` = the controlled-stop deceleration floor. `K2` = the resume waypoint obeys the locked latch. `K3` = a latch unlock during a run never re-arms the FIRE drive: a plain run starts at the full step rate with no ramp, so K3 proves the running half of the kernel's rule. Software witnesses (`cnc/state`, `laser_enable`, `laser_on`, `laser_on_sampled`, interlock bit 3) plus the LASER_ON scope point on the PSU connector. K3 unlocks under its own run, which raises HV, and its FIRE line stays an input. So it runs only with the remote-interlock loop open (the interlock connector unplugged on a Pro, the J8 jumper pulled on a Basic or Plus), as `fire_test.py` B and U do, on the same guard, read before the pulse device is opened and again right before the unlock, and only while nothing else feeds the charge pump. The button latch must read set after the unlock, and every sample of the run must read it set, the loop open, and FIRE and LASER_ON off; a reading that says otherwise relocks the latch at once and K3 fails. The page's Abort, a lost terminal and a Ctrl-C relock the latch too and halt the run of the drill they end, K1 and K2 included; no later signal cuts that way out short, and a Ctrl-Z does not stop a drill. Keep your hands off the button. Exit 2 = refused. |
| `laser_stream_test.py` | The host-side laser pulse-stream emission harness. Runs the native null-sink controller with `GFSINK_DUMP`, drives small laser jobs over TCP, and compares the dumped bytes with the kernel feeder contract ([Test](testing.md)). `GFSINK_STALL_MS` and `GFSINK_WRITE_STALL_MS` starve the producer or hold the sink's write once, and `GFSINK_LATCH_LOG` records every latch write for the rules. Runs in the CI of the grblHAL repository. |
| `z_envelope_test.py` | The host-side Z envelope harness (null-sink controller): the Z soft limit belongs to the driver, not to `$20`, so an unreferenced Z stays collapsed to where the lens stands through a `$20` write and a `$132` write, while X and Y stay free. After a scripted home the bed is the X/Y envelope: a move past it raises `ALARM:2` before any step ships, a jog past it stops at its edge (either end) while a lens jog past its range is `error:15`, after a soft reset at the edge a jog along it moves that axis alone and an outward jog ships no step, one whole step past the edge a jog along it is `error:15`, a jog from a head the port's open envelope left outside it moves nothing (`error:15`), a move inside it runs, two `$J=` lines back to back are both taken, and a `$J=` line sent while a move runs is `error:8`. A sender's `$22` never reaches the core's homing cycle, under any homing mode, and a startup line holds modal state only: a motion line is refused when stored with the motors released, and one already in the settings file is cleared at the next start with no step shipped. Runs in the CI of the grblHAL repository. |
| `ctlport_test.py` | The host-side controller port harness (null-sink controller): a scripted sender that counts every `ok` and `error` runs beside the port's one client. A port jog's status goes to the port and never to the sender, a port error does not reach the sender's parser, a sender line cancels a port jog and gets its own `ok`, and under an open armed window with `M3` modal and `S` above zero every port jog is refused (`busy:armed`) and no port operation ships a FIRE tick. Runs in the CI of the grblHAL repository. |
| `manual_home_test.py` | The host-side manual homing and motor release harness (null-sink controller, `GFSINK_DUMP` and `GFSINK_ATTR_LOG`): `$H` under `homing_mode = manual` ships nothing and declares X0 Y0, and with a manual home offset declares minus it and jogs dark to the origin before it answers, a jog cancel ending the move short; while the motors are released every motion source is refused and ships nothing, `$X` and a soft reset do not unlock it, and only the operator's own act writes the energize (`$ME`, a manual `$H`, a press of the button, the lid closing); with `manual_home_release` on, a manual `$H` over energized motors releases them for the home and that release's end declares it, while a release `$MD` made ends in no home; a release whose marker cannot be made still releases, is reported as not saved, and a restart energizes X and Y, while one whose marker is made over a failing write, or whose marker path exists and cannot be opened, is saved and a restart keeps it, and an `$ME` that cannot remove the marker says so and logs it, while one whose marker is already gone says nothing. After a home a jog past the bed's edge stops at it, and a jog with the head behind the envelope moves nothing. Runs in the CI of the grblHAL repository. |
| `mcode_test.py` | The host-side M-code barrier harness (null-sink controller, a stand-in for forgectrl on the port): the port's M-code table and its refusals, `error:20` for a number nothing answers, an M-code sent right behind a move named only at the move's end, and with a stand-in kernel that drains (`GFSINK_DRAIN_MS`) only once the kernel has played it, an answered M-code's wait with the head still and a port jog `busy:mcode`, an answer that the work was not done and no answer in time each holding the job, a soft reset ending the wait, and a wait under an open armed window with `M3 S500` shipping no FIRE tick. Runs in the CI of the grblHAL repository. |
| `envelope_test.py` | The host-side measured envelope harness (null-sink controller): `envelope_x_mm` and `envelope_y_mm` are the far edges at a home, where a jog past one stops (an unset key being the axis travel, and a key held to 50 mm up to the travel plus 30 mm, are `lens_home_test`'s in the grblHAL repository), the port's `envelope open` is refused before a home and under an open armed window and lets the port's jogs reach the travel plus 30 mm, `envelope apply` puts the keys' edges back, and the sender's first line (never a status poll or an empty line), a soft reset, and the port client going away each close an open envelope, the sender's line read only after it closed. A producer stall in a jog (`GFSINK_STALL_MS`) drops X and Y's reference once X or Y owed a full step, at x8 and not at x32 for the same stall (the pair is judged on each run's logged count of late events: from 8 to 31, x8 owes a full step and x32 does not; a count outside that runs the pair once more), and the lens's once the lens owed two half-steps, each told to the sender. While the lens jog still runs after its drop, a lens jog to the step the status shows is refused, an X jog runs, and the lens ends at the jog's end; a reset at the drop holds it where it stopped; after a stream fault's reset, an X jog inside the travel runs and lens jogs are refused. Runs in the CI of the grblHAL repository. |
| `xy_mode_test.py` | The host-side XY microstep mode harness (null-sink controller): `xy_microsteps` sets `$100`/`$101`, a typed `$100` is overwritten, `$110`/`$111` are held under a lowered tick, a `$120` below its floor is refused and a `$0121=` write below it is held at it, and a `G65 P1` write of `$30` is refused, in check mode too, and its read taken; a `$32=0` write is put back and named; with the settings store on a device that takes no byte, a `$` write is answered `ok` and reported as failed. Each mode's machine tick, and a value that is not a mode parsed as none so the controller runs at x32 as with no key, are `xy_scale_test`'s in the grblHAL repository. Runs in the CI of the grblHAL repository. |
| `planner_blocks_test.py` | The host-side planner buffer depth harness (null-sink controller): the controller restarted at `$398` 1000 answers, reports the depth and runs a move. Runs in the CI of the grblHAL repository. |
| `laser_lifecycle_test.py` | The host-side lifecycle harness of the operator-armed window (null-sink controller) ([Test](testing.md)). Runs in the CI of the grblHAL repository. |
| `live_fire_drills.py` | **LIVE LASER** drills, on the board (the bench page) or from a LAN host (`GF_HOST`; `expstop` and `ctrlstart` write to forgectrl, so they run on the board): `live_fire_drills.py <drill> [S] [F]`. The drills are listed below. Each drill waits for the physical arm press of the operator. The exit status is the drill's verdict: 0 pass, 1 fail, 2 refused before anything ran. The page's Abort sends the controller's soft reset first, which ends the drill's job wherever it stands: canceled in the button wait, the latch relocked in motion. A drill that stops waiting for its job's end (`witness`, `ircut`, `pthresh`, `dladder`, `expstop`) sends the same reset before it reports the fail, so no job of its own waits for a late press. |
| `pacing_test.py` | The protocol-loop pacing check (on the board, dry motion). The idle state and the parked-in-Hold state are coarse-paced. Active motion is tight-paced. A feed hold and resume in the middle of a move keeps the position, with no feeder starve. |
| `gfbench.py` | Not a tool: the helper that the board and host tools share. `HOST` and `LOCAL` from `GF_HOST`; `board(cmd)` (a local `sh -c`, or ssh); the factory coolant conversion `degc()`; `data_path()` (`FORGETEST_BENCH_DATA`, else `/data/forgetest/bench/` on the board, else next to the tool); the HTTP API of forgectrl with the panel token; `setting(key)` (from forgectrl, or from `/data/forgefirm/forgefirm.conf` on the board while forgectrl is stopped); `arming_processes()` (forgectrl, a controller, the cloud client or any holder of the pulse device, while one runs); `exit_on_signal()` and `put_back()` (a SIGTERM or a SIGHUP ends a tool through its restore steps, each in its own try, and a second one waits for them). |
| `fan_test.py` | The fan and coolant bench (board or host; the controller runs). Takes a snapshot of the fan PWMs, the tachometers, and the temperatures. Drives M8 (the cut fans), then M9 (cooldown, then idle). Verifies through the tachometer readbacks. |
| `fan_floor_measure.py` | The numbers that the airflow gates ship with (board or host). `spinup` opens a run session with M8 from idle and samples the four tachometers and the purge current at 1 Hz. It reports, for each fan, the steady speed, the time to 90 percent, and the spread over the steady window, plus the purge current at idle and at run duty (the pump is always on; a dead pump reads about 1), and candidate floors at 55 percent. `cut` only samples, during a real cut, for the spread under load. Results as JSON in the bench data directory. |
| `temp_calibrate.py` | The coolant temperature spot-check helper (board or host): `watch [seconds]`, `point <measured_C> [note]`, `fit`. Pairs a measured temperature with averaged raw ADC readings and fits a per-machine line, to compare the factory curve with a thermometer. The points accumulate in `temp_calibration.json` in the bench data directory. The `supply-*` modes (`supply-watch`, `supply-point <C>`, `supply-fit`) do the same for the sensor of the power supply (`pic/pwr_temp`, raw) against a thermometer on its heatsink. The fit is printed next to the unverified guess on the [Kernel module](../technical/forgefirm/kernel-module.md) page. Three points during a long cut settle it. |
| `critical_tier_drill.py` | The coolant critical tier on a rising temperature (board only, since it writes the heater). Sets the ceiling, the resume gate, and the critical line a few tenths above the live upstream reading. Then it opens one `M8` session and runs the loop heater at full duty to warm the loop through them. The heater goes off at `CRITICAL`, past 45 °C downstream, on `SENSOR`, if anything else writes it, and on every exit. The drill writes the heater again every second, so a drill that dies leaves it off at the end of the kernel's lease ([Kernel module](../technical/forgefirm/kernel-module.md#heater_pwm)). Expects `OVERTEMP` at the ceiling, then `CRITICAL` (fire blocked, hold, no resume). It turns the coolant flow watch off for the run, and does nothing while a failure already waits for the operator's acknowledgment. Restores the settings and cycles a session, so that the engine reads them again. Then it hands the machine back as found: it waits for the cause to clear, acknowledges the fault it provoked (`POST /cool/attention/ack`), and fails if the verdict is not the one at its start. Results as JSON in the bench data directory. |
| `offset_probe.py` | Which actuator moves both coolant readings (on the board). Switches one actuator at a time, dark (no laser, no press): the exhaust, the intake, the air assist, the purge air, the heater, the pump, the TEC, and the lid lamp, with both coolant sensors sampled at 25 Hz, and scores the common-mode step at every edge and the toggling inside every dwell. The pump stops for one short dwell, with the heater off. `offset_probe.py [repeat]` (repeats of the exhaust run edge, default 2) and `ladder` (the air-assist duty ladder alone) are the actuator runs: they run with forgectrl, the controller and the cloud client stopped (the page's takeover), so nothing can arm a job while the pump is off, and refuse while any of the three runs or anything holds the pulse device (checked at the start and again right before the pump goes off), or unless the pump is on and the heater off. `jog` (the air assist at its run duty while the gantry jogs dark; GRBL mode, 35 mm of free +X and 10 mm of +Y) runs with forgectrl up and never touches the pump; the page lists it as a tool of its own. `armed` (an armed window with the tube dark: `M3 S0`, the operator's press, a 60 s dwell, `M2`; any lit sample soft-resets the job). Every value is restored on the way out, a SIGTERM or a lost terminal included (a second Abort waits for the restores), and a restore that failed exits 1. Results as JSON in `FORGETEST_BENCH_DATA`, or `/tmp`. |
| `flow_sampler.py` | The board-side coolant sampler (`flow_sampler.py <duration_s> <interval_s>`, prints `elapsed,raw_down,raw_up`). Run it on the board (dev image: `/usr/share/forgetest/bench/`), so that the cadence does not depend on the ssh latency. |
| `aa_offset_check.py` | The coolant offset correction under the run airflow (on the board; the controller runs; dark, no press). `M8` brings the fans to the run profile while the raw coolant counts, `/status` and the engine's readings are averaged before, during and after. With `cool_aa_offset_counts` at the machine's value the readings hold still while the raw counts step; at zero they drop by about a degree. `aa_offset_check.py [dwell_s]`. |
| `build-glowforge.sh` | Cross-compiles **grblHAL-glowforge** (the driver repository) in the Yocto build environment, with the toolchain of the recipe. Run: `bash <path>/build-glowforge.sh` (from Windows, start it through the WSL distro from PowerShell; Git Bash mangles the mount paths). Environment: `FF_SRC_TOP`, `FF_BUILD_TOP`. It builds as the image does (Release with `NDEBUG`, `-O2`, the stack protector, `_FORTIFY_SOURCE=2`, 64-bit time), so a drill on its binary proves the code the image ships; record the binary's `-v` (build type, compiler, flags) with each measurement made on it. |
| `build-forgectrl.sh` | Cross-compiles **forgectrl** (the daemon repository) in the same way, with the toolchain from the work directory of the forgectrl recipe (run `bitbake forgectrl` again after a clean). |
| `build-feeder.sh` | Cross-compiles `feeder.c` in the same way. |
| `accel_fast.py` | A direct-I2C sampler for the two LIS2HH12 accelerometers on the head bus (on the board, the page's takeover). It unbinds `st-accel` for the capture, which would leave forgectrl's liveness probe and crash watch without the part, so it runs with forgectrl, the controller and the cloud client stopped and refuses while any of them or anything holding the pulse device runs; nothing here commands motion. 800 Hz ODR, about 270 Hz polled for each device. `st-accel` is bound again on every exit, an Abort included, and a rebind that did not take exits 1. CSV to `/tmp/accel.csv`. The head accelerometer is i2c-3 address 0x1e. |
| `bump_seek.py` | The accelerometer bump-seek homing prototype (on the board, from the shell on the bench reference only: a seek that misses the contact stalls the X motor at the rail once a segment, so the page does not offer it). Creeps toward a rail in bounded jog segments through grblHAL TCP, learns the moving-noise baseline for each segment, detects the contact jolt (about 530 Hz sampling, 2-sample confirm), cancels the jog (0x85), and backs off. `st-accel` is bound again on every exit. CSV to `/tmp/bump.csv`. |
| `lens_travel.py` | The lens travel drill (on the board, from the shell; it stops the controller through forgectrl and restarts it; lens motion only; its stall drills on the bench reference only, so the page does not offer it). Steps the lens over sysfs the way the focus card's lens home does and counts, for each condition and round, the hall's hysteresis band (down off the rising edge until the hall leaves home, back up until it reads home), the rising edge's height above the bottom stop after a drive onto it, and the top stop's height above the edge (a drive up, down until the hall leaves home, back up; the difference). The conditions: the card's half-step drive onto the stop, a short drive, a long one, and the factory's full-step home mode. `--ladder` drives a list of half-step descents below the leave-home point and counts each back (exact until the stop, short by an even number after a stall); `--current` picks the run current, the hold current, or the hold current down and the run current up; `--settle` and `--cadence` vary the timing; `--park bottom`, `top`, `edge-N` or `edge+N` holds the lens there for a depth-gauge reading with the controller stopped, and `--park edge` returns it to the rising edge and restarts the controller. The posture found is put back. |
| `lens_stop_accel.py` | Lens stop detection by the head accelerometer (on the board, from the shell; it stops the controller through forgectrl and restarts it; lens motion only; its stall drills on the bench reference only, so the page does not offer it). Reads the LIS2HH12 straight over `/dev/i2c-3` in six-byte bursts at 800 Hz, steps the lens one half-step at a time from the hall's rising edge toward each stop and past it, and prints the peak-to-peak on each axis for each step. A free step rings strongly on every second half-step; at a stop the ring dies, and a rotor slip a few steps later is a burst three times any free ring. `--find N` runs the contact rule N times per stop (a strong-parity step ringing under `--thresh`, or a burst over four times it, calls contact; the lens backs off `--back` half-steps and the count home proves no slip). `--save` keeps the sample traces of each step as JSON. |
| `puls_profile.py` | Decodes factory `.puls` streams (raw or with a GF1 header) into velocity and acceleration profiles: the peak speeds, the ramp-slope fits, the segments for each move, the Z cadence. Runs anywhere (standard library only). The source of the factory-true grblHAL defaults: 700/590 mm/s² acceleration, 200 mm/s maximum rate, 28160 Hz travel tick. |
| `cp_watchdog_timing.py` | The one-shot timing of the HV charge-pump watchdog (on the board). Latches each CHG_PUMP feed pulse in the edge detector of GPIO3 (pin 24 only, IMR untouched, ICR2 restored on every exit, an Abort included) and polls the `!Q` (`charge_pump_alive`) and `!HV_ENABLE` (`hv_enable`) pads through `/dev/mem` in a tight loop, while it commands short local jogs. Prints, for each run, t_w (the last pulse to the fall of Q), the delay from Q to HV_ENABLE, the priming latency, and the feed period, with the worst gap of the loop as the resolution. Motion only, laser locked, no other Grbl sender attached. |
| `resume_dark_lead.py` | The pause and resume timing of the safety chain (on the board, as root). Samples LASER_ON, FIRE, HV_ENABLE, the charge-pump watchdog, the button, and the doors from the SoC pads through `/dev/mem` at about 2 kHz, with the motion dated from the kernel step counters, across a pause and a resume that the button presses of the operator drive. Reports how long HV_ENABLE survives after the stream stops, how fast the chain re-arms on the resume, and, with `--run live`, the dark lead between FIRE on again and LASER_ON that follows it, in milliseconds and in millimeters at the feed of the job. `--run dry` (the default) commands no laser at all. `--auto P,R` drives the pause and the resume with `!` and `~` for an unattended rehearsal. `--run live` needs the arm press and the live-fire precautions. GRBL mode, no other Grbl sender attached. The page's Abort sends the controller's soft reset before the tool exits. |
| `pgood_probe.py` | The supply's power-good line against the laser chain (on the board, as root, no scope). Polls the kernel's readbacks (`laser_pgood` as the raw pin level, `laser_on`, `laser_enable`, `charge_pump_alive`) and the switch device's HV_ENABLE and doors bits at a few hundred hertz, with `hv_current` at 20 Hz, and prints every transition with a timestamp plus a per-line summary. Drive the machine meanwhile (a dry jog, an armed cut, a pause, a lid open); the probe only watches. It needs no file on the board: run it as `python3 -` over an ssh session with the script on standard input. |
| `bench_m2.py` | The motion-quality bench. Runs against the board over TCP port 23: bounded round-trip jogs (sanity, maximum rate, diagonal) and a feed hold and resume in the middle of a move. Reports the peak feed, the state transitions, and the position drift. |
| `xy_pattern_accel.py` | The XY microstep modes by the head accelerometer with the machine silent (on the board, the machine homed and standing at home, the lid closed, no other Grbl sender). Per mode given (default 8, 16, 32) it stores `xy_microsteps`, waits for the restarted controller, takes the cooling engine's quiet hold (`POST /cool/quiet`: the air assist, exhaust, intake and purge fans, the coolant pump and the TEC off, so the modes can be heard as well as measured; the pattern is dry, the laser latched), waits the fixed 10 s, then samples the head accelerometer straight over the bus at 800 Hz through the pattern: from home to (18, 9) in, to (9, 9) in, a 9 in circle from its mid-bottom back to (9, 9), to (9, 0), home, every leg at F12000. Reports the cruise-window RMS and peak-to-peak of X and Y per leg and overall, the leg times, the kernel counters against home, and `cnc/underruns`; a JSON record with the raw trace goes to the bench data directory. The engine releases the hold itself when the coolant crosses its ceiling: the tool then stops at the end of the leg and exits 1, since the reading is no quiet one. The hold and the accelerometer go back on every exit, an Abort included; the mode it found (an unset key unset again) goes back once the machine has stopped, and when it has not stopped within 120 s the tool says so and exits 1. |
| `arc_tolerance_sweep.py` | How fine an arc the controller can plan: a `$12` ladder on the 9 in circle at F12000 (on the board, the machine homed and at home, the lid closed, no other Grbl sender, the machine silent through the quiet hold). Per rung it reports the chords and the chord boundaries a second, the circle time against the ideal, the lowest feed mid-circle and the fewest free planner blocks (a starved planner shows as both), the controller CPU, clamped events, underruns and the accelerometer's cruise RMS. The quiet hold goes back on every exit path, an Abort included. `$12` and the XY microstep mode it found go back, each write checked, and the head returns home from where it stands, once the controller reports Idle and the kernel is idle; when the machine has not stopped within 120 s none of the three is attempted, and the tool says so and exits 1. `--mode` picks the XY microstep mode (default 16). |
| `raster_dry.py` | A dry raster at top speed at each XY microstep mode (on the board, the controller in GRBL mode, idle, no other Grbl sender). For each mode given (default 8, 16, 32) it stores `xy_microsteps` through forgectrl, waits for the restarted controller, streams 60 passes of 150 mm at F12000 with the laser off, and reports the peak feed, the controller CPU, the kernel counters against the start, `cnc/underruns` and any clamped-event line. Needs 150 mm of free +X and 12 mm of free +Y travel from where the head stands. The mode it found (an unset key unset again) goes back on every exit, an Abort included, once the raster already queued has played out; when it has not within 120 s the tool says so and exits 1. |
| `platform_drills.py` | The kernel platform drills (on the board, forgectrl stopped so that the pulse device is free; start forgectrl again after). `platform_drills.py deadman|decay|led|all`. None of them takes the 40 V rail down. `deadman` trips the kernel dead-man in the middle of a run and reads back what it touched: the heater and the TEC off, with the heater's lapse count (`heater_lapses`) unmoved, so the dead-man and not the lease turned the heater off; it puts back the resting posture it found on every exit. `decay` sets each decay mode and microstep mode on each axis and reads each back. `led` drives the button and lid LEDs through their target and pulse settings and back to rest. |
| `button_colors.py` | The button color viewer (on the board, forgectrl up). Puts a color and a pattern on the button to judge it by eye: `names` lists the fourteen named colors, `show --color <name or R,G,B>` holds one, `walk` shows each in turn, and `states` shows every light the firmware writes, each as forgectrl writes it ([The button's light](../technical/forgefirm/forgectrl.md#the-buttons-light)). `--pattern` is `solid`, `breathe` (0.8 s up, 0.8 s down), `blink` (0.35 s on, 0.35 s off), `flash` (1 s on, 1 s off) or `fast` (0.24 s on, 0.24 s off); one that is not solid is the LED trigger's own pulse on every lit channel, written once as forgectrl leaves its own, each channel swinging between dark and its own level ([LEDs](../technical/forgefirm/kernel-module.md#leds)). forgectrl writes the button whenever the light it shows changes, so the tool stops the controller through forgectrl while it shows a light (an idle machine only) and starts it again; the LEDs are put back as found on every exit. It starts from a dark button only: with the button lit it says so and writes nothing. |
| `sound_player.py` | The sound player (on the board). Puts a sound on the speaker to judge it by ear: `names` lists the sounds the tool makes, `play --sound <name>` plays one (`--times` repeats it), `walk` plays each in turn, `tone --hz --ms --wave` plays one tone of a chosen pitch, length and wave (sine, square or saw), and `status` prints the driver's numbers. `--volume` is 0 to 100. `--prescale`, `--lead-ms` and `--settle-ms` set the driver's clock divider, silent lead and settle for the run ([/sys/glowforge/sound](../technical/forgefirm/kernel-module.md#sysglowforgesound)); each is put back as found. The driver plays a sound only while no run plays: under a run the tool says so and plays nothing, and a run that starts silences the sound at once. |
| `debug_kernel_drills.py` | The lock drills of the debug-kernel image (on the board, the page's takeover, forgectrl stopped: it refuses while forgectrl, the controller or the cloud client runs, and never starts or stops forgectrl itself). Three `glowforge.ko` load and unload cycles under `DEBUG_MUTEXES`, with another thread reading `cnc/state`, `cnc/position`, `cnc/faults` and `head/hall_sensor` in a tight loop the whole time, and the stepper driver's remove and probe under the 40 V regulator's unbind and bind (the driver has no bind or unbind files of its own), each read against `dmesg` for lock splats and oopses. Takes the 40 V rail down; forgectrl's start after the takeover brings it back up. Refuses on a kernel without `CONFIG_DEBUG_MUTEXES`. |
| `fault_inject_drill.py` | The stepper fault path drill of the debug-kernel image (on the board, from the shell; the page does not offer it). `fault_inject_drill.py [--dir +x|-x]`. Dark throughout: the laser latch stays locked, each stream starts with a power byte of duty 0 and carries no FIRE bit, and Y and Z stay locked (`motor_lock` 14). Each fault line masked alone (`ignored_faults`) must answer EPERM at `cnc/inject_fault` with the kernel left idle; one injection at idle must latch the fault and put the driver in `fault` with nothing moving. Then, for each line 0 to 2, a 6 mm run on X at 10 mm/s from where the head stands takes an injection once the X counter has advanced 1 mm: `cnc/state` must read `fault` within 50 ms of the write, the position must stop, `laser_on` and `laser_enable` must read 0 at every sample, `cnc/faults` must show the line's bit, and `dmesg` must hold "fault injection: stepper fault line N", "driver fault N" and "critical fault occurred: emergency stop" in that order. An `enable` clears each fault, and a dark run back by the counted steps returns the head, judged against the start. With X referenced, the run takes the side with 11 mm of the work area free; with X unreferenced, `--dir` names the side, and the operator checks that it has that room. Refuses (exit 2) without `cnc/inject_fault`, with the kernel not idle or a fault latched, with the latch unlocked, or while something other than forgectrl and what it supervises holds the pulse device. A running forgectrl is stopped for the drill and started again after it, and the drill then waits for the controller start to zero the X and Y counters. Every way out, an Abort and a Ctrl-C included, locks the latch, halts a run, clears a fault, puts `ignored_faults`, `motor_lock` and `step_freq` back, and returns the head while the counters' frame is unchanged. Each check prints PASS or FAIL, a JSON record goes to the bench data directory, and the exit is 0 only when every check passes. |
| `fdscan.sh` | On the board (copied to `/tmp`). While forgectrl spawns helper children (the curl of the update check, the media-ctl and v4l2-ctl of the snapshot), scans each child for a descriptor on the pulse device. Expected: none. Only the controller (the GRBL controller, or the cloud client in cloud mode) inherits `/dev/glowforge`. A scan that sees no helper child (the controller, itself a child of forgectrl, does not count) fails. Usage: `fdscan.sh <panel-token>`; exit 0 pass, 1 fail. |
| `netblip.sh` | On the board (copied to `/tmp`), while a cloud session is live. Blackholes each established port 443 peer and breaks name resolution for N seconds, then restores both, on every exit (an interrupt, a SIGTERM and a lost terminal included). The cloud client must see the dead socket and exit toward stopped-and-safe, and the respawn of the supervisor must connect again when the network is back. Usage: `netblip.sh [seconds]` (default 75). |

### The live-fire drills

`live_fire_drills.py <drill> [S] [F]`:

| Drill | What it does |
|---|---|
| `witness` | The emission witness: lid-IR peaks against the ambient baseline, the HV current, and the job-based disarm on M2. PASS needs emission seen and ended, the window read armed during the job, and the window closed within 10 s of the program end. It refuses when `laser_disarm_s` is under 30 s, so that the idle grace cannot close the window inside that bound, and when the configuration file holds a value for it that forgectrl does not take, since the driver may read another grace from that value. |
| `hold` | The disarm grace in Hold. PASS needs the feed hold to take within 5 s, the window to read armed at the first poll in Hold, and the job to stay in Hold until the window closes. |
| `faultpos` | An armed job refuses a stale origin after an underrun. |
| `ircut` | A lid-IR characterization cut at S and F. |
| `pthresh` | The laser density-threshold ladder: 13 constant-power rungs from 2 to 30 percent of S max, on scrap, every pulse at full duty, so a rung's level is the density of its FIRE ticks. The lowest rung that leaves a continuous mark is the lowest density that marks: the value for `laser_floor_density`. It refuses unless S maps straight onto density: `laser_floor_density` = 0 (the driver loads the floor into `$35` at every arm, so a typed `$35` changes nothing) and `laser_dose_curve` = `off`. Set both on the panel for the run and put them back after. It prints the density each rung lands on at the floor its own arm loads. |
| `dladder` | A density ladder at a selected base period. It writes no setting: it refuses unless `laser_dose_curve` = `off` (the curve bends every rung) and `laser_pulse_ticks` already holds the period, both set on the panel for the run and put back after. A floor may stand; the rungs print at the floor the arm loads. |
| `xymode` | The XY microstep mode under the laser: one out-and-back 20 mm line pair per feed (default 1200 and 6000 mm/min) at the same S under M4 density, the passes 5 mm apart in +Y, the block shifted +X by an offset so the runs at 8, 16 and 32 sit side by side. Reports the mode, tick and ramp the kernel holds, the discharge window and the HV current per pass. Set `xy_microsteps` before each run. |
| `xycircle` | The same question for the eye: a dark rapid +X by an offset, one full circle of the given diameter (default 152.4 mm) from its top at S under M4 density, laser off, and a rapid back to the origin. One armed run per mode, each at its own offset. Reports the mode, tick and ramp, the discharge window against the expected time, and the HV current. |
| `pcurve` | The laser performance-curve ladder: one 100 mm line for each level, at 10 mm/s under M3, with the laser off between rungs, and one mid-ladder rung repeated at the end. Reads `pic/hv_current` and the head thermopile `head/beam_detect_analog` from sysfs at about 25 Hz on the board. The thermopile is a scatter detector in the beam path before the final mirror, so it sees the beam, not the material. The drill brackets each rung on the Run and Idle states of the controller. For each rung it reports the current with a clipped-at-1023 flag, the thermopile delta over its laser-off baseline, and the in-line drift. Then it reports the normalized curve, the monotonicity, a line fit with its threshold intercept, and the drift of the repeated rung. JSON record with the raw trace in the bench data directory. The rungs follow `laser_power_model`; a comma-separated list overrides them. It refuses unless `laser_floor_density` = 0 and `laser_dose_curve` = `off`, as `pthresh` does, and a run in which no rung read lit fails. |
| `dpatch` | The depth witness for the density curve: two rows of small serpentine-filled patches. Row A is CW at feeds that give relative doses from 1.0 to 0.25. Row B is density 100, 80, 60, 45, and 30 percent at the reference feed (F1500 by default). The operator matches each row-B patch to the row-A patch of equal depth. This reads the light fraction of the density off the material, next to the prediction of the thermopile. It refuses unless `laser_floor_density` = 0 and `laser_dose_curve` = `off`, as `pthresh` does, since otherwise row B fires other densities than it names. JSON record. |
| `m5dark` | The rapids after an M5 ship dark: one 20 mm line at M3 S400, M5, dwell, rapid back, dwell, rapid forward. PASS when the 25 Hz current trace shows one discharge segment and reads dark after the M5, and `laser_on_sampled` never lights again. The catalog test `laser.emission-witness` carries its check: a rapid out and back after its M5, sampled dark with the window open and the latch released, the kernel's LASER_ON count read in every ~1 s window of the stretch and in the one that latches after the close. |
| `expstop` | The armed kill on the expected-stop path. On the board, with the panel token (`GF_TOKEN`, or the token file of the board); from a LAN host it refuses before it arms. A stop that forgectrl does not take fails the drill, which sends the soft reset at once: the job is canceled. |
| `ctrlstart` | The separate controller restart after `expstop`. On the board. |

### Data files

These data files stay in the bench data directory:

- `temp_calibration.json`: the coolant sensor spot checks.
- `supply_calibration.json`: the spot checks of the power supply's sensor.

The build scripts use the Yocto cross toolchain and sysroot from the work
directory of a target recipe in the build tree (`FF_BUILD_TOP`, default
`../forgefirm/build`). If that path is gone after a `bitbake -c clean`, you
have three options:

- Build the named recipe again.
- Point `TC` at the current work directory of any target recipe.
- Build an SDK with `bitbake meta-toolchain`.

## The bench actuator: forgefixture

The acceptance campaign asks a person for about eighty small things. Most of
them are the same three: open the lid, pull the interlock, press the button.
`forgefixture` (`fixture/` in the `forgefirm` repository) is the box that
does those on request. Thus the acceptance tool can run an operator test
with nobody in the room. An ESP32-S3 DevKitC-1 on the bench network drives
three relays that are wired into the connectors of the machine. The acceptance tool (`forgetest`, on the machine) asks it over HTTP. Then
the tool watches the machine for the result, in the same way as it watches
the hand of an operator.

Nothing here touches the safety chain of the laser. Two of the contacts are
normally closed, and they sit in series with loops that the chain already
reads. The third is normally open, across the button input, and it is only
ever pulsed. With the fixture unpowered, unplugged, in a reboot, or crashed,
the machine is a stock machine.

### Hardware

| Part | What |
|---|---|
| ESP32-S3-DevKitC-1 | Any flash size. Powered from its USB port by a USB wall adapter (see the note on grounds). |
| 3 × 1-channel 3.3 V optocoupler relay modules, high-level trigger | VCC, GND, IN; each coil about 100 mA |
| A 2-pin header and a jumper | The enable of the button channel |
| The interposer harness at the machine | Bench-local. It is described in the hardware facts bank of the project, not here. |

The pins on the DevKit are plain GPIOs, with no strapping, USB, flash, or
PSRAM role:

| Signal | GPIO | Relay contact | Where in the machine |
|---|---|---|---|
| lid | 4 | NC, in series with the lid-switch loop | energized = the loop opens = lid open |
| interlock | 5 | NC, in series with the interlock loop | energized = the loop opens = interlock pulled |
| button | 6 | NO, across the button input | energized = pressed; pulsed only, 20 to 500 ms |
| button enable | 7 | input, internal pull-up | a jumper to GND enables the button channel; no jumper, no presses |

Connect the parts as follows:

- The relay coils (the VCC and GND of the modules) to the 3.3 V of the
  machine.
- The three IN pins to the GPIOs above.
- The GND of the DevKit to the GND of the modules.

The opto inputs of the modules share GND with their
coils. Thus the ESP32 and the machine share a ground. Power the DevKit from
a wall adapter, not from a PC, unless you want the ground of that PC on the
machine.

### Build and flash

The only input is `fixture.env`: the wifi network, the API key, and the
hostname. Everything else is pinned (ESP-IDF v5.5, the mDNS component in
`dependencies.lock`).

```
./fixture.sh env              # fixture.env from the example, with a fresh key; fill in the wifi
./fixture.sh build            # idf.py if installed, else the espressif/idf container (docker or podman)
./fixture.sh flash COM5       # or /dev/ttyUSB0; esptool from pip talks to the board directly
./fixture.sh monitor COM5     # the log
./fixture.sh test             # the host tests: the policy, the request authentication, the relays, the API handlers
```

Either USB port of the DevKit flashes. The port marked UART also shows the
log. `fixture.env` is git-ignored and never leaves the bench. A build in the
container works where docker or podman runs (Git Bash on Windows included).
`pip install esptool pyserial` is the full host-side requirement for the
flash and the monitor.

### What it does on the network

The fixture joins the wifi as `forgefixture` (the `HOSTNAME` in
`fixture.env`). It sends that name in its DHCP request. It announces
`forgefixture.local` over mDNS, with a `_forgefixture._tcp` service. It
connects again forever, and it never puts the radio to sleep. The API is
HTTP on port 80, JSON, LAN only, with no OTA (the flash occurs over USB and
nowhere else).

The key never travels. Each request but `GET /nonce` carries a nonce that
the fixture issued for it, in `X-Fixture-Nonce`, and in `X-Fixture-Mac` the
lowercase hex of HMAC-SHA256 under the key over the method, the URI as sent,
the nonce, and the body (`method "\n" uri "\n" nonce "\n" body`). The fixture
takes each nonce once, and a nonce expires 10 s after it was issued. Without
a good nonce and MAC, each path answers 401, and the attempt is logged with
the address of the caller.

| Request | Does |
|---|---|
| `GET /nonce` | `{"nonce": "<32 hex>", "expires_s": 10}`: the nonce for one request. It needs no key |
| `GET /` or `/state` | The identity, the firmware version, the uptime, the states of the three channels, whether the button is enabled, the wifi link, and `httpd_stack_free`: the least stack the server's task has had free since boot, in bytes |
| `POST /lid {"state":"open"}` | Energizes the lid channel (the loop opens); `"close"` releases it |
| `POST /interlock {"state":"open"}` | The same for the interlock loop |
| `POST /button {"ms":200}` | One press. `ms` is clamped into 20 to 500 (200 when absent). 409 while the enable jumper is out, or while a press is in progress |
| `POST /release` | Releases each channel |

An action answers with the state as `GET /` shows it. The fixture does not
read the switches of the machine. The tool verifies each action through the
readings of the machine, which is the point.

A request is signed, so a bare `curl` cannot make one. The client of the
tool can: on a dev image, where `forgetest` is an installed package, or from
the `forgetest/` folder of a forgefirm checkout:

```
KEY=... python3 -c 'import json, os; from forgetest import fixture
f = fixture.Fixture({"hostname": "forgefixture", "key": os.environ["KEY"], "channels": list(fixture.CHANNELS)})
print(json.dumps(f.status()))'
```

### The side of the tool

`forgetest` looks for `/data/forgetest/fixture.json` on the machine:

```
{"hostname": "forgefixture", "key": "<the API_KEY>", "ip": null,
 "channels": ["lid", "interlock", "button"], "arm_press": false}
```

`ip` overrides the mDNS lookup. The tool resolves `<hostname>.local` itself,
because the image has no mDNS resolver. `channels` names what is wired.
`arm_press` stays false unless the fixture is permitted to press the button
to arm the laser for a live test. By default, that press belongs to a person.
The file has mode 0600 and is bench-local. The tool probes the fixture before
each run, and at most every 30 s otherwise. What holds:

- **The machine still proves each action.** The fixture does not read the
  switches. `ctx.act` asks the fixture, then waits for the reading of
  forgectrl, in the same way as it waits for the hand of an operator. If the
  box fails to do an action, the test falls back to the notice for the
  operator, and the record says so (`evidence.actions[].by`,
  `fixture_error`). A loop that the operator opened in the box's place is
  closed by both: the box is asked, since it may hold the loop open as
  well, and the operator is asked to restore it. In an unattended run there
  is nobody to fall back to,
  and the test ends ERROR with the refusal named. The tool spaces two button
  presses: the next one waits for the end of the last pulse, plus a 300 ms
  release. Thus the controller sees the release between them, and not one
  long press. A request that may have reached the box is not sent again,
  except one that the box takes the same way twice (a state read, a lid or
  interlock state, the release): a press whose answer is lost is reported,
  and never made a second time. An answer to a press that is neither 200
  nor one of the refusals the box makes before it presses (400, 401, 409,
  413) counts as lost too. Nobody is asked to make such a press either,
  since a person asked then could press twice: the test watches for what
  the press does, and a press that is not seen ends the test ERROR. The
  watch ends 20 s after the tool had the nonce for the press at the latest
  (the request goes out right after the nonce), whatever the test's own
  wait. The end of the test then ends its job. So a cut whose pause press
  was lost plays on, as commanded and with the operator present, for 20 s
  from the request at most, plus the time the test's end takes to stop the
  job. The box can still make such a press until the nonce of its request
  expires (10 s) and hold it for one pulse, so a cut can pause up to 10.5 s
  late. It pauses late, never twice, as long as nobody else presses in that
  time: a person who pauses the cut unasked has it resumed by the box's
  late press. An arm or resume press that a test asks for by name is
  treated as the pause press is. At the arm cue of a live test nobody is
  asked for a press while the box can still make it; once that time is
  over (about 11 s after the request), a button that is still lit is asked
  of the operator, and after an Abort nobody is asked. The end of a test's
  body waits that time out before the box is released, and so does the
  next press that the box is asked for, whichever client sent the lost
  one. A loop request whose answer was lost is timed the same
  way: the next loop request and the end of the test's body wait until the
  box can no longer serve it (10 s), so a close or a release that was held
  up never lands on a loop that a later test opened. The tool counts the
  10 s and the pulse as the firmware's headers give them, and it does not
  use a nonce that the box says lives longer.
- **An operator test that the fixture can run alone runs unattended.** A
  test declares its actions and, with `hands=(...)`, what else it asks of a
  person ("app" for a job in the Glowforge app). An `operator` test whose
  actions the fixture covers, and whose `hands` are empty, goes into the
  unattended queue and out of the attended one. Its Ready gates pass, because the fixture does the timed step. A prompt
  that the test raises anyway is a FAIL that names the undeclared step. It
  is never a wait for nobody. A `live` test
  never moves: the fire watch and the acknowledgment belong to a person.
- **The button channel needs the jumper.** With the enable jumper of the
  fixture out, the button is not covered, and the tests that press it stay
  attended. The arm press of a live test belongs to a person unless the
  bench configuration says `arm_press: true`. Then, and only with the jumper
  in, the fixture presses when the button asks for the press (breathing or
  blinking green: the green channel pulsing alone, which the button shows
  only while a job waits for a press), and the record says so. Every press a test asks for by
  name counts as an arm press, a resume press included, with two
  exceptions, each judged on the machine: a pause press while the kernel
  plays (it takes the beam off), and a plain press while the cooling engine
  reads no armed window and the laser latch reads locked (a dark check's).
  Neither is made while the button asks for a press or cannot be read, and a
  reading that fails withholds the press. The press is judged before the
  fixture is asked and again right before its request goes out, after the
  spacing and the request's nonce. The fixture makes those; any other press
  is a person's unless `arm_press` is true, and in an unattended run it
  fails the test. A pause or plain press that the judgment withholds is
  asked of the operator in a notice that says what the judgment found, not
  in the test's own words, which no longer describe what a press would do.
  The presence press at a Ready gate hands the fixture the
  test's pause presses and nothing else: presence is not consent to fire.
  An arm press the fixture was asked for is made only while the test's
  body runs: a test that ends before its job reaches the arm wait leaves no
  press for the next job that does, and the end of a test's body waits for
  a press under way: the box's pulse, and the time in which the box can
  still make a press whose answer was lost.
- **No press is ever held.** Every reader of the button catches a press of
  a quarter second or less: forgetest reads the presence press as an edge
  from the switches' input events, the controller's arm wait reads the
  button every 50 ms, and forgectrl's own waits every 100 ms or less. A
  press notice goes down the moment the controller takes the press (the
  button goes out), so nobody presses again: a press during a job pauses
  it.
- **What the box still holds after a run is released** and recorded
  (`evidence.fixture.released`), before the post pass of the baseline. Thus
  a lid that a failed test left open never reaches the next test.

### What keeps it safe

- Each line is driven low first thing at boot, before the radio or the
  server exist, and after each reset.
- The button is a pulse whose end is armed before the line rises. The task
  watchdog watches the idle tasks: a task that spins starves them, and the
  watchdog panics and reboots to all-low. A task that blocks (the HTTP
  server, or the timer task that ends the pulse) does not trip it.
- The key never travels, and a request is good once. A host on the bench
  network without the key can ask for nonces and nothing else, and a
  request that it captures answers 401 when it is played again. A host that
  answers the mDNS name of the fixture, or sits on the path, can hold a
  request back, drop it, or let it through up to 10 s late. So can any host
  that can connect to the fixture: its server serves one request at a time,
  and a connection that sends part of a request holds the ones behind it
  until the server gives up on it. None of them can change
  a request or make one of its own. Set `ip` in `fixture.json` to skip the
  lookup. A host that asks for nonces fast enough pushes out one that the
  tool holds (the fixture keeps eight): that request is refused, and nothing
  is done. The answers of the fixture are not signed, which is why the tool
  proves each action through the readings of the machine. One thing does
  rest on an answer: the tool takes a 400, 401, 409 or 413 to a press as a
  refusal that the fixture made before it pressed, and asks the operator.
  A host on the path can pass the press on to the fixture and answer the
  tool with one of those itself. The operator is then asked for a press
  that the fixture has made, and a second press resumes a paused cut. Such
  a host can also feed an answer in slowly: the tool's 3 s timeout bounds
  each read of an answer, not the whole of it, so the 20 s above hold for
  an answer that is lost and not for one that is drawn out. Neither occurs
  without a hostile host on the bench network.
- The button channel needs the jumper. Even with the key, nothing presses
  the button on a fixture whose jumper is out.
- The contacts in the loops are NC. A fixture fault can only add an open. It
  can never mask a real lid open or a pulled interlock.
- No OTA, no configuration over the network, and nothing persisted other
  than the own calibration of the wifi driver.

### Layout

```
main/         the firmware: main.c, wifi.c, api.c, relays.c, policy.c (the pure decisions),
              auth.c and sha256.c (the nonces and the request MAC)
test/         the host tests of policy.c, auth.c, sha256.c, relays.c and api.c (./fixture.sh test)
fixture.env.example, sdkconfig.defaults, dependencies.lock
```
