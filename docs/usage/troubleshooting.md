---
title: Troubleshooting
---

# Troubleshooting

This page collects what to do when something looks wrong: the machine's
alarms and faults, the cooling verdicts, the motion fault, and the refusals
the panel can give you.

!!! danger "Read the Safety page first"

    ForgeFIRM is not the manufacturer's firmware. Read [Safety](../safety/index.md)
    before you run a job.

If anything looks wrong during a job, stop first and diagnose second: open
the lid (the hardware cuts the beam the same instant and the job cancels),
or press Stop in your sender.

## The machine will not start a controller

Before the first controller start of a session the machine makes a short test
move and confirms it with the accelerometer in the print head. If it sees no
motion it powers the motor rail down and retries with progressively longer off
periods. If the stepper drivers still will not wake, it reports a **motion
fault** instead of starting a controller: `GET /mode` reads `motion-fault`,
and the panel offers a retry. Retry from the panel. A stepper driver that
reports a fault holds the controllers the same way, with the fault's words;
Retry clears it once its cause is gone (the panel then starts the
controller, `POST /controller/start`, as `POST /mode` waits for an idle
machine). Position
counters advancing are never accepted as proof that the machine moved: the
drivers on this board can latch into a state where the counters count while
the motors produce nothing ([Modes](modes.md)). The button flashes red
until the retry clears the fault.

## The button flashes red

