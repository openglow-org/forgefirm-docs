---
title: Kernel module
---

# Kernel module: glowforge.ko

`glowforge.ko` is the kernel driver for the Glowforge factory control board. It
exposes the machine to userspace as a sysfs tree under `/sys/glowforge/`, a
pulse-stream character device `/dev/glowforge`, a sound device
`/dev/glowforge_sound`, and LED class devices. This
page is the interface reference for the sysfs attributes and for the driver's
safety functions. The pulse device, the ring, and the rules a feeder must obey
are on [Pulse feeder contract](pulse-feeder-contract.md).

The driver is the OpenGlow fork of
[Glowforge/kernel-module-glowforge](https://github.com/Glowforge/kernel-module-glowforge)
and differs from the Glowforge original; this reference applies to the fork
only. The source is
[openglow-org/kernel-module-glowforge](https://github.com/openglow-org/kernel-module-glowforge).
This page and [Pulse feeder contract](pulse-feeder-contract.md) are the
module's contract: the module repository carries no separate document.

What a sensor physically is, and how a raw value converts to a temperature or
an RPM, is on [Sensors](../machine/sensors.md). The hardware safing chain that
the readbacks observe is on [Safing chain](../machine/safing-chain.md).

## Overview

The module provides an interface to the Glowforge brand CNC laser hardware:
the Basic, Plus, and Pro models on the factory i.MX6 control board. It owns
the SDMA + EPIT pulse engine, the laser latch, the safety-chain readbacks, the
PIC analog and digital I/O, the thermal outputs, the head peripherals, the
speaker, and the button and lid LEDs.

### Build assumptions

The target is the factory i.MX6 Solo control board, which is
**uniprocessor**, and the module's locking is written for it: the state
spinlock (`spin_lock_bh()`) serializes the main path against the SDMA and
hrtimer callbacks, which is sufficient when only one CPU can execute kernel
code at a time. Building for a multiprocessor i.MX6 (Dual/Quad) needs that
locking re-reviewed first, in particular every place a callback reads or
writes driver state without taking the lock.

### Probe, bind and remove

The SDMA script writes one GPIO data register, with a constant bit for each
line it drives: Z_DIR 17, Y1_DIR 18, X_DIR 19, Y1_STEP 20, Z_STEP 21,
X_STEP 22, Y2_DIR 28, Y2_STEP 29, FIRE 30 and LASER_ON_HEAD 31. The register
is the `reg` of the GPIO controller that the device tree names for those
lines. The stepper driver's probe fails, and the driver does not bind, when
the tree puts one of those lines on another GPIO controller than the others,
or at another bit than the script writes for it, by the line's GPIO cell or
by its GPIO number. The log names the line. The probe also fails when the
EPIT timer's node has no `sdma-event`, the event that clocks the script. So
a step or FIRE word never drives a line that nobody meant. The check is
host-tested
([`tests/pin_tables_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/pin_tables_test.c)),
and so is the script's use of the same bits
([`tests/sdma_script_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/sdma_script_test.c)).

No driver of the module can be unbound through its own sysfs files. All
five (`glowforge_cnc`, `glowforge_pic`, `glowforge_head`,
`glowforge_thermal`, `glowforge_sound`) set `suppress_bind_attrs`, so sysfs gives them no
`unbind`, and the open pulse device holds the module loaded: the data of a
driver outlives every open file and every attribute access. Root can still
unbind a driver that one of them depends on, such as the 40 V regulator's,
and the driver core then runs the stepper driver's remove through the
device link between them, with the pulse device possibly still open. That
is root acting on the machine outside ForgeFIRM.

The stepper driver's remove, at the module's unload or on that route,
first stops the engine and parks the outputs as the reboot stop does, in
one hold of the driver's lock: the EPIT stopped, FIRE high impedance,
LASER_ON_HEAD and the charge pump low, the laser latch reset asserted, the
drivers in reset, and the driver marked shut down, so an enable or a run
start still in flight is refused at its commit. A run started by hand with
the latch unlocked by hand, or a job lit when root unbinds the regulator,
is dark from that point. The remove then removes the pulse device and
marks its driver data gone once no operation on an open file is in flight:
from then on every operation on a file still open (a write, a lock, a
seek) answers ENODEV and touches no hardware, a new open finds no device,
and the file's final close
does nothing but give back the file's hold on the data. The data is freed
at the later of the remove and that close. The remove frees its fault
interrupts and stops their tasklet before it releases a GPIO or the SDMA
channel, so a fault edge cannot stop the engine through hardware already
released. It then powers the steppers off in every state, a stepper fault
included: the 40 V rail off, then the shutdown pin set. The next load starts "disabled" with
the drivers in reset, and an [`enable`](#enable) powers the rail up again.
So an unload and a load of the module is a rail cycle over whatever state
the machine is in. It takes root with the pulse device closed (forgectrl
stopped); nothing in the shipped firmware unloads the module, and the bench
drills that do are named on [Bench](../../developers/bench.md).

`/sys/module/glowforge/version` reads the version the image built the
module from: the recipe pin's `PV` and the first 12 characters of its
`SRCREV` (for example `0.0.11+gd3e8af670950`). A build outside the image
reads `dev`.

A build of the module made with `GF_FAULT_INJECT=1` on its `make` line, and
only such a build, adds a write-only `cnc/inject_fault`, for drills of the
stepper fault path. Writing a stepper
fault line's number (0 to 2) takes that line's falling edge as the fault
interrupt takes one whose line reads asserted: the fault is latched and the
driver goes to "fault" from any other state, stopping a run if one plays;
an [`enable`](#enable) recovers it, since the line itself reads clear. A line that `ignored_faults` masks is refused (EPERM),
as a masked line's edge is ignored, and a number past 2 is refused
(EINVAL). The line is named in the log before its edge is taken. Only the
[debug-kernel dev image](../../developers/building.md#the-debug-kernel-variant)
is built with it; the release and dev images are not.

### Fail-safe behavior

At an oops, and again at a kernel panic, the driver stops the EPIT and
drives the output pins safe directly: the laser FIRE line to high impedance,
the charge pump low so the hardware watchdog stops being fed, the latch
reset asserted, and the steppers de-energized. SDMA and EPIT run without the
CPU, so without this the machine would play out the rest of the pulse ring
with no kernel alive. The thermal driver then drives the loop heater's and
the TEC's pins low; interrupts stay off from the panic to its reset, ten
seconds later, so the heater's PWM timer takes no edge in that time and its
lease cannot end the heater. The kernel configuration turns an oops into a
panic ([Image and BSP](image-and-bsp.md#kernel-configuration)), but the
panic's notifiers run only after the whole oops is printed on the 115200
baud console with interrupts off, which takes tenths of a second and can
take over a second. The oops handlers take the same steps after the oops
header, before the rest of it: the header is the fault's or the BUG's own
lines and the "Internal error" line, 3 to 5 lines, about 15 to 25 ms at
115200 baud. Nothing else changes at an oops or a panic: the fans and the
pump keep their last state, and the head, which the module reaches over
I2C, is not written, so a measuring laser or a UV LED lit then stays lit
through the reset until the module's next load makes the head safe.

On a dead man's switch trip the head is put in its safe state (measure laser
and UV LED off, lens motor de-energized), the thermal loop de-energizes its
heat sources (loop heater and TEC), and the PIC driver writes every PIC
output to zero: the X and Y stepper current DACs, the lid LED and the
button LEDs. Everything airflow- and
circulation-related is deliberately left as it is: the head fans, the white
LED, the coolant pump, and the exhaust and intake fans belong to the cooling
engine and the camera respectively. Airflow and coolant circulation after an
aborted cut are wanted, and a pump stop/start cycle can airlock the loop.

The loop heater and the TEC also go off by themselves when whatever turned
them on stops writing them: a write that turns either on holds only for a
lease ([`heater_pwm`](#heater_pwm), [`tec_on`](#tec_on)).

At a halt, a power-off, or a reboot, orderly or forced (`reboot -f`, with the
pulse device still open), every driver has a shutdown step. Before any of
them, the stepper driver stops the engine (the EPIT and the charge-pump feed
stopped, the shutdown pin set of the panic, the state `disabled`, a `fault`
kept as it is; the 40 V rail is left as it is) and refuses every enable and
run start from then on (`-ESHUTDOWN`). Then the head is marked shut down
and put in its safe state in one hold of its lock, the mark first, so every
write to its emitters and its lens driver is refused from then on
(`-ESHUTDOWN`), one that waited for the lock through the safe state
included; only the safe state's own steps write them after it (the dead
man's switch, `head/safe`), a retry of a step that did not hold. The PIC's
outputs go to zero (the stepper current DACs, the lid lamp, the button
LEDs) and the PIC takes no transfer after it, so the reset cannot cut one ([The PIC across a reboot](#the-pic-across-a-reboot)); and the
thermal driver refuses a TEC write of 1 from then on (`-ESHUTDOWN`: a forced
reboot or halt can leave the cooling engine writing it, with no timer left
to end a lease) and turns the loop heater and the TEC off. The pump and the
fans stay as they are. The head keeps its registers across a reset of the
SoC, so the head is also put in its safe state when the module loads. An
emergency restart (sysrq) runs no shutdown step, and an oops or a panic only
the oops and panic handlers.

An oops the kernel goes on from (root has turned the panic off with the
`panic_on_oops` sysctl) leaves the engine stopped and the shutdown pin set
applied, with `cnc/state` reading what it read: a run still reads
"running" until a stop or a halt. The oops handler therefore marks the
stepper driver shut down, as a halt, a power-off and a reboot do: every
enable and run start is refused with ESHUTDOWN from then on, each refusal
named in the kernel log, and every later stop takes the shutdown pin set.
The machine moves again after a restart (the mark lives in the driver's
data, so a reload of the module by root clears it as well). An oops in a
task that held the
driver's own lock (a run start, an enable's power-on, a motor setting)
leaves that lock held for good: an enable and a run start still answer
ESHUTDOWN, and a write that needs the lock (a write of pulse data, a
`disable` that has a rail to take off, a motor setting, `free`) waits
without end. The wait takes no signal, so a process blocked in it cannot
be killed, SIGKILL included: a controller caught there stays until the
restart, and forgectrl's stop of it goes on signaling it and writing the
safing pair every five seconds without returning. Nothing fires or moves
in that wait.

## Safety functions

Every function below sits in front of the hardware chain. It can only
withhold FIRE, hold the lock, or starve the charge pump. None can produce
emission the hardware would not allow.

- **Laser latch** (`cnc/laser_latch` and `cnc/laser_latch_cooling`,
  write-only): 1 = lock. Locking drives LATCH_RESET high (the button latch
  SETs) *and* puts the FIRE line in high impedance, so the SDMA stream
  physically cannot raise it. The latch has two holders, each with its own
  attribute: the controller (`laser_latch`) and forgectrl's cooling engine
  (`laser_latch_cooling`). It is locked while either holds; the rules are
  under [laser_latch](#laser_latch). **Both hold by default, and the final
  close of `/dev/glowforge` locks both again** (the release of the open
  file, once every inherited copy of the descriptor is gone). Unlocking
  never restores the FIRE drive while a run or ramp is in flight. Only run
  start does, and only if no holder holds and the line reads unlocked at
  that moment; nothing in the driver writes the GPIO data register while
  the script runs. The script sets each byte's laser bits before that
  byte's first GPIO write, so every word it writes carries the byte being
  played, never the byte before it: a run started after a stop on a lit
  byte starts dark unless its own first byte is lit. A resume's laser-off
  lead is the script's own doing too: it masks the laser bits out of every
  word it writes until the waypoint byte, then clears the mask itself, and
  the module refuses a lead shorter than the resume's acceleration
  ([`resume`](pulse-feeder-contract.md#resume)).
- **Charge pump only while running.** The 200 ms retrigger starts with the
  run, and the callback returns without rearming as soon as the state leaves
  `running` (stop, halt, fault, underrun). The stop, disable, and unload pin
  sets force CHG_PUMP low. A paused job is one of those states, so the chain
  de-energizes itself behind a pause without anyone asking it to. Measured at
  the pads: motion stops 317 ms after the pause command, and HV_ENABLE drops
  with the watchdog 550 ms after it (the feed ends with the run, then t~w~
  expires). A pause shorter than about half a second never drops HV at all.
  On the resume the pump primes with the run and HV_ENABLE is back within
  about 3 ms, while motion restarts at about 219 ms: the chain re-arms about
  216 ms **before** the first step, so a resumed cut never waits on it, and no
  dark dwell is warranted
  ([the grblHAL driver](grblhal-driver.md#faults)). The measurements are
  from the SoC pads, sampled at about 2 kHz across an operator-driven pause
  and resume.
- **Charge pump only while processes run.** The feed runs in softirq
  context, and a kernel bug that spins with preemption off starves every
  process (forgectrl's fire gates and dead-man, the controllers) while
  softirqs go on, so the feed also checks a liveness token. A thread of the
  module's own, at real-time priority 50 (above the pulse feeder's),
  stamps it every 100 ms. The first feed that finds the stamp more than
  1 s old ends the feed for the rest of the run and logs it, and the next
  run start primes it again. In such a spin HV_ENABLE therefore drops at
  most about 1.45 s after the spin begins (1 s of lease, then the
  one-shot's 0.45 s), while the preloaded ring keeps playing dark until
  the soft-lockup panic stops the EPIT
  ([Image and BSP](image-and-bsp.md#kernel-configuration) gives when it
  comes). The stamp can also stop while the CPU runs, and each of these
  ends the feed with the cut going on dark: a console flush of more than
  about 11.5 KB (printk keeps preemption off across the whole backlog it
  writes at 115200 baud), and another priority-50 or higher real-time
  thread (a threaded interrupt handler, the watchdog core's worker)
  running for more than 1 s. The real-time throttle, which, once
  real-time threads have run 950 ms of a second, holds them off for the
  remaining 50 ms, only delays a stamp. A spin with interrupts off stops
  the feed at once, so HV_ENABLE drops 0.45 s later, while motion goes on,
  dark, until the hardware watchdog resets the board
  ([Boot and storage](../machine/boot-and-storage.md) gives when). A live
  GRBL feed runs dry within about 200 ms either way, and end of data parks
  FIRE. The feed rule is host-tested
  ([`tests/feed_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/feed_test.c)).
- **FIRE backstop.** At end-of-data and on underrun the SDMA script drops FIRE
  and the step lines within one tick, then publishes end-of-data in a mailbox
  word the driver reads without a channel-0 transfer, so an end-of-data that
  arrives while a waypoint is still pending is decoded as what it is. The
  FIRE line is parked Hi-Z at every run end, and only a latch unlock plus a
  new run restores it.
- **Interlock latch drive.** The board's interlock latch is reset by a closed
  loop but can only be *set* by the SoC's INTERLOCK_RESET line; an open loop
  alone does not trip it. The driver owns that line through an in-kernel
  input handler bound to the switch device the cnc node's
  `interlock-switches` property names (a phandle to the machine's gpio-keys
  `switches` node), and to no other input device that reports the same
  switch code, a second node of the same name included. A device tree that
  names none attaches nothing, and the line stays high. The line is high
  (latch set, LASER_ON blocked) from
  probe until the switch device attaches, whenever the loop reads open, and
  again if the switch device goes away: an unobservable loop counts as
  open. Any reading other than 0 is open. Only an attached device that
  reports the loop closed releases it, and the set-dominant latch then
  clears through its own RESET. The reading is checked against the switch
  device's own state (the input core's switch bitmap) every 10 ms and at
  every run start, so a grab of the device alone, which keeps every event
  from the handler, cannot hold the line released past one check: the
  reading becomes the bitmap's, and a check that found the two apart counts
  the loop open until a check finds them agreeing. A writer that injects a
  closed reading into the device's event node moves the bitmap with it, so
  the check does not catch that; it takes root. The
  policy is host-tested
  ([`tests/interlock_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/interlock_test.c)).
- **Dead man's switch.** A feeder holds `/dev/glowforge` open with
  `flock LOCK_EX`. If that fd closes while a program runs, the driver performs
  an emergency stop, puts the head in its safe state, and de-energizes the
  thermal-loop heat sources. The close halts, locks the laser latch and
  makes those safe before it writes its log lines, and the handlers that
  make the head, the PIC's outputs and the heat sources safe log at info
  level, which the console does not print, so no console line stands
  between the close and the last of those writes unless a write fails (the
  order is held by
  [`tests/start_lint.pl`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/start_lint.pl),
  the handlers by
  [`tests/teardown_lint.pl`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/teardown_lint.pl)).
  The flock semantics are on
  [Pulse feeder contract](pulse-feeder-contract.md#the-device-devglowforge).
- **Oops and panic handlers.** At an oops, after the oops header, and again
  at a kernel panic, the driver stops the EPIT and drives the pins safe
  directly (FIRE Hi-Z, CHG_PUMP low, LATCH_RESET asserted, steppers
  de-energized), because SDMA and EPIT would otherwise keep playing the
  ring with no kernel alive; after it, the loop heater's and the TEC's pins
  go low ([Fail-safe behavior](#fail-safe-behavior)).
- **Engine state unknown.** A channel-0 transfer that timed out, or found
  the channel still busy, and a ring-changing one that failed, halt a
  running engine and refuse every run with `-EIO` until a data clear lands
  ([Pulse feeder contract](pulse-feeder-contract.md#run)). The rule is
  host-tested
  ([`tests/backtrack_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/backtrack_test.c)).
- **One run start at a time.** A run start takes a claim before anything
  about the run changes. While one holds it, another start is refused and
  `step_freq` and `ramp_rate` keep the values it read. A stop request in
  any state (`stop`, `halt`, `disable`, the dead-man close) refuses the
  start in flight at its commit, and so does a stepper fault that is
  latched, still pending, or asserted on a line that is not ignored. A
  fault edge that comes after that last check stops the run once the
  commit lets the fault's tasklet run, which stops it before it writes its
  log lines: about one commanded byte later, by the code. An edge that
  lands while another context is writing a console line waits for that
  line, and one that lands while a softirq runs or bottom halves are off
  waits for that. A plain run writes the laser PWM's sample register to zero duty before it
  commits: the PWM framework skips a request for the duty it last applied,
  and the power bytes of earlier runs wrote the register past it
  ([Pulse feeder contract](pulse-feeder-contract.md#run)). The write takes
  no ERR051198 workaround: a lower sample written while the PWM's FIFO is
  empty can leave the output high to the end of the carrier period, up to
  about 25 µs at the 40 kHz carrier. FIRE is not driven in that time
  unless the run's first FIRE byte lands in it, which an estimate puts
  above a step rate of roughly 80 kHz, and the script's own power-byte
  decreases have the same exposure. Whether this SoC's PWM shows the
  erratum is not established. The rules are
  host-tested
  ([`tests/backtrack_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/backtrack_test.c)),
  and a lint checks that the module calls them where they apply
  ([`tests/start_lint.pl`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/start_lint.pl)).
- **Shutdown.** A halt, a power-off, or a reboot, orderly or forced, stops
  the engine before any device's shutdown step and refuses every enable and
  run start after it, then makes the head, the PIC's outputs and the heat
  sources safe ([Fail-safe behavior](#fail-safe-behavior)).
- **Readbacks** (`interlock_circuit` bits 0 to 5, `laser_on[_sampled]`,
  `laser_pgood[_sampled]`, `button_latch`, `charge_pump_alive`,
  `interlock_latch_reset`) are monitoring only; the driver enforces nothing
  from them. Bits 1, 3, and 4 are driven outputs read back from the data
  register: bit 3 says what the driver *commanded*, `laser_on` says what the
  chain *did*.

The layers above the kernel (the controller's armed window, the machine
services daemon, cloud mode) are on
[grblHAL driver](grblhal-driver.md), [forgectrl](forgectrl.md), and
[Cloud mode](cloud-mode.md). The operator's view of the gates is on
[GRBL mode](../../usage/grbl-mode.md) and
[Cooling and fans](../../usage/cooling-and-fans.md).

## The sysfs and device tree

```
/sys/glowforge/cnc       <- Motion control, machine state
    |---button_latch:        (RO) Button-latch line state
    |---charge_pump_alive:   (RO) Charge-pump watchdog state
    |---disable:             (WO) Stop all motion and turn off stepper motors and laser
    |---enable:              (WO) Power on steppers and make ready for run
    |---faults:              (RO) Status of stepper axis faults
    |---free:                (RO) Free ring space in bytes (advisory; see the feeder contract)
    |---halt:                (WO) Immediately stop running program (no deceleration)
    |---ignored_faults:      (RW) Stepper axis faults to ignore
    |---interlock_circuit:   (RO) Safety-chain GPIO snapshot (bitmask)
    |---interlock_latch_reset: (RO) Interlock latch-reset line state
    |---laser_enable:        (RO) Laser-enable (FIRE) line state
    |---laser_latch:         (WO) The controller's lock of the laser latch
    |---laser_latch_cooling: (WO) The cooling engine's lock of the laser latch
    |---laser_on:            (RO) Gated LASER_ON output state
    |---laser_on_sampled:    (RO) LASER_ON low-sample count (last ~1s)
    |---laser_pgood:         (RO) Laser power-good state
    |---laser_pgood_sampled: (RO) LASER_PGOOD good-sample count (last ~1s)
    |---max_backtrack:       (RO) Longest backward run the ring can still play, in bytes
    |---motor_lock:          (RW) Disable step output per motor
    |---position:            (RO) Current axis positions and loaded program size/progress
    |---ramp_age_ms:         (RO) ms since the last accel/decel ended; 0 while one runs, 4294967295 if none yet
    |---ramp_rate:           (RW) Accel/decel rate in Hz/s
    |---resume:              (WO) Resume paused program
    |---run:                 (WO) Run loaded program
    |---sdma_context:        (RO) Value of SDMA registers
    |---state:               (RO) Current operating state
    |---step_freq:           (RW) Step frequency
    |---stop:                (WO) Controlled stop of running program (decelerate to idle)
    |---stop_requests:       (RO) Stop requests (stop, halt, disable, dead-man close) since module load
    |---streaming:           (RW) Live-feed mode: end-of-data mid-run is an underrun, not completion
    |---underruns:           (RO) Streaming underruns since module load
    |---x_decay:             (RW) X-Axis current decay mode (0 to 2)
    |---x_mode:              (RW) X-Axis Micro-stepping mode
    |---y_decay:             (RW) Y-Axis current decay mode (0 to 2)
    |---y_mode:              (RW) Y-Axis Micro-stepping mode
    |---z_step:              (WO) Single step Z-Axis

/sys/glowforge/head      <- Laser head hardware
    |---accel_irq:           (RO) Head accelerometer IRQ tripped flag
    |---air_assist_pwm:      (RW) Air Assist fan PWM output setting
    |---air_assist_tach:     (RO) Air Assist fan tachometer reading
    |---beam_baseline:       (RO) The head's own beam-detector baseline
    |---beam_coeffs:         (RO) The beam detector's five coefficients
    |---beam_detect_analog:  (RO) Current state of beam detector - analog
    |---beam_detect_digital: (RO) Current state of beam detector - digital
    |---beam_samples:        (RO) Beam detector samples in the last window
    |---flags:               (RO) The head's flag register, whole
    |---hall_sensor:         (RO) Status of lens hall sensor
    |---info:                (RO) Head identity: hardware id, serial, firmware version
    |---measure_laser:       (RW) Output PWM of material height measuring laser
    |---purge_air:           (RW) Purge Air fan on/off
    |---purge_air_current:   (RO) Purge Air fan current
    |---safe:                (WO) The head's safe state: emitters off, lens driver disabled
    |---uv_led:              (RW) Output PWM of UV LED
    |---white_led:           (RW) Output PWM of White LED
    |---z_current:           (RW) High/Low Z-Axis current
    |---z_enable:            (RW) Z-Axis driver enable
    |---z_mode:              (RW) Z-Axis Micro-stepping mode

/sys/glowforge/pic       <- PIC analog/digital I/O
    |---button_led_1:        (RW) Output PWM of Button Red LED
    |---button_led_2:        (RW) Output PWM of Button Green LED
    |---button_led_3:        (RW) Output PWM of Button Blue LED
    |---errors:              (RO) The sampler's failed reads since probe
    |---hv_current:          (RO) HV current measurement
    |---hv_voltage:          (RO) HV voltage measurement
    |---id:                  (RO) PIC Firmware ID
    |---lid_ir_1:            (RO) Lid IR sensor 1 measurement
    |---lid_ir_2:            (RO) Lid IR sensor 2 measurement
    |---lid_ir_3:            (RO) Lid IR sensor 3 measurement
    |---lid_ir_4:            (RO) Lid IR sensor 4 measurement
    |---lid_led:             (RW) Output PWM of Lid LEDs
    |---means:               (RO) The sampler's 1 s and 10 s means of the analog inputs
    |---pwr_temp:            (RO) Power supply temperature
    |---resyncs:             (RO) Resyncs that brought the PIC back in step since probe
    |---snapshot:            (RO) The sampler's newest read of every register, binary
    |---tec_temp:            (RO) Thermo-Electric Cooler temperature
    |---water_temp_1:        (RO) Coolant temperature, downstream
    |---water_temp_2:        (RO) Coolant temperature, upstream
    |---x_step_current:      (RW) X-Axis stepper driver current
    |---y_step_current:      (RW) Y-Axis stepper driver current

/sys/glowforge/sound     <- The speaker
    |---cuts:                (RO) Sounds a run start silenced since module load
    |---lead_ms:             (RW) Silent lead ahead of the amplifier's enable, ms
    |---playing:             (RO) Whether a sound plays
    |---prescale:            (RW) The PWM's clock divider (sets the sample rate)
    |---rate:                (RO) Samples a second the device plays
    |---settle_ms:           (RW) Silence after the amplifier's enable, ms
    |---starved:             (RO) Times the PWM ran dry with more queued since module load
    |---stop:                (WO) Stop the sound now

/sys/glowforge/thermal   <- Cooling hardware
    |---exhaust_pwm:         (RW) Exhaust fan PWM output setting
    |---heater_lapses:       (RO) Heater leases that ran out since load
    |---heater_pwm:          (RW) Coolant heater PWM output setting (held for a lease)
    |---intake_pwm:          (RW) Intake fan PWM output setting
    |---tach_exhaust:        (RO) Exhaust fan tachometer reading
    |---tach_intake_1:       (RO) Intake fan 1 tachometer reading
    |---tach_intake_2:       (RO) Intake fan 2 tachometer reading
    |---tec_lapses:          (RO) TEC leases that ran out since load
    |---tec_on:              (RW) Enable/Disable Thermo-electric cooler (on held for a lease)
    |---water_pump_on:       (RW) Enable/Disable water pump

/dev/glowforge:              (WO) Load/Clear program, reset positions

/dev/glowforge_sound:        (WO) Samples for the speaker

/sys/class/leds/button_led_X  <- Big Button LED interfaces
    |---pulse_off:           (RW) Off time in milliseconds
    |---pulse_on:            (RW) On time in milliseconds
    |---speed:               (RW) Speed to target brightness
    |---target:              (RW) Brightness set-point
    |---(standard LED interfaces not used)

/sys/class/leds/camera_mux_oe  <- Enable output for camera mux
    |---brightness:          (RW) Output level
    |---(standard LED interfaces not used)

/sys/class/leds/lid_led    <- Lid LED interface
    |---pulse_off:           (RW) Off time in milliseconds
    |---pulse_on:            (RW) On time in milliseconds
    |---speed:               (RW) Speed to target brightness
    |---target:              (RW) Brightness set-point
    |---(standard LED interfaces not used)
```

The switch inputs (lid, button, remote interlock, the HV_ENABLE readback, the
interlock latch, the head-attention line) are not module attributes. They are
`gpio-keys` switches on `/dev/input/event0`; the switch map is on
[forgectrl](forgectrl.md#switches-and-button).

### Level and on/off writes

A level attribute takes a decimal count from 0 to 1023, read whole, with one
optional trailing newline: `head/air_assist_pwm`, `head/measure_laser`,
`head/uv_led`, `head/white_led`, and the PIC's `x_step_current`,
`y_step_current`, `lid_led` and `button_led_1` to `button_led_3`. A value
past 16 bits is refused with ERANGE, never stored modulo 65536. A value from
1024 up is refused with EINVAL, and so is text after the number. The PIC
driver holds every write to an output to 0 to 1023, its own writes included.

An on/off attribute takes exactly `0` or `1`, with one optional trailing
newline: `head/z_enable`, `head/z_current`, `head/z_mode`, `head/purge_air`,
`thermal/tec_on`, `thermal/water_pump_on`, `cnc/z_step` and
`cnc/streaming`. Anything else is refused with EINVAL: `10`, `1abc` and
`01` are never read as their first character. The laser latch pair
(`cnc/laser_latch` and `cnc/laser_latch_cooling`) takes the same two texts,
read fail-safe: only `0` unlocks, and any other text locks the latch and is
refused with EINVAL, so a malformed write never leaves it unlocked. The
rules are host-tested
([`tests/head_format_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/head_format_test.c)).

The five command attributes (`cnc/run`, `cnc/stop`, `cnc/halt`,
`cnc/disable` and `cnc/enable`) act on a written `1`. The two that start
something, `run` and `enable`, take `1` alone, with one optional trailing
newline. Any other text (`10`, `1abc`, `0`) is refused with EINVAL, and the
refused write changes nothing: no run starts, and the state, the 40 V rail,
the stepper drivers and the laser latch stay as they were. The three that
stop something, `stop`, `halt` and `disable`, are read by their first
character: any text that begins with `1` acts, whatever follows it, and a
text that does not begin with `1`, an empty write included, is refused with
EINVAL. The rule goes by the name of the file written, and is
host-tested
([`tests/backtrack_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/backtrack_test.c)).

## /sys/glowforge/cnc

The run-control attributes `free`, `halt`, `max_backtrack`, `resume`, `run`,
`stop`, `stop_requests`, `streaming`, and `underruns` are described on
[Pulse feeder contract](pulse-feeder-contract.md#run-control-attributes).

### button_latch

Read, ASCII, 0-1

State of the safety chain's button latch: 1 = set (emission blocked until the
operator presses the button with the lid closed and the laser latch
unlocked), 0 = cleared (armed). A laser latch lock, by either holder, sets
it, and a press taken under the lock does not clear it
([The safing chain](../machine/safing-chain.md#logic)).

### charge_pump_alive

Read, ASCII, 0-1

Logical state of the charge-pump watchdog: 1 = the retriggerable one-shot fed
by the driver's charge-pump pulses is still within its period (the HV_ENABLE
path is alive), 0 = it has timed out. The line is active low on the board;
this attribute reports the logical state. Monitoring only.

### disable

Write, ASCII, 1

Writing "1" switches the device to the "disabled" state. From "idle",
"running" and "underrun" it stops the driver at once, with no deceleration,
to "disabled": the shutdown pin set (the drivers' reset and sleep lines low,
their enables off, the laser latch line at its locked level, FIRE in high
impedance, LASER_ON_HEAD and the charge pump low, the step and direction
lines low). Then, under the lock that an enable holds through its power-on
and commit and a run start holds through its commit, the disable reads the
state again and acts on what it finds: any state but "disabled" and
"fault", left by an enable or a run start that committed in between, stops
at once to "disabled", and the 40 V rail goes off while the state reads
"disabled". From "disabled" and from "fault" a disable changes nothing. A
fault keeps its rail, its drivers and its latched faults, so no disable
cycles the rail over a fault or resets a driver that latched one;
[`enable`](#enable) recovers the fault once its lines read clear. A fault
that lands between the disable's stop and its second look is left the
same way: the state reads "fault", the rail stays on, and the drivers stay
held by the shutdown pin set. In every state, a disable refuses a run start
in flight ([Pulse feeder contract](pulse-feeder-contract.md#run)).

### enable

Write, ASCII, 1

Writing "1" switches the device to the "enabled" (idle) state. From "idle"
it changes nothing. From "disabled" this powers the steppers on: the 40 V
rail on, then the drivers out of reset and enabled. It is refused with
EPERM there while a stepper fault is latched. Of the module's commands,
only this one turns the rail on: no run start powers it
([Pulse feeder contract](pulse-feeder-contract.md#run)). The device tree
gives the 40 V regulator no `regulator-boot-on`, so the kernel's fixed
regulator driver drives the rail's enable line off when it loads, at every
boot, and the module requests the drivers' reset and sleep lines low when
it loads: from a boot to the first enable the rail is off and the drivers
are in reset, and the state reads "disabled". That is how the tree and the
two drivers read; the rail's level across a boot has not been measured on
the bench reference. A restart is therefore a 40 V rail power-off of the
boot's length. From "fault" this
is the explicit recovery lever: it clears the latched faults, powers the
steppers on and returns to idle, but only once every non-ignored fault line
has physically cleared. A still-asserted line refuses with EPERM. From
"running" and "underrun" it is refused with EPERM.

An enable whose regulator does not enable, or does not read enabled after
its power-on, is refused, with the regulator's error or with EIO, and it
powers the steppers off again: "idle" always has the regulator enabled.
What the module reads there is the kernel regulator's own record of its
enable line, which follows the kernel's own enables and disables; nothing
reads the 40 V rail itself. An enable refused at its commit for a fault
that landed during its power-on also powers the steppers off again: the
rail off and the drivers held by the shutdown pin set, the state "fault";
a later enable recovers that fault once its lines read clear, with a rail
power-up. The device tree gives the 40 V regulator no start-up delay, so
the power-on in which such a fault can land is the regulator's enable, the
startup pin set's GPIO writes and whatever interrupts or preempts the
enable before its commit; a fault a
driver raises later than that lands after the commit, in "idle", and
stops the driver to "fault" with the rail on. The power-on and the commit run under the lock that a run start
commits under and that a disable's second look takes, so a disable that
lands during the power-on finds the state the enable started from,
"disabled" or "fault", and changes nothing: the enable's "idle" stands.
Once a halt, a power-off or a reboot has begun, or after an oops the
kernel goes on from, `enable` is refused with ESHUTDOWN, as `run` is
([Fail-safe behavior](#fail-safe-behavior)). It reads that mark before it
takes the lock its power-on runs under, so it answers even when a task the
oops killed inside the driver still holds that lock. Each such refusal, of
an enable or of a run start, puts one line in the kernel log ("refused: the
stepper driver is shut down until a restart"), rate-limited.

The rail policy (who writes `enable` and `disable`, and why the 40 V rail
stays up while the machine is on) is on
[forgectrl](forgectrl.md#pulse-device-ownership).

### faults

Read, ASCII, 0-7

Indicates any faults that have been set by the stepper drivers.
Bits: 0: X Axis, 1: Y1 Axis, 2: Y2 Axis

A fault's falling edge is taken by an interrupt and latched by its tasklet,
which stops the driver into "fault" at once (the engine stopped, FIRE
parked, the rail and the drivers left as they are) and only then writes its
log lines, one for each newly latched fault and one for the stop: a console
line costs milliseconds
([Image and BSP](image-and-bsp.md#device-tree)), and nothing waits on one
before the stop.

### ignored_faults

Read/Write, ASCII, 0-7

Sets which stepper driver faults to ignore.
Bits: 0: X Axis, 1: Y1 Axis, 2: Y2 Axis

Every fresh open of the pulse device sets it back to 0
([Pulse feeder contract](pulse-feeder-contract.md#the-device-devglowforge)).

An ignored line is left out everywhere a fault is judged: its edge is not
taken, it seeds no fault at the module's load, and it does not refuse an
enable. So with a line ignored, [`enable`](#enable) recovers a fault to
"idle" while that line still reads asserted, and a
[`disable`](#disable) from that "idle" resets the drivers and takes the
40 V rail off. Nothing in ForgeFIRM writes this attribute other than 0.

### interlock_circuit

Read, ASCII, 0-63

Raw snapshot of the laser-safety-chain GPIOs as a bitmask. Monitoring only;
enforcement is in the hardware AND-gate.

| Bit | Line | Note |
|---|---|---|
| 0 | LASER_ON | raw pin, active low |
| 1 | LASER_ENABLE | driven output (FIRE) |
| 2 | BUTTON_LATCH | |
| 3 | LASER_LATCH | driven output; the driver's commanded lock state |
| 4 | INTERLOCK_LATCH_RESET | driven output |
| 5 | CHARGE_PUMP_ALIVE | raw pin, 0 = alive |

Bits 1, 3, and 4 are driven outputs: mainline gpio-mxc reads output lines
back from the data register, so those bits report the value the SoC last
drove, not a sense of the pad. Bit 3 is therefore the authoritative view of
what the driver commanded the latch to do (the latch attributes are write-only) and
not evidence that the latch hardware responded. The physical proof is
`laser_on` and `laser_on_sampled`, which read the gated output of the safety
AND-gate. forgectrl's `/status` reports bit 3 as `laser_locked`.

### Debug surface

Two attributes have no consumer in ForgeFIRM and no acceptance test:
`cnc/interlock_latch_reset` (the same line as bit 4 of `interlock_circuit`)
and `head/accel_irq`. A third, `cnc/sdma_context`, is read by one bench tool
alone (`scripts/bench/bench_phase2.py`). They are a debug surface for the
bench, and all three are read-only.

### interlock_latch_reset

Read, ASCII, 0-1

State of the interlock latch-reset line, the SoC's SET input to the safety
chain's interlock latch (read back from the data register, that is, the
value last driven). The driver owns this line: it is 1 (latch set, LASER_ON
blocked in hardware) whenever the remote-interlock loop reads open, and also
from probe until a switch device reporting the loop has attached. An
unobservable loop is treated as open. It is 0 only while every attached
switch device reports the loop closed. The loop state comes from the
machine's gpio-keys switch device (the device tree's `switches` node, EV_SW
code 5, `interlock`, active = open) through an in-kernel input handler,
checked against the device's own switch state every 10 ms and at every run
start ([Safety functions](#safety-functions)), so no userspace round trip is
involved and the GPIO stays owned by gpio-keys. Because the interlock latch
is set-dominant, it stays set until this line is released *and* the loop is
closed. The latch's own state is the `interlock_latch` switch (EV_SW code 6).

The line is not writable from userspace.

### laser_enable

Read, ASCII, 0-1

State of the laser-enable (FIRE) drive line.

### laser_latch

Write, ASCII, 0-1

The controller's lock of the laser lockout latch. 1 = LOCK: LATCH_RESET goes
high (the button latch sets) and the FIRE (laser-enable) drive line is put in high
impedance (the SDMA stream cannot enable the laser). 0 = UNLOCK: LATCH_RESET
goes low and the line is restored as a driven output under SDMA control
(never while a run or ramp is in flight). Only `0`, with one optional
trailing newline, unlocks; any other text locks, as `1` does, and is
refused with EINVAL ([Level and on/off writes](#level-and-onoff-writes)).
Lock it whenever no print is in progress. Its writers are the GRBL
controller and the cloud client; forgectrl's supervisor locks it for a
controller it stops or that dies, the controllers' init scripts lock it at
a stop, before they ask forgectrl or send a signal of their own
([forgectrl](forgectrl.md#mode-supervision)), and the cooling engine locks
it after its own lock
([Cooling engine](cooling-engine.md#the-engines-latch-hold)).

The latch has two holders: the controller, through this attribute, and the
cooling engine, through [`laser_latch_cooling`](#laser_latch_cooling). It
is locked while either holds:

- Both hold at probe, and both hold again after every final close of
  `/dev/glowforge`.
- A lock by either holder drives the latch locked, every time it is
  written. The cooling engine's lock is the controller's lock too.
- An unlock here is **refused with `EBUSY` while the cooling engine holds**,
  and then changes nothing. Otherwise it clears the controller's hold and
  unlocks the latch.
- The cooling engine's release clears its own hold and never unlocks the
  latch by itself.

So the latch goes from locked to unlocked only at an unlock written here
while the cooling engine does not hold, after the last lock of either
holder: no controller undoes the cooling engine's lock, and the engine's
release never reopens a latch a controller had unlocked before that lock.
FIRE is driven only while neither holds. The rules are a kernel-independent
policy, host-tested
([`tests/latch_holders_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/latch_holders_test.c)).

### laser_latch_cooling

Write, ASCII, 0-1

The cooling engine's lock of the laser latch: 1 = LOCK (the controller's
hold is locked with it), 0 = RELEASE (the engine's own hold only; the latch
stays locked until the controller unlocks it). Only `0` releases; any other
text locks and is refused with EINVAL, as for `laser_latch`. Its writer is forgectrl's
cooling engine, which locks at its fail tier and its dead-man checks and
writes the release on every tick on which no reason stands
([Cooling engine](cooling-engine.md#the-engines-latch-hold)). With forgectrl
stopped, a takeover drill that unlocks the latch writes the release right
before its unlock: the kernel catalog's fire and resume phases, and the bench
drills `fire_test.py` and `gate_a_kernel_drills.py`. The final close that
ended forgectrl's hold set this holder, and no engine runs to release it.
The rules are under [laser_latch](#laser_latch).

### laser_on

Read, ASCII, 0-1

Logical state of the gated LASER_ON output of the hardware safety AND-gate
(the line is active low; 1 = laser on).

### laser_on_sampled

Read, ASCII, 0-255

Number of samples in the last ~1 second window (255 samples, one every
~3.9 ms) in which the LASER_ON line read low. Updated once per window.

### laser_pgood

Read, ASCII, 0-1

Logical state of the laser supply's power-good line (active high; 1 = the
supply reports its outputs within spec). The supply drives the line high the
whole time it is healthy: it does not follow HV_ENABLE or emission, and it
reads 1 at idle, through an HV enable, and through a cut. It is a supply-fault
witness, not an emission witness.

### laser_pgood_sampled

Read, ASCII, 0-255

Number of samples in the last ~1 second window (255 samples) in which the
LASER_PGOOD line read good (high). 255 on a healthy supply. Updated once per
window.

### motor_lock

Read/Write, ASCII, 0-15

Sets axis lock. If the axis bit is set, that axis does not move when running
a program. This does not prevent the Z axis from moving when commanded by
`z_step`.
Bits: 0: X Axis, 1: Y1 Axis, 2: Y2 Axis, 3: Z Axis

A write is refused with EINVAL above 15, and when it locks one Y motor and
not the other: the two Y motors move one gantry, so they lock together or
not at all. A write is refused with EBUSY while a program is running or
starting. A fresh open of the pulse device keeps the lock
([Pulse feeder contract](pulse-feeder-contract.md#the-device-devglowforge)).
A read whose channel-0 transfer fails answers 0, the same as no axis
locked ([Safety functions](#safety-functions)).

A program streamed with a bit set counts that axis's steps and never makes
them (with bit 3 set, a print burns every line at one height). Each
controller sets the lock as its own page says:
[the grblHAL driver](grblhal-driver.md#the-lens-z) and
[the cloud client](cloud-mode.md#what-is-different-about-the-motion-path).

### position

Read, Binary, 32 bytes (little-endian)

Current axis position and program size and position.

| Bytes | Value |
|---|---|
| 00-03 | X position in steps |
| 04-07 | Y position in steps |
| 08-11 | Z position in steps |
| 12-15 | Program bytes processed (a 32-bit SDMA counter: wraps modulo 4 GiB under a long live stream) |
| 16-19 | Program size in bytes (a 64-bit host tally, saturates at 4 GiB under a long live stream) |
| 20-31 | Reserved: read as zero |

Under a live feed the two byte counters diverge past 4 GiB (one wraps, one
saturates). A controller that compares them for progress must track the wrap
itself, or use its own count of bytes written.

Position counters are not proof of physical motion: the step-stream drives
are open loop. The head accelerometer is the motion witness
([The accelerometer path](#the-accelerometer-path)).

### ramp_rate

Read/Write, ASCII, 10000-500000

Controlled acceleration/deceleration rate in Hz/s: how fast the step
frequency is ramped up or down during a controlled accel/decel (for example
`stop`, `resume`). Default is 125,000. A value outside the range is refused
with -ERANGE. The rate is kept in steps of 100 Hz/s, one step of frequency
per 10 ms update, so it reads back rounded down to a multiple of 100.
A deceleration falls to a 900 Hz floor and the run stops there at once; an
acceleration starts at that floor. `ramp_age_ms` reads how long ago the
last ramp ended (0 while one runs, 4294967295 when none has ended since the
module loaded). Independent of `step_freq`; the rate
is constant rather than scaling with the target speed. Cannot be changed
while a program is running or starting (returns -EBUSY).

### sdma_context

Read, ASCII, (formatted)

Dumps internal registers and status of the CNC SDMA context.

### state

Read, ASCII, CNC State

The current CNC state:

| State | Meaning |
|---|---|
| `idle` | The steppers and the 40 V rail are on, and no program is in progress. A run starts from here only |
| `running` | A program is in progress |
| `disabled` | Steppers are disabled, no program in progress. A run is refused here: `enable` first |
| `fault` | Stepper driver fault. Recoverable via `enable` once every non-ignored fault line has physically cleared |
| `underrun` | A run with `streaming` set (see `streaming`) ran out of pulse data while still running: a feeder let the pulse buffer run dry mid-run, or a controlled `stop`'s ramp outlasted the bytes left in a short queue. The stop is instantaneous (no deceleration), so steps can be skipped at speed and the reported position can no longer be trusted. New runs are refused until the underrun is acknowledged by writing "1" to `stop` or `halt`; a feeder treats this as an alarm and re-homes before it continues |

### step_freq

Read/Write, ASCII, 1000-200000

Step frequency in Hz. Default is 10,000. A value outside the range is
refused with -ERANGE. Immutable while running or
starting (-EBUSY); see
[Pulse feeder contract](pulse-feeder-contract.md#fixed-byte-density).

### x_decay

Read/Write, ASCII, 0-2

Sets the current decay mode for the X axis.
0: Slow (fast stop, slow response)
1: Mixed (decay pin Hi-Z)
2: Fast (fast response, slow stop)

Cannot be changed while a program is running or starting (returns -EBUSY).

### x_mode

Read/Write, ASCII, [1, 2, 4, 8, 16, 32]

Microstepping mode for the X axis. 1 = full steps. Cannot be changed while
a program is running or starting (returns -EBUSY).

### y_decay

Read/Write, ASCII, 0-2

Sets the current decay mode for the Y axis.
0: Slow (fast stop, slow response)
1: Mixed (decay pin Hi-Z)
2: Fast (fast response, slow stop)

Cannot be changed while a program is running or starting (returns -EBUSY).

### y_mode

Read/Write, ASCII, [1, 2, 4, 8, 16, 32]

Microstepping mode for the Y axis. 1 = full steps. Cannot be changed while
a program is running or starting (returns -EBUSY).

### z_step

Write, ASCII, 0-1

Moves the Z axis one step in the requested direction (direct GPIO pulse, not
via the pulse stream).
0: Negative, toward the bed
1: Positive, away from the bed

Taken in "idle", "disabled" and "underrun"; refused with EPERM while
running or in a fault. The state check and the pulse are one hold of the
lock that a run start commits under, so the pulse's GPIO writes never land
while the SDMA script runs.

## /sys/glowforge/head

The head board takes its register writes over an I2C bus it shares with
the head camera's sensor. While that camera starts or stops, the board now
and then takes a write and does not apply it: the bus reports no error and
the register keeps its old value (on the bench reference, about one write
in a hundred made at those moments). So every write to a writable head
attribute (`air_assist_pwm`, `measure_laser`, `uv_led`, `white_led`, and the
`z_*` and `purge_air` bits) is read back and written again, up to five
times 20 ms apart, until the register reads it; the module's safe state
writes the same way. A bit is compared on its own, so the group register's
other bits never fail it. A write that needed more than one try is logged
(`register 0x18 held 0x0 after 2 writes`); one that never held is logged
and the write fails with the bus's error, or `EIO` when the writes went
through.

The driver binds to a laser head of generation 2 or later. Register 0 is
the head's ID word: the low byte 0x4c marks a laser head, the high byte is
its generation (0x044c on the bench reference; 0x034c and 0x104c are heads
of generation 3 and 16). The probe logs both (`head connected: id 0x044c,
generation 4`). From generation 2 on the lens's step mode is register 0x06
bit 3 ([z_mode](#z_mode)), which every ForgeFIRM lens move writes first. A
head of generation 0 or 1 has a fixed step mode, so ForgeFIRM's full-step
lens moves, which count two half-steps each, would travel half as far as
they count: the probe refuses it (`head generation 1 is not supported (id
0x014c)`). Any other word is no head (`head not detected`).

### accel_irq

Read, ASCII, 0-1

Indicates if the head accelerometer set its IRQ.

### air_assist_pwm

Read/Write, ASCII, 0-1023

Air assist fan PWM duty. 0: Off, 1023: Full speed. The factory firmware
never sets this below 204, so the fan is never off.

### air_assist_tach

Read, ASCII, 0-65535

Period between tach pulses, in microseconds, as the head's 16-bit register
holds it (0 when no pulse has arrived).
The RPM conversion is on
[Sensors](../machine/sensors.md).

### beam_baseline

Read, ASCII, 0-65535

The beam detector's own baseline, as the head computes it (register 0x2e).
It follows `beam_detect_analog` at rest: 1825 against 1834 on the bench
reference. The sensors logger records it every beat
([Logging](logging.md#the-sensors-logger)).

### beam_coeffs

Read, ASCII, five 4-digit hex values

The beam detector's five coefficients as the head holds them (registers
0x22, 0x24, 0x26, 0x28, 0x2a), in that order. The module never writes them.
The head keeps the values it last held until it loses power, so they read
the head firmware's own defaults once the machine has been powered off,
and whatever an earlier writer left until then
([Sensors](../machine/sensors.md#beam-detect-inside-the-head-mcu)).

### beam_detect_analog

Read, ASCII, 0-65535

Analog output from the beam detector (register 0x16). What the value means
depends on the head's firmware; the head firmware every factory release from
1.12.1 on installs reports a mean with 2048 for no signal
([Sensors](../machine/sensors.md#beam-detect-inside-the-head-mcu)).
forgectrl uses it as the live emission witness, the dose-curve recorder
samples it ([forgectrl](forgectrl.md#the-dose-curve-recorder)), and the
sensors logger records it every beat.

### beam_detect_digital

Read, ASCII, 0-1

Digital output from the beam detector: the head's flag register, bit 2, an
input pin fed by a comparator outside the head MCU.

### beam_samples

Read, ASCII, 0-65535

How many samples the head averaged into the last `beam_detect_analog` value
(register 0x2c): 5 to 6 on the bench reference. Zero means the head's
converter is not sampling.

### flags

Read, ASCII, 0-255

The head's flag register (0x05), whole: bit 0 the hall sensor, bit 1 the
accelerometer's interrupt line, bit 2 the beam comparator, bit 3 an input
whose function is not known (it reads 1 on the bench reference), bit 7 the
beam detector's own verdict. The sensors logger records it every beat.

### hall_sensor

Read, ASCII, 0-1

The lens position sensor's bit, raw, as the head reports it.
0: The lens carriage is over the sensor (home)
1: It is not

Home reads 0 from an edge partway up the lens's travel to the top stop. Where
that edge sits differs from head to head, and it is the one per-head number
for Z. The Glowforge service's "hunt" program steps the lens 4 full steps down
from the edge; that point is its zero, and its prints count full steps up from
there. The lens, its travel, and how the edge is referenced are on
[The motion hardware](../machine/motion-hardware.md#the-lens-and-its-travel).

### measure_laser

Read/Write, ASCII, 0-1023

Measurement laser PWM. 0: Off, >0: On. Any value above 0 turns the head
measurement laser on.

### purge_air

Read/Write, ASCII, 0-1

Turns the purge air fan on or off. 0: off, 1: on. This fan purges smoke from
the lens cavity.

### purge_air_current

Read, ASCII, 0-1023

The current being drawn by the purge fan. The meaning of the values is not
characterized. Observed values are 1 when off and 628 when on.

### safe

Write, ASCII, 1

Puts the head in its safe state: the measuring laser and the UV LED off,
the lens driver disabled at its low current (`z_enable` and `z_current` 1);
the air assist, the purge fan and the white LED are left as they are. Each
step is written and read back as every head write is; the write fails with
the first step's error that did not hold, after every step was tried.
forgectrl writes it at every controller exit, since a controller's exit is
no close of the pulse device under forgectrl's broker
([forgectrl](forgectrl.md#mode-supervision)). The dead man's switch,
the module's load and every shutdown take the same steps. Once a halt, a
power-off or a reboot has made the head safe, a write to `uv_led`,
`measure_laser`, `z_enable`, `z_current` or `z_mode` fails with ESHUTDOWN;
`safe` still takes its steps, so a step the shutdown could not make hold is
tried again.

### uv_led

Read/Write, ASCII, 0-1023

Head UV illumination LED PWM. 0 = Off, 1023 = 100 %.

### white_led

Read/Write, ASCII, 0-1023

Head white illumination LED PWM. 0 = Off, 1023 = 100 %.

### z_current

Read/Write, ASCII, 0-1

Z stepper drive current. 0: high, 1: low. The lens rises only at the high
current; the low current is a hold current, at which the motor stalls two
steps into a move up at the service's rate. Set 0 before a Z move and 1
after.

### z_enable

Read/Write, ASCII, 0-1

Enable or disable the Z driver. 0: enabled, 1: disabled.

### z_mode

Read/Write, ASCII, 0-1

Z axis microstepping. 0: Full, 1: 2 (half-step). The service's pulse headers
carry `ZSmd` 0, so its Z steps are full steps; ForgeFIRM's own lens moves use
half-steps, about 0.34 mm each.

## /sys/glowforge/pic

The PIC (a PIC16F1713) converts its analog inputs in a free-running loop,
about 25 µs a channel, and a read returns the last conversion of that
channel, at most one loop (about 0.35 ms) old; a read never triggers a
conversion. What a conversion counts depends on the SoC's load at that
moment: the PIC converts against its own supply while the sensor dividers
hang on the board's reference, and the CPU's idle-to-busy step moves the
count by about 6 on the coolant thermistors (both regimes tight). A reader
that wakes and reads at once gets an idle-regime value; one that has been
busy gets the other. So the module keeps the CPU busy for `pic_settle_us`
microseconds before every transaction, longer than one PIC loop: a module
parameter, 500 by default, that root may write at run time (mode 0644). A
write of more than 2000 is taken as 2000 as it lands; text that is no
decimal count is refused with EINVAL and a count past 32 bits with ERANGE,
and neither changes anything; and the PIC's
probe holds the value it finds the same way, so
`/sys/module/glowforge/parameters/pic_settle_us` always reads back the
settle in use. The next transaction takes a new value. The bound keeps the settle short against the bus lock that every PIC
reader waits on while it runs. With the settle, the value read was
converted under the same load whoever the reader is and whatever it was
doing: the cooling engine, `/status`, a diagnostic and a bench sampler read
the same value. Zero turns it off. The
settle does not hold off every load: on the bench reference a lid camera
stream moves both coolant thermistors about 5.5 counts colder, alike on both
within 0.3, and two busy loops move them 1 and 3 counts. Its measured gain is
the noise: with it a coolant channel's one-second mean at the full read rate
wanders about 0.09 counts, without it about 0.19.

### The sampler

A kernel thread reads every PIC register in one transaction (register 0
to the last, `pic_settle_us` included) `pic_sampler_hz` times a second: a
module parameter, 50 by default, fixed at load, 0 for no sampler, more than 200
taken as 200 (`/sys/module/glowforge/parameters/pic_sampler_hz` reads back
the rate in use). It keeps the newest read and, for each analog input
(`water_temp_1`, `water_temp_2`, `tec_temp`, `pwr_temp`, `lid_ir_1` to
`lid_ir_4`, `hv_current`, `hv_voltage`), rolling one-second and ten-second
windows. Every input of one read is converted within the same transaction,
and a reader takes the mean of many reads instead of one read of its own.
On the bench reference one transaction takes about 1.4 ms, 0.5 ms of it the
settle, so the default rate keeps the CPU busy about 25 ms a second for the
settles and holds the PIC for about 70 ms a second in all; the thread itself
measures about 2.9 percent of the core. A single coolant read wanders about
2 counts, and the one-second mean of 50 reads about 0.3 to 0.5 with the
loop's own drift in it. `water_temp_2` reads about 0.7 counts lower inside
the full transaction than read alone, a constant. The thread runs at normal priority on an absolute grid (20 ms
at the default rate), and after an overrun the grid restarts from the
moment it notices.

A read counts only when register 0 holds the PIC's ID word, the one the
probe latched (see [id](#id)): a PIC that is reset or absent reads as all
zeros or all ones with no bus error, so a read without the ID is counted as
an error. After an error,
or a gap of more than two periods since the last good read (a stall, an
overrun), both windows start over, so the one-second and ten-second means
hold one unbroken run of reads and never an old run with a new read on its
end; the read counts in `means` say how many each window holds. A read's
time is taken as the read starts, before its transfer, and the gap is
measured from one read's start to the next. The age `means` reports and the
time in `snapshot` therefore include the transfer: a read is reported at
least as old as it is, never newer.

`means` and `snapshot` report what it holds. Both refuse with `ENODATA`
while the sampler is off or its newest read is older than one second (two
periods, at a rate under 2 Hz), so a reader cannot take stale values for
current ones. Every other attribute reads the PIC itself. A single
register's attribute reads register 0 in the same transfer, and fails with
`EIO` when register 0 does not hold the PIC's ID, so a reset, absent or
out-of-step PIC never reads as a value. Every read the module sends carries a
value of zero.

A read without the ID starts a run of failed reads, and the kernel log says
so once a run, as a warning: "stopped answering". The thread then recovers
the PIC at once, or a second after the last recovery if one ran less than a
second ago; then at most once a second, so a PIC that is gone costs one
recovery a second. While reads fail, the recovery is a resync
([The PIC across a reboot](#the-pic-across-a-reboot)), logged as "back in
step" when it works and as "not back in step" the first time in a run it does
not. Once reads are good again without a resync, the recovery writes every
output again and the log says "answering again": whatever kept the PIC from
answering, a reset of its own or a write it took out of step, may have
changed them. Either way the run ends there. The failed reads are counted in
[`errors`](#errors), which stays readable when `means` refuses. With no
sampler (`pic_sampler_hz=0`) nothing recovers the PIC after probe.

### The PIC across a reboot

A transfer that a warm reboot cuts part way through leaves the PIC out of
step ([Buses and the serial console](../machine/buses.md) says why): it
takes a later byte of every frame as its command, and every read answers
without the ID. Two things keep that from stopping a machine:

- **Shutdown.** At a halt, a power-off, or a reboot, `reboot -f` included,
  the driver stops the sampler, then takes the PIC's lock, writes every
  output zero (the stepper current DACs, the lid lamp, the button LEDs) and
  closes the bus in that one hold of the lock: the transfer under way
  finishes, nothing lands between the zero and the close, and every later
  transfer is refused with `ESHUTDOWN` (an attribute's, the LED trigger's,
  a controller's current write), so the reset that follows cuts nothing.
  The PIC keeps its power across a warm reboot, so the lid lamp and the
  button LEDs stay dark until they are written again after the next boot,
  and the probe writes the stepper currents' own values. The stepper
  driver's engine has stopped before then, whichever driver shuts down
  first ([Fail-safe behavior](#fail-safe-behavior)). An emergency restart
  (SysRq `b`) and the reboot at the end of a panic run no shutdown.
- **Resync.** A probe that reads no ID, and the sampler while its reads fail,
  resync the PIC with zero bytes only, built in the transfer buffer whatever
  it held. A zero byte is a read of register 0 in any phase, so nothing sent
  is a write; a write the PIC was already part way through completes with
  zero bytes, so its value is at most the low byte it had already taken.
  Nine zero bytes show the phase, by
  where two whole replies of one ID word (its low byte, then 0x4d) land in
  what comes back: 0 in step, 1 or 2 bytes out; once the probe has latched
  an ID, only that word shows a phase. That many zero bytes more complete
  the PIC's transaction, and a read of register 0 in step must then return
  the word the phase showed in both frames. A resync during the probe
  latches that word as the PIC's ID. A reply that shows no phase sends nothing more; two
  tries, then the resync gives up, and the outputs get no write. Once the
  ID reads, every output is written again with the last value the driver
  sent, under the same hold of the lock, so nothing lands in between: the
  stepper currents (33 and 5 from the probe on, until a controller writes
  its own) and the LEDs (off until written). A write counts as sent once
  the bus takes it, even if its transfer then fails, since part of it may
  have landed. A resync that had to send padding bytes is counted in
  [`resyncs`](#resyncs). A probe the resync does not bring back fails, and
  the machine has no `/sys/glowforge/pic` that boot.

The resync and the sampler's decisions are host-tested
([`tests/pic_stats_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/pic_stats_test.c)).

### button_led_1, button_led_2, button_led_3

Read/Write, ASCII, 0-1023 (0 = OFF, 1023 = FULL)

Red (1), Green (2), and Blue (3) LEDs in the big button. These are not
intended to be set directly. Set them through the
`/sys/class/leds/button_led_X` interface instead ([LEDs](#leds)).

### errors

Read, ASCII, a count

The [sampler](#the-sampler)'s failed reads since probe, the `errors` of the
`means` header, readable whatever the age of the newest read, so a PIC that
has stopped answering can be told from one that is not sampled. 0 with no
sampler. Reading it touches no bus.

### hv_current

Read, ASCII, 0-1023

HV current. The exact meaning of this value is not characterized. It is the
only live HV telemetry; the sensors logger records it every beat and sums
it over the lit seconds of each job
([Logging](logging.md#the-sensors-logger)).

### hv_voltage

Read, ASCII, 0-1023

HV voltage. Every power supply examined ties the input of this A/D to
ground.

### id

Read, ASCII (19795 on the bench reference)

The PIC's ID word, register 0, read live. The word is a constant of the
PIC's firmware build: the high byte is `M` (0x4d) in every build and the low
byte names the build (0x53 on the bench reference; 0xac, 19884 in all, on a
newer Basic).

The probe takes the word register 0 shows in both frames of one transfer,
or, when that read is out of step, the word a resync brings back in step
([The PIC across a reboot](#the-pic-across-a-reboot)), provided its high
byte is 0x4d and its low byte is neither 0x00 nor 0x4d. A PIC one byte out
of step reads its low byte as the high byte, over a zero filler byte
(`5300` on the bench reference), so a word ending in 0x00 could be an out of
step PIC whose low byte is 0x4d; and a low byte of 0x4d would match two
phases. The probe logs the word (`found device, ID=4d53`)
and latches it; from then on a reply counts only with that word, so a PIC
that answers any other word after the probe reads as lost. A PIC that shows
no such word fails the probe.

### lid_ir_1, lid_ir_2, lid_ir_3, lid_ir_4

Read, ASCII, 0-1023

Output of the four IR sensors on the lid. The cooling engine's fire watch
reads them ([Cooling engine](cooling-engine.md#the-fire-watch)).

### lid_led

Read/Write, ASCII, 0-1023 (0 = OFF, 1023 = FULL)

Lid LEDs, the raw register. forgectrl writes it directly for the lid
lamp's idle level and a capture's working level; the cloud client sets the
lamp through the `/sys/class/leds/lid_led` interface, whose fade and gamma
sit in front of this register ([LEDs](#leds),
[The video pipeline](video-pipeline.md#lighting)).

### means

Read, ASCII, varies

The [sampler](#the-sampler)'s statistics. The first line is
`hz <rate> age_ms <age of the newest read, from its start> reads <total> errors <total>`;
then one line per analog input:

```
<name> <mean 1 s> <mean 10 s> <min 1 s> <max 1 s> <reads in 1 s> <reads in 10 s>
```

The means are raw counts to three decimals; the minimum and maximum are raw
counts; a window not yet full, or started over after an error or a gap,
reports the reads it holds. `ENODATA` on the sampler's freshness rule
([The sampler](#the-sampler)).

### pwr_temp

Read, ASCII, 0-1023

Power supply temperature, as a raw count. The conversion is a best guess
and unverified; the value is published as a raw count. See
[Sensors](../machine/sensors.md).

### resyncs

Read, ASCII, a count

The resyncs since probe that brought the PIC back in step with padding
bytes, at the probe or by the sampler
([The PIC across a reboot](#the-pic-across-a-reboot)). A PIC found in step
by a resync is not counted. Reading it touches no bus.

### snapshot

Read, Binary, 42 bytes

The [sampler](#the-sampler)'s newest read: a little-endian signed 64-bit
`CLOCK_MONOTONIC` time of the read's start in nanoseconds, then every register
from register 0 up, as little-endian 16-bit values. `ENODATA` on the same
rule as `means`.

### tec_temp

Read, ASCII, 0-1023

Thermoelectric cooler temperature input, a raw count. What it reads is on
[Sensors](../machine/sensors.md#power-supply-and-tec-temperatures-picpwr_temp-pictec_temp).

### water_temp_1

Read, ASCII, 0-1023

Water temperature, downstream of the heater. The conversion (the factory
beta-equation NTC formula, with reference points) is on
[Sensors](../machine/sensors.md).

### water_temp_2

Read, ASCII, 0-1023

Water temperature, upstream of the heater. Same conversion.

### x_step_current

Read/Write, ASCII, 0-1023 (a 10-bit DAC value; the module refuses more)

X stepper drive current. 0 = minimum. The factory runs 135, 33 at hold.

### y_step_current

Read/Write, ASCII, 0-1023 (a 10-bit DAC value; the module refuses more)

Y stepper drive current. 0 = minimum; the Y DAC scale differs from X by
design. The factory runs 22, 5 at hold.

## /sys/glowforge/sound

The speaker. PWM3 drives the board's amplifier as an 8-bit DAC, and SPKR_EN
(GPIO5_IO04, high for on) is the amplifier's enable. The driver takes
samples from one writer on `/dev/glowforge_sound` and moves them into the
PWM's four-sample FIFO from the PWM's own FIFO interrupt, which comes
while two or more slots are empty. Each sample plays for eight PWM
periods. The driver uses no timer and no SDMA channel: the pulse ring stays
the SDMA's only client.

A sample is one unsigned byte, mono, with 128 as silence. The device plays
`rate` samples a second and converts nothing: a writer makes its samples
at that rate. The rate is the PWM's clock over `prescale`, 256 counts a
period and eight periods a sample: 16113 a second on the bench reference
at the default divider of 2 (a 66 MHz clock).

### A sound and a run never play together

The gate between them is in the stepper driver's data, under the lock a
run commits under:

- **A sound starts only while no run plays.** A write that would start a
  sound is refused with `EBUSY` while the engine's state is `running` or a
  run start is under way, and nothing is queued. The sound's hardware
  starts inside the same hold of the lock as that answer, so no run can
  commit between the two.
- **A run start silences a playing sound.** The commit of a run stops the
  PWM, turns the amplifier off and drops what is queued, before the
  engine's timer starts. A run never waits for a sound. `cuts` counts
  these.
- **The stepper driver's remove silences a playing sound**, and no sound
  starts after it. A sound plays only under a probed stepper driver:
  without one a write is refused with `ENODEV`.

A single lens step (`cnc/z_step`) is not a run and silences nothing.

The rules are host-tested
([`tests/sound_test.c`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/sound_test.c)),
and a lint holds the calls where the rules need them: the silence straight
before the commit goes to the running state, and the start and the end
each in one hold of the lock
([`tests/start_lint.pl`](https://github.com/openglow-org/kernel-module-glowforge/blob/master/tests/start_lint.pl)).

### The sound device

`/dev/glowforge_sound` takes one open at a time; a second is refused with
`EBUSY`.

- **write** queues samples and starts the sound if none plays. The queue
  holds 16384 samples. A write blocks while the queue is full; on a
  non-blocking file it returns `EAGAIN` instead. `EBUSY`: a run plays or
  is starting, or the sound was silenced or stopped during this write with
  none of it queued (with some queued, the write returns that count).
- **fsync** returns when the sound has ended.
- **close** leaves the sound to play out what is queued.

A sound opens with a lead: `lead_ms` of silence played with the amplifier
off, so the output settles unheard. The amplifier comes on when the lead is
spent, and `settle_ms` more of silence follows, because the amplifier
passes no sound for a moment after its enable: on the bench reference a
sound with no settle loses its beginning. The writer's first sample plays
after both. When the queue runs empty the PWM holds its last sample;
20 to 30 ms later, if nothing more was written, the amplifier goes off and the
PWM stops. A writer that comes back before then plays on with no
gap in the amplifier's enable. A writer ends its sound on 128.

The driver's shutdown hook (halt, power-off, reboot) stops the sound and
turns the amplifier off.

### cuts

Sounds a run start silenced since module load.

### lead_ms

The silent lead ahead of the amplifier's enable, in milliseconds: 0 to 500,
50 at load. A write while a sound plays is refused with `EBUSY`.

### playing

1 while a sound plays, from its start until the amplifier goes off after its last
sample; 0 otherwise.

### prescale

The PWM's clock divider: 1 to 4, 2 at load. It sets the carrier and with
it `rate`: on the bench reference 1 gives 32226 samples a second, 2 gives
16113 and 4 gives 8056. A write while a sound plays is refused with
`EBUSY`.

### rate

Samples a second the device plays, at the `prescale` in force.

### settle_ms

The silence between the amplifier's enable and the writer's first sample,
in milliseconds: 0 to 500, 150 at load. A write while a sound plays is
refused with `EBUSY`.

### starved

Times the FIFO interrupt found the FIFO empty with more samples queued,
since module load. Each is a moment the PWM held one sample longer than
its time: the interrupt was served late.

### stop

Any write stops the sound now and drops what is queued. A write in
progress is answered `EBUSY`.

## /sys/glowforge/thermal

In service forgectrl is the only writer of this group: the cooling engine,
and the coolant flow watch, which borrows the heater when an owner turns it
on ([Cooling engine](cooling-engine.md#coolant-flow)). The one exception is
a controller's own fallback, once, when the engine's verdict goes stale
with the laser armed: both controllers write the run duties to
`exhaust_pwm` and `intake_pwm` (and the head's `air_assist_pwm`)
themselves, the writes no engine is left to make, and the cloud client
writes `heater_pwm` 0 with them. Bench tools write
the heater for their drills: `critical_tier_drill.py` (it turns the flow
watch off for its run), and `offset_probe.py` and the dead-man drill of
`platform_drills.py`, with forgectrl stopped
([The bench](../../developers/bench.md)).

### exhaust_pwm

Read/Write, ASCII, 0-65535

Exhaust fan PWM duty. 0: Off, 65535: Full speed. A read returns the duty in
force, the last one the PWM took; a write the PWM refuses fails with the PWM's
error and changes nothing.

### heater_pwm

Read/Write, ASCII, 0-65535

Water heater PWM duty. 0: Off, 65535: Full power. The heater sits in the
coolant loop between the two water temperature sensors, so heat it puts in
shows up as a difference between them. The cooling engine's warm-up hold and,
when an owner turns it on, its coolant flow watch use it.

**A write above zero holds only for a lease.** The lease is
`heater_lease_ms` milliseconds from the write: a module parameter, 5000 by
default, held to 2000 to 60000 (the least is two of a writer's one-second
periods), fixed at load (mode 0444, under
`/sys/module/glowforge/parameters/`, where it reads back the lease in use,
not a value given out of range). A writer keeps the heater on by
writing it again within the lease, and keeps doing so. When the writes stop
(the writer died, hung, or forgot), the module turns the heater off within
one heater PWM period (10 ms) of the lease's end, and logs
`heater: no write within its N ms lease; heater off (lapse K)`. A write of 0
needs no lease. A read returns the duty in force, 0 once a lease has run
out. The cooling engine, the flow watch, and the bench tools that drive the
heater each write their duty again every second
([Cooling engine](cooling-engine.md#low-temperature-the-floor-and-the-warm-up-hold)).

### heater_lapses

Read, ASCII, 32-bit

How many heater leases have run out with the heater on since the module
loaded ([`heater_pwm`](#heater_pwm)).

### intake_pwm

Read/Write, ASCII, 0-65535

Intake fans PWM duty. 0: Off, 65535: Full power. This controls the output
for both intake fans. A read returns the duty in force, the last one the PWM
took; a write the PWM refuses fails with the PWM's error and changes nothing.

### tach_exhaust

Read, ASCII, 64-bit

Period between exhaust fan tach pulses, in nanoseconds: under 100,000,000,
or 0 when the last pulse or the last period is that long (a fan under 10
pulses a second, or stopped). The same holds for both intake tachs. The RPM conversion
is on [Sensors](../machine/sensors.md).

### tach_intake_1

Read, ASCII, 64-bit

Period between intake fan 1 tach pulses, in nanoseconds.

### tach_intake_2

Read, ASCII, 64-bit

Period between intake fan 2 tach pulses, in nanoseconds.

### tec_lapses

Read, ASCII, 32-bit

How many TEC leases have run out with the TEC on since the module loaded
([`tec_on`](#tec_on)).

### tec_on

Read/Write, ASCII, 0-1

Turns the thermoelectric cooler on or off. 0: off, 1: on. Pro machines
only. Basic and Plus have no TEC fitted, and writing here does nothing on
those. The output has no readback; a read returns the level the SoC drives.

**A write of 1 holds only for a lease**, the heater's
(`heater_lease_ms`, [`heater_pwm`](#heater_pwm)). A writer keeps the TEC on
by writing 1 again within the lease. When the writes stop, the heater's PWM
timer turns the TEC off within one heater PWM period (10 ms) of the lease's
end, and the module logs `TEC: no write within its N ms lease; TEC off
(lapse K)`. A write of 0 needs no lease. The cooling engine writes the TEC
every second; a bench tool that holds it on longer than the lease writes it
again within it. Once a halt, a power-off or a reboot has begun, a write of
1 is refused with ESHUTDOWN and a write of 0 is taken: the shutdown stops
the timer that ends a lease.

### water_pump_on

Read/Write, ASCII, 0-1

Turns the water pump on or off. 0: off, 1: on.

## LEDs

### /sys/class/leds/button_led_X, /sys/class/leds/lid_led

Interface to control the button LEDs and the lid LEDs, driven by the
`ledtrig_smooth` trigger. It carries four attributes:

- `target` (0 to 255): the brightness to settle on. The LED eases there from
  wherever it currently sits, and the target may be moved again mid-fade.
  A fade ends once it is within a sixteenth of a count of its target, and
  the LED then stands on the target: `target` reads back the level that was
  written, whatever path the fade took to it, and while the LED pulses too.
- `speed` (1 to 160): how fast the LED closes on its target. Defaults to 64.
- `pulse_on`, `pulse_off` (milliseconds): raise both above zero and the LED
  swings between its target and zero brightness on its own. `pulse_on` is
  how long it aims at the target before it turns toward 0, `pulse_off` how
  long before it climbs back. Each is rounded down internally to a whole
  multiple of the trigger's 20 ms step. The fade is the same in both
  directions and scales with the target, so LEDs pulsed together with the
  same periods and speed keep the proportions of their targets through the
  whole swing: a color on the button's three channels breathes as that
  color. A slow `speed` under a short period turns the LED back before it
  arrives: at speed 12 with 1800 ms each way, a target of 255 swings
  between about 52 and 202.

### /sys/class/leds/camera_mux_oe

This controls the output enable of the camera multiplexer. Set `brightness`
to 255. A value of 0 shuts the output off. There is no reason to ever shut
the output off.

## The accelerometer path

The head carries an ST LIS2HH12 accelerometer on I²C. It binds to the
mainline `st_accel` IIO driver, not to `glowforge.ko`; the module exposes
only its IRQ flag as `head/accel_irq`. forgectrl reads it in two ways: the
motion-liveness probe reads the part through `st_accel` in unarmed sessions
to prove that a commanded move physically happened
([forgectrl](forgectrl.md#mode-supervision)), and the crash watch arms the
part's two on-chip interrupt generators over i2c-dev while `st_accel` stays
bound ([Cooling engine](cooling-engine.md#the-fire-watch)). Position
counters are never accepted as proof of motion; the accelerometer is.
