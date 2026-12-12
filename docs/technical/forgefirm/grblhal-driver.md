---
title: The grblHAL driver
---

# The grblHAL driver

`grblHAL-glowforge` is the controller of GRBL mode: a
[grblHAL](https://github.com/grblHAL) driver for the stock Glowforge
(Basic, Plus, and Pro) control board, the factory NXP i.MX6 SOM running
Linux. This page describes how the driver turns G-code into pulse bytes,
how it drives the laser, how a job is armed, and how it handles the lid,
the button, faults, and the cooling verdict.

- The operator's view of GRBL mode is [GRBL mode](../../usage/grbl-mode.md);
  sender setup is [LightBurn](../../usage/lightburn.md).
- The pulse-byte layout and the playback engine are
  [The step engine](../machine/step-engine.md).
- The laser hardware, the PWM, and the thresholds are
  [The laser](../machine/laser.md).
- The geometry, the speeds, and the limits are
  [The motion hardware](../machine/motion-hardware.md).
- Building the driver is [Build](../../developers/building.md).

## Architecture

The grblHAL core (the project's fork, a git submodule at `src/grbl`; its
changes are listed in the fork's `FORK-CHANGES.md`) runs as a Linux
userspace process. Steps are not fired from a GPIO ISR. The driver streams
**pulse bytes** (one byte per machine tick) into the kernel module's
SDMA + EPIT playback engine (`glowforge.ko`, `/dev/glowforge`), the same
jitter-free hardware step generator the factory firmware uses, fed live
from grblHAL's planner instead of from a cloud-generated file.

Four threads carry the work:

- **grbl protocol thread**: the parser, planner, and protocol loop. Grbl 1.1
  protocol over raw TCP (`-p 23`, compatible with LightBurn, UGS, and gSender)
  or stdio. Over TCP a telnet client's option negotiation (IAC sequences)
  is dropped with no reply (a subnegotiation up to its end or 64 bytes,
  whichever comes first; a stop byte inside a sequence goes with it, and
  the next one lands), and so is `^F` (0x06), which on stdio asks for
  the exit. A refused `$` command's error is not held against the next
  G-code line; a refused G-code line's is, until an empty line.
- **stepper producer thread** (`SCHED_FIFO`): replaces a hardware step
  timer. It runs the core's stepper interrupt callback against a virtual
  step clock (1000 x the machine tick), wall-clock paced, and maps each step
  event onto the pulse-byte grid.
- **shipper thread** (`SCHED_FIFO`): writes due bytes to `/dev/glowforge`
  with a bounded queue (default 200 ms, which is also the feed-hold latency).
  It owns the kernel run/stop/streaming/underrun state machine and finds when
  the PIC hold currents are owed; the PIC writes themselves (the run currents
  at a start, the hold currents once the kernel idles) are the protocol
  thread's, so no real-time thread waits on the PIC. The hold drop is owed
  after a stream fault's reset too, once the kernel idles. It builds each
  chunk under the engine's lock and writes it with the lock released, so a
  write that blocks never holds the producer. At the controller's exit the
  latch is locked first, and a kernel that still plays the last of a
  stream is then waited for (2 s at most), dark, rather than halted.
- **cooling reporter thread**: reports the job state to the forgectrl
  cooling engine at 1 Hz ([Cooling engine](cooling-engine.md)).

The machine constants (steps/mm, maximum rates, accelerations) are measured
from the factory machine and its pulse streams. Their sources are noted in
[`src/boards/glowforge.h`](https://github.com/openglow-org/grblHAL-glowforge/blob/main/src/boards/glowforge.h);
the values are on [The motion hardware](../machine/motion-hardware.md).

### The XY scale

The X and Y microstep mode is one number in the shared config,
`xy_microsteps` (8, 16 or 32; unset reads as 32, and 8 is the factory's), read once at
the driver's start. Three things are derived from it and never typed:

| Mode | `$100`/`$101` (steps/mm) | Machine tick (Hz) | Kernel stop ramp (Hz/s) |
|---|---|---|---|
| 8 | 53.333 | 28160 | 125000 |
| 16 | 106.667 | 56320 | 250000 |
| 32 | 213.333 | 112640 | 500000 |

The tick scales with the mode so the ticks per step, and with them the
top speed, stay the same. The stop ramp is Hz per second of tick
frequency, so it scales with the tick in force to keep a controlled stop
over the same distance. `$100`/`$101` are re-asserted from the mode on
every settings dispatch, in RAM only: a `$100` typed by a sender is
overwritten on the spot. `$110`/`$111` are held under the feed the
tick carries (one step per tick per axis), which only bites when the bench
lowers the tick with `GFSINK_RATE`. These are pinned the same way:

| Setting | Pinned to | Why |
|---|---|---|
| `$102` | the lens screw's half-steps per millimeter | a typed value would move the Z envelope off the head |
| `$32` | 1 (laser mode) | laser mode is the machine's, not a sender's choice |
| `$63` | 3: the laser off in a hold (bit 0), the laser state restored on resume (bit 1), the laser not held at its floor (bit 2 clear) | a held job's laser is off whatever a sender typed. The window's grace counts in a hold whatever the laser reads ([The armed window](#the-armed-window)), so neither a laser left at its floor nor a sender's spindle-stop override (`0x9E`), which turns the laser state back on in a hold, keeps the window open past it. With bit 1 clear a resumed job would run dark past its buffered blocks |
| `$34` | 0 (the laser's off value) | the core turns the laser off between blocks at 0, and the driver judges fire against `$34`, so any other value would read that off as fire |
| `$22` | the homing cycle's bits off (enable, single-axis commands, homing at start, set origin, manual, override locks); the word's other bits stay the sender's | the core's cycle drives an axis one and a half times its travel toward a switch the machine does not have, so it never runs ([Homing](homing.md#the-homing-methods) says what `$H` and the axis forms answer) |
| `$341` | 4 (ignore `M6`) | a laser has no tool to change. Under the default mode (0) an `M6` parks the job in Tool Change with the laser state on. Tool Change is not a hold, so the core leaves the laser state on there and the sender's cycle start resumes the job, and a lit job's armed window would stay open for as long as it sat parked. Modes 1 to 3 run the core's tool change, which turns the laser off and moves the lens to its home position. `M6` is accepted, and its tool number is taken at once |
| `$673` | 0 (no coolant on-delay) | `M8` and `M9` drive the fan profile here ([The cooling engine](cooling-engine.md#what-the-fans-do-and-when)), so a delay serves nothing. A hold's resume would wait it out in the hold, after the laser is restored and before the cycle starts, and a grace that ran out in that wait would close the window under the resume, which would then run on dark |
| `$394`, `$539` | 0 (no laser on or off delay) | in laser mode an `M3`, `M4` or `M5` that changes the laser's state drains the planner and waits the delay at rest, where the armed window's grace runs down ([The armed window](#the-armed-window)). A wait that runs the grace out closes the window, and after an `M3` the job runs on dark with no alarm |
| `$60` | bit 0 on (the overrides back to 100 % at `M2` and `M30`); bit 1 (back to `G54`) stays the sender's | a power override raised in one job would otherwise light the next one at that level |
| `$9` | bit 0 on (the laser output enabled); the other bits do nothing here | with bit 0 clear, a restarted controller fires nothing on any lit move |
| `$130`, `$131` | the board's travel, 495 and 279 mm | nothing else holds them to the machine, and they set the far edges where the bed is not measured ([Homing](homing.md#the-far-edges)). The core drops an axis's homed bit, and with it the bed limit, when its travel changes, so a write of another value is answered before the core stores it |
| `$44`-`$46` | the core's defaults (`$44=4`, `$45=3`, `$46=0`) | the core keeps an axis homed only while a homing cycle names it, so a typed `$44` would drop the Z homed bit that the lens hold rests on; the driver's `$H` never runs them ([Homing handover](#homing-handover)) |

A `$` write to a setting in this table answers `ok` and is put back, and the
sender reads a line that names the setting first, for example
`[MSG:Warning: $32 is set by the machine here: the write did not take]`. A
write of `$130` or `$131` is answered the same way before the core stores
it, so the axis keeps its homed bit. `$35` is
loaded at every arm (and by `M102`), not on a write: a `$35` a sender types
reads back in `$$` until then ([Laser control](#laser-control)).

A `$` write is answered from the settings' RAM copy, and the settings file
is written later, at Idle, one block in one write and one sync. A block the
file does not take is retried at the next pass, and the fifth failed sync
is reported as `[MSG:Warning: Settings write failed!]` and gives up the pending
writes: the values hold in RAM until the controller restarts.

**The rates and accelerations are bounded.** `$110`-`$112` are held at
most at the board's values (12000, 12000 and 300 mm/min) and `$120`-`$122`
at least at half of theirs (350, 295 and 25 mm/s²). A `$` write past a
bound is refused before it is stored, with `error:52` and a line that
names the bound (`$120 takes 350 mm/s^2 or more`); a value that reaches
the settings another way (a value already stored, or one a `$` line
writes under another form of the setting's number, such as `$0120=` or
`$120.0=`, which the core stores as `$120` and answers `ok`) is held at the
bound at the controller's start and on every settings write, in RAM as the
pins above. A stop lasts the speed over the acceleration, and the cooling
pause's first deceleration runs lit ([The cooling client](#the-cooling-client)),
so the bounds hold the longest such stop to Y's at its floor, 200 mm/s over
295 mm/s², 0.68 s.

**A G-code line writes no setting.** grblHAL's `G65 P1 Q<n>` reads setting
`<n>`, and with an `S` word writes it, at parse time in any state but Alarm,
E-stop and a jog: mid-job, in a hold and in check mode, with none of a `$` line's
checks. A job could lower `$30` before its cuts and multiply their power
(at `$30=100`, `M3 S100` fires on every tick), or change `$130`-`$132` and
clear that axis's homed bit. The driver refuses the write in every state,
with `error:20` and a line that says to use a `$` line; the read is taken.
A `$` line writes a setting at Idle, and a job is at Idle at every sync
point (a `G4 P0`, an M-code barrier), so a write of a power setting is
refused while the armed window is open, with `error:8` and a line that
names the setting: `$30` and `$31` (the scale), `$36` (the ceiling),
`$35` (the floor) and `$33` (the PWM clock), the settings the power mapping
reads when the arm or an `M102` computes it (`$34` is pinned). The number is
read as the core reads it when it stores a setting, so `$030=`, `$30.0=`,
`$30.0005=` (the core takes a number within 0.001 above a whole one as that
whole one) and `$30x=` are all `$30`. A job cannot
change the power under the press it already has. `$RST=$` and `$RST=*`,
which restore those settings with the rest, are refused the same way;
`$RST=&` and `$RST=#` touch none of them. A bare `$RST` names no form and
answers `error:3`. With no window the write and the restore are taken.
`M102` reloads the panel's laser keys (the floor, the curve, the gamma)
inside a window; the driver leaves it open, since the setup's calibration
burns use it. forgectrl's `POST /settings` locks only while the kernel
is not idle ([forgectrl](forgectrl.md)), so at a sync point the panel can
change the floor, the curve or the gamma, and a job's `M102` loads them.
That change is the operator's own, made at the panel.

**A jog past the bed stops at its edge.** After a home, a jog (`$J=`, the
sender's and the [controller port](controller-port.md)'s) whose X or Y
target lies past the work envelope is held to the envelope's edge on that
axis before the core checks it, so a long relative jog runs to the edge
instead of being refused. The hold applies on an axis only while the head
stands inside the envelope on it, judged on the step grid: a head a
fraction of a step past the edge, where a reset reads it after a jog held
there, is still inside. An axis the jog does not name keeps its place. A
head that stands outside the envelope (the bed check's open envelope
reaches 30 mm past the axis travel, beyond a measured edge) gets the core's
refusal, `error:15`, with no motion, for a jog that does not bring it back
inside the bed on that axis, lens jogs included: jog back in far enough,
or send a move onto the bed. A lens jog past its range is still refused
with `error:15`, and a program move past the bed still raises `ALARM:2`.

**Startup lines** (`$N0`, `$N1`) take modal-state words only: the plane
(`G17`-`G19`), the units (`G20`, `G21`), the work coordinate system
(`G54`-`G59.3`), the distance modes (`G90`, `G91`, `G91.1`) and the feed
mode (`G93`, `G94`), in every block of the line. The core runs them at every
controller start and every soft reset, with no sender connected, X and Y
unreferenced and the lens not yet referenced, and it checks a line by
running it when it is stored, in Alarm too. So a line with anything else (a
motion, an axis word, a spindle word, an offset write, an M-code) is refused
when it is stored (error 20, with a message naming the words a line may
hold), and a stored line holding anything else is cleared at the
controller's start, before the core first runs the lines, with a log line
that names it.

The driver writes the mode to the
drivers' MODE pins at its start, at idle. A change of the setting takes a
controller restart, which forgectrl does for an idle machine when the
setting is saved. Cloud mode runs at the service's own 8.

Under the ForgeFIRM image the driver runs as a **supervised child of
forgectrl** and receives `/dev/glowforge` as a broker-inherited file
descriptor (`GF_PULSE_FD`). Handovers such as the `$H` homing session then
never close the device or cycle the 40 V motor rail. Standalone (no
`GF_PULSE_FD`), the driver opens the device itself; a takeover that finds
the motor rail off (the device disabled) waits out a settle period
(`rail_settle_s`) before its enable powers the rail, and one that finds the
rail up leaves it up, never cycling it. The broker and the rail policy are
described under [forgectrl](forgectrl.md).

## From G-code to pulse bytes

1. The sender streams G-code over TCP.
2. grblHAL parses it and plans motion in the usual way: look-ahead, junction
   deviation, acceleration ramps.
3. The producer thread runs the planner's step generator against a virtual
   clock a thousand times finer than the machine tick and places each step
   event on the byte grid.
4. The high-priority shipper thread writes due bytes to the pulse device
   roughly every 10 ms, keeping a bounded queue ahead of real time.

The queue depth is the trade: deeper means more immunity to system load,
shallower means a feed hold or a power override takes effect sooner. The
default is 200 ms, and the machine tick is the microstep mode's: 28160 Hz at
8, the same tick the factory firmware uses for travel moves, doubled at 16
and quadrupled at 32 ([The XY scale](#the-xy-scale)). The test hooks that
override the tick and set the depth in a null-sink run are on
[Building](../../developers/building.md).

The controller live-streams: it keeps a fraction of a second of the job in
the ring and refills it continuously, so a write that would overflow is
refused and the shipper backs off. That is normal flow control, not an error.
A feed that falls far enough behind to empty the ring is an **underrun**, and
that is a fault ([Step engine](../machine/step-engine.md#the-ring-and-two-ways-to-fill-it),
[Pulse feeder contract](pulse-feeder-contract.md)).

## Real-time design

The step timing itself is immune to the CPU: the hardware plays the bytes,
and no software runs between the timer and the pins. The software's only
duty is to supply bytes in time, and the design makes that duty cheap to
meet:

- The kernel runs with `CONFIG_PREEMPT=y`. A deep ring and a `SCHED_FIFO`
  shipper are enough; PREEMPT_RT is not selectable on arm32 6.12, and the
  buffer arithmetic makes it unnecessary
  ([The image and the BSP](image-and-bsp.md)).
- The shipper's queue is bounded (default 200 ms) so a feed hold or a power
  override takes effect within that time.
- The shipper and the producer log only faults and warnings, through a raw
  write to a non-blocking descriptor of their own on stderr, the
  supervisor's log relay: a line the relay's pipe has no room for is
  dropped. The shared `fflog` emitter uses a non-blocking socket. So a
  stalled log daemon or relay never parks a real-time thread
  ([Logging](logging.md)).
- A feed that does fall behind is detected as an underrun and treated as a
  fault, never as silent damage (see "Faults" below).

### The protocol loop paces on the file descriptors

`serial_wait()` drains the transmit side and then waits on the listening and
client descriptors with a timeout that depends on the state: 10 ms at idle and
in alarm (1 ms while a delay callback is pending), 200 µs during motion, and
the coarse idle poll in the parked states, a completed feed hold, a door ajar
or closed, and sleep. The motion sub-phases that are still moving, a hold's
deceleration and a park retract or resume, keep the tight pace.

Traffic therefore wakes the loop at once while an idle machine ticks cheaply.
Measured on the bench reference: **2.7 percent of the core at idle, 34 to 35
percent during an active move, and 2.7 to 3.0 percent parked.** Client receive
is armed only while the ring has a full read's worth of room, so a sender that
ignores flow control is paced rather than spun on.

**Every sender that connects is welcomed with the banner**
(`GrblHAL 1.1f ['$' or '$HELP' for help]`), the way a UART build prints it at
power-up, so a sender that waits for the banner before it speaks does not sit
on a running controller in silence. The transmit ring holds 2048 bytes, and a
`$$` dump (about 750 bytes) queues whole. A sender that stops reading for a
second is dropped, and a drop is a sender change ([The armed window](#the-armed-window)).
A sender that goes, by its own hang-up, a drop or a displacement, takes what
it had under way with it: a running cycle is held (a laser job's window
closes too), the core is handed a cancel that clears a partial line the
sender left in the core's line buffer and ends the sender's own jog (a port
jog is the port client's), and the status of a line it was running when it
went is not sent to the next sender, nor is that line's error held against
the next sender's first line. The line's message lines still go out.

**One sender at a time, and a sender at work keeps its session.** A second
connection takes the session only from a sender that is idle: the core Idle,
in an alarm or in E-stop, nothing planned, no line of the sender's running or waiting,
no job at an extension's M-code, no arm waiting for the press. The displaced
sender reads a `[MSG:]` line saying why before its socket closes, and
whatever was still queued for it is dropped: the newcomer's first line is
its welcome. While the
first sender is at work, the newcomer reads a `[MSG:]` line saying the
machine is busy and is closed, and the session stands. A sender that closed
and reconnects at once is no second sender: its hang-up is looked for first.
A link that died without a FIN is a disconnect within about 11 s, not a
session held forever. A quiet link is probed after 5 s of silence, 2 s
apart, and three unanswered probes end it. A link with the controller's
answers outstanding (a sender mid-job, whose oks go unacknowledged) sends no
probe, and those bytes unacknowledged for 11 s end it (`TCP_USER_TIMEOUT`).
A Wi-Fi outage longer than that ends the session, a job under way included,
as any disconnect does. While senders are kept out for a
package ([The controller port](controller-port.md)), one from the network is
turned away before any of this.

### Idle is produced, not played

**The controller reports Idle when the stream is produced; the kernel is still
playing it, one queue depth behind.** The machine keeps moving for about one
depth after the status says Idle.

The tail is flat, not cumulative: chaining moves does not grow it, however
they are spaced. A stream that starts while the kernel still plays the last
one's tail reads what the kernel still holds (the bytes the driver has
written to the ring less the bytes the kernel has processed, from
[`position`](kernel-module.md#position))
and preloads only what the queue is short of one depth, with at least one
pad byte; a stream that starts at an idle kernel preloads the whole depth.
So a feed hold, a soft reset or a lid hold has about one depth to play
through, with one exception: a stream whose count read fails preloads the
whole depth behind whatever the kernel holds (the driver logs it at every
level), and the queue is deeper by that tail until the kernel next idles.
The count is in bytes, and a power byte costs no tick, so a tail with power
bytes in it leaves the queue that many ticks short of a depth: short by up
to half a depth (a power byte always has a tick byte behind it), 100 ms at
the default, plus what the kernel plays between the read and the ship
(about a millisecond). Each preload is logged at debug level (what the
kernel held, the pads shipped). Measured
against `cnc/state` across four chained 50 mm jogs, it read 171, 175, 177 and
176 ms. A `cnc/stop` issued at Idle discards whatever is still queued, and the
position counters stay true to what was actually played, so nothing is lost
except the rest of the move. A soft reset at Idle does that itself
([Faults](#faults)).

The shipper writes the live flag (`cnc/streaming`) once bytes of a stream
that has more to ship are in the ring and the flag is not set, and before
it asks for a run. Until then the kernel's end of data is the last
stream's own, a normal end: a tail that runs out just before the new bytes
land leaves an idle kernel, and the new bytes start a run of their own. A
stream that has failed, been reset or handed over, or that has nothing
more to ship, gets no flag.

Anything that must keep position waits for `cnc/state` to read idle before it
stops the controller. forgectrl's own idle test reads that attribute, and the
mode switch and the cooling gate gate on it. The daemon's stop and
`POST /controller/stop` deliberately do not, because each must end a job in
progress: they safe the machine with `cnc/stop` and the latch before the
signal instead ([forgectrl](forgectrl.md#mode-supervision)).

## Laser control

The laser path is `src/glowforge_laser.c`. grblHAL laser mode maps spindle
power onto the pulse stream's power bytes and fire bits:

- `$32` (laser mode) is **on by default**, so `M3`/`M4` and `S` behave the
  way senders expect. `M4` gives dynamic power scaled with speed through the
  acceleration ramps; `M3` gives constant power.
- `$30` is 1000, and S values command a light fraction of full through the
  dose curve: `S1000` is full power, and the density a lower S delivers is
  the one the curve maps its light fraction onto (see "The dose curve"
  below), not a linear share of the power byte.
- Power changes are emitted ahead of the tick they apply to, so a power
  change and the motion it belongs to stay together.
- The **fire bit** (bit 4 of a step byte) requests emission for that one
  tick, and only that tick. Because power and fire travel with the steps,
  power and position cannot drift apart.
- Fire only ever rides motion segments of laser blocks. Every other motion
  is fire-free by construction, not by convention: in laser mode the core
  plans a `G0`, both moves of a `G28` or `G30`, every move of a canned
  drilling cycle and a `$J=` jog at zero power, whatever motion mode and
  S are modal, and homing runs with the spindle off. The canned cycles the
  controller accepts are `G73`, `G81`, `G82`, `G83`, `G85`, `G86` and
  `G89`, the dwelling ones (`G82`, `G86`, `G89`) with a `P` word; it
  refuses `G84`, which needs a spindle that reports reaching its speed,
  and the core has no `G87` or `G88`. The stream masks fire for as long as the core is jogging as
  well, so a jog is dark on two counts. A sender's status report shows a
  spindle speed of 0 during a jog, as during a rapid; the modal S is
  unchanged, and the cut after the jog runs at it.
- How a laser state reaches the stream. The core keeps a record of the
  level it last sent, and a segment carries a laser update only when its
  level differs from that record: the first segment of every laser block
  is compared, and every segment of an `M4` cut. The stream keeps the
  state the core last asked for,
  turns the beam off at the end of every run, and lights the next run's
  first byte with that state (within the armed window, and never while
  jogging); a segment's update on the same byte wins. Each way out of a
  state keeps the two in step:
    - A laser state set with nothing moving (an `S` word or an `M3` at
      Idle, a `G1` to the current position, a power override at Idle)
      marks the core's record unknown, so the next block's first segment
      carries its own level: a rapid or an `S0` move ships dark from its
      first byte. A cut at the same S after an `M3` at Idle carries no
      update (the core records the level once the state is set), and the
      first byte's state lights it.
    - A run the core stops itself (a canceled jog, a stop) forgets the
      wanted state, and the core's record of the level is then zero, so
      nothing is lit for the next run until a block or a state asks for it.
    - A run that the planner ran dry keeps both, the record and the wanted
      state, so the rest of its block relights from the next run's first
      byte. A hold that ends a run turns the laser off with a push of its
      own. A sender's spindle-stop override (`0x9E`) in the hold turns the
      laser state back on at level 0, which fires nothing; the job cuts
      again only once it resumes under an open window
      ([The armed window](#the-armed-window)).
- The driver obeys the three stream rules of the hardware: power before
  fire, no two power bytes in a row, and end dark. The reasons are on
  [The laser](../machine/laser.md). The duty setting persists after a
  program ends, so the laser-off guarantee rests on the fire bit and the
  hardware chain, never on power being zero.

**Dose model.** Density is the only model: every pulse fires at full power,
and the commanded level only masks FIRE ticks the core asked for, never adds
one, so emission stays exactly where the core commanded it. The density
base period is `laser_pulse_ticks` in ticks of the 28160 Hz reference tick
(35.5 us each; the driver scales the count to the tick in force, so the
period is a time at every microstep mode), and `laser_pulse_min_ticks` is
the shortest pulse in the same ticks; below it a
period is skipped and its debt carried. `laser_floor_density` is the S-range
floor, the lowest density that still marks; the driver loads it into `$35`
at every spindle precompute, so `$35` is derived, never typed. S commands a
light fraction, and `laser_dose_curve` maps it onto the density that
delivers it; `laser_corner_gamma` is the corner rolloff under `M4`. `M102`
reloads the three inside a job, synchronized behind every buffered motion,
through the same spindle configuration the arm runs: the setup's Laser
floor burn turns the floor and the curve off for its rungs that way. The
analog rendering (continuous FIRE at a duty) is not selectable on a machine.
It fires the tube's strike transient as a spot at every beam-on, and exists
only as the host harness's conservatism reference. The settings and their
defaults are on [Settings](../../usage/settings.md); the panel's recorder
that measures a machine's own curve is described under
[forgectrl](forgectrl.md).

**Why the model has the shape it has.** The base period ships at 20 reference
ticks, 710 µs, which is the factory's own roughly 1.43 kHz. The minimum pulse
ships at 3 ticks, 106 µs, because that is what the tube will re-strike: the
gap between pulses, not the pulse, is what decides at the low end, and a
longer minimum makes the gap longer in proportion
([The laser](../machine/laser.md#the-low-end-is-bounded-by-the-gap-between-pulses-not-by-the-pulse)).

Skipping a period carries its whole debt forward, so the average density is
untouched and only the texture changes. At level 2 the stream goes from 444
one-tick bursts to 147 three-tick bursts: the same density to four decimal
places, delivered as fewer, longer pulses the supply can actually strike.
Every level already above the minimum is bit-identical either way.

Structurally the model is a mask on the core's fire state and never a source
of one, which is what keeps it out of the safety argument: the armed window,
the latch, the coolant gates and the hardware chain are all upstream and
untouched. Emission stays exactly where the core commanded it.

Rasters hold their tonality down to about 14 pulse slots per pixel, which is
508 DPI at 6000 mm/min: the dither accumulator's averaging across pixels
recovers the levels, with no visible dither pattern.

**The laser latch.** The driver keeps the kernel's laser latch locked except
inside an operator-armed job window, and the kernel relocks it at the final
close of the pulse device ([The kernel module](kernel-module.md#laser_latch)).
The driver writes the controller's hold, `cnc/laser_latch`, and has one
writer for it in the process: every lock and unlock goes through the stream
engine, which records which way this process last wrote it. A write that
fails is tried again up to three times, 10 ms apart. A lock that still fails is a stream
fault (the window closes, the homing anchor drops, the job alarms), and an
unlock that fails refuses the arm. While the cooling engine holds its own
lock the kernel refuses every unlock: that one is not retried, and the arm
is refused with words that say so. A run start writes no latch: a lock
(the driver's, the supervisor's, or the cooling engine's, which locks the
controller's hold with its own) stays until the arm that opens the next
window, and a job under it plays dark. Locking the latch also sets the
hardware button latch, which only a press taken with the lock released
clears ([The safing chain](../machine/safing-chain.md#logic)), so every lock
the software writes costs a new press by construction. The hardware safety
AND-chain stays authoritative regardless: an armed underrun fails safe, and
the latch relocks on disarm, alarm, and reset.

## The armed window

The first laser-on of a job does not fire. Instead the controller runs the
arm flow on the protocol thread:

1. **Checks the coolant verdict.** If an over-temperature or another
   cooling hold stands, arming is refused outright with `ALARM:3`
   ([The cooling engine](cooling-engine.md)). The refusal says
   `laser fire blocked: a cooling gate is closed`, or, while a fault waits
   for its Acknowledge (the verdict's `ack_wait`, under any verdict name),
   `laser fire blocked: a fault waits for its Acknowledge on the
   control panel`
   ([The operator's attention](cooling-engine.md#the-operators-attention)),
   or, while the machine's button is reserved (the verdict's
   `button_reserved`: a prompt on the control panel, a package's check, or
   a package's ask for a press), `laser fire blocked: the machine's button
   is reserved for a prompt`
   ([The reserved button](cooling-engine.md#the-reserved-button)).
   The re-check after the press uses the same words. Every refused arm,
   and a wait that ends without a press (the button timeout, a sender
   change, unreadable switches, an alarm under the wait), also resets the
   job the way `^X` resets it, and the alarm stands through the reset:
   the parser drops the job's `M3`/`M4` and the rest of the stream, so
   after `$X` the next laser-on asks for the press again. A lid or
   interlock opening during the wait cancels the job with the reset alone
   (below).
2. **Checks that a print head is present.** No head, no arming: the lens,
   the air assist, and the beam detector live on the head, and the hardware
   chain has no head term. Presence is the head driver having probed (the
   `/sys/glowforge/head/` group exists), never the head-attention switch
   bit.
3. **Checks that the button can be read.** On hardware the button is an
   EV_SW bit on the input device the device tree names `switches`; no
   device, no arm, because a button that cannot be read is no consent.
4. **Forces the cut airflow profile on**, so every fire window is covered
   by running fans.
5. **Unlocks the kernel laser latch, sets the button breathing green, and
   pauses the job** until the operator presses the physical button. The
   sender keeps getting status reports, so it does not time out; the `ok`
   for the line that armed the laser follows the press.

The press consents to the job that is waiting for it, whichever sender sent
that job. A sender takes the session only from an idle one, never while a
job waits for the press ([One sender at a time](#the-protocol-loop-paces-on-the-file-descriptors)),
and a sender change during the wait cancels the job, so a job the press
starts is the connected sender's. A job held when its sender went is the
exception: it stays held, and a press (or the next sender's `~` and then a
press) resumes it, whoever is connected then.

The hardware button latch is what the press clears. The software wait exists
so the job does not start streaming FIRE bits into a blocked gate. A press
counts only after the button has been seen released during the wait, so a
button held from before the job never arms. A press with the lid open does
not arm; the hardware button latch would not clear on it either. A press
while the verdict carries `button_reserved` arms nothing: the panel asked
for it, so the latch locks again and the job ends in `ALARM:3` with the
reset. On the machine the press must also have cleared the button latch
(`cnc/button_latch` reads 0,
[Kernel module](kernel-module.md#button_latch)): a press that left it set,
which is a press that landed while the latch was locked (the cooling
engine's hold taken between this wait's unlock and the press), or a latch
that cannot be read, refuses the arm in the same way, so no window opens
dark on a verdict read before the lock. The latch is read again where the
window opens, after the wait for the acknowledgment, so one set during that
wait (a lid opened and closed, a latch hold taken and released) refuses the
arm there; and a `button_reserved` that appears during that wait refuses
the arm at once. A soft
reset, a lid or interlock open, a sender change (the consent belongs to the
session that asked), a feed hold (`!` or `0x82`: the arm takes it, and the
job is refused, `feed hold during arm - job canceled`, `ALARM:3`; taken by
the core, the hold would park the wait where its bounds do not run; a hold
read in the wait's last moment refuses the job before the window opens, and
one read inside the window's own report closes the window it found open and
refuses the job the same way), or
three unreadable switch reads in a row cancel the
job instead, in the wait for the press and in the wait for the
acknowledgment after it alike: the lid, the loop and an alarm are read
through both. If nobody presses within `laser_button_timeout_s` (default
300 s), the job ends in an alarm with the latch relocked. Check mode (`$C`)
never arms: a dry run keeps the laser off. The coolant verdict is re-checked
after the press, so a window can never open against a fault that appeared
during the wait.

The re-check waits for a verdict that answers this job. Forcing the airflow
profile on is a report to the cooling engine, and the engine applies the run
duties when it reads that report. Until it does,
the verdict on file is the one computed for the idle session before the arm,
which says fire is fine because at idle nothing is wrong. So the controller
holds at the re-check until the engine's own armed flag comes back in the
verdict, and refuses the job if it does not arrive within its wait
([The cooling engine](cooling-engine.md#airflow-gates-a-fan-that-is-not-moving-the-air),
"The first fire waits for the fans"). A press that lands the instant the
button starts breathing is the case this covers: it reaches the re-check before the
engine has ticked, and without the wait the first fire goes out with the
fans still at their idle duty. The acknowledgment is the window's own:
every change of the window the controller reports clears it, and only a
verdict read begun after the engine has answered that window's report gives
it back (the engine takes the acknowledgment off its file before it answers
a report that closes a window or opens one). So a window that opens soon
after the last one closed waits for its own acknowledgment, never the one
read for the last. A window whose reports the engine has answered none of
for 3 s closes, the job held as at a sender change (`the cooling service has
answered no report for 3 s - job held, laser disarmed; a resume re-arms`):
the engine's own silence bound is 5 s, after which the extension host reads
the window closed. The hold's line in the controller's log carries three
times that tell its causes apart: the age of the engine's last answer, how
long ago the last report was handed to the reporter thread, and the longest
gap between two polls of the protocol thread in the last 5 s (no report is
handed over while that thread is away from its poll). A report that stops
before an answer could be read (no socket, a connection that does not open
in its 250 ms, a request that is not written) is logged as an unanswered
report, once at the start of an episode, with the step it stopped at. The
window belongs to the sender that asked
for the press: a sender that changes during this wait cancels the job as a
change during the button wait does (`sender changed during arm - job
canceled`, `ALARM:3`, the reset), and the poll closes an open window whose
sender is any other. The core reads no line while an arm waits, so a sender
whose status polls carry a line end fills the receive ring in a long enough
wait: an overrun there refuses the arm the same way (`laser arm canceled: the
receive buffer filled during the button wait - press the button sooner, or
poll status without a line end`, `ALARM:3`, the reset), never as the
sender's flow control. The button wait's state reads `Idle`, and its press
line is said again about every 30 s.

**The window is per job, not per fire.** Once something has fired in it, it
survives `S` changes and `M5`/`M3` toggles, so nothing re-prompts mid-job.
It closes, relocking the latch, when any of these happens:

- a programmed `M5` when no FIRE tick has shipped since the window opened
  (the stream counts the FIRE ticks it ships, and the window takes the
  count at its opening): a test fire, a frame at `S0`. It is judged once
  the motion before the `M5` has shipped and the kernel is idle, or by the
  next laser-on first, which waits for that answer (2 s at most; still
  unsettled then, it counts as unlit). The console says `the laser fired
  nothing since its press: the M5 closes the window, and the next job asks
  for the button`. A window that fired keeps its grace. Only the parser's
  `M5` asks: the core turns the laser off at every feed hold and back on
  at its resume, with the job's `M3` or `M4` still modal, and a hold is no
  `M5`, so a held job that has not fired yet keeps its window;

- program end (`M2`, `M30`), the normal case, within the cycle. A `%` is
  not a program end here: the core reports one only for a program read
  from a file stream, which the TCP transport is not, so a program that
  ends on `%` closes its window by the grace;
- the sender's connection changes (the consent belonged to that session);
- `laser_disarm_s` (default 60 s) of grace. It counts with the laser off
  in Idle, in a jog, and in a job parked in Hold or Door, and with
  `M3`/`M4` still modal whenever the machine is at rest: Idle with
  nothing planned, a jog, or a hold. A window does not outlive its job at
  rest, and a jog is not the job the press consented to. A hold counts
  whatever the laser reads, whether the sender or the cooling verdict's
  pause tier took it: `$63` is pinned so that a hold turns the laser off
  ([The XY scale](#the-xy-scale)), and a sender's spindle-stop override
  (`0x9E`), which turns it back on in the hold, does not keep the window
  open either. A resume past the grace, the sender's `~` or the verdict's
  clear, asks for the button; a `0x9E` sent after the window has closed
  asks for nothing and leaves the job held and dark (`laser not armed -
  hold and resume again to re-arm`). A hold's resume inside the grace
  starts its cycle with no wait after the laser is restored (`$673` is
  pinned to 0). A program's own pause is such a hold: `M0` and `M60` pause
  as a feed hold does, and `M1` does only while optional stop is on, which
  `$O` toggles and which is off when the controller starts; a cycle start
  resumes. A program end (`M2`, `M30`) puts the overrides back to 100 %
  (`$60` bit 0 is pinned, [The XY scale](#the-xy-scale)); bit 1, `G54`
  at a program end, stays the sender's.
  Only a cycle, or a laser the core left on in a job parked in Door, keeps
  the window open, and only while the cooling verdict allows fire. While
  the verdict blocks fire the grace counts whatever the machine does: a
  `~` or a press inside the verdict's hold is refused, the job held where
  it stopped (`laser fire blocked: a cooling gate is closed - the job
  stays held`), and a cycle that runs under the verdict all the same (a
  job's next cut, held as it starts) does not start the grace over. So
  the grace of a verdict's hold counts from the verdict, and a verdict
  that clears after it finds the window closed, whatever was sent during
  the hold. At the grace's end the close waits for the kernel to be idle,
  in 0.5 s steps, so a verdict that clears in that wait still finds the
  window open. No job parks in Tool Change: `$341` is pinned so that `M6`
  is ignored;
- the cooling verdict's fail tier (`FIRE`, `CRASH`, `EMISSION`, `AIRFLOW`, `CRITICAL`):
  the latch locks, the job is reset the way `^X` resets it, and `ALARM:3`
  says why ([The cooling client](#the-cooling-client));
- the lid or the interlock loop opening, in every state, the ones the
  door is hidden from the core in included (`lid opened - the laser window
  closed; the next fire asks for the button`): the lid sets the hardware
  button latch, which only a press clears, so a window left open over it
  would let the next job, or the rest of this one, run dark; an open loop
  is the lockout engaged;
- grblHAL's stop (`0x19`, a sender's Stop button), at the stop: the stop's
  deceleration and the kernel's queue play dark, and the next job asks for
  its own press;
- the cooling engine answering no report of the controller's for 3 s (the
  job held);
- on a home of either kind (the web-service home before its session
  starts; the manual home, which never leaves Idle, at the completion event
  every provider ends on), a stream fault, or a reset at rest: at once. A
  soft reset during motion shuts the fire gate and locks the latch the
  moment it is asked for, and closes the window once the core has reported
  its alarm; an alarm the core reports before the driver's poll sees it
  closes the window after the core's alarm report ([Faults](#faults)).

Nothing widens the window. A jog under an open window ships dark and does not
restart the grace, and the pause tier of the verdict holds the job under the
window without touching the latch.

**The parser's `M3`/`M4` goes with the window.** The core asks the spindle
only when an `M3`, `M4`, or `M5` changes the modal state, so a window that
closed with `M3`/`M4` still modal would leave the next job's identical word
asking nothing: no arm and no prompt. When a window closes that way with no
job parked, the controller turns the modal state off once, at Idle
(`modal_poll`, through the core's `gc_spindle_off`: `M5` and `S0` in the
parser and in the reports), and says
`laser off (M5): the armed window closed - the next M3 or M4 asks for the button`.
The next `M3`/`M4` is then a state change and runs the arm. A job parked in
Hold or Door keeps its `M3`/`M4`: the resume gate re-arms a held job by that
state ([Lid, interlock, and button](#lid-interlock-and-button)), and a
window that opens again cancels the drop.

**A stalled job does not run on dark.** The drop takes `M3`/`M4` from under
whatever was in progress, and a job that had only stalled (a sender that
stopped sending for longer than the grace, a long dwell) would carry on with
the laser off. From the drop on, the first feed move that the core plans
with the laser off under an `S` above zero ends the job
(`dark_watch_poll`): the sender is told
`the laser window closed while the job waited - job stopped; start it again`,
the job is reset the way `^X` resets it, and `ALARM:3` follows. The drop
zeroes the modal `S`, so that `S` is a word the job sent after it; a feed
move with no `S` word or with `S0`, a rapid, and a jog move on. The newest
planned block is looked at on every poll and each time the core reads the
sender's stream, which follows the line that planned it. The watch ends at
an `M3` or `M4` (the arm asks for its own press), a program end, a reset or
an alarm, any disarm, and a window that opens. One limit stands: an `M5`
that changes nothing never reaches the driver, so after such a drop a
stream that sends `M5` and then feed moves with `S` words is stopped once,
where it would have run dark.

**Disarm.** After the disarm grace, or on program end or abort, the
controller relocks the latch, says its lamp is `off`, and stands the
cooling profile down. A job paused on the button is no laser use: the grace
counts down through the hold and closes the window under a job left
standing, so a long pause ends with the machine disarmed and the next
emission needs a fresh press. The relock waits for the kernel to finish the
queue tail, so a controlled stop can never leave FIRE driven. A laser-on
that arrives while a program end's close is still waiting for that tail
belongs to the next job: the controller waits for the tail (2 s at most),
closes the window, and runs the arm, so it gets a press of its own. In a
held state the window closes at once.

The next job re-arms with a fresh button press, the same press the hardware
button latch itself requires. That is why software and hardware cannot
disagree about whether the machine is armed.

## Lid, interlock, and button

The safety inputs are `src/glowforge_switches.c`. The lid switches and the
remote-interlock loop drive the core's safety-door signal. The `doors` bit
(both lid switches closed, the series combination the hardware chain sees)
and the `interlock` bit (loop open) are read from the gpio-keys switch
device; the switch map is under [forgectrl](forgectrl.md). The
device must be the one the device tree names `switches`; on a host,
`GF_SWITCH_DEV` points a null-sink run at another path, a test hook the
controller ignores with `GFSINK` set
([Building](../../developers/building.md#grblhal-glowforge)). A device
that cannot be opened refuses the
arm, and a read that fails is never "still closed": one or two failed polls
in a row keep the last reading, and from the third the lid reads open until a
read succeeds (the armed window closes, a running job is shown the door as
for a real lid and the lid policy acts, the episode is logged once, and the
device is opened again, its name checked, once a second); a failed first
read at startup reads open; a failing read ends an arm wait, and a lid cancel
in flight goes on to its reset and its park without waiting on the device.

**The safety door.** The signal comes from the lid and the loop alone: a
sender's safety-door byte (`0x84`) is dropped before the core's real-time
handler, so no sender can park a job with it. The signal is shown to the
core only while it is in a job-time state (cycle, hold, tool change,
door). A running job parks with a planned deceleration, and what happens
next is the `lid_policy` setting:

- `cancel` (the default, and the factory firmware's behavior): the job is
  canceled. Motion stops within milliseconds of the switch edge, the armed
  window closes, the reason is reported, and a soft reset ends the sender's
  stream from a fully parked state, so the position is kept and no alarm is
  raised. The head then returns to where the job started, with the latch
  locked, lid open or not, exactly as the factory does. The return-home move
  always runs to completion. The next job re-arms with a fresh button press,
  which is also what clears the hardware button latch the lid set.
- `hold`: the stock Grbl door hold. The job parks in the Door state, and
  the opening closes its armed window (the lid set the button latch); once
  the door or loop closes the controller reports `Door:0`, and a cycle start
  asks for the press (`press the button to resume the laser job`), re-arms,
  and finishes the move with its position intact.

A resume while the `cancel` policy cancels a job (from the cancel until its
soft reset has landed) is dropped: the job is gone.

During the arm wait (the button breathing), either opening cancels the job outright
under both policies.

While the core is idle, jogging, or homing, and during the return-to-start
motion after a cancel, the signal is hidden from it. The lid is opened at
idle every time material is loaded, and a door seen there would strand the
controller in Door. The signal is delivered the moment the core leaves
those states, so a job started with the lid open parks (and cancels) on its
first poll. Consequences:

- **Idle lid cycles park nothing.** Opening the lid to load material, or
  powering up with it open, does not leave the controller parked; senders
  connect normally. A lid opened while an armed window is open (a job that
  ended without `M2`, inside its grace) closes the window all the same.
- **Jogs are not lid-gated.** A jog both starts and runs with the lid open;
  the beam is blocked in hardware regardless.
- **Homing is lid-gated in practice**, even though the core does not see
  the door during `$H`. How, and the one part of a homing session that
  ignores the lid, is on [Homing](homing.md).

This is a motion and UX gate. The lid is *also* cut in hardware by the button
latch, and the interlock by the interlock latch
([The safing chain](../machine/safing-chain.md)).

**The button.** Outside the arm wait the button is the job pause/resume
toggle: a press while running is a feed hold, and a press while held is a
cycle start, in a hold whose head has stopped and in the door state once
the lid is closed again and the job parked. With the lid open, at idle, in
a jog, in homing, in a hold whose head has not stopped (the core takes no
cycle start until it has), or in an alarm, a press does nothing. A held button has no further meaning during a job. A pause is
deliberately **not** a cancel: the latch stays unlocked and the armed window
open, which is what lets the next press resume the job. Emission still ends
with the pause: the stream stops driving FIRE, and the chain drops HV_ENABLE
by itself ([The kernel module](kernel-module.md)). The window closes on its
own if the pause outlives the disarm grace. A cycle start after that, from
the sender or the button, goes through the resume gate
(`gflaser_resume_gate`) and re-arms first: the latch unlocks, the button
breathes green (`press the button to resume the laser job`), and the press
is recorded once the button has been seen up. One press resumes a job paused
on the button: the press of the button that asked for the re-arm
(`gflaser_resume_press`) is also its arming press when it is held down
until the latch is unlocked and it has cleared the hardware button latch
(`rearm_poll`). A press that ended first, or a resume sent from the Grbl
sender, leaves the button breathing for another press. The window opens, and the
cycle start follows, when the cooling engine has acknowledged the job
(its `armed` in the verdict), inside the same budget as at the first arm;
an acknowledgment that does not arrive refuses the job with `ALARM:3`.
The press and the acknowledgment are both taken from the poll, because a
blocking wait cannot run in a held state. The switches are read through
the whole re-arm, the wait for the acknowledgment included. A sender
change or a button timeout ends the re-arm with the latch relocked and the
job still held, and so does a feed hold (`!` or `0x82`) anywhere in the
re-arm, before the press or after it (`feed hold - the resume is canceled;
the job stays held`): the core, already in its hold, would take no second
one, so the re-arm takes it, and no window opens and no cycle start
follows; under a standing pause-tier verdict, or a fault that waits
for its Acknowledge, the gate refuses and the job stays held
([The cooling client](#the-cooling-client)). So does a press while the
verdict carries `button_reserved`, and on the machine a press that left
`cnc/button_latch` set or a latch that cannot be read, at the press or
read again where the window opens, as at the first arm: the re-arm ends
with the latch relocked and the job held, no alarm. A held job whose window
is still open resumes with no new press, so its resume is refused while
the verdict carries `button_reserved` (`laser fire blocked: the machine's
button is reserved for a prompt - the job stays held`), and taken
once the reservation has ended. A lid or interlock open while
paused takes the cancel path, so nothing resumes past an enclosure opening.

**The indication** follows the machine's state (`lamp_for`, from
`gflaser_poll`). The controller writes no LED: it publishes the lamp and
its why, and forgectrl shows the light; what each light means is on
[The button's light](forgectrl.md#the-buttons-light):

| The machine | The lamp (the light) | `why` |
|---|---|---|
| The arm waits for the press | `press` (breathing green) | `arm` |
| The re-arm waits for the press | `press` (breathing green) | `pause` |
| The press is taken, at the arm or the re-arm, and the window is open: a cycle, a jog, homing, a hold whose head has not stopped, or at rest | `armed` (solid green) | |
| A cycle, a jog, homing, or a hold whose head has not stopped, with the window closed; a job the lid policy cancels | `run` (solid white) | |
| The door state with the lid open | `act` (blinking amber) | `lid` |
| Held (a hold, or the door state with the lid closed again), no Grbl sender connected | `act` (blinking amber) | `sender` |
| Held by an M-code that failed or did not answer (`gflaser_held_because`) | `act` (blinking amber) | `mcode` |
| Held with the cooling service not heard (its reports unanswered, or no fresh verdict) | `act` (blinking amber) | `service` |
| Held with the button reserved for a prompt | `off` (dark) | |
| Held by a cooling hold | `wait` (solid amber) | `cooling` |
| Held with the window open, and a press resumes it | `resume` (blinking green) | `pause` |
| Held with the window closed, and a press arms the laser and resumes it (through the resume gate) | `press` (breathing green) | `pause` |
| An alarm or an emergency stop | `alarm` (solid red) | `alarm` |
| An alarm held by a release of the motors | `off` (forgectrl blinks the button magenta from the release's marker) | |
| Anything else, idle with the window closed included | `off` (dark) | |

The rows of the held job are taken in that order: the first that applies
sets the lamp. A press of the button under `act` leaves the job held
(`resume_gate`): it starts no cycle, unlocks nothing, starts no re-arm and
raises no alarm, and a message says why
(`button pressed - the job stays held: resume or stop it from the sender`,
or `... the cooling service is not answering`). The sender's `~` is judged
there as at any hold. The arm and the re-arm have the lamp to themselves while
they wait, and the press they take turns it to `armed` at once, ahead of
the cooling engine's acknowledgment. The lamp and its why are published as
the state file's `indication` member, on every change
([Controller state reports](forgectrl.md#controller-state-reports),
[The indication](forgectrl.md#the-indication)).

**Telemetry that gates nothing.** The `hv_enable` bit is the readback of the
board's HV_ENABLE output (high only while a run feeds the charge-pump
watchdog with the lid closed). It is telemetry and gates nothing.

## Faults

The operator's table of what each stop does is on
[GRBL mode](../../usage/grbl-mode.md). The mechanisms behind it:

- **Feed hold** is a controlled ramp to a stop with the position kept. The
  deceleration runs lit (velocity-scaled under `M4`), the stationary stretch
  is dark, and the disarm grace keeps counting.

    The deceleration is lit in both spindle modes, and it has to be: the
    core's own laser-off-during-hold acts only once the hold has *completed*,
    so the beam goes off at the end of the ramp, never at its start. Measured
    on the stream at the 28160 Hz tick, a 100 mm/s cut at `S500`: under `M4`
    the density follows velocity down to the floor (2.9 fire ticks per step at
    cruise, 5.4 in the last 25 ms at 13 mm/s), and under `M3` the fire rate
    stays constant through the ramp, so fire per step rises from 2.9 to 22.
    That is the `M3` corner dose, and it is why `M4` is the mode to pause in.
    Between the last step and the first step the stream is dark.

- **Cycle start** resumes from the hold, **lit from its first step** in both
  modes (measured: the first fire lands 9 ticks after the first step under
  `M4`, with the deceleration's profile in reverse). So a pause is a sharp
  corner in time, and the corner rolloff governs its mark.

    There is no resume dwell, and none is warranted: the safing chain is back
    within about 3 ms of the resume while motion only restarts about 219 ms
    later, so the chain re-arms roughly 216 ms *before* the first step
    ([the kernel module](kernel-module.md#safety-functions)).

    The driver does not request a backtrack from the kernel (the ring keeps a
    retained gap that would allow one; see
    [Pulse feeder contract](pulse-feeder-contract.md)): the kernel's own stop
    plays the shipped bytes time-stretched with the beam on, which would
    over-dose more than the planned deceleration does. A resume against a
    window the grace has closed re-arms first: the button breathes green,
    the press is taken, and the job resumes once the cooling engine has
    acknowledged it ([Lid, interlock, and button](#lid-interlock-and-button)).
- **A sender change while a job runs** holds the job and closes the window.
  The next sender finds the cut in Hold where it stopped and resumes it
  through the same re-arm, or resets it. A job with no window open is held
  the same way.
- **grblHAL's stop** (`0x19`) ends the job with a planned deceleration. The
  window closes and the latch relocks at the stop, so the deceleration and
  the kernel's queue play dark, and the next job asks for its own press. A
  stop while the machine waits for the press, or for the fans after it,
  ends that arm: no press is taken and no window opens, with no alarm.
- **A feed hold that comes with a resume.** In a held job, a feed hold
  byte read while a cycle start is still pending (a `~` just before it in
  the same read, the re-arm's start once the engine has acknowledged, the
  cooling client's resume, the button's) withdraws the start: the core
  would take the start and drop the hold that came with it. The hold wins,
  and the job stays held.
- **Jog cancel** is a controlled stop with the jog abandoned and the
  position kept.
- **Soft reset** (`^X`) during motion: the moment the reset is asked
  for, the driver shuts the stream's fire gate and relocks the latch, so
  nothing the kernel plays from then on is lit. The rest takes effect once
  the core has reported the alarm (`ALARM:3`), which holds 100 ms: until
  then the kernel plays its queue at the commanded rate, dark. A reset asked
  for inside one of the core's other blocking delays (a dwell's 50 ms step,
  `$680`'s stepper enable delay) takes effect when that delay ends, at most
  500 ms later, dark the same way. Then the
  kernel ramps the motion down (`cnc/stop`), and the driver drops the bytes that it had not
  shipped. When the ramp has ended, the driver clears from the ring what
  the ramp did not reach, and reads the position back from the kernel's
  step counters ([`position`](kernel-module.md#position)). The steps
  that never played come off the core's count, so the machine position
  counts only the steps that the kernel played. The core keeps its
  reference. `$X` clears the alarm. A position that cannot be read back
  is lost, as is one a reset dropped during the web-service homing
  session, where nothing is read back. On either, the driver tells the
  sender (one warning), drops the X and Y reference and the homing
  anchor, and holds the lens where it reads: after `$X` a Z
  jog is refused with error 15 and a program Z move raises `ALARM:2`
  ([The lens (Z)](#the-lens-z)). The machine must be re-homed before its
  coordinates are trusted. A reset that lands right after a move, a jog
  or a starve has ended, before the core takes the cycle complete, gets
  the same stop and read-back. So does a reset at Idle while the kernel
  still plays the last stream's tail, or while the shipper still holds the
  last of it or has yet to start its run: the unshipped bytes drop, the
  kernel ramps down, the ring is cleared, and the steps that never played
  come off the core's count. The shipper asks for no run behind that
  reset's stop; a run request already made is ahead of the stop, which
  ends the run it started. A kernel state the reset cannot read is taken
  as playing, and gets the same. The core was at rest then and does not
  count its position lost, so a tail whose steps cannot be read back (the
  counters, or a state that stays unreadable for the second the reset
  waits) is a stream fault: the sender is told that the position cannot
  be read back, and `ALARM:17` follows with the reference dropped. A
  kernel that reads `underrun` or `fault` at a reset, under a stream the
  driver still owns there (live, or ended and not yet finished by the
  shipper), is a stream fault too, raised by the reset: the kernel stopped
  under bytes the core counted and its counters are not trusted, so
  nothing is read back, the sender is told that the position cannot be
  read back, and `ALARM:17` follows with the reference dropped. A reset's
  clear waits for the ramp's end and a kernel state that reads; one that
  has waited past a second holds whatever a new job would move, so the
  job is a stream fault (`ALARM:17`) before a byte of it is shipped, at
  each start until the clear runs.
  A termination signal during motion is
  treated the same way: the latch relocked, the kernel's ramp, then the
  exit.
- **Underrun** stops motion instantly. An underrun while the kernel plays a
  stream is a fault, armed or not: alarm (`ALARM:17`), latch relocked,
  position invalidated, so the machine must be re-homed before its
  coordinates are trusted ([Homing](homing.md)). The one sanctioned retry
  is for an underrun the driver meets at a run start outside an armed
  window: an underrun that nothing has acknowledged since the last stream.
  (The previous stream's tail running out just before the new bytes land
  is not one: the live flag is not yet written then, and that end is a
  normal end.) The driver acknowledges it, drops the anchor, asks for
  the run again, and takes the answer to that request as the answer.
  Armed, that case fails safe too. An empty ring at the retry's answer, or
  at the stream's first run request, means that the new bytes are gone
  (they played and ran out, or the ring was cleared): a fault.
- **A stop by another writer** (the cooling engine's safing stop, a halt)
  that leaves bytes of a stream unplayed is a fault too. While the driver
  feeds a stream, a run that runs out of bytes ends in an underrun, never
  in idle, so a kernel that stops running then was stopped by someone
  else. A stop that ends the run after the stream's end, short of its last
  byte, leaves the rest of the stream in the ring, and the next run start
  finds it: the driver asks for a run only over exactly the bytes that it
  wrote for that run ([run](pulse-feeder-contract.md#run)). Either way the
  driver raises `ALARM:17`, relocks the latch, invalidates the position,
  and asks for no run over what the ring still holds.
- **After any stream fault** (an underrun, a stop by another writer, a
  kernel fault, a refused run, a write error) the sender first reads a line
  that names the cause and says that the reference went (`Stream fault: the
  kernel stopped mid-run. Home before the coordinates are trusted.`), then
  `ALARM:17`. The alarm is critical: `$X`
  is refused (error 79) until a
  soft reset. The reset acknowledges the fault: the kernel is stopped and
  re-armed, and what the ring still held is cleared. Then `$X` unlocks, and
  the controller moves again without a restart. The position stays invalid
  until a re-home. A kernel fault (a stepper driver's fault line) is the
  exception. The kernel stays in its fault state through the reset and
  refuses a run there, so after `$X` the next move alarms again. The
  kernel leaves that state only on an `enable` write, once the fault line
  has cleared ([The kernel module](kernel-module.md#enable)).
- **The cooling verdict** has two tiers ([The cooling client](#the-cooling-client)):
  the pause tier is a feed hold, resumed when the verdict clears, with no
  press while the window is still open, unless the operator paused the
  job while it held (a feed hold), or in the same moment it was asked for
  (a feed hold, or the button's pause while the job still ran)
  (`feed hold - the job stays held when the cooling verdict clears;
  resume with ~`): that hold is the operator's, the client claims none for
  the rest of that cycle, and the job waits for their `~` (a `!` the core
  keeps as text, with `$39` at 0 inside a comment or a `$` line, is not a
  pause);
  the fail tier ends the job with
  `ALARM:3`, and so does a pause tier whose hold the core does not take
  (the core refuses `M53 P0`, feed hold disabled, in laser mode, so the
  hold not taken is a backstop).
- **Late step events.** A producer that falls behind real time (starved of
  CPU) has its late events clamped forward onto later bytes, and the clamp
  is counted. Unarmed the move completes, and the clamp is a warning in the
  log. Once X or Y has owed a full step in a stream (the microstep mode's
  count of steps: 8, 16 or 32), the X and Y reference drops and the sender
  is told `late step events: X and Y are no longer trusted - home again`;
  once the lens has owed two half-steps, the lens reference drops and the
  sender is told `late step events: Z is no longer trusted - the lens holds
  until it is referenced again`. The blocks already planned run to their
  end; until the lens is at rest it is held on the step they end on, so
  lines that move X and Y alone run; then it is held where it stopped. X
  and Y stay homed. Each drops once a stream: a motor can lose a jump of a
  full step while every counter agrees.
  Inside an armed window it is a fault (`ALARM:17`): the burst the clamp
  compresses onto later bytes is energy where it was not commanded, so the
  stream stops the kernel, the latch locks, and the anchor drops. Until the
  producer runs again the shipper sets FIRE only on the slots the producer
  has covered (its cursor, published after each of its steps): a slot past
  it ships dark, since the head may have stopped there.
- **Uncommanded emission.** Once a second the driver reads the emission
  sample count on the gated output (`cnc/laser_on_sampled`). Emission with
  the window closed for more than 3 s (the sample window's lag past a
  disarm) locks the latch and raises `ALARM:3`. A check that reads no count
  (a failed read, an empty one, one that is not a number) is no reading:
  three in a row, about 3 s, are a blind witness, met the same way (the latch
  relocked, `ALARM:3`), once until a count is read again. The cooling engine
  runs the same witness from its side ([The cooling engine](cooling-engine.md#the-fire-watch)).
- **The stepper drivers and the motor currents.** The drivers' configuration
  (the X and Y microstep mode and decay, the motor lock) is written at the
  controller's start and after a homing session; a write that does not take
  refuses the start or the session's hand-back (`ALARM:18`). After a refused
  hand-back every motion start writes the configuration again, and one that
  still does not take is a stream fault (`ALARM:17`) before a step plays,
  past any `$X`, until a write takes. The X and Y run currents are written
  at every motion start, and one that does not take is a stream fault
  (`ALARM:17`) before a step plays. A failed current write is
  logged once per episode; the lens's refuses nothing.
- **A kernel state that cannot be read** is never taken for a kernel at
  rest. The relock after a job waits for the kernel to idle, a state that
  stays unreadable is relocked after 2 s, a run is refused rather than
  started against a state the driver cannot read, and a soft reset takes
  it as playing (the soft-reset bullet above).
- **A stop another writer makes during a run start.** A stop that the
  cooling engine or forgectrl writes while the stream's run start is in
  the kernel makes the kernel refuse that start at its commit
  ([Pulse feeder contract](pulse-feeder-contract.md#run)). The stream
  takes the refusal for a stream fault and raises `ALARM:17`
  (`run refused (state=idle)`). A soft reset's own stop never lands
  there: the driver writes it and its run request under one lock, so a
  request already made is ahead of the stop, which ends the run it
  started, and none is made behind it. A stream fault is ordered the same
  way, though its writer does not take that lock (the armed clamp's stop
  comes from the producer, which never waits on the shipper): no run is
  asked for once the stream has failed, and a fault that lands while the
  request is in the kernel gets a stop written behind the run, which ends
  it as the clamp's own stop ends a run already playing.
- **A controller crash or hang** is caught by forgectrl: it stops motion,
  relocks the latch, and restarts the controller ([forgectrl](forgectrl.md)).

Anything that invalidates position (an underrun, a stream fault, a soft
reset whose position cannot be read back, a soft reset during the
web-service homing session) drops the homing anchor deliberately, so a
stale origin cannot be reused. Late step events that owed a full step
outside an armed window drop part of it: X and Y's when X or Y owed the
step, the lens's when the lens did. A controller restart drops it too: the
anchor belongs to the controller that wrote it, and a respawn starts
unreferenced. forgectrl restarts the controller after a crash or hang and
after the fail-tier verdicts that end the controller, `FIRE`, `CRASH`,
`EMISSION` and a coolant short's `SENSOR` in a run ([The cooling engine](cooling-engine.md#what-the-verdicts-do)). The other fail-tier
verdicts, `AIRFLOW` and `CRITICAL`, do not restart the controller: the
cooling engine stops the kernel and locks the latch itself in the tick the
verdict rises, and the driver ends the job on whichever it meets first:
the verdict, read every 500 ms, whose fail tier resets the job
(`ALARM:3`; the reset reads the position back, and the home stays), or,
while the stream plays, the kernel no longer running once the stop's ramp
has ended, read every 10 ms: a stop by another writer, the stream fault
([Faults](#faults)), `ALARM:17`, and the home is dropped. A trip while the
head moves can meet either, depending on the ramp's length against the
time left to the next verdict read; with no stream playing only the
verdict is met.

## The cooling client

Cooling is enforced in-process but owned by the forgectrl cooling engine,
the sole owner of the thermal hardware. The driver is a client of it over
two channels ([The cooling engine](cooling-engine.md) owns both formats):

- **Job-state reports.** The driver reports its job state to the engine
  (`POST /cool/state`: mode and armed, level-triggered at about 1 Hz, each
  with the secret the supervisor handed the controller at its spawn). GRBL
  mode omits the per-job fan duties, so the engine's configured run profile
  applies. A report the engine does not answer with its 200 (a refusal, a
  refused connection) is logged once, with the engine's status line, at
  the start of an episode, and once when reports are answered again; a
  secret that is not 32 hex digits is dropped and logged once, never its
  value. It also publishes `grbl.state` and `grbl.settings` under
  `/run/forgefirm`, written atomically on change from the protocol thread,
  and `grbl.state` again on a 5 s heartbeat with a fresh `ts_mono`; a write
  that fails is logged once and retried on the heartbeat until one
  succeeds, which is logged too. No file is rendered inside a write that
  waits on the full TX ring (the core's reporters share static buffers
  with the line being written); the next pass does it. forgectrl echoes them in its status and
  takes a `grbl.state` older than 10 s as unknown ([forgectrl](forgectrl.md)).
  `grbl.state` carries `alarm3_raised`, the count of the alarm-3 raises the
  driver made itself (a refused or canceled arm, the alarm owed after a
  standstill reset, the emission witness), which forgectrl's job runner
  reads to tell them from the alarm a soft reset in motion leaves.
- **The verdict.** The driver reads the engine's published verdict file
  every 500 ms and enforces the cached flags on every poll. A missing or
  stale verdict (older than 2 s) reads as fire-blocked and held, and with
  the window open or `M8` on a jog is canceled (grblHAL holds no jog). The
  window's opening (the arm and the re-arm) requires a fresh `fire_ok`
  verdict (over-temperature, the airflow floors on every fan, the lid-IR
  fire watch) and the engine's own `armed` acknowledgment; inside the open
  window the per-tick fire gate and the per-segment laser update read
  `fire_ok` alone. Inside an open window the
  verdict has two tiers, keyed on its name:
    - `FIRE`, `CRASH`, `EMISSION`, `AIRFLOW`, and `CRITICAL` are the fail tier. The
      window closes, the latch locks, the job is reset the way `^X` resets
      it, and `ALARM:3` is raised. Nothing resumes it. The engine has
      stopped the kernel and locked the latch itself in the tick the
      verdict rose: a stop that caught the stream playing can reach the
      driver first, as the stream fault (`ALARM:17`, the home dropped;
      [Faults](#faults)).
    - Every other `fire_ok=false` verdict, and a stale one, is the pause
      tier. The job is held under the open window: under a fresh verdict
      the first deceleration runs lit, in `M3` and `M4` alike, and the fire
      gate masks from the stop on; under a stale verdict nothing vouches
      for the airflow, so fire is stripped at once and the deceleration
      runs dark (a lit deceleration under way when the verdict goes stale
      goes dark there, and does not light again). A resume under the
      standing verdict (the button, `~`) is refused at the resume gate, the
      job held where it stopped, in the gate's words (under
      `button_reserved` in its own:
      [The armed window](#the-armed-window)); a job that leaves the hold
      under the verdict by another way is held again within the next poll
      with the sender told why; and the clean
      verdict's `resume_ok` resumes the hold the driver took once the head
      has stopped, unless the operator paused the job inside it, or in the
      cycle it was asked in (the sender's feed hold, or the button's pause
      while the job still ran), which makes the hold theirs (`feed hold -
      the job stays held when the cooling verdict clears; resume with ~`)
      and leaves the client no claim for the rest of that cycle; a press of
      the button inside the hold is a resume, which the gate refuses, and
      changes nothing
      (a verdict that clears during the deceleration is
      resumed at the stop: the core takes no cycle start before it), with
      no new press while the window is open. The grace counts from the verdict
      on, through the hold, so once it
      has closed the window the resume re-arms first: the
      button breathes green, and the press resumes the job
      ([The armed window](#the-armed-window)). The lit deceleration
      belongs to a cut a fresh verdict met in progress: a cycle the driver has
      seen run under a verdict that allowed fire. A cut that starts under
      the verdict (the job sat at Idle with `M3` on, in a dwell or
      between two lines, or in the sender's own hold, when the verdict
      turned) is held with the gate closed, and its first move is dark.
      The lit deceleration is
      bounded. It ends when the head has stopped, when the core did not
      take the hold, or after the longest stop the settings allow (the
      largest of the axes' maximum rate over acceleration, `$110`-`$112`
      over `$120`-`$122`, plus 0.5 s: 0.84 s at the defaults), whichever
      comes first. The rates and accelerations are bounded
      ([The XY scale](#the-xy-scale)), so the longest stop is Y's at its
      floor, 200 mm/s over 295 mm/s², 0.68 s, and the bound 1.18 s; the
      bound's own cap, 60 s plus the margin, holds a value no settings
      dispatch has seen. Feed hold cannot be turned off: in laser mode the
      core answers `M53 P0` with error 20, and, as after any error, the
      job's later lines with the same error until a `$` line or an empty
      line; the job runs on from there with feed hold on. A hold the core
      does not take all the same stops the job:
      the driver, which sees two of its requests in a row executed with
      the job still in its cycle, closes the fire gate and resets the job
      the way `^X` resets it (`ALARM:3`), and says
      `cooling hold: the hold was not taken - job stopped`.
      The pause tier never writes
      the latch: a lock sets the hardware button latch, which only a press
      clears, so a lock belongs to the fail tier alone. A `SENSOR`,
      `FLAME`, or `BUMP` still standing when the window closes leaves a
      fault waiting for its Acknowledge once it clears: the verdict's
      `ack_wait`, and the name `ACK` where no other verdict stands
      ([The operator's attention](cooling-engine.md#the-operators-attention)).
      The driver does not resume its hold while a fault waits for its
      Acknowledge (`gfcool_poll`; `gfcool_ack_waits` reads the field and
      the name): the job stays held until the
      operator acknowledges it, and the clean verdict's resume then goes
      through the re-arm's press.
    - **A resume with the window closed** (the button, `~`, a sender) goes
      through the resume gate (`gflaser_resume_gate`). Under a fresh
      verdict short of the fail tier that blocks fire or carries
      `ack_wait` (`gfcool_hold_stands`), the gate refuses and the job
      stays held: no alarm, no reset, no unlock. Under a closed cooling
      gate it says
      `laser fire blocked: a cooling gate is closed - the job stays held`,
      and the same resume re-arms once the verdict has cleared. Under a
      fault that waits for its Acknowledge it says
      `laser fire blocked: a fault waits for its Acknowledge on the control panel - the job stays held`,
      and while the machine's button is reserved
      `laser fire blocked: the machine's button is reserved for a prompt - the job stays held`.
      A re-arm already waiting when a gate closes, or a fault comes and
      goes, ends the same way once its press is in: the latch relocks, the
      job stays held. The fail tier and a stale verdict end the job on the
      resume instead: the arm's refusal (above), `ALARM:3`, and the reset.
- **What the sender is told.** The verdict's `reason` goes to the sender as
  a `[MSG:Warning ...]` line once per change, and the engine's latest
  warning that changes no verdict (`warning`) once per change of its number
  (`warning_seq`): the crash watch off or down for the session, the laser
  supply's power-good dropping in the window, a warm-up stalled, and the
  rest the engine's notices list
  ([The notices](cooling-engine.md#the-operators-attention)). At the
  controller's start the reason and the warning standing on the file are
  each sent once; the file carries a warning only while it is in force.
- **The fire gate.** The stream engine masks the FIRE bit of every tick it
  ships with a gate the laser module publishes from the protocol thread,
  sampled once per ship pass (10 ms): the window, and the verdict's
  `fire_ok`, held open through the pause tier's first deceleration under a
  fresh verdict and no longer than its bound. Every laser update the core
  sends for a segment (each one under `M4`, whose power follows the speed)
  passes the same verdict input, so the two spindle modes cut alike to the
  stop. A gate
  that falls clears the fire state in flight and every queued fire-on, so no
  fire in flight survives a closed window beyond the bytes already in the
  kernel's queue, and fire returns only when the core asserts it again.

The thermal gates are settings with a wide range whose far end turns the gate
off by value, loudly ([Cooling and fans](../../usage/cooling-and-fans.md)).
The fresh-report rule, the emission witness, the dead-man, and the latch are
not settings and stay in force whatever the gates are set to.

**Emergency fallback.** If the verdict goes stale while the laser is armed,
the driver (besides gating fire and holding) writes the run fan duties
directly once, compiled-in factory values with no config dependency, then
stands down. This is the one sanctioned exception to the single-writer rule,
taken only when the single writer is provably absent.

## Witnesses

Position counters are not proof of motion: the step-stream drives are open
loop. The head accelerometer is the motion witness, and the kernel's count
of samples with the gated LASER_ON output active (`cnc/laser_on_sampled`)
is the live emission witness; the driver's own check of it once a second is
under [Faults](#faults). The driver does not read the head's beam detector.

## Homing handover

`$H` is a driver command that shadows the core's homing cycle. Under
`homing_mode = gfcloud` it suspends the stream engine, runs a service-driven
homing session in a child process that inherits the pulse device, and hands
the machine back. Under `homing_mode = manual` it releases the X and Y motors, and the
release's end declares the spot the
operator put the head in (against the gantry stops) as X0 Y0, or as minus
`manual_home_x`, `manual_home_y` and then jogs the head to X0 Y0. `$MD` and `$ME` release and
energize the X and Y motors on their own; the lid closing and a press of the
button end a release as `$ME` does, and while the motors are released the driver
holds the machine in the alarm state so that nothing moves. The mechanism is
on [Homing](homing.md).

## The controller port

Beside the Grbl socket the driver serves a second, local channel,
`/run/forgefirm/grbl.ctl`: forgectrl jogs and reads state through it without
displacing the Grbl sender, and the panel's motor release and manual home go
through it. Its only motion is `$J=`, the one motion the stream ships dark
whatever the modal laser state is. A port line runs clear of the error the
core holds against the sender's next G-code line, and the sender has that
error back after it. A port that cannot be made (its socket, its bind) is
logged. The wire format, the two operation sets, and the sender-goes-first
rule are on [The controller port](controller-port.md).

## The lens (Z)

The driver's Z is the focal point's height above the tray: Z 0 focuses on
the bed, Z 3 focuses 3 mm above it, on the top of 3 mm material. With the
crumb tray out it is the height above the floor of the cut area instead
([below](#the-crumb-tray)). The lens is
a 2 in lens under a collimated beam, so the focal point moves 1:1 with the
lens and +Z is lens up; the travel is the lens carriage's 0.485 in
([The motion hardware](../machine/motion-hardware.md#the-lens-and-its-travel)).
Every head shares the lens screw and its travel, so the Z scale is a
constant: `$102` is 2.922 half-steps per millimeter (36 over the carriage's
12.32 mm), about 0.34 mm a half-step. What differs from head to head is the
step along the travel at which the hall sensor trips. That rising edge is
the one reference the head has, and the setup's Focus burn measures
the one number the head needs: `lens_hall_edge_z_mm`, the focal height above
the tray when the lens sits on it. A home in gfcloud mode leaves the lens on
that edge, sets Z to the number, placed on the whole step the controller
counts (so the reported position and the home position agree), and then
parks the focus at `lens_park_z_mm`, a user setting (default 3 mm; the runner
takes the whole half-steps from the edge to the nearest step at the park
height). The park and the Z envelope keep to the head's free travel as the
setup's Lens travel check found its stops (`lens_stop_below_steps`,
`lens_stop_above_steps`), or, until it has run or when the stops could not
be found, to the fallback window of ten half-steps below the edge to twelve
above; the lens is never driven onto a stop on a user's machine. The
defaults are the bench reference's, placeholders until those steps have
run. The homing
session answers the service's lens hunt as done without moving the lens;
the lens reference is the session's own, after the service goes quiet.
The lens is in the pulse path like X and Y (the driver writes
`cnc/motor_lock` 0 at its start): a job's or a jog's Z moves it, in
half-steps, at its drive current during a run and its hold current at
rest. The lens is never moved without a reference: the driver's Z soft limit
is always on, whatever `$20` says, and until Z is referenced it holds one
half-step: the Z envelope is that step's cell, 0.49 of a half-step either
side of it, so a line whose Z rounds to that step plans no Z step and runs,
and any other Z is refused (a jog with error 15, a program move with the
soft-limit alarm before it starts). Between a lens drop and rest the step
is the planner's, where the queued motion ends; at rest (the controller and
the kernel idle), and after a reset, it is where the lens stopped. The hold rests on the Z homed bit,
which the core keeps only while a homing cycle names Z, so `$44`-`$46` are
pinned ([The XY scale](#the-xy-scale)): a `$44=1` from a sender answers
ok and changes nothing. X and Y join it after a home: a
successful home turns the driver's X and Y soft limits on with the bed as
the envelope (from the home corner to the far edges, `$130` by `$131` unless
the bed check measured them; [Homing](homing.md#the-far-edges)), whatever
`$20` says,
and whatever invalidates the position (an underrun, a stream fault, late
step events that owed X or Y a full step, a soft reset whose position
cannot be read back, a soft reset during the
web-service homing session, a new homing session) turns them off again
([Homing](homing.md#the-position-after-a-home)). In practice Z is referenced from the
start: forgectrl sweeps the lens onto its hall edge before the controller
exists, and the driver takes that reference on its first protocol pass
outside Alarm, once the core has loaded its settings and settled the
position, which
opens the envelope to the head's free travel (the found stops, a half-step
of slack at each end). The daemon steps the lens over GPIO, which the kernel
counters never see, so the driver re-zeroes them at the reference and
anchors Z alone. A gfcloud home references the lens the same way and anchors
all three axes. Beyond the free travel, referenced, the same refusal. The
panel's Machine tab shows the reach, and Z reads its height while X and Y
still show as unreferenced
([Homing](homing.md#the-lens-reference-at-every-start)).

### The crumb tray

The crumb tray comes out for work taller than it allows. The work then sits
on the floor of the cut area, `tray_offset_mm` below the tray (1.35 in,
34.29 mm, by default, as measured on the bench reference; held to 13 to
60 mm), and Z is the focal height above that floor. `M103 P1` sets the tray
out and `M103 P0` sets it in; any other `P`, a missing `P`, or an axis word
on the line is an error (28, 39, 31) and changes nothing. The M-code is
synchronized: the planner drains, and the switch waits for the kernel to
finish playing the move before it, the wait a package's M-code makes
([A package's M-code](extensions.md#a-packages-m-code)), before the frame
changes. The Grbl sender is told `[MSG:Tray out]` or `[MSG:Tray in]`, also
when the mode it asked for already stands.

Nothing moves: the driver moves the numbers. The Z position, the home
position, the Z envelope (a referenced one, or the one pinned where an
unreferenced lens stands), and the anchor's Z all move by the offset in
whole lens half-steps, the offset times `$102`, rounded (1.35 in is 100
half-steps, 34.22 mm), so nothing drifts by rounding. The lens reference at
a controller's start and a gfcloud home take the edge in the frame of the
mode that stands. The park after a home is counted from the edge, so the
lens parks in the same place in both modes and only the Z it reports
differs: on the bench reference with the defaults, Z 3.08 with the tray in
and Z 37.30 with it out. The offset is larger than the lens's whole travel,
so the two modes' Z ranges never overlap: a program written for the other
mode that commands Z stops at the Z soft limit instead of running out of
focus.

The mode persists across a soft reset, a controller restart, and a reboot:
the marker `/data/forgefirm/tray.out` means the tray is out. The controller
is its only writer. It writes the marker, synced, before the frame changes,
so a mode that cannot be saved does not change, and a job that asked for it
is held with a message. forgectrl reads the marker for the panel, and
refuses a change of `tray_offset_mm` while the tray is out, so the offset in
force never changes under a live frame. The panel's switch is the controller
port's `tray` op ([The controller port](controller-port.md)). The setup's
laser burns need the tray in ([Setup](../../usage/setup.md#the-laser-burns)).

Host tests: `tray_test.py` on the null-sink controller build, in the
driver's CI (the shift and its envelope, the errors, the wait for the move
before it, the port's `tray` op and its refusals, the mode across a soft
reset and a restart, an unreferenced lens, and a camera
home in both modes), and `lens_home_test` for the offset on the step grid.

## Where the driver sits in the safety design

Every software layer sits *in front of* the hardware chain: it can only
withhold FIRE, hold the lock, or starve the charge pump. None can produce
emission the hardware would not allow. The driver's layer is the armed
window, the disarm, the dose model, the coolant fire gates, the safety
door, the button, and the witnesses, described above. The kernel's layer is
on [The kernel module](kernel-module.md), forgectrl's on
[forgectrl](forgectrl.md), and the chain itself on
[The safing chain](../machine/safing-chain.md).
