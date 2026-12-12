---
title: Homing
---

# Homing

The machine has no limit or home switches as it ships. This page describes
how ForgeFIRM establishes an origin in each mode: camera-referenced homing
through the Glowforge service, what the controller assumes when it runs
unhomed, and the planned limit-switch cycle.

- The operator's view (when to home, what the panel shows, the settings) is
  [Homing](../../usage/homing.md).
- The origin, the work area, and the Z reference are
  [The motion hardware](../machine/motion-hardware.md).

## The homing methods

`homing_mode` in `/data/forgefirm/forgefirm.conf` selects what `$H` does. The panel's
Machine tab sets it, and the driver re-reads the file on every `$H`:

- `gfcloud`: camera homing through the Glowforge web service, the same cycle
  the factory machine runs. A cycle takes roughly a minute.
- `manual`: `$H` releases the X and Y motors, the operator puts the head
  against the gantry stops by hand, and the release's end declares that
  spot X0 Y0, or minus `manual_home_x`, `manual_home_y` and then jogs the
  head to X0 Y0 ([Manual homing](#manual-homing)).
- `switches`: the planned limit-switch cycle. `$H` is refused (error 53).
- `none`: `$H` is rejected (error 5).

The core's own homing cycle never runs: `$22`'s homing bits are pinned off
whatever a sender writes ([The grblHAL driver](grblhal-driver.md#the-xy-scale)),
so `$H` under `none` and `$HX`, `$HY` and `$HZ` under every method answer
error 5.

The methods are rows of one table in the driver, `homing_providers[]` in
`glowforge_homing.c`: an id, a kind, and the function `$H` runs. The kind is
a property of the code, never of configuration. A `builtin` provider is a
function in the driver. A `runner-fd` provider hands the pulse device to a
root process that moves the machine; it suspends and resumes the stream
engine around its session, and it is refused while the motors are released.
Every provider ends in the same completion code: the soft limits, the
planner's position, the kernel counters cleared, the anchor written, the
core's homing-completed event, and the idle state.

## Camera-referenced homing in GRBL mode

### What the driver does

`glowforge_homing.c` in the grblHAL driver registers a driver `$H` that
shadows the core's homing cycle. Under `gfcloud`:

1. The driver **suspends the stream engine**, and only from a fully idle
   kernel: closing the flock'd pulse-device fd mid-program is an emergency
   stop, so a handover never happens with a run in flight.
2. It **forks the homing runner**, `/usr/sbin/gfhome.py`. The runner
   inherits the brokered pulse device and its environment (`GF_PULSE_FD`),
   so the handover opens and closes no device and never moves the 40 V rail
   ([forgectrl](forgectrl.md)). The runner's configuration is
   `/data/forgefirm/gfhome.conf`, seeded from `/etc/gfhome.conf.sample` on first
   run. The runner also reports job state to the cooling engine in the
   driver's place, which reports nothing while the session runs, so the
   driver hands it the report channel's secret at its spawn
   ([The cooling engine](cooling-engine.md)).
3. While the session runs, the driver **pumps the Grbl protocol**, so the
   sender keeps getting status reports and does not time out. What the service
   does during it is the factory's own camera homing
   ([Factory firmware](../machine/factory-firmware.md)).
4. On completion it **reacquires the device** and re-applies the analog
   configuration and `step_freq`, then writes the homing anchor,
   `/run/grblhal.homed`, which forgectrl uses to serve position.

`^X` aborts the session (SIGTERM, then SIGKILL 5 s later) with `ALARM:6`, and the
position is lost ([Faults](grblhal-driver.md#faults)). A failure or a timeout
queues `ALARM:18`, like a failed core homing cycle; the budget is
`gfcloud_home_timeout_s` (default 300 s, held to 30 to 3600 s: a value
outside is clamped with a log line, as `gfcloud_home_x` and
`gfcloud_home_y` are to the axis travel either side of the origin). The `ok` for `$H` is sent when the
session ends, so a sender that waits for it waits the whole session while
the status reports keep flowing.

The runner is handed its share of the budget as a deadline on the monotonic
clock the two processes share (`GFHOME_DEADLINE`; the park's whole
half-steps come the same way, as `GFHOME_PARK_HALF_STEPS`): the budget less 30 s, or
half of a budget of 60 s or less, counted from the `$H`, so its own start-up
counts against it. The runner ends its session by then and keeps the rest
for its last steps: the lens moves, its stop and its socket close. Its
sign-in and its socket connect are waited for with the deadline and SIGTERM
watched. SIGTERM stops the machine from the runner's handler at once: the
running action is canceled, so a motion still loading never starts, the
kernel is stopped and the latch locked. The handler takes no lock the main
thread can be holding: a second SIGTERM that lands inside the handler
returns at once. The lens reference and the park read the stop before every
step, so a lens move under way stops at its next step, with the driver
rested at its hold current, and the run is not homed. The runner stops the
machine before it closes the socket.

### The homing session

The runner dispatches with `allow_print=False`, so a print can never run
inside a homing session. It reads the service's actions from the socket and
calls `dispatch_action` for each itself, because it judges every action as
it ends: a motion that did not run whole, a repeated correction, and the
quiet that ends the sequence. The
service's sequence, as it runs against the current service, is `settings`,
`hunt`, `lid_image`, a single corner move, `lid_image`, then silence: the
service takes a lid image, moves the head, takes another, and computes where
the head is ([The cloud protocol](../machine/cloud-protocol.md)). The hunt is
answered as done without moving the lens or playing its file: the session
borrows the service for its camera homing only.

Completion is guarded:

- The runner treats a hunt, plus at least one motion that ran whole, plus at
  least one motion window witnessed by the head accelerometer, plus 10 s of
  quiet as complete.
- A service that does not start homing (no hunt) within 120 s fails the
  session.
- A run of near-identical service corrections aborts: four motions in a
  row, each ending within 60 microsteps of the one before on both axes. The
  machine is not physically moving.
- **A quiet service without an accelerometer-witnessed motion window is a
  failure, not a homing.** Position counters advancing are not proof of
  motion.
- **A motion that does not run whole fails the session** at its end:
  canceled, stopped short (a fault, the cooling engine's stop), or ended
  with no step totals on record. The service goes quiet after it all the
  same, and the head is short of the home.

After the service goes quiet the lens takes the run's one reference, on the
hall sensor's edge, and the driver places it in Z.

The runner writes only what the session needs. Its first write locks the
laser latch, and the next turns the head emitters off (the measuring laser,
the UV LED and the white LED). Every motion it plays starts locked and
refuses a FIRE byte before the ring. It leaves the button lamp to the GRBL
controller, in its start, its motions and their ends, and the lid lamp's
level and the rail to forgectrl: its images go through forgectrl's snapshot,
the only capture path, and a snapshot forgectrl does not deliver fails the
action. It leaves the controller's step settings (tick, ramp,
microstepping, decay and currents) standing at its start, and writes its
own only for a motion the service asks it to play, just before that
motion's feed; the driver writes the controller's again when the session
ends. It writes no `cnc/enable` and
starts only from an idle kernel: a stepper fault met there is not the
session's to clear, and the session fails
([forgectrl](forgectrl.md#pulse-device-ownership)). Run by hand with no
broker, the runner enables the rail once at its start, as the cloud client
does.

### The lid

Homing is lid-gated in practice, even though the grblHAL core does not see
the door signal during `$H`. The session's move to the home corner is an
ordinary motion action: refused with the lid open, and stopped if the lid
opens partway through. The camera steps need the lid closed anyway
([The video pipeline](video-pipeline.md)). Only the lens (Z) **hunt** inside
the session ignores the lid, and in GRBL mode a hunt happens only inside a
homing session; there is no hunt outside one.

### What the session needs

- **A service session.** This is the factory homing method, so it signs in
  to the Glowforge service with the machine's built-in identity (the fuse
  serial and password), or with the `gf_serial` / `gf_password` overrides
  ([Cloud mode](cloud-mode.md)), and names its software as
  `ForgeFIRM/<version>` through the User-Agent, as cloud mode does. The
  service holds one session per machine.
  It is the one part of GRBL mode that needs the service, and an internet
  connection.
- **The lid closed**, for the motion and for the camera captures.
- **An upstream coolant sensor that reads.** The session's moves are motion
  actions of the cloud client, which refuses one while that sensor gives no
  reading ([Cloud mode](cloud-mode.md#header-enforcement)).
- **The head accelerometer**, as the motion witness.

### The position after a home

After a successful session the machine coordinates are set to
`gfcloud_home_x` and `gfcloud_home_y` on the step grid (defaults 0 and 0;
either may be negative, and then the work envelope reaches back to the home
position on that axis, since the head stands there). Those two keys belong to
this provider alone, as `manual_home_x` and `manual_home_y` belong to the
manual one: no provider reads another's. Z is set to the park
height: the runner leaves the lens on the hall's rising edge, whose focal
height the setup's Focus burn measured (`lens_hall_edge_z_mm`), then moves it the
whole half-steps to `lens_park_z_mm` (default 3 mm), inside the window every
head reaches without touching a stop
([The grblHAL driver](grblhal-driver.md#the-lens-z)).
The factory home is the machine origin, the back-left corner,
with the workspace all-positive from there
([The motion hardware](../machine/motion-hardware.md)). The position is then
anchored, and the panel shows it normally. A successful home also turns the
driver's X and Y soft limits on, with the bed as the envelope (to the far
edges, [The far edges](#the-far-edges)), whatever `$20` says; they go off with the anchor whenever the position is invalidated
([The grblHAL driver](grblhal-driver.md#the-lens-z)).

## Manual homing

The operator's procedure is [Homing, Manual homing](../../usage/homing.md#manual-homing).

### The `manual` provider

`$H` under `manual` is accepted in Idle or Alarm, as every provider is.
With `manual_home_release` on (the default; `0` turns it off) a `$H` that
finds X and Y energized releases them for the home and answers `ok`: the
release `$MD` makes ([The motor release](#the-motor-release)), marked as the
home's, whose end runs the home. The sender reads `[MSG:Warning: Motors
released for the home: push the head to the gantry stops, then close the
lid or press the button]`. A `$H` that finds them released, and every `$H`
with the key at `0`, runs the home at once.

The home waits for the kernel to finish any decel tail, energizes X and Y if
they are released, and then declares the position: `sys.position` X and Y to minus
`manual_home_x` and `manual_home_y` on the step grid, X and Y added to the
homed mask, the kernel counters cleared, and the anchor written with the
source `manual`. The two keys are how far in front of the gantry stops the
origin lies, and they belong to this provider alone. Unset, the gantry stops
are X0 Y0. They are never negative (forgectrl refuses one, and the driver
holds a hand-edited value to 0 up to the axis travel, with a log line). The
work envelope starts at the origin, so the strip between the stops and the
origin is outside it, and ends at the far edges
([The far edges](#the-far-edges)). Z is not touched: its position, its
reference, and its envelope stay as they were, and since the counters are
cleared for all three axes the anchor carries the height the lens stands at.

With no offset nothing moves: there is no stream suspend, no runner, and no
pulse byte. With one, the sender is told where the head was declared, and the
driver jogs the head to X0 Y0 at the X and Y rate limit through the core's jog
(`mc_jog_execute`), pumping the protocol until the jog ends and the kernel has
played its tail, and only then does `$H` answer; a sender's next line never
meets the jog. The jog is the motion that ships dark whatever the modal
spindle state is ([The grblHAL driver](grblhal-driver.md#laser-control)), and like every jog
it runs with the lid open, since the door is hidden from the core while it
jogs; a jog cancel, a feed hold, a cooling verdict, or a reset ends it. The
core acts on a jog cancel when its main loop reads it out of the input
stream, and that loop is waiting for `$H`, so while the jog runs the driver
turns a jog cancel into a motion cancel itself. The
home stands however the move ends, and a move that ends short of the origin
is reported with where it stopped, unless the stream drops it under the move
as it would under any other move (an underrun, or late step events that owed
X or Y a full step). There is no lid gate on the home
itself: the lid is open while the head is being pushed.

The sender gets a warning at every manual home, and the anchor names its
source so a reader can tell a position a hand declared from one the machine
found. The soft limits are exactly as true as the placement: a misplaced home
shifts the whole envelope, so a move inside the limits can reach the frame.
That is a mechanical matter and never an emission one. The crash watch is not
a backstop for it, since it arms only inside the laser's armed window
([The cooling engine](cooling-engine.md)).

### The far edges

Every provider ends X's and Y's envelope at the same far edges:
`envelope_x_mm` and `envelope_y_mm`, the machine coordinates the Setup
page's **Bed size** check measured, counted from the origin (so a changed
manual home offset moves them by the same amount)
([Setup](../../usage/setup.md#bed-size)), and the axis travel (`$130`,
`$131`, pinned to the board's: [The XY scale](grblhal-driver.md#the-xy-scale))
while they are unset. The driver reads them at every home, and holds
a value to 50 mm up to the travel plus 30 mm, with a log line; forgectrl
refuses one outside 50 to 600 mm. The travel keeps a margin the factory took
for its tolerances, which the check gives back: the operator jogs the head
to each far end, watching it, and the edge is set 1 mm short of where they
stopped.

For the measurement the check opens the envelope through the controller
port (`envelope open`): X's and Y's far edges go to the travel plus 30 mm,
for the port's jogs alone
([The controller port](controller-port.md#the-sender-goes-first)). `envelope
apply` sets them from the keys again without a home. A home, a soft reset, a
Grbl sender's line, and the port's client going away each close an open
envelope.

### The motor release

`glowforge_release.c` registers two system commands, the way `$H` is
registered. A manual home's release is the same release, made by `$H`.

| Command | What it does |
|---|---|
| `$MD` | Waits up to 3 s for the kernel to finish a move's tail, then releases X and Y by taking their step currents (`pic/x_step_current`, `pic/y_step_current`) to 0. On the bench reference that lets the gantry and the head move freely by hand, with the steppers' detents still felt; the drivers stay enabled and the 40 V rail stays up. Accepted in Idle or Alarm with the kernel idle, and refused while a laser job is armed or arming. It drops the X and Y reference at once (homed bits, soft limits, their part of the anchor) and keeps Z's. |
| `$ME` | Energizes X and Y: the hold currents. The position stays invalid until a home. The machine returns to the state it was in before the release, so an alarm that was already standing is not cleared. Under `homing_mode = manual`, the `$ME` that ends a release `$H` made runs the manual home instead: it energizes, declares the position, and leaves the machine Idle and homed. |

**The operator at the machine ends a release as `$ME` does**: a press of the
button, or the lid going from open to closed. The switch poll
(`glowforge_switches.c`) sees both in a read that succeeded, and the release
module runs `$ME` as a line of the protocol loop at its next pass, the way a
sender's own runs. The lid's edge is the lid switches' alone; the Pro's
interlock loop is no part of it. A press counts with the lid open or
closed, and a button reserved for a prompt
([The reserved button](cooling-engine.md#the-reserved-button)) ends no
release. A controller that starts over a release takes it over as `$MD`'s,
whoever made it.

**While released, the controller refuses every motion, and nothing but the
operator's own act energizes the motors**: `$ME`, the button, the lid
closed, or a manual `$H`. The operator's hands are on the
gantry, and a stray jog from a sender or the panel must
not snap the rotors to a detent under them. The lock is the core's own alarm state
(ALARM:11), where the core refuses every g-code line and every jog with an
error, whoever sent it. The driver makes the lock unpickable:

- `$X` is shadowed and refused (error 9) while released.
- A soft reset leaves the alarm standing, as the core does for any alarm.
- A `runner-fd` homing provider is refused, since its session would energize
  the motors and move the head.
- The realtime poll puts the alarm back if anything else clears it.
- The driver's current scheme writes 0 to X and Y, and nothing else, for as
  long as the release is held, so neither the run nor the hold posture can
  energize them.
- The release leaves a marker, `motors.released`, in the state directory. A
  controller that starts over it (the one before it died, or was restarted)
  takes the release over before it writes its first current, and comes up
  locked. Its readers test only that it exists, so the release is saved
  once the file is made, even when its write fails. A marker that cannot
  be made leaves the release in force for
  this controller only: the sender reads `[MSG:Warning: Motors released,
  but not saved: a controller restart energizes X and Y]`, the log has the
  error, and forgectrl does not see the release. An `$ME` that cannot
  remove the marker still energizes, and the sender reads
  `[MSG:Warning: Motors energized, but the release marker could not be
  removed: a controller restart releases X and Y again]`.
- forgectrl reads the same marker: the button blinks magenta
  ([The button's light](forgectrl.md#the-buttons-light)), its motion probe
  is skipped, and a switch to cloud mode is refused while it stands. Its lens sweep before a new
  controller still runs, since the lens is not released, and it waits for
  the lid and the interlock to close like every start
  ([forgectrl](forgectrl.md#mode-supervision)).

A refused line gets a `[MSG:]` that says the motors are released, at most one
every two seconds.

## Homing in cloud mode

Cloud homing is camera-based, in the same way: the service takes a lid image,
moves the head, takes another, and computes where it is. The lens hunt
references Z against the hall sensor: down until the sensor lets go, then up
until it trips, in full steps, each leg bounded alike on every head: the
whole travel ForgeFIRM takes (36 half-steps) plus 14 half-steps, 25 full
steps, whatever the setup's lens travel check found. A leg down from the
top stop crosses at most the head's stop-to-stop travel, since the sensor
lets go above the bottom stop, and a rotor that starts against a stop can
lose up to two full steps: about 21 full steps on the bench reference's
38-half-step travel. The 25 cover any head up to a 44-half-step travel. A dead
sensor ends the reference at that bound, the hunt failed and the lens
driver rested. What
a hunt's stream may play, and when the lid gates it, is on [Cloud
mode](cloud-mode.md).

- **Connecting zeroes the machine's counters** at the head's current
  position. GRBL-mode coordinates do not survive a switch to cloud mode and
  back: re-home after switching.
- **The connect-time hunt.** A process's first settings report carries the
  machine's values, and the service answers it with its connect-time hunt: a
  Z home, the service's hunt stream, and the home offset. A report in the
  reconnect form (no values) makes the service keep the head position it
  already has instead, which is what the factory client does on every
  reconnect within a session. `gfcloud.py --no-hunt` starts that way on
  purpose ([Cloud mode](cloud-mode.md)); a print placed on a stale head
  position can run the gantry into a rail, so a fresh boot always reports
  the values and gets the hunt. So does every switch from GRBL mode to
  cloud mode, even one where the head has not moved since the client last
  ran: forgectrl writes no marker and passes no `--no-hunt`.
- **The service dead-reckons position** from the hunt onward. After any
  mid-job abort it re-hunts, and after a completed print it issues a
  `lid_image` and a Z re-hunt. The park after every print, finished or
  aborted, matters for that reckoning: a park cut short would offset every
  motion until the next camera home, which is why the park ignores the lid
  and the cancel flag ([Cloud mode](cloud-mode.md)).

## The lens reference at every start

The lens does not wait for a home. Before any controller starts, forgectrl
sweeps the lens onto the hall sensor's rising edge in the motion-verify
window, and the controller reads the focal height of that edge out of
`lens_hall_edge_z_mm`. A controller moves the lens (a sender's Z, a camera
home's park, a cloud session's own homing), so every controller exit drops
the reference, and forgectrl sweeps the lens again before the next GRBL
controller starts. Z is therefore referenced on every start, on its own,
while X and Y wait for a home ([forgectrl](forgectrl.md#mode-supervision)).
The exceptions are a sweep that cannot reach the edge, and a setup step
that moves the lens and then cannot put it back on its edge
([forgectrl](forgectrl.md#the-setup-burns-and-the-lens)): the controller
then starts with Z unreferenced, and refuses Z moves.

A lens that cannot reach its edge behind the motion probe is a **hard
fault**, not a fallback: the lens motor is wedged, the carriage is jammed,
or the hall sensor is dead, and a machine whose focal height would be a
guess does not get to run. The supervisor holds every controller down and
the panel names the reason. The sweep's legs have the cloud lens
reference's bound ([Homing in cloud mode](#homing-in-cloud-mode)): a leg
that cannot reach its transition fails at 25 full steps, about 4.5 s at
the 180 ms step cadence, and a whole sweep takes at most 50 steps, about
9 s.

## Running unhomed

**The machine cuts fine unhomed** in GRBL mode. Without a reference, X and Y
are relative to wherever the head happened to be when the controller started,
so the panel shows them in red to say so, and the sender should use a
job-start mode that does not depend on machine coordinates
([GRBL mode](../../usage/grbl-mode.md)). After a successful home the position
is anchored and shown normally. Z is the exception: it carries its own
reference from the start, so it reads normally while X and Y do not.

Position comes from the kernel step counters, anchored through
`/run/grblhal.homed`, which the controller writes. forgectrl serves it from
there and never queries the Grbl socket ([forgectrl](forgectrl.md)). The
anchor names the axes it references, so the lens reference anchors Z alone
and a completed home anchors all three. Its last field names what set it:
`gfcloud`, `manual`, or `startup` for the lens reference.

Anything that invalidates position (an underrun, a stream fault, a soft reset
whose position cannot be read back, a soft reset during the web-service
homing session) drops the anchor deliberately, so a stale origin cannot be
reused. A motor release drops
X and Y from it and keeps Z, and so do late step events that owed X or Y a
full step; late step events that owed the lens a full step drop Z from it
and keep X and Y, and the lens holds the step it comes to rest on
([The grblHAL driver](grblhal-driver.md#faults)). Z is never driven blind, homed or
not: the lens carriage is referenced against the hall sensor's edge, low in
its travel ([The motion hardware](../machine/motion-hardware.md#the-lens-and-its-travel)).
