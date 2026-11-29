---
title: Pulse feeder contract
---

# Pulse feeder contract

`/dev/glowforge` is the pulse-stream ring device of `glowforge.ko`. This
page is the contract a feeder must obey: the device semantics, the
run-control attributes, live appends and backpressure, end-of-data and
underrun, the dead man's switch, and backtrack. The byte layout and the
hardware ring (SDMA + EPIT into a GPIO register) are on
[Step engine](../machine/step-engine.md). The other attributes of the module
are on [Kernel module](kernel-module.md). This page is the authoritative
text of the feeder contract.

Everything here is enforced by the SDMA script and the driver. It is not
negotiable at run time.

## The ring, and two ways to fill it

The ring itself, and the two ways a controller uses it (GRBL mode's live
stream and cloud mode's preload), are on
[Step engine](../machine/step-engine.md#the-ring-and-two-ways-to-fill-it).
The GRBL-side feeder is on [grblHAL driver](grblhal-driver.md); the cloud
preloader is on [Cloud mode](cloud-mode.md). What follows is what a feeder
must obey either way.

## Ring size and the reserved pool

The ring size is the `ring_mb` module parameter: the size in MiB, a power of
two from 1 to 1024, default 32. An invalid value is logged and the default
is used. The ring must fit the cnc reserved-memory pool (`cnc-pulsebuf` in
the device tree), a size-aligned no-map pool of 32 MiB that the device tree
reserves for it; the pool is described on
[Image and BSP](image-and-bsp.md#the-reserved-motion-memory-pool). A
`ring_mb` larger than the pool fails the ring's allocation, and with it the
stepper driver's probe: the driver does not bind. The ring bounds no job's
length: a cloud-mode job longer than the ring is fed as it drains
([Pacing and backpressure](#pacing-and-backpressure)).

A writer must leave 32 KiB of ring unwritten behind the play head. The gap
is retained history: 32 KiB is 3.2 s at the 10 kHz print tick, and it
survives any fill, live-fed or preloaded, so a pause always has at least
this much to back into.

## The device: /dev/glowforge

Write/Seek/Lock, Binary, ring (size = the `ring_mb` module parameter,
default 32 MiB; power of two, must fit the cnc reserved-memory pool).

Interface to the pulse-stream ring buffer. **Exclusive-open:** a second open
fails with EBUSY, so one process holds one fd and routes every write and
seek through it. An fsync is refused with EINVAL, and so is a read on a
descriptor opened for reading (a write-only one, as forgectrl holds,
answers a read with EBADF). Once root
unbinds a driver the stepper driver depends on (the 40 V regulator's),
which removes the stepper driver under the open fd, every write, lock and
seek on that fd answers ENODEV, and its close only lets go of the driver
data ([Kernel module](kernel-module.md#probe-bind-and-remove)).

| Seek to | Effect |
|---|---|
| 0 | Clear program data, byte counters, and position counters |
| 1 | Clear program data and byte counters |
| 2 | Clear position counters |

A seek is refused with `-EPERM` while a program is running.

Locking the file (`flock LOCK_EX`) arms the **dead man's switch**: if the fd
is closed while locked and a program is running, the device performs an
emergency stop. The switch is per-holder state: every fresh open starts with
it disarmed, shared locks (`LOCK_SH`) are rejected with EINVAL, and
`LOCK_UN` disarms.

A fresh open also sets `cnc/ignored_faults` back to 0, so the new holder
starts with no stepper fault ignored. Unless a run is in flight or
starting, it sets [`streaming`](#streaming) back to 0 too, so the new
holder's first run ends at its last byte unless it declares a live feed
itself. A run in flight keeps the flag it started with to its end.
`cnc/motor_lock` carries over: a holder that locks the motors before its
open keeps them locked.

Every final close of the device locks the laser latch for both of its
holders, the controller and the cooling engine
([Kernel module](kernel-module.md#laser_latch)). A feeder unlocks the latch
with `cnc/laser_latch`, its own hold only; that unlock is refused with
`EBUSY` while the cooling engine holds, and nothing changes then. The open
itself has no rail side effect; the 40 V rail moves only on `cnc/enable`
and `cnc/disable` writes.

Under ForgeFIRM, forgectrl opens the device once and holds it for its
lifetime, and the controllers inherit the fd (`GF_PULSE_FD`). A controller
crash is therefore not a final close, and the supervisor is the dead-man for
its writers. That arrangement is on
[forgectrl](forgectrl.md#pulse-device-ownership).

## Run control attributes

These attributes live under `/sys/glowforge/cnc`.

### run

Write, ASCII, 1

Writing "1" switches the device to the "run" state from "idle" and starts
executing the loaded program. Every run started this way resets the laser
duty to zero (see [Power bytes](#power-bytes)). The text each command
attribute takes is on the kernel module page
([Level and on/off writes](kernel-module.md#level-and-onoff-writes)): `run`
takes `1` alone.

A run, a resume and a backward run start from "idle" only. In any other
state (running, disabled, fault, underrun) each is refused with `-EPERM`.
The 40 V rail comes on at [`enable`](kernel-module.md#enable) and at
nothing else: a run start never powers the steppers or the rail, so a
refused start leaves the rail as it was.

Run starts go one at a time: a run, resume or
backward run requested while another one is still starting is refused with
`-EPERM` before anything about it changes, and `step_freq` and `ramp_rate`
refuse changes with `-EBUSY` until that start is over. A `stop`, `halt` or
`disable` written in any state, and the dead-man close, refuse a start in
flight with `-EPERM`: a stop refuses every start that has already begun in
the driver. So does a stepper fault at the start's last check, whether
latched, still on its way to being latched, or only asserted on a fault line
that `ignored_faults` does not mask. A final close with no dead man's switch
armed (no `flock`) is not a stop: it locks the latch, and a start already in
flight on another path (a sysfs write) commits and plays dark. Once a
halt, a power-off or a reboot has begun, every run is refused with `-ESHUTDOWN`, one that was starting
included. A run requested on an empty ring is refused with `-ENODATA`,
logged at debug level. Bytes appended while the device runs
play as a continuation of that run, unless the run has already reached its
end of data. A run whose head sync fails (the module cannot read the
engine's place in the ring) is refused with `-EIO`, never with `-ENODATA`:
an unreadable ring is not an empty one, and the module logs the fetch's
error (`context fetch failed`).

A run is refused with `-EIO` as well while the engine's state is unknown.
The module talks to the SDMA engine through its command channel (channel
0), and a transfer there that timed out is not stopped: it may still land,
late, or never. So after any channel-0 transfer that timed out
(`-ETIMEDOUT`) or found the channel still busy with one that did (`-EIO`),
and after a transfer that changes the ring (a write's tail publish, a
clear, a run start's context writes) failed in any way, the engine may
play bytes the module does not count or miss bytes it does. A running
engine is halted when the failed transfer's answer reaches the module (the
state goes to `idle`): up to about 24 ms after a timeout, while the SDMA
driver waits for the channel to stop, and later when the caller runs at
normal priority under real-time load. The bytes played meanwhile are ones
the feeder wrote. Every run is then refused until a seek that clears the
program data (0 or 1) lands.
Nothing is rolled back, and a write that failed this way is not retried:
the feeder clears the ring and regenerates. Every feeder clears the ring
before it loads a job, so the next job runs normally.

The grblHAL step backend
([grblHAL driver](grblhal-driver.md#from-g-code-to-pulse-bytes)) reads
`state` before it asks for a run. While `state` reads `running`, it asks
for none: its bytes go in behind what the device plays, and its request
waits and ends with its stream. At `underrun` and at `fault` it asks, and
[Faults](grblhal-driver.md#faults) says what it does with the answer. At
any other state, it asks for a run only when the ring holds exactly the
bytes that it wrote for that run. The processed count of
[`position`](kernel-module.md#position) must equal the backend's own count
of bytes written before the run's first byte, and the program size must
equal its count of bytes written, until the size saturates. Anything else
is a stream fault: the residue of a stop that another writer made, or
bytes that another writer added. So is a `state` or a count that cannot be
read. Past its run start, while the backend owns bytes of the stream it
feeds, any state but `running` is a stream fault. With `streaming` set, a
run out of data ends in `underrun`, never in `idle`. `-ENODATA` at the
backend's own run start is a stream fault too.
A stream that has faulted drops its request and asks for no run, and what
the ring still holds waits for the reset.

### stop

Write, ASCII, 1

Writing "1" performs a controlled stop of a running program: the step
frequency ramps down to the minimum at `ramp_rate` and the device switches to
the "idle" state, with no steps lost, so the reported position stays accurate
([Step engine](../machine/step-engine.md#stopping-and-resuming-at-the-hardware-level)).
For an immediate stop with no deceleration, at the cost of possibly losing
steps, see `halt`.

In the "underrun" state, writing "1" acknowledges the underrun and returns
the device to "idle" (re-home before the position is trusted). In "idle"
and "disabled" it changes nothing. In "fault" it is refused with `-EPERM`.
In every state it refuses a run start in flight ([`run`](#run)).

### halt

Write, ASCII, 1

Writing "1" performs an immediate stop of a running program: pulse-data
processing ends at once with no deceleration, and the device switches to
the "idle" state. As with `stop`, the laser-enable line is released (laser
off) and the step lines are driven low, while the stepper motors remain
powered. Unlike `stop`, there is no controlled ramp-down, so if the machine
is moving at speed the motors may lose steps (overshoot) and the reported
position may no longer be accurate. Use `halt` for an immediate or
emergency stop where stopping promptly matters more than preserving
position; use `stop` for a clean, position-preserving stop.

In the "underrun" state, writing "1" acknowledges the underrun and returns
the device to "idle", as `stop` does. In "idle" and "disabled" it changes
nothing. In "fault" it is refused with `-EPERM`. In every state it refuses
a run start in flight ([`run`](#run)).

### resume

Write, ASCII, -268435455 to 268435455

- **Negative values:** laser disabled. Accelerate backward, run the number
  of specified bytes, then decelerate and stop. A backward run plays,
  inverted, exactly the bytes the program played, newest first, so the
  resume that follows replays them over the same path. Refused (EPERM) if the
  request is longer than `max_backtrack`: the run is never quietly
  shortened, because a caller sizes the laser-on lead of its resume to the
  distance it asked for, and a silent shortfall would put the beam back on
  ahead of the pause point. A live feed is backtrackable on the same terms
  as a preloaded program: what bounds the walk is the ring's retained
  history, not how the ring is filled.
- **Positive values:** accelerate forward, run the number of requested
  bytes with the laser held off, re-enable the laser at that byte, and
  continue the program normally. The hold and the release are the SDMA
  script's own (a mask it applies to every word it writes and clears at
  the waypoint byte), so the lead is exact to the byte. The lead must
  outlast the acceleration: a lead shorter than the bytes the resume plays
  below `step_freq` is refused with ERANGE before anything about the run
  changes, because a shorter one puts the program's FIRE bytes on the path
  below the commanded speed, at 900 Hz first. The acceleration starts at
  900 Hz and gains `ramp_rate` / 100 every 10 ms until it reaches
  `step_freq`; each 10 ms interval counts its bytes whole. At the 10 kHz
  print tick and the default `ramp_rate` that is 424 bytes; at a 28160 Hz
  tick, 3091. The count is in bytes at one byte per tick: a power byte in
  the lead plays in the same tick as the step byte after it, so a lead
  that holds power bytes ends sooner than its count.
- **Zero:** accelerate forward, continue the program without re-enabling
  the laser.

The byte count is a 28-bit waypoint counter; magnitudes at or above 2^28^
are rejected with EINVAL rather than silently truncated. A negative count
may also be written in its 32-bit two's-complement form: `4294967295` is
-1.

A write whose head sync fails is refused with EIO, as a [`run`](#run) is,
and a resume or a backward run is refused with EIO while the engine's
state is unknown ([`run`](#run)).
A backward run whose history bound cannot be read counts as one with no
history, and is refused with EPERM.

### max_backtrack

Read, ASCII, bytes

The longest backward run (see `resume`) the ring can still play: bytes it
has already played, that belong to this program, that are not overwritten,
less the bytes the controlled deceleration plays past the waypoint. That
tail is counted in ticks first: one 10 ms interval at each frequency the
ramp passes, from `step_freq` down to 900 Hz, each counted whole, and two
more intervals at `step_freq` for the waypoint and the ramp's updates
coming late. A backward run applies no power byte and takes each one in the
same tick as the step byte after it, so a program whose power bytes are
spaced by step bytes ([Power bytes](#power-bytes)) plays at most two bytes a
tick backward; the tail is two bytes a tick, and one more byte for the
waypoint's own tick: 1323 bytes at the 10 kHz print tick and the default
`ramp_rate`. A softirq delay past that allowance, on a backward run asked
at the bound, reaches the dead stop: the run is dark, and under
`streaming` it ends as an underrun, which loses the job. At the 10 kHz
print tick the allowance is about 86 ms for a program with no power bytes
and about 20 ms for one dense with them. Once a live feed has
wrapped the ring, the byte one whole ring behind the write position stays
out of reach, so a backward run never stops where the ring would read as
empty. A pause reads this and sizes both its backtrack and the laser-on
lead of the resume that follows from it, so a pause early in a program (or
on a ring a live feed has just refilled) shortens the retrace instead of
failing it.

The floor is the retained gap: a writer must leave 32 KiB of ring unwritten
behind the play head, so 32 KiB of history (3.2 s at the 10 kHz print tick)
survives any fill, live-fed or preloaded. Each read performs SDMA channel-0
transactions.

### streaming

Read/Write, ASCII, 0-1

Declares how end-of-data is interpreted. A live feeder (one that streams
pulse data while the program runs, rather than preloading it) writes "1"
before starting a run: running out of data mid-run then transitions the
device to the "underrun" state instead of "idle", making buffer starvation
distinguishable from normal completion. Write "0" after enqueueing the
final bytes of a job so the terminal end-of-data counts as completion.
Default is 0 (factory/preload behavior: any end-of-data is a normal stop).
It takes exactly `0` or `1`, with one optional trailing newline; any other
text is refused with EINVAL.

At end-of-data the SDMA script itself forces the laser and step lines low
before signaling the host, regardless of this setting.

### underruns

Read, ASCII, count

Number of streaming underruns (see `streaming`) since module load.

### stop_requests

Read, ASCII, count

Number of stop requests since module load, wrapping at 2^32: every write
of `stop`, `halt` or `disable` that the command takes as a request (its
text accepted), and the dead-man close's halt, from any writer, in every
state, whether the request stopped anything or was refused (a `stop` in
`fault`). A run's own end, a backward run's, a fault and an underrun are
not requests and do not move it. It is read under the same lock the
requests are counted under. A writer that counts its own requests tells
another writer's stop from them by it, at idle and under a ramp too, where a
stop changes nothing and leaves no other trace: the cloud client reads it at
a print's arm and before every unlock ([Cloud mode](cloud-mode.md)).

### free

Read, ASCII, bytes

Free space in the pulse ring (already net of the reserved 32 KiB backtrack
gap): the largest write that succeeds at the moment of the read. The read
syncs the play position and counts the space in one hold of the ring lock,
the lock that every write and every clear holds. A read whose sync fails
(the play position cannot be read) answers the sync's error instead of a
number, never a count from a stale position. This is a diagnostic,
advisory readback, not the backpressure primitive: a feeder paces by wall
clock and takes the write's -ENOMEM return as the back-off signal (see
[Pacing and backpressure](#pacing-and-backpressure)). Each read performs
SDMA channel-0 transactions. Do not poll it for pacing.

## The feeder contract

Everything a streaming feeder (for example the grblHAL step backend) must
obey.

### Byte layout

One byte per EPIT tick. If bit 7 is clear, the byte is a step/laser
command; if bit 7 is set, the low 7 bits are a laser power level. The bit
table and the X, Y, and Z direction conventions are on
[Step engine](../machine/step-engine.md).

### Fixed byte density

There is no per-byte timing. The engine consumes exactly one byte per timer
tick at `step_freq`. All velocity is expressed as step **density** across
bytes (software DDS/Bresenham resampling of variable-rate segments into a
fixed-tick stream). `step_freq` is immutable while running or starting
(-EBUSY); a mid-run speed change is density, not clock.

### Effective rate ceiling

The script's per-byte execution time is about 6 µs: above about 165 kHz the
EPIT outruns the script and the effective consumption rate saturates
(measured on hardware: 164.6 kHz sustained at `step_freq=200000`). Plan
machine ticks well under that ceiling: the grblHAL driver's default tick is
112640 Hz, at 32 microsteps
([The XY scale](grblhal-driver.md#the-xy-scale)), and 20 to 50 kHz covers
realistic kinematics with a large margin.

### Power bytes

A power byte sets the laser PWM duty (7-bit, written raw into PWMSAR; full
range at the ~40 kHz carrier). Two rules:

- **One power change per tick.** A power byte applies its duty and plays in
  the same tick as the byte after it. A power byte that follows it in that
  tick is consumed without effect and ends the tick; the next tick starts
  afresh, so in a run of power bytes the first, third, fifth and so on
  apply. Runs of power bytes are allowed; to be sure a change applies, put
  a step byte between power changes. Running forward, a tick therefore
  plays at most two bytes: a power byte with the byte after it, or two
  power bytes, the second dropped. Running backward, power bytes are not
  applied, and a run of them plays in one tick with the step byte after
  it; [`max_backtrack`](#max_backtrack) allows two bytes a tick, so a
  program that pauses and backs up spaces its power bytes with step bytes.
- **Every run started without preserve_power (the plain `run` attribute)
  resets the duty to zero.** A stream must still send its first power byte
  before its first laser-on byte: its first pulses otherwise play at zero
  duty, not at the power it meant. A resume and a backward run keep the
  duty in force.

The cloud client checks every chunk of a downloaded job for this rule
before it writes it ([Cloud mode](cloud-mode.md#header-enforcement)).

### Termination

End every stream with laser-off bytes (bit 4 clear). The script forces the
laser and step lines low at end-of-data as a hardware backstop, but the
stream must not rely on it: it is the underrun safety net.

### Streaming protocol

Write `streaming=1` before a live-fed run. End-of-data mid-run then lands in
the `underrun` state (position no longer trusted; re-home) instead of
"idle", and new runs are refused until acknowledged via `stop` or `halt`. Write
`streaming=0` after enqueueing the final bytes of a job so its terminal
end-of-data counts as completion. A feeder that starts a new stream while
the kernel may still play the previous one's tail writes the 1 only after
the new stream's first bytes are in the ring: written before them, it turns
the previous stream's normal end into an underrun.

### Pacing and backpressure

Writes commit whole or not at all (no partials; 32 KiB of ring is
reserved as a backtrack gap): `-ENOMEM` when the ring has no room,
`-EBUSY` while a backward run plays, and the channel-0 read's error when
the play head cannot be read. One error comes after the commit: during a
run, a write whose tail publish fails answers that error with its bytes in
the ring, and leaves the engine's state unknown, so they never play
([`run`](#run)). Do not poll `free` for pacing: every read
costs two channel-0 SDMA transactions. Pace by wall clock
(`enqueued_target = elapsed * step_freq + queue_depth`) and treat -ENOMEM as
"back off". Keep the queue depth **bounded** (50 to 200 ms) so feed and
power overrides take effect promptly. A stream that starts behind bytes the
kernel still holds preloads only what the queue is short of
(`depth - (enqueued - processed)`), or each such start adds a depth and a
stop has all of it to play through. The ring (default 32 MiB, the
`ring_mb` module parameter) holds many minutes of stream, so depth is a
latency choice, not a capacity one. A feeder that produces under a lock
writes with the lock released: a write that blocks must never hold the step
producer. A producer that falls behind real time clamps its late events
forward onto later bytes; inside an armed window that clamp is a fault,
because the burst it compresses is energy where it was not commanded
([The grblHAL driver](grblhal-driver.md#faults)).

A whole-file preloader (cloud mode) buffers as much of the job as the ring
holds, about 1 MiB per 100 s of 10 kHz stream, so about 56 min at the
32 MiB default, and appends the rest as the ring drains.

Measured reference (i.MX6 Solo, `CONFIG_PREEMPT`, `SCHED_FIFO` feeder, full
CPU and I/O load): a 150 ms depth at 100 kHz ran 2 minutes with 0.2 ms worst
write latency and zero underruns.

### Do not write while running backward

A write during a backtrack would clobber the backtrack dead-stop. Such
writes are rejected with -EBUSY.

### Pausing a live feed

The 32 KiB the writer keeps clear is retained history, so a live-fed program
can back up and resume exactly like a preloaded one. Read `max_backtrack`
for the distance available, ask for no more than that (a longer request is
refused, not shortened), and lead the laser back on over the ground the
backward run retraced. Topping the ring up between the read and the
`resume` write can shorten the answer, so treat an -EPERM there as "read it
again", not as a fault. The lead must cover the acceleration (see
`resume`), so a pause whose history is shorter than that cannot resume lit:
end the program there instead.

### Recommended feeder shape

Hold the fd open and flock'd for the whole job (dead-man armed). Prefill
one queue depth. Write `run`. Top up on a 10 to 20 ms cadence by wall
clock. On `underrun`, raise a controller alarm, re-home, acknowledge via
`stop`, seek-clear, and regenerate. For feed hold or jog cancel use `stop`
(controlled deceleration) or `halt` plus seek-clear and regenerate.

## Progress counters under a live feed

The `position` attribute's two byte counters diverge past 4 GiB under a long
live stream, because one wraps and the other saturates. A feeder that compares
them for progress must track the wrap itself, or use its own count of bytes
written. The layout and the reason are on
[Kernel module](kernel-module.md#position).

## Fast beam stop on a feeder stall

The fast beam-stop path on a feeder stall is the ring-drain chain: the ring
runs dry, the SDMA script forces the FIRE and step lines low in the same
tick, the driver leaves the running state, the charge pump self-terminates
on its next 200 ms tick, and the HV watchdog disarms the chain. Cloud mode
preloads a job that fits the ring, so that ring does not drain on a feeder
stall (a job longer than the ring is live-fed past it, and can); that
residual is covered by the cooling engine's hung-controller dead-man
([forgectrl](forgectrl.md#watchdog-scope)): while a print is armed the cloud
client's reports carry its control loop's heartbeat, so a loop that hangs
goes silent ([Cloud mode](cloud-mode.md)). A feeder whose producer stalls
while its shipper keeps shipping (the grblHAL driver's two threads) never
lets the ring drain either: the shipper sets FIRE only on slots the
producer has covered, so the stretch past the producer ships dark
([The grblHAL driver](grblhal-driver.md)).
