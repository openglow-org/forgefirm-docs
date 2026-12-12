---
title: GRBL mode
---

# GRBL mode

GRBL mode turns the machine into a standard Grbl-speaking laser cutter. This
page tells you how to connect a sender, how the laser is armed and mapped, and
what pausing, stopping, the lid, and the button do.

!!! danger "Read the Safety page first"

    ForgeFIRM is not the manufacturer's firmware. Read [Safety](../safety/index.md)
    before you run a job.

GRBL mode is the default mode and the one to use for your own designs
([Modes](modes.md)). Every code and setting the controller takes is listed in
the [G-code reference](gcode-reference.md). How the controller turns G-code into the pulse stream, and
the state machine behind the behavior on this page, are in
[The grblHAL driver](../technical/forgefirm/grblhal-driver.md).

## Connecting

The controller speaks **Grbl 1.1 over TCP port 23**. Point LightBurn, UGS,
gSender, or any Grbl sender that connects over TCP at the machine's address
on port 23. Setup details and a first job are in [LightBurn](lightburn.md).

One sender at a time. A second connection takes the session only from a
sender that is idle, and that sender's console says why before it is
closed. While a job is under way (running, held, waiting for the button or at
an extension's M-code) the second connection is refused, and its console says
why. A sender whose link died without closing is found within about 11
seconds, mid-job too, so a network outage longer than that ends the
session. That is also why the web panel reads position from the machine's own
counters and never from the Grbl socket.

A TCP disconnect never stops the controller process. A disconnect during a
job holds the job where it stopped, a motion-only job too (see the table
below); the lines the controller had received and not yet run are dropped,
so a resume runs only what was already planned. On connect the console shows the
controller's banner. Jog from a sender's console with a standard jog command,
for example `$J=G91X40F1200`.

??? note "Running the controller by hand"

    Under ForgeFIRM the controller `grblHAL_glowforge` is a supervised child
    of `forgectrl`, which hands it the pulse device. You do not start it
    yourself. For bench or debug work it can run standalone once forgectrl
    is stopped (`/etc/init.d/forgectrl stop`): forgectrl holds the device for
    as long as it runs
    ([Pulse-device ownership](../technical/forgefirm/forgectrl.md#pulse-device-ownership)),
    so a standalone start beside it cannot open the device:

    ```sh
    GFSINK=/dev/glowforge grblHAL_glowforge -p 23 -e /data/forgefirm/EEPROM-glowforge.DAT
    ```

    Environment: `GFSINK` (the pulse device; unset = null-sink test mode).
    The machine tick is the microstep mode's: 28160 Hz at 8, the factory's
    own travel-move tick, doubled at 16 and quadrupled at 32. The stream's
    tick and depth overrides are test hooks, honored only in a null-sink run
    ([Building](../developers/building.md)). Standalone, the driver opens the
    device itself; a takeover that finds the motor rail off waits out a
    settle period (`rail_settle_s`) before it powers the rail, and one that
    finds it up leaves it up.

## Laser mapping and power

- `$32` (laser mode) is **on by default**, so `M3`/`M4` and `S` behave the way
  senders expect. `M4` gives dynamic power scaled with speed through
  acceleration ramps; `M3` gives constant power.
- `$30` is 1000, and S values map onto the laser drive with `S1000` = full
  power. Set your sender's S-value maximum to 1000.
- A power change lands at exactly the point along the path where it was
  planned, whatever else the machine is doing.
- An S value commands a fraction of the light, not a fraction of the pulses:
  the controller maps it through a measured dose curve onto the pulse density
  that delivers it. Every power level marks, low levels included.
  [LightBurn, Power](lightburn.md#power) explains the model as you meet it,
  and [Settings](settings.md) lists the laser keys.
- `$35`, the power floor, is derived from the `laser_floor_density` setting
  at every job. Do not type it; the controller overwrites it.
- A change to a laser power setting (`$30`, `$31`, `$33`, `$35`, `$36`) takes
  effect at the next button press, or at `M102`. `$$` reports the new value at
  once, but the mapping in force stays the one loaded at the last press. While
  the armed window is open the controller refuses these writes with `error:8`.

Fire only ever rides motion segments of laser blocks. Rapids (`G0`, and the
moves of `G28` and `G30`), canned drilling cycles (the ones the controller
accepts are listed on
[The grblHAL driver](../technical/forgefirm/grblhal-driver.md#laser-control)),
jogs and homing are fire-free by construction, not by convention, whatever S
and motion mode are modal, even with the laser on and
the button pressed: the Move panel never fires. During a jog your sender's
status shows a spindle speed of 0, as during a rapid; the next cut runs at the
S you set.

## Arming: the button press is part of every job

The first laser-on of a job does not fire. Instead the machine checks that it
is fit to cut, and then waits for you:

1. **Is the cooling healthy?** If the coolant is too warm or too cold, the
   machine refuses to arm and says so
   ([Cooling and fans](cooling-and-fans.md)). So it does while a fault waits
   for your **Acknowledge** on the control panel:
   `laser fire blocked: a fault waits for its Acknowledge on the control panel`
   ([The control panel](control-panel.md#the-page)).
2. **Is the print head there?** No head, no arming: the lens, the air assist
   and the beam sensor all live on it.
3. **The fans go to the cut profile**, so every moment the beam can fire is
   covered by running fans.
4. **The button breathes green and the job waits** for your press. Your
   sender keeps getting status reports, so it will not time out; they read
   `Idle`, and the console repeats `press the button to start the laser job`
   about every 30 seconds while the job waits. From your
   press the button is solid green: the laser is armed. While the job is
   paused or held, the button says what it waits for: blinking green when a
   press resumes it (breathing green once the laser has locked again, after
   a minute),
   solid amber while it waits on the machine's cooling, blinking amber while
   it waits for the lid, your sender, or the control panel
   ([The button](index.md#the-button)).

The mechanism behind each step is on
[The grblHAL driver](../technical/forgefirm/grblhal-driver.md#the-armed-window).

A press with the lid open does not arm the machine, and neither would the
hardware latch clear on it. The machine reserves the button for a prompt
that asks for it (a dialog that needs a press of the button, a package's check on
the Setup page, a package that asks the machine for a press), and its own
prompts ask only once the controller has read that: a press made for such a
prompt arms nothing, and the job ends in alarm 3; a job that starts while
the button is reserved is refused before the button breathes, and a paused
job does not resume on it. A package's page reserves nothing, so press only
for what the machine itself shows: a press made because a page said so,
while a job waits, starts that job ([Extensions](extensions/index.md)). A
press that left the hardware latch set arms nothing either.
A soft reset, opening the lid or the interlock, or a pause (`!`) cancels
the job instead, also in the moment between your press and the fans
coming up to speed; your sender's Stop ends it there too, with no alarm. If nobody presses within `laser_button_timeout_s`
(300 s by default), the job ends in alarm 3 with the laser locked again. The
cooling is checked once more **after** your press, so the window can never
open against a fault that appeared while the machine was waiting.

**One press covers one job, not one cut.** Once the job has fired, the
window survives `S` changes and `M5`/`M3` toggles, so nothing asks you again
in the middle of a job. It closes, and the laser locks again, when:

- an `M5` ends something that never fired: a test fire (an `M3` with a
  dwell and no motion, then `M5`) or a frame at `S0`. Its press served
  nothing lit, so the next job asks for its own;
- the job ends (`M2`, `M30`), the normal case. A `%` does not end a job
  that a sender streams: a file that ends on `%` alone closes its window
  by the idle time below;
- your sender disconnects or a different one connects, because the consent
  you gave belonged to that session;
- the machine has been idle for `laser_disarm_s` (60 s by default),
  whether or not the job sent an `M5`. The time also counts while a job
  sits paused and while you jog: a jog is not the job you consented to, and
  never keeps the window open. Until the window closes, the control panel's
  Jog card and an extension's jog are refused (your sender's own jog is
  not);
- the cooling engine's fail tier (`FIRE`, `CRASH`, `EMISSION`, `AIRFLOW`, `CRITICAL`):
  the machine stops the motion and locks the laser itself. `FIRE`,
  `CRASH` and `EMISSION` restart the motion controller (home again); `AIRFLOW` and
  `CRITICAL` end the job with alarm 3 or alarm 17 (home again after
  alarm 17);
- you open the lid or the interlock loop, also between jobs at Idle
  (opening the lid sets the machine's own latch, which only a press
  clears);
- your sender's Stop sends grblHAL's stop (`0x19`);
- the cooling service stops answering the controller for 3 s (a running
  job is held and the button blinks amber; once the service answers, the
  button breathes green, and a press resumes the job);
- the machine homes, by either method ([Homing](homing.md));
- anything goes wrong: an alarm, a reset, or a stream fault.

The next job asks for a fresh press, also when it starts right behind the
last one's `M2`. That is the same press the machine's own
hardware latch needs, which is why the software and the hardware can never
disagree about whether the machine is armed.

When the window closes with `M3` or `M4` still in force and no job paused,
the controller turns the laser off for you, so the next `M3` or `M4` asks
for the button.
The console says
`laser off (M5): the armed window closed - the next M3 or M4 asks for the button`.
A job that was only waiting (a sender that stopped sending, a long dwell)
does not carry on without the laser. Its next cutting move, a feed move
under an `S` above zero that it sent since, ends it with alarm 3 and
`the laser window closed while the job waited - job stopped; start it again`.

## Pausing, stopping, and faults

| You do | What happens |
|---|---|
| Feed hold (`!`) | Controlled ramp to a stop, position kept. A `!` that comes with a `~` in the same read (or just as a held job resumes on its own) wins: the job stays held. The ramp runs lit (velocity-scaled under `M4`), the stop is dark, and the disarm grace keeps counting. Feed hold cannot be turned off: the controller refuses `M53 P0` with `error:20`, and the lines after it too, until your sender sends an empty line or a `$` line. |
| Cycle start (`~`) | Resumes from the hold, lit from the first step: a pause is a sharp corner in time, and the corner rolloff governs its mark. If the window closed during the pause, the button breathes green first, and after your press the job resumes once the fans are back up to speed. A pause (`!`) sent after that `~`, before your press or after it, keeps the job held: nothing resumes, and the next `~` asks for the press again, unless the window had already opened (then the next `~` resumes the job with no new press, inside the disarm grace). Under a standing pause-tier verdict the resume is refused, and the job stays held where it stopped (below). |
| Your sender disconnects mid-job | The job is held where it stopped, and a laser job's window closes. The button blinks amber until a sender connects, and pressing it meanwhile does nothing. The next sender finds it in Hold: `~` resumes it (for a laser job the button breathes first, and a press resumes it), or `^X` ends it. A jog of the sender's that was running stops. |
| Jog cancel (`0x85`) | Controlled stop, jog abandoned, position kept. |
| Stop (`0x19`, some senders' Stop button) | Controlled stop, position kept, the job's remaining lines dropped. The laser locks at the stop, so the slow-down is dark, and the next job asks for its own press. |
| Safety door (`0x84`) | Nothing: the controller ignores the byte. The machine's door is the lid, and opening it is what stops a job (below). |
| Soft reset (`^X`) | The laser locks and the machine slows to a stop. The position stays true; after a job the machine is in Alarm and `$X` clears it. If the console says that the position cannot be read back, the machine is in alarm 17: send `^X` again, then `$X`, and home before you trust the coordinates ([Homing](homing.md)). |
| Soft e-stop (`0x9F`) | The machine stops as for a soft reset and enters alarm 10 (E-stop). `$X` answers `error:79` until you send `^X`; then `$X` clears it. |
| Press the button mid-job | Pause; press again to resume (below). |
| Open the lid or the interlock loop | The job is **canceled**, not paused (below). |
| Ring runs dry (underrun) | Motion stops instantly. Under a playing stream it is a fault, armed or not: alarm, latch relocked, position invalidated; re-home before trusting coordinates. Outside the armed window, an underrun as motion starts raises no alarm and the job goes on, but the position is invalidated all the same: re-home before trusting coordinates ([Homing](homing.md)). |
| Cooling verdict, pause tier (`OVERTEMP`, `COLD`, `WARMUP`, `SENSOR`, `FLAME`, `BUMP`, `EXT`, or a verdict gone stale) | Feed hold with the cut airflow on (a `WARMUP` holds with the fans idle); the deceleration runs lit and the stop is dark, and the button turns solid amber (blinking amber for a verdict gone stale: the control panel says why). A `SENSOR` for a shorted coolant sensor while a job cuts, past its warm-up ("a short"), is not a pause: the machine stops the motion, locks the laser and restarts the motion controller, as for `FIRE` and `CRASH`, so the job ends; home again before the next job ([The cooling engine](../technical/forgefirm/cooling-engine.md#low-temperature-the-floor-and-the-warm-up-hold)). When the verdict clears, the job resumes on its own. A job you paused yourself before the verdict (`!` or the button), or with `!` while the verdict holds it, stays paused: send `~` or press again once the verdict clears. A press of the button while the verdict holds the job is a resume, refused under the verdict; it pauses nothing, so a job that only the verdict held resumes by itself when the verdict clears. If the grace closed the window during the pause, the button breathes green first and your press resumes the job. A press or `~` while the verdict stands is refused, and the job stays held where it stopped: `laser fire blocked: a cooling gate is closed - the job stays held`. It does not keep the window open either. A `SENSOR`, `FLAME`, or `BUMP` that stood when the window closed needs your **Acknowledge** on the control panel once it clears: the job stays held until then, and after it the button breathes green and your press resumes the job. A press or `~` before the Acknowledge is refused the same way: `laser fire blocked: a fault waits for its Acknowledge on the control panel - the job stays held`. If the cooling service is not answering, a resume over a closed window ends the job with alarm 3. |
| Cooling verdict, fail tier (`FIRE`, `CRASH`, `EMISSION`, `AIRFLOW`, `CRITICAL`) | The machine stops the motion and locks the laser itself; nothing resumes the job, and the button flashes red, fast while the cause lasts ([The button flashes red](troubleshooting.md#the-button-flashes-red)). `FIRE`, `CRASH` and `EMISSION` restart the motion controller: home again. `AIRFLOW` and `CRITICAL` end the job with alarm 3 or alarm 17: home again after alarm 17. A held job whose window has closed ends the same way when you resume it under one of these. Resolve the verdict, press **Acknowledge** on the control panel, `$X`, start again ([Cooling and fans](cooling-and-fans.md)). |
| A move past the bed, after `$H` | Alarm 2 before any motion for a program move; a jog stops at the edge of the bed. A Z jog past the lens's range is refused with error 15. After a home the bed is the limit ([Homing](homing.md)). |
| Controller crash or hang | The daemon stops motion and relocks the latch, then restarts the controller. |

The controller clamps any feed faster than its limits: travels run up to
200 mm/s (`$110`/`$111` = 12000 mm/min). You cannot raise the rates
(`$110`-`$112`) above their defaults, or lower the accelerations
(`$120`-`$122`) below half of theirs: 350, 295 and 25 mm/s². The
controller refuses such a value with `error:52` and says the limit. If
the setting's number is written another way, such as `$0120=`, the
controller answers `ok` and holds the value at the limit.

## The crumb tray: M103

You can remove the crumb tray when your work is too tall to fit on it. 
`M103 P1` sets the tray out and `M103 P0` sets it back in. With the tray out, Z is
automatically adjusted to the focal height above the floor of the machine instead of above the tray.
The console answers `[MSG:Tray out]` or `[MSG:Tray in]`, even when the mode
was already set, so jobs you normally run without the tray can run this command
at every start. The machine remembers the mode through restarts, and the control
panel's Lens card shows it and switches its state ([The control panel](control-panel.md#machine)). 
The distance to the floor is the `tray_offset_mm` setting ([Settings](settings.md)),
and the details are in [The grblHAL driver](../technical/forgefirm/grblhal-driver.md#the-crumb-tray).

Z is the lens's focus, a live axis with a soft limit that is always on. Take Z
out of your Grbl sender's start and end G-code: a footer such as `G0 X0 Y0 Z0`
moves the focus to Z0 after every job, and stops the job with `ALARM:2` when
Z0 is outside the focus range.

## M-codes an extension answers

M160 to M179 belong to extension packages. When a package you installed
answers one, a job may name it, as `M160 P1`, and the job waits there, the
head still and the laser dark, until the package answers: the console shows
`[MSG:M160 waits for its extension]` and then `[MSG:M160: done]`. When the
package says it could not do its part, or does not answer in 30 s, the job
is held with a message that says why, and the button blinks amber (pressing
it does nothing): resume
it from your sender to go on without what the M-code was for, or stop it. A job that names one no package answers stops
at that line with `error:20`, as for any unsupported command. See
[Extensions](extensions/index.md).

## Lid, interlock, and button

ForgeFIRM reproduces the factory machine's behavior:

- **A lid or interlock open during a job cancels it.** Motion stops within
  milliseconds of the switch edge, the job is not resumable, the latch relocks,
  and the head returns to the position the job started from, **with the lid
  still open**, exactly as the factory does. The return-home move always runs
  to completion. Until the head is back, the controller refuses your
  sender's lines with error 9.
- **The button pauses and resumes.** In GRBL mode a press is a feed hold and
  the next press is a cycle start. A pause is not a cancel: the armed window
  stays open across it. A pause longer than the disarm grace closes the
  window, and the job re-arms the laser before it resumes. Hold the button
  down for a moment and one press does both. After a short tap, or a resume
  sent from your sender, the button keeps breathing green for one more
  press.
- **Idle lid cycles park nothing.** Opening the lid to load material, or
  powering up with it open, does not leave the controller parked. Senders
  connect normally. A lid opened while the laser is still armed (a job
  that ended without `M2`, within its idle time) locks it again: the next
  job asks for a fresh press.
- **Jogs are not lid-gated.** A jog both starts and runs with the lid open;
  the beam is blocked in hardware regardless.
- **Homing needs the lid closed.** With `homing_mode = gfcloud` the cycle is a
  cloud homing session, and its move to the home corner is an ordinary motion
  action: refused with the lid open, and stopped if the lid opens partway
  through. The camera steps need the lid closed anyway. Only the lens hunt
  inside that session ignores the lid ([Homing](homing.md)).

If you prefer stock Grbl door behavior, set `lid_policy = hold` (the GRBL
tab): the job parks in the Door state, the laser locks, and the button
blinks amber while the lid is open; a press then does nothing. Once the lid
is closed again, a cycle start or a press of the button resumes the job: the
button breathes green, and your press finishes the move with its position
intact.

Your sender's status reports never show the lid or the button in `Pn:`: an
open lid at Idle is kept from the controller's state, so that it parks
nothing. The control panel shows the lid.

## Homing, and running unhomed

The homing method is a setting, `homing_mode`, chosen in the web panel:
`gfcloud` (camera homing through the Glowforge service), `manual` (you put
the head against the gantry stops by hand, and `$H` sets the home there),
`switches` (the planned limit-switch cycle, not available), or `none` (`$H`
is rejected).
[Homing](homing.md) has the procedure.

**The machine cuts fine unhomed.** Without a reference, coordinates are
relative to wherever the head happened to be, so the panel shows position in
red to say so, and your sender should use a job-start mode that does not depend
on machine coordinates ([LightBurn, Job start mode](lightburn.md#job-start-mode)).
After a successful home the position is anchored and shown normally.

Anything that invalidates position drops the reference deliberately, so a
stale origin can never be reused ([Homing](homing.md#running-unhomed)).

A `G92` origin your sender sets is kept across a controller restart and a
reboot (`$384`, grblHAL's default), until `G92.1` clears it. The setup burns
set and clear one of their own ([Setup](setup.md#the-laser-burns)).

## Fans

In GRBL mode the cut fan profile follows your sender's `M8`/`M9` (LightBurn's
per-layer Air Assist), OR'd with the armed window: while the laser is armed the
fans run the cut profile whatever the sender says
([Cooling and fans](cooling-and-fans.md)). The controller starts in `M9`, and a
soft reset (`^X`) puts it back there: send `M8` again after one.