Firing is blocked by something you need to look at: a flame, a bump or a
crash, laser light with no job armed, a fan, a coolant sensor or a lid IR
sensor, or the critical coolant line. The banner at
the top of the control panel says what and since when
([The control panel](control-panel.md#the-page)). A failed motion check
flashes the button red too, with no banner: the Status tab's Controller
mode card shows the motion fault and its **Retry**
([above](#the-machine-will-not-start-a-controller)).

- **Fast or slow.** A fast flash is a fire, a crash, laser light with no
  job armed, a fan failure, or the critical coolant line, while it lasts;
  the siren sounds with it. Every other fault flashes slowly, and a flame, a
  bump, or a coolant sensor sounds the two-tone alarm while it lasts. A
  press of the button silences the siren or the alarm for the rest of that
  fault; the flash stays ([The button](index.md#the-button)).
- **While the cause stands**, deal with it: the verdicts are below.
- **Once it has gone**, a fire, a crash, a fan failure, the critical line,
  or anything still wrong when its job ended stays in the banner with
  **Acknowledge**. Press it; no job fires until you do, and the button keeps
  flashing, slowly. After a fire, a crash, laser light with no job armed, a
  fan failure, or the critical line the siren keeps sounding too, unless a
  press silenced it. **Acknowledge** appears only once the cause has gone. Turning
  the machine off and on also clears it, with the banner and the notices:
  the machine keeps none of it across a restart. Find the cause before you
  run a job again.
- **A notice** in the second banner is a fault that cleared on its own. It
  blocks nothing; read it, then **Dismiss** it.

## The lid was open at power-on

The test move needs the lid and the interlock closed. With either open when
the machine powers on (or when `forgectrl` restarts), the machine starts no
controller and waits: `GET /mode` reads `waiting` with what is open, the
panel's Status tab shows a banner, and the button blinks amber. Close the
lid (or close the interlock loop). The test move runs at once, the lens takes
its reference, and the controller starts; nothing else to do.

## GRBL mode alarms and refusals

| You see | What it means | What to do |
|---|---|---|
| The button breathes green and the job waits | The job's first laser-on is waiting for your press: the armed window ([GRBL mode](grbl-mode.md)) | Check the bed and the lid, then press the button. Press Stop in your sender if you did not mean to fire. |
| Alarm 3 at the button prompt, "laser fire blocked: no head detected" | No print head is present; the machine refuses to arm without one | Seat the head, then start the job again. |
| Alarm 3 at the button prompt, a coolant message | An over-temperature or another cooling hold stands, and arming is refused | Resolve the cooling verdict (below), then start again. |
| Alarm 3 at the button prompt, "laser fire blocked: a fault waits for its Acknowledge on the control panel" | A failure ended an earlier job, or still stood when it ended, and nobody has acknowledged it ([The button flashes red](#the-button-flashes-red)) | Read the banner on the control panel, press **Acknowledge**, `$X`, then start again. |
| Alarm 3 after a long wait at the prompt | Nobody pressed within `laser_button_timeout_s` (default 300 s) | `$X` to clear, then start again. |
| The job ends with a lid or interlock message, no alarm | The lid or the interlock loop opened during the job or the button wait; the job is canceled and the head returns to where the job started | Close the lid, start the job again; the next job asks for the button. |
| The resume asks for the button again | The job sat paused past `laser_disarm_s` (default 60 s) and disarmed itself, and the resume came from your sender or from a press that ended before the laser unlocked | Press the button. |
| A resume is refused, "laser fire blocked: a cooling gate is closed - the job stays held" | The job disarmed itself during a cooling pause, and the cooling verdict still stands | Wait for the verdict to clear ([Cooling verdicts](#cooling-verdicts)); the button then breathes green and a press resumes the job. |
| "laser off (M5): the armed window closed - the next M3 or M4 asks for the button" | The machine sat idle past `laser_disarm_s` with the laser still switched on by the last job | Nothing; the next job asks for the button. |
| Alarm 3, "the laser window closed while the job waited - job stopped; start it again" | A job stood still for longer than `laser_disarm_s` (a sender that stopped sending, a long dwell), disarmed itself, and then tried to cut | `$X`, then start the job again. A job that must stand still that long needs a longer `laser_disarm_s` ([Settings](settings.md)). |
| Alarm 3 or alarm 17 mid-job with a cooling message (`AIRFLOW`, `CRITICAL`) | The cooling engine's fail tier ended the job: motion stopped, laser locked, job reset | Resolve the verdict ([Cooling and fans](cooling-and-fans.md)), press **Acknowledge** on the control panel, `$X`, home again after alarm 17, start again. |
| The job ends and the motion controller restarts, with a cooling message (`FIRE`, `CRASH`, `EMISSION`, or `SENSOR` with "a short") | The cooling engine's fail tier stopped the motion, locked the laser and restarted the controller | Resolve the verdict ([Cooling and fans](cooling-and-fans.md)), press **Acknowledge** on the control panel, home again, start again. |
| The job pauses with a cooling message and resumes by itself | A pause-tier verdict held the job under the armed window and cleared | Nothing; the resume needs no press. A pause you send while the verdict holds the job keeps it held until your `~`. |
| The job stays held after the cooling message clears, and the button flashes red | The cause still stood when the window closed, so it waits for your **Acknowledge** ([The button flashes red](#the-button-flashes-red)) | Press **Acknowledge** on the control panel; the button then breathes green and a press resumes the job. A press or `~` before that is refused, and the job stays held. |
| Alarm 2 before a move, after `$H` | The move would leave the bed; the limits are on after a home | Fix the job's origin or size; `^X` then `$X` clears the alarm ([Homing](homing.md)). |
| Error 15 on a jog | A Z jog would leave the lens's range, or Z is unreferenced. A jog past the edge of the bed after a home is not refused: it stops at the edge. But with the head already outside the bed (a jog during the [Bed size](setup.md#bed-size) check can leave it there), a jog that does not bring it back inside the bed on that axis is refused, lens jogs included | Jog the other way. Outside the bed, jog back in far enough, or send a move onto the bed, such as `G0 X10 Y10`. |
| Error 9 on every line after a lid-open cancel | The lid cancel is still running: the head is on its way back to where the job started, and the controller refuses your sender's lines until it is there | Wait for the head to stop, then send again. |
| "late step events: X and Y are no longer trusted - home again" | The controller fell a full motor step behind during a move, so the head may not be where it thinks; X and Y are no longer homed | Home again before the next job. If it keeps happening, note what else the machine was doing (a camera stream, a diagnostic). |
| "late step events: Z is no longer trusted - the lens holds until it is referenced again" | The controller fell a full motor step behind while the lens moved, so the lens may not be where it thinks. The move in progress finishes, then Z moves are refused; X and Y still move | The lens references itself again at the next controller start; move Z only after that. |
| Alarm 17, "late events while the laser is armed" in the `grblhal` log | The controller fell behind real time during an armed job and stopped it rather than play the burst | `^X` then `$X` clears the alarm (`$X` alone answers error 79); re-home, start again. If it repeats, note what else the machine was doing (a camera stream, a diagnostic). |
| The console repeats the same error for every line | After a refused G-code line the controller answers the next G-code lines with that error until an empty line or a `$` command clears it | Send an empty line. |
| Error 8 | A `$` command sent while the machine is busy | Wait for Idle. |
| Error 20 | The controller does not support the command: a G or M code it does not have, a startup line (`$N0`, `$N1`) with more than modal words, or a G-code line that writes a setting (`G65 P1 Q<n> S<v>`) | Take the command out of the job, and set a setting with a `$` line. A `$` write to a setting the machine sets (`$32`, `$100`, `$101`, `$102` and others) answers `ok` and is put back ([Settings](settings.md)). |
| Error 53 on `$H` | `homing_mode` is `switches`, which is planned | Set `homing_mode` to `gfcloud` ([Homing](homing.md)). |
| Alarm after Stop | A soft reset slows the machine to a stop and raises an alarm; the position is read back when the machine has stopped | `$X` and carry on. If the console says that the position cannot be read back, home before you trust the coordinates ([Homing](homing.md)). |
| Alarm 17 mid-job, "underrun" in the `grblhal` log | The stream ran dry mid-job: a fault; the laser is locked and the position is invalidated | `^X` then `$X` clears the alarm (`$X` alone answers error 79); then re-home before you trust coordinates ([Homing](homing.md)). |
| ALARM:18 after `$H` | The homing session failed or ran past `gfcloud_home_timeout_s` (default 300 s) | Check the lid is closed and the machine has a signed-in service session; `$X` and try again. |
| Error 5 on `$H` | `homing_mode` is `none` | Set `homing_mode` to `gfcloud` or `manual` on the Machine tab ([Homing](homing.md)). |
| ALARM:11, every move refused, and `$X` answers error 9 | The X and Y motors are released (`$MD`, or a manual `$H`), and the button blinks magenta | Close the lid or press the button, or send `$ME`. After a manual `$H`, put the head in the home corner first: that sets the home ([Manual homing](homing.md#manual-homing)). |
| The panel's position is red | The machine is unreferenced; coordinates are relative to where the head was | Normal. Use Current Position mode, or `$H` ([Homing](homing.md)). |
| Your sender disconnects when another program connects | One Grbl connection at a time: a second one takes the session from an idle sender | Close the other client. Never point a status poller at port 23. |
| A second sender cannot connect, and its console says the machine is busy | Another sender's job is under way: running, held, or waiting for the button | Let the job end, or stop it from the sender that runs it, then connect. |
| Your sender is dropped mid-job | It stopped reading for a second (a busy network, a frozen program); a drop is a sender change, so a laser job holds and the window closes | Reconnect; `~` sets the button breathing and a press resumes the job. |
| The controller does not start, and the sender cannot connect | The machine is in cloud mode, or a motion fault stands | Check the Status tab's controller mode and state ([Modes](modes.md)). |

A spindle `$` setting that does not seem to take: the mapping in force is the
one loaded at controller start; `$$` reports the new value at once. Restart
the controller (a mode switch away and back, or a reboot). A baked default that
does not appear: stored settings win; `$RST=$` restores the defaults
([Settings](settings.md)).

## Cooling verdicts

The cooling engine publishes one verdict at a time, and the active controller
enforces it. Your sender shows the hold state and a warning message; the panel's
Status tab and `GET /cool/status` show the verdict.
[Cooling and fans](cooling-and-fans.md) has the table of what the machine does
when; this is what you do.

| Verdict | What you see | What to do |
|---|---|---|
| `OVERTEMP` | A hold with the cooling airflow forced on | Wait. The hold ends once the upstream coolant is under the resume gate (31 °C by default), and the job resumes; if the button blinks or breathes green, press it. A jog is canceled instead of held. |
| `CRITICAL` | Fire blocked, hold, no resume for the rest of the job; a resume under it is held again | Reset the job and let the loop cool. The next job judges the line afresh. A loop that ran through the pause tier and kept climbing needs looking at. |
| `COLD` | Fire blocked; the coolant is under the floor | Let the room and the machine warm up. The gate clears a degree above the floor. |
| `WARMUP` | The job holds with the loop heater on and the fans idle | Wait for the coolant to reach the warm-up gate; the job then runs. If the heater goes off after 30 minutes short of the gate (`WARM-UP: heater off after 30 min`), the job keeps holding: lower `cool_temp_start` or warm the room, then start the job again. If the heater stays off from the start, the upstream coolant sensor has no reading: see `SENSOR`. |
| `SENSOR` | Fire blocked, hold; the reason names the coolant sensor the machine cannot read | Wait a moment: a passing read failure clears by itself a few seconds after the readings are back, and the job resumes. One that stands, or comes back again and again, means the sensor or its wiring needs looking at; the coolant readings on the Status tab show which one is missing. A reason that says `a short` (`over 70 C`, or `at count 0` during a job) means a shorted sensor, not a hot loop: it or its wiring needs looking at. While a job cuts (past its warm-up) it stops the motion, locks the laser and restarts the motion controller, so the job ends; in a job's warm-up the job holds and goes on once the sensor reads again: fix the sensor, press **Acknowledge** on the control panel, home again, and start the job again. |
| `SENSOR` (`lid IR channel N unreadable`) | Fire blocked, hold, during a job or its cooldown | A lid IR channel has stopped reading; the coolant readings are not the cause. The hold ends once all four channels read again. One that stays unreadable needs the lid sensor or its wiring looked at. |
| `AIRFLOW` | Fire blocked, hold, no resume for the rest of the job; a resume under it is held again; the reason names the fan, the reading, and the floor | Reset the job and check that fan. The next job judges every fan afresh after the spin-up grace. A fan that reads differently from the shipped floor on a healthy machine gets its own floor on the Machine tab. |
| `FANS` | Fire blocked, hold, in a job whose fans had read their floors, or whose window was open when forgectrl restarted; the reason names the fan now under its floor | Wait: the hold ends once every fan has read its floor for three seconds again, and the job resumes (a print in cloud mode waits for a press). A fan that stays under trips `AIRFLOW` once the spin-up grace is over. One that keeps dropping under its floor and coming back keeps the job held: cancel the job and check that fan. When a `CRITICAL` or a `SENSOR` stands with it, the machine shows that name instead: follow that row. |
| `BUTTON` | Fire blocked while a dialog, a package's check on the Setup page, or a package that asked for a press has the machine's button; under a dialog or a check a running job holds too. The reason says which, and names the package | Close the dialog ([The control panel](control-panel.md)), answer or abort the check ([Setup](setup.md)), or turn the named package off on the Extensions tab ([Extensions](extensions/index.md)). |
| `FLAME` | Hold, fire blocked, while a lid-IR reading is over its alert | Look at the bed. The hold releases when the reading is back under the alert. |
| `EXT` | Fire blocked, hold; the reason names an extension package and says why it holds the job | Do what the package asks for (present the badge, change the filter). To run without it, turn the package or extensions off, or enter safe mode: the hold ends at once. A reason that says the extension host is not answering means a required hold is standing because the host is down. |
| `FIRE` | Motion stopped, laser locked, the smoke airflow on; once the machine is back at idle after its cooldown, `ACK` | Deal with the fire, then press **Acknowledge** on the control panel. Jogs work meanwhile. The fire watch is not a fire alarm: never leave a running laser unattended. |
| `BUMP` | Hold, fire blocked, after a knock past the head accelerometer's alert | Check that the head is clear; the hold releases once the head sits quiet. |
| `CRASH` | Motion stopped, laser locked, for the rest of the job | Check the head and the gantry for a collision before the next job. |
| `ACK` | Fire blocked, the button flashing red, after the failure behind it has gone; the reason is that failure's | Press **Acknowledge** on the control panel ([The button flashes red](#the-button-flashes-red)). |

## The panel refuses something

| You see | Why | What to do |
|---|---|---|
| Settings cannot be saved (409); the controls are disabled with a banner | The machine is not idle, or a diagnostic, a setup wizard, the dose-curve recorder, or an update job has the machine (the banner and the refusal name it) | Finish or stop the job, or wait for what holds the machine to end. |
| The mode switch is refused | The switch is idle-gated: no job, no diagnostic | Wait for idle. |
| A standing banner says a gate is off | A cooling gate setting sits at the off end of its range | Intended if you set it. Otherwise set the value back ([Cooling and fans](cooling-and-fans.md)). |
| A field is flagged outside its recommended band | The value is legal but outside the band measured on the bench reference | Fine if your machine's loop or fans read that way. |
| A compatibility warning in cloud mode | The Glowforge service reports a firmware version other than the one cloud mode is tested against | Cloud mode may still work; watch for changed behavior. Update ForgeFIRM when a newer release exists. |

## Cloud mode

- **The button is solid amber after you start a print.** The coolant is
  out of range: a cold machine warming up, or coolant that is too warm. The
  button breathes green once it is in range; press it then ([Cloud mode](cloud-mode.md#pause-cancel-and-park)).
- **A print stopped and the button blinks green.** A cooling pause has
  cleared. Press the button to carry on. If it breathes green, the pause
  lasted over a minute and the laser locked: the same press arms it again.
- **The app cannot focus, or homing fails.** The lid is open. With the lid
  open nothing moves and nothing captures. Close the lid
  ([Cameras](cameras.md)).
- **The service stalls silently mid-sequence.** After an abnormal end of an
  earlier session the service can stall in the next one. A fresh session
  recovers it: stop and start the controller (a mode switch away and back does
  it).
- **The machine hunts every time it connects.** That is the service's
  connect-time hunt; it is deliberate on a fresh start
  ([Cloud mode](cloud-mode.md)).
- **The socket drops about once an hour.** Routine; the client reconnects on
  its own.
- **Coordinates are wrong after switching back to GRBL mode.** Connecting to
  the service zeroed the counters. Re-home ([Homing](homing.md)).

## Cameras

[Cameras, When something looks wrong](cameras.md#when-something-looks-wrong)
covers a 409 that names the lid, a black picture, a stream that stops, a
camera switch timeout, a 503 on a snapshot, and an unknown sensor.

## Getting help

Export a **sanitized log bundle** from the Logs tab and attach it to your
report ([Logging](logging.md)); skim it first. The community forum is at
[community.openglow.org](https://community.openglow.org).
