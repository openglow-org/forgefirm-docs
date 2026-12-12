---
title: Cloud mode
---

# Cloud mode

ForgeFIRM's optional **factory cloud mode** runs the machine under the
Glowforge web service: the machine signs in with its own identity, names its
software to the service as `ForgeFIRM/<version>` through the User-Agent, and
uses the service the way a stock machine does; the Glowforge phone or web app
drives it end to end: connect homing, Set Focus, material imaging, and full
prints (button press, cut, return-home).
It is distinct from the `gfhome.py` one-shot, which borrows the service only
for a camera-referenced homing cycle ([Homing](homing.md)). This page
describes the components, the scope, how a job runs, the policies, and the
test levers.

- The operator's view (credentials, connecting, what works) is
  [Cloud mode](../../usage/cloud-mode.md).
- The wire protocol (connection and authentication, the wire format, the
  action table, the events, progress reporting, image upload) is
  [The cloud protocol](../machine/cloud-protocol.md).
- The pulse header tag table and the factory's own action behavior are
  [The factory firmware](../machine/factory-firmware.md).

!!! warning "The protocol is undocumented"

    The Glowforge protocol is undocumented and can change without notice.
    Each ForgeFIRM release validates cloud mode against one specific
    factory service and firmware version, the version it advertises as
    `MCov` (`2.6.0-2228`). forgectrl surfaces a compatibility warning when
    the live service moves past that baseline (see "Firmware-update
    policy").

## Components

| Piece | Role |
|---|---|
| `gfcloud.py` (`/usr/sbin`) | Full cloud-mode controller daemon. Spawned and supervised by forgectrl when `controller_mode = cloud` (the init script defers to the supervisor and remains a manual stop only); the pulse device arrives as a broker-inherited fd (`GF_PULSE_FD`) that is never closed, so job boundaries and mode switches do not cycle the 40 V rail. SIGTERM's handler stops the kernel, locks the latch and tells the running action that the process is going down, before it does anything else; then the service loop stops, waits up to 3 s for the action, and safes the hardware. An action told so starts no run, no park, no cool-down, no backward run, no resume and no latch unlock; a run or a park already written does not start, and one already running is stopped. The exit itself is not bounded here: the switch thread's join and the service library's flush and socket join come after, and forgectrl kills a client still alive 5 s after its SIGTERM, the safing pair already written before the SIGTERM. If the WebSocket thread itself dies, the service loop ends the same way and the process exits; the supervisor starts it again. |
| `gfhome.py` (`/usr/sbin`) | One-shot service-driven homing, invoked for `$H` when `homing_mode = gfcloud`. Its session, what completes it, and how it ends, SIGTERM included, are on [Homing](homing.md#camera-referenced-homing-in-grbl-mode). |
| `ffmachine.py` (site-packages) | Shared hardware-machine glue: identity overrides from the shared config, and the forgectrl-routed capture machine both clients use. |
| `gfutilities` | Protocol and service layer: auth, WebSocket client, action dispatch, settings report, pulse-file handling ([Glowforge-Utilities](https://github.com/openglow-org/Glowforge-Utilities)). |
| `gfhardware` | The hardware `Machine`: motion, laser latch, switches, cameras ([python3-gfhardware](https://github.com/openglow-org/python3-gfhardware)). Thermal hardware belongs to the forgectrl cooling engine: the cloud client reports job state (`POST /cool/state`, with the pulse header's run fan duties as the per-job profile) and enforces the published verdict on its fire path, gaining the over-temperature protection and the other gates the engine provides ([The cooling engine](cooling-engine.md)). |

`gfhardware` is the Python library for accessing and controlling Glowforge
brand CNC laser hardware. Its repository's `forgefirm-app/` directory holds
the ForgeFIRM Glowforge web-service applications built on it: `gfhome.py`
(one-shot service-driven homing), `gfcloud.py` (the full cloud-mode
controller daemon, with its init script), and `ffmachine.py` (the shared
hardware-machine glue both use). They are not part of the `gfhardware`
Python package; the ForgeFIRM image recipes install them directly from that
directory.

### How the service layer works

`gfutilities` implements the machine side of the Glowforge cloud workflow:

- **Authenticates** a machine to the web service (`/machines/sign_in`) using
  its serial number and password, retrieving the session and WebSocket
  tokens. Every request and the WebSocket handshake carry the User-Agent
  from `SERVICE.USER_AGENT`: ForgeFIRM sets it to `ForgeFIRM/<version>` from
  the image stamp `/etc/forgefirm-version`, and the library's own default is
  `OpenGlow/<factory firmware version>`.
- **Checks for firmware** advertised by the service (a version probe only;
  see "Firmware-update policy").
- Opens the **real-time WebSocket control channel** to the status service
  and reacts to the service's *action* messages.
- **Emulates** a machine's responses: it reports the full machine
  **settings** schema, uploads camera images, downloads and parses **motion
  ("pulse") files**, and emits the lifecycle **events** the service expects
  (`:starting`, `:capture:*`, `:upload:*`, `:completed`, and so on).
- Provides helpers for working with the **pulse byte-stream** format
  (decoding motion statistics, generating simple linear moves).

It works over the protocol's two channels, HTTPS and the WebSocket, exactly
as the factory machine does
([The cloud protocol](../machine/cloud-protocol.md#two-channels)); it uses
`requests` for the first and `websocket-client` for the second.

<div class="diagram" style="--diagram-min: 0" markdown>

```mermaid
flowchart TB
    auth["authentication<br>HTTP helpers"]
    cloud["Glowforge cloud<br>app.glowforge.com (HTTPS)<br>status.glowforge.com (WSS)"]
    ws["WsClient<br>websocket-client thread"]
    svc["GFUIService<br>dispatch loop"]
    machine["Machine object<br>BaseMachine, Emulator,<br>or the hardware Machine"]
    auth -- "HTTPS: sign_in, update probe,<br>images, motion files" --> cloud
    cloud -- "WSS: actions" --> ws
    ws -- "rx" --> svc
    svc -- "tx: events" --> ws
    svc -- "actions" --> machine
```

</div>

`GFUIService` owns the receive and transmit queues and dispatches each
incoming action to the machine object. The machine performs the work
(capture, upload, download, motion) and pushes status events back onto the
transmit queue, which the `WsClient` drains to the service. The details of
each channel are on [The cloud protocol](../machine/cloud-protocol.md).

### Camera captures

Camera captures route through forgectrl's snapshot endpoint (it owns the
imx-media pipeline; the snapshot works during an active stream and takes a
per-shot lamp override). It is the only capture path: a snapshot forgectrl
refuses or does not deliver (a busy queue, a frame it does not vouch for, no
answer) fails the image action.

**The cameras capture for the cloud client only with the lid closed.** This
is a privacy rule, not a factory behavior. forgectrl enforces it (it answers
`409`), and the check fails closed. A head capture also reads the lid itself
before it lights the measuring laser, so a capture refused for a lid already
open never lights it. A client that is shutting down, or an action that is
canceled, takes no head image: the stop is read before the laser is lit and
again right after, and a stop read with it lit puts it out with nothing
captured; an image taken while a stop came is not uploaded.
The head camera's exception for a local viewer, the panel or an extension
package, does not reach the cloud client: it is not one
([The video pipeline](video-pipeline.md#the-privacy-gate)). A refused or
failed image action is reported to the service as `<action>:failed`, so it
resolves rather than hanging. So is an image the storage does not take: the
upload's refusal fails the action, never `:completed`.

Head images are captured with the white torch off, because added white light
washes out the measure-laser dot the cloud's focus analysis needs.

## Scope: telemetry is excluded

The factory streams continuous telemetry; ForgeFIRM does not. Excluded
channels:

- `POST /api/sensor`, the binary sensor firehose.
- WSS `type:"log"` messages, the in-band advisory logs.
- The `estop:*` / `interlock:*` **cloud reporting** namespace, and every
  `fault:*` but the hold faults below. (Local fault-to-safe handling is
  independent of reporting and fully active.)

On-demand requests are still answered: the `settings` report, image
captures, and the functional action handshake.

**Kept: the reason a print is held.** The app says why a print is paused
only when it hears a `fault:<name>:set` just ahead of `print:paused`
([What the app shows](../machine/cloud-protocol.md#what-the-app-shows)).
While a print is held on the cooling verdict, the client (`machine.py`,
`HOLD_FAULTS` and `AIRFLOW_FAULTS`) reports the factory fault that matches
the verdict just ahead of `print:paused`:

| Verdict | Fault sent | The app shows |
|---|---|---|
| `OVERTEMP` | `coolant_recoverable_alert` | COOLING DOWN |
| `BUMP`, `CRASH` | `head_accel_x_alert` | BUMPED |
| `FLAME`, `FIRE` | `lid_ir_1st_quartile_alert` | OVERHEATED |
| `CRITICAL` | `interior_temp_alert` | OVERHEATED |
| `AIRFLOW`, by the fan its reason names | `exhaust_fan_alert` (exhaust), `air_assist_alert` (air_assist), `intake_2_fan_alert` (intake_2), `intake_1_fan_alert` (intake); none for the purge air (purge) | AIR ASSIST FAN, or no message for the exhaust; PAUSED for the purge air, as with no fault |
| `SENSOR` | `coolant_hardware_fault`, the factory's fault for the coolant hardware | Not read from the app |
| Any other (`COLD`, `WARMUP`, `EXT`, `ACK`) | None | PAUSED |

The client keeps one fault set at a time. It resets it with
`fault:<name>:reset` as the hold ends (just ahead of `print:resumed`), as
the job ends however it ends, and when the holding verdict changes to one
with another fault or none. A fault left set stays on the machine's record
at the service, so at every start the client resets every fault in that
map: a client stopped mid-hold, as the fail tiers stop it, cannot reset its
own. In a run, the fail tiers (`FIRE`, `CRASH`, `AIRFLOW`, `CRITICAL`)
are not a hold: the engine stops the kernel and locks the latch itself,
and on `FIRE` and `CRASH` ends the client too. A client pass that reads
one of them first ends the print there (the fault sent, with no
`print:paused` and no `print:resumed`; [How a job runs](#how-a-job-runs)).
A pass that finds the kernel already at rest short of the program's end
first takes the run as stopped from outside and cancels the print there,
with no retrace and no park, and no fault sent. A coolant short in a run
ends the client through the supervisor, as `FIRE` and `CRASH` do
([Cooling engine](cooling-engine.md)); a pass that reads its `SENSOR`
first takes it as a hold, with its fault. A hold waited out before the button
is asked for reports the same way: a hold there that has a fault sends it and
`print:paused`, and `print:resumed` follows when the print goes on (a print
the wait cancels gets none); a hold there with no fault sends neither. The app's PAUSED asks for a press, and a
press changes nothing while the cooling verdict holds the print (the button
solid amber); once the hold clears the button blinks green and a press resumes the print
([How a job runs](#how-a-job-runs)), and the
[control panel](../../usage/control-panel.md#the-page) has the real reason.

**Kept: the progress frame.** The app's progress
bar rides a WSS `type:"progress"` frame the machine sends every 30 s during
a job ([The cloud protocol](../machine/cloud-protocol.md)). That is a UI
status update, not the sensor telemetry this section excludes, so ForgeFIRM
carries it. The bar is the operator's only sign a multi-hour print is
advancing; going dark for hours is not a scope we want. Everything else
above stays excluded, including inside that frame: of the fifteen periodic
tags the factory packs into it, ForgeFIRM fills the five that describe the
job (`CAid`, `CCbp`, `CCst`, `CCxp`, `CCyp`) and leaves the temperatures and
the IR readings out. The service already has this machine's settings
report; it does not get a sensor feed by the side door.

## Per-action settings

Actions carry a sparse `settings` dict (for lidar, a list of dicts),
normalized and made available to every image handler. Policy per key:

- **Honored:** `HCil` (head illumination) and `LCfl` (lid flash) are lighting
  the capture path can apply directly.
- **Deliberately not applied:** `HCex`/`HCga`/`HCae`/`HCag`: the
  factory-scale exposure and gain values use different units than the
  mainline camera controls and would mis-expose; per-camera defaults are
  used instead.
- The opening `settings` action can carry service-pushed values (for
  example the `NRic` network-retry family); ForgeFIRM reports its own values
  and the service tolerates that.

The service pushes very little outside the pulse header, and it is worth
knowing that before going looking for a setting that is not in one:
**the operating envelope reaches the machine only in the header, per job**
([The pulse header](../machine/cloud-protocol.md#actions) lists the seven keys
that ever arrive any other way, none of them thermal).

The other half of that: for the header fields the service does not override
with its own policy, what comes back is what this machine last reported. The
`MACHINE_SETTINGS` defaults are largely placeholders, so those fields
round-trip as placeholders. A field arriving as zero usually means ForgeFIRM
sent zero, not that the service has nothing to say. Nothing downstream
consumes them, but it does mean the service is not a source of truth for any
limit the machine itself declares.

## Jobs (motion and print)

### What is different about the motion path

In cloud mode the machine does not plan anything. The service sends a
**precomputed pulse file**, already resampled to the pulse-byte format
([The step engine](../machine/step-engine.md)), which the client downloads,
writes into the ring, and plays:

1. The service issues a print action with a URL for the motion data.
2. The client downloads it and validates the header before a byte reaches
   the ring. The machine tick (`STfr`) and the X and Y motor currents
   (`XSrc`, `XShc`, `YSrc`, `YShc`) must fall in the band every captured
   factory header falls in: a tick of 10000 to 28160 Hz, and the currents
   X 135 (33 at hold) and Y 22 (5 at hold), the GRBL controller's own. A
   value outside its band refuses the job, of any kind, and a print must
   carry all four currents.
3. The header's own parameters are applied: the machine tick (captured
   prints run at 10 kHz or 28160 Hz, hunts at 10 kHz), the motor currents,
   the Z step mode (`ZSmd`, 0 is full-step: the service's focus is a count
   of full steps up from its zero, 4 full steps below the hall edge), and
   the per-job fan duties, which are passed to the cooling engine as the
   run profile. No header carries a stop ramp: the client writes the
   kernel's default, 125000 Hz/s, at its start, with a 10 kHz tick and the
   X and Y hold currents, so nothing the GRBL controller left (its tick,
   its ramp, its currents) reaches a cloud job.
4. The lens is unlocked for the motion (`cnc/motor_lock` bit 3 clear) and
   its driver is set to the drive current (`head/z_current` 0); both go
   back at idle. With the idle lock left in place the service's focus
   steps would be counted and never made, and at the hold current the lens
   rises two steps into the service's ramp and stalls ([The motion
   hardware](../machine/motion-hardware.md#the-lens-and-its-travel)).
5. A print is armed in this order: the pre-checks; the armed session
   opens; a cooling hold, where one stands, is waited out with the laser
   latch locked, the button solid amber; the latch is unlocked; the
   button breathes green and the press is taken; the engine's
   acknowledgment of the armed window is waited for; the warm-up dwell;
   the run. With no hold standing the button breathes as soon as the
   session is open, as it does in GRBL mode
   ([The armed window](grblhal-driver.md#the-armed-window)). The kernel's lock sets the hardware
   button latch, which only a press taken with the lock released clears
   ([The safing chain](../machine/safing-chain.md#logic)), so the press is
   asked for only once it can count, and every later lock costs a new
   press. The button is solid green from the moment the press is taken,
   through the warm-up and the run, and goes dark when a wait ends without
   one. The latch locks again when the job ends.
6. The ring plays to the end; the client supervises it and reports state.
   The button is solid green while an armed print runs, and solid white
   while a run that never fires moves (a motion, a hunt, a park). It blinks
   green while a press would resume a print inside its armed session (one
   paused on the button, or one whose cooling hold has cleared and whose
   latch is unlocked again). It breathes green while a print paused past
   the grace waits for the press that arms it again, and is solid green
   from that press when the press also resumes the print. It is solid amber
   while the cooling verdict or a wedged feed holds the print, a print
   paused on the button under a cooling hold included, since a press does
   not resume that one. Outside a pause past the grace it never asks for a
   press with the latch locked. The client writes no LED: it sends its
   indication with every job-state report (`lamp` and `why`: `press` with
   `arm` or `pause`, `armed`, `resume` with `pause`, `run`, `wait` with
   `cooling` or `feed`, and `off`;
   [The indication](forgectrl.md#the-indication)), at once on a change, and
   forgectrl shows the light
   ([The button's light](forgectrl.md#the-buttons-light)).

There is no live re-planning. The ring is filled before the button is asked
for and topped up as it drains, so the ring size caps how much of a job is
buffered at once, not how long a job may be (below).

### How a job runs

- The pulse file at `motion_url` is downloaded and written into the kernel
  pulse-device ring, then run. Under forgectrl the job runs on the
  descriptor the supervisor holds and hands down, which the client never
  closes, so the client's death is no close of the device: the supervisor's
  stop and latch lock when it reaps the client are its dead man
  ([forgectrl](forgectrl.md#pulse-device-ownership)). Run standalone, the
  client holds its own descriptor under the dead-man flock for the whole
  job, and its death fires the kernel dead man's switch
  ([The pulse-feeder contract](pulse-feeder-contract.md)).
- The job is supervised the way the factory firmware supervises it. The
  hardware chain kills the beam on the lid by itself, and on the interlock
  loop through the interlock latch, which the kernel sets when the loop
  opens and only a closed loop can clear; the client decides what motion and the job do, reacting on the switch
  edge (the switch thread wakes the run loop; the level read every 100 ms is
  the backstop). The level reads go through a descriptor of their own, never
  the switch thread's, which keeps an edge that has not been read yet
  ([Switches and button](forgectrl.md#switches-and-button)). The client
  takes no `EVIOCGRAB` on the switch device. The
  device must name itself `switches` (`EVIOCGNAME`): one of another name, or
  one whose name cannot be read, is not read, and the lid reads open. The
  switch thread counts the lid and interlock openings, and only the job side
  takes the count, so an opening is never cleared unread: the press forgets
  the openings before it, and the warm-up and the run's first pass take the
  ones after it; the run loop takes the count before its level read.
    - The lid or interlock loop opens during a print or motion, or the
      service cancels it: controlled stop (`cnc/stop`, position kept), job
      canceled, a print's latch locked before the stop (as on a feed that
      fails), a second gate over the kernel's park of FIRE as the stop's
      deceleration starts; a print then parks (with the lid open, if it is) and
      reports the cancel. The park first drops
      what the job left in the ring (the rest of an aborted print, or the
      whole print after a cancel at the button wait), the factory's
      "clearing pulse data", so nothing plays ahead of it; a job that never
      moved parks nothing. The feeder is stopped before that clear, on every
      way out of the job (a cancel, a blocked verdict, a timed-out button
      wait, a crash): a print longer than the ring parks its feeder on a
      full ring with the rest of the print in hand, and one left alive
      would refill the ring behind the clear. The park refuses to run with
      a feeder alive. Its program is counted in ticks, and it runs at a
      10 kHz tick whatever the print's (about 31 mm/s at cruise); a tick
      the kernel refuses parks nothing and reports no success.
    - The lid or interlock opens during the pre-print button wait: latch
      relocked, job canceled; a press with the lid open never arms.
    - **The cooling verdict during a print**, per the engine's contract
      ([Cooling engine](cooling-engine.md)): `fire_ok=false` locks the
      laser latch at once, first in the pass, and `hold`
      pauses the print the way the button does (controlled stop, laser-off
      backtrack, `print:paused`, just after the hold's fault where it has
      one, [Scope](#scope-telemetry-is-excluded)). A verdict that refuses
      fire without asking for a hold pauses it the same way, so a print
      never plays on dark to its end. The lock sets the
      hardware button latch and so spends the press on record, and the
      button never asks for a press over a latch that pass locked. When the
      verdict is clean again (`resume_ok` with `fire_ok`, and the engine's
      `armed` acknowledgment), the client
      unlocks the latch, sets the button blinking green, and the print waits
      for a press the way a print paused on the button waits, for the
      armed window's grace (`laser_disarm_s`) and then locked and disarmed
      (the pause bullet below). While the kernel refuses that unlock (the cooling
      engine still holds its own lock) the print stays held with the
      button solid amber, the unlock is tried again, and the hold's bound
      still applies. The press resumes it with the laser lead and
      `print:resumed`; a press taken while the latch was locked does not
      count; the lid, the interlock loop, or a cancel ends it; and a
      verdict that closes again locks the latch and takes the print back
      to the hold. A hold that stands longer than
      `cloud_hold_max_s` (default 1800 s, counted afresh each time the
      print goes back to the hold) cancels the job, since the fail
      tiers never offer a resume. A verdict that goes missing (the engine
      gone with the laser armed) locks and holds; once it has been missing
      for 1 s past the 2 s staleness window, the client turns the loop
      heater off and writes the run airflow, once per absence, whatever
      locked the latch before it. A reservation of the machine's button for
      a prompt on the control panel (`BUTTON`,
      [The reserved button](cooling-engine.md#the-reserved-button)) holds a
      print like any verdict that refuses fire, and its press resumes
      nothing. Before every lit resume the client reads `cnc/button_latch`:
      set, the press did not reach the laser (it landed while the latch was
      locked), so the print waits for a new press; unreadable ends the job.
      Motions and hunts are not armed and are not held.
    - **The fail tiers end the print where it stands.** On `FIRE`,
      `CRASH`, `AIRFLOW` and `CRITICAL` the engine has written its own stop
      and latch lock (and on `FIRE` and `CRASH` is ending the client). A
      pass that reads one of them locks the latch, writes a stop of its
      own, waits out the ramp, sends the fault, and ends the print
      canceled, whatever the kernel reads on that pass (a stop's ramp
      still reads `running`) and whatever the print is doing (running,
      paused on the button, disarmed past the grace, held on a verdict): no
      backward run, no resume, and no park.
    - **The last look before motion or an unlock.** A pass reads the
      shutdown, the cancel and the verdict once, at its top; a pause or a
      hold then stops, waits for the ramp, retraces and unlocks in one
      piece. The client looks again just before a run start (for a park,
      at the shutdown alone), each backward run, each resume and
      each latch unlock inside a run: with the process going down, the
      action canceled, a fail-tier verdict, or a stop request it did not
      make (below), it writes none of
      them and the run ends, with the latch locked. Every pass reads the
      shutdown, so a run of an action accepted after the stop signal
      stops on it too. What that look cannot see is a stop that lands
      between it and the write, or a verdict the engine has not published
      yet: a print resumed by a press in the moment between the engine's
      stop and its verdict runs forward until the pass that reads the
      verdict once it is published (a running print's passes are 0.1 s
      apart at the most), then the stop's ramp. It runs dark twice over:
      the resume plays its laser-off lead first, and the engine's own
      latch hold stands from the write after its stop.
    - **No park after a stop the client did not make.** A run that ends on
      a fail-tier verdict, idle short of its program (the engine's
      or the supervisor's stop), in an underrun, or with the kernel not
      idle, is followed by no park and no
      `print:return_to_home:succeeded`; the service hunts for the head
      again. A park is not started with the kernel in any state but idle
      (a stop is written, which acknowledges an underrun), and a park that
      a stop from outside cuts short reports no success.
    - **The cooling verdict before the press.** Two conditions refuse to
      arm at all, before the armed session opens and with no press asked
      for: no verdict (an absent engine,
      `no cooling verdict; the print cannot arm` in the log), and a fault
      that waits for its Acknowledge, by the verdict's `ack_wait` or the
      name `ACK`
      (`a fault waits for its Acknowledge on the control panel; the print cannot arm`).
      Otherwise the armed session opens and the client reads the verdict
      with the latch locked. A hold (`WARMUP`, `COLD`, a hot loop) is
      waited out there, the button solid amber, bounded by
      `cloud_hold_max_s`, with `print:paused` and
      its fault for a hold that has one
      ([Scope](#scope-telemetry-is-excluded)); a verdict
      that refuses fire for the whole bound cancels the print with the
      latch never unlocked. A verdict with no hold that permits fire
      passes, with no amber shown, once it answers the armed report
      (`answers_arm`: its `ts_mono` is past the report's): the verdict
      on file as the session opens is the one computed for the idle
      machine, with none of the session's holds (the warm-up) in it,
      and the engine judges the session in its own pass, up to a second
      later. Until that verdict lands the client looks every 0.1 s and
      shows nothing (on the bench reference the button breathes green
      0.15 s after the fans rise, one sample). The engine's own
      `armed` flag, its acknowledgment that the run airflow is up, is
      not waited for here: the fans take
      some seconds to come up (about 5 s on the bench reference, with
      the coolant in range, one sample), and the press is asked for
      meanwhile. The first fire waits for the acknowledgment (the next
      bullet). A service cancel ends the wait at
      its next pass (the passes are 0.5 s apart), ahead of a verdict that
      clears in the same pass, so a print canceled there is never told
      `print:resumed`. A fault that comes to wait for its
      Acknowledge during the wait cancels the print at once, the log saying
      `cooling hold a fault waits for its Acknowledge on the control panel - relocking the laser`
      ([The operator's attention](cooling-engine.md#the-operators-attention)).
      Then the latch is unlocked and the button is asked for, bounded by
      `laser_button_timeout_s`. An unlock the kernel refuses because the
      cooling engine holds its own lock
      ([The engine's latch hold](cooling-engine.md#the-engines-latch-hold))
      cancels the print with no press asked for. A verdict that stops permitting fire
      (a hold the engine raises once the session is open, a warm-up
      among them, or the button reserved for a prompt on the control
      panel), withdraws an acknowledgment the engine has given (`armed`
      false again: a fan under its floor for three ticks), or goes
      missing, while the button waits does not
      cancel the print, and no press is taken meanwhile:
      within one 100 ms pass the button goes dark and the latch is
      locked, the verdict is waited out again (the button solid amber), and the latch is unlocked
      and the press asked for anew once it clears. On that way around a
      missing verdict has 10 s (`VERDICT_STALL_GRACE_S`) before it is lost
      and the print canceled, and the whole arm is bounded from the first
      time the press is asked for: `laser_button_timeout_s` plus
      `cloud_hold_max_s`, whatever the number of trips.
    - **The engine's acknowledgment after the press.** With the press
      taken and the button solid green, the client waits for a verdict
      that permits fire and carries `armed`, for the fans' grace plus
      5 s from the press (`cool_fan_grace_s`, 20 s in all by default,
      the GRBL controller's budget); an operator who takes longer than
      the fans to press does not wait at all. A window still
      unacknowledged at the bound cancels the print
      (`the armed window: not acknowledged by the cooling engine in 20 s - relocking the laser`
      in the log), and the lid, the interlock loop, and a service cancel
      cancel it as they do in the warm-up. A verdict that stops
      permitting fire, goes missing, or withdraws an acknowledgment it
      gave does not: nothing has started, so the latch is locked, the
      verdict is waited out (the button solid amber), and the press is
      asked for again, under the same overall bound as the button wait.
    - **The cooling verdict after the acknowledgment** cancels the print: a verdict
      that stops permitting fire, withdraws the engine's acknowledgment, or
      goes missing, in the warm-up dwell or at the run's start locks the
      latch, disarms, and cancels. The
      warm-up is taken in 100 ms slices, and the lid, the interlock loop,
      a service cancel, and the verdict are sampled between them. The run
      starts only on a press taken since the last unlock, a verdict
      that permits fire and carries the acknowledgment, and the lid and the
      interlock loop closed, read as levels and as the openings counted
      since the press (with no warm-up, nothing else reads them between
      the press and the run); inside the run the gate is `fire_ok` alone.
      Before the run the client reads `cnc/button_latch`: set, the press
      did not reach the laser, so the run does not start dark: the latch
      is locked again and the press asked for again, the verdict waited
      out first as at every arm (twice at most), and the warm-up held
      again after it, and a latch still set after that, or one that
      cannot be read, cancels the print with the latch locked.
    - **The verdict as read.** An age outside 0 to 2 s (a stamp that is no
      number included) is no verdict, and a `fire_ok`, `hold`, `resume_ok`,
      or `armed` that is no JSON boolean reads as its fail-safe value.
    - The kernel leaves the run on its own (a fault, a disable, an underrun
      a backward run met), cannot be read, or has not ended a stop within
      the 10 s the client waits for it: the job ends canceled, never
      completed, with its cool-down and its idle configuration. The client
      writes a stop again (it acknowledges an underrun and is refused in a
      fault), no park follows, and a park that faults reports no
      success; the service re-hunts rather than dead-reckon from a position
      the head never reached. A kernel state that cannot be read is its own
      state (`UNKNOWN`), never taken for a kernel that has stopped. The
      failsafe cleanup after every action runs
      each of its steps (stop, latch, feeder, idle report) whatever the ones
      before it did: a stop the kernel refuses in a fault never skips the
      latch relock. The lens lock (`motor_lock` 8, which the kernel refuses
      under a run) comes after the safing steps and a wait for the stop's
      deceleration to end: up to 10 s, and 1 s in a shutdown. After an
      action that raised past its run configuration, the cleanup then rests
      X and Y at their hold currents (the header's `XShc` and `YShc`, or 33
      and 5 where it carries none). They are written with the kernel idle, in a fault, in an underrun or
      disabled; a kernel still running then, or one whose state cannot be
      read, keeps its run currents.
    - A feeder thread that outlives its stop's join (5 s; 1 s in a
      shutdown) is kept, and no park runs while it is held. The next job
      stops it again and does not start while it still lives. While it
      lives, every action that moves the machine (prints, motions and
      hunts) is canceled at its start after about 10 s of waiting (two
      joins of 5 s), with no reason shown in the app and an error line in
      the log, until the client restarts.
    - A hunt passes the start check (the kernel idle, a coolant reading)
      before the lens moves, and then references the lens on the hall
      sensor (a sweep bounded alike on every head,
      [Homing](homing.md#homing-in-cloud-mode)), plays the service's hunt
      stream, and steps the configured home offset (`MOTION.Z_HOME_OFFSET`,
      0 by default) in half-steps. Every captured hunt stream steps the
      lens alone, about 2.7 mm down, with no X or Y step and no FIRE byte;
      a stream that moves the lens alone ignores the lid, as the factory's
      hunts do.
      The whole stream is read before a byte of it reaches the ring: a FIRE
      byte anywhere in it refuses the hunt, and X or Y steps in it gate it
      on the lid and the interlock loop as a motion is gated, refused with
      the enclosure open and stopped when it opens. No lens move follows a
      hunt that was refused or canceled, and a cancel or a shutdown ends the
      lens reference or the home offset at its next step (the hunt stream's
      own lens steps at the run's next pass and its stop).
    - **The button pauses and resumes a print**: press, then controlled
      stop, then `cloud_pause_backtrack_ticks` (default 2000) ticks backward
      with the laser off, `print:paused`; press again, then forward with the
      laser re-enabled after `cloud_resume_lead_ticks` (default 1950),
      `print:resumed`. What the two counts really say is that the beam comes
      back on 50 ticks before the point the pause stopped at, over ground
      the job already cut, and that is the invariant the client keeps: the
      retrace is sized to `cnc/max_backtrack`, the history the ring still
      holds, and the lead follows it down. The lead covers the resume's
      acceleration, which the client computes from `cnc/step_freq` (the
      print's tick) and `cnc/ramp_rate` as the kernel does (424 ticks at
      10 kHz and the kernel's default ramp, 3091 at a 28160 Hz print tick;
      the kernel refuses a shorter lead,
      [`resume`](pulse-feeder-contract.md#resume)), plus one ramp interval
      at the step rate (100 ticks at 10 kHz, 282 at 28160 Hz) for a last
      ramp update that runs late. That minimum is in ticks, and the kernel
      counts the lead in bytes: a power byte plays in the same tick as the
      step byte after it, so the client counts the lead in step bytes. The
      feeder counts the power bytes of everything it writes, per 256 bytes
      of the job, and the lead from where the resume starts is lengthened
      until the step bytes in it cover the minimum, a block's power bytes
      taken to come first in it; with no count, the lead is twice the
      minimum: the engine plays at most two bytes in one tick, a power
      byte with the byte after it, or two power bytes, the second dropped.
      The retrace is sized to hold that lead and the overlap (with no
      reading of `cnc/max_backtrack`, the kernel refuses an ask longer
      than the history), and the lead is sized again on the window the
      resume really plays once the backward run has ended. That window
      starts a deceleration tail behind the one the retrace was sized on;
      where it needs more than was retraced, one more backward run, dark
      like the first, for the shortfall and the overlap, makes the room,
      and the lead is sized again on the window it leaves. Every byte of
      the overlap plays at the power its own place in the job sets: a
      backward run applies no power byte and a resume keeps the duty in
      force ([Power bytes](pulse-feeder-contract.md#power-bytes)), so the
      resume starts at the power the print stopped at, and the lead plays
      its own power bytes, dark. Where the overlap holds a power byte and
      the lead does not, the same extra backward run reaches back to the
      last power byte before the point the beam comes back on, so the lead
      replays it; the feeder keeps each 256-byte block's first and last
      power byte for this. That run reaches at most 32 KiB behind where the
      first one ended (about 3.3 s at 10 kHz, 1.2 s at 28160 Hz): a power
      byte further back cancels the print at the pause, before any extra
      run, so a print that held one power longer than that and changed it
      in the overlap (50 bytes and the backward run's deceleration tail,
      behind where the stop's own deceleration ended) is canceled, whether
      it was preloaded or live-fed. There is never a
      third. The lid and the interlock loop are watched under every
      backward run as under the run: an opening locks the latch, stops the
      motion and cancels the print, with no resume. A backward run that ends short of its waypoint (a stop
      another writer made under it, such as an init script's stop) is a
      failed retrace, the button pause's and a hold's alike: the print is
      canceled there, with the latch locked, no unlock, no resume and no
      park after it. A backward run whose end cannot be read fails the same
      way, with no unlock and no resume (a park may follow it), and with
      the play position unread before it none is asked for and the print
      is canceled. A stop that leaves a backward run whole is seen by the
      kernel's count of stop requests
      ([`stop_requests`](pulse-feeder-contract.md#stop_requests)): the
      client reads it as the print's arm begins (a print makes no stop of
      its own between the arm and its run), counts its own stops (it reads
      the count after each, taking a move of one request as its own), and
      reads it
      at every look before an unlock, a backward run, a resume or the run
      start. A request it did not make (an init script's stop, the cooling
      engine's, the supervisor's), wherever it landed (within a stop's
      length of a backward run's waypoint or on its deceleration, on the
      pause's or the hold's own stop ramp, on the print's deceleration from
      a stop that landed just before the pause was taken, in an idle gap),
      cancels the print at that look, with no unlock, no motion and no
      park, and the script's lock stands. A count that cannot be read
      cancels it the same way, and at the arm the print does not arm. A
      stop another writer makes in the arm's cooling hold, the button wait
      or the warm-up is in the count too: the look before the arm's unlock
      (at the cooling hold's end, and for the press asked again when the
      writer's lock spent the press) or the run start's cancels the print,
      with no unlock. A print past the grace re-arms on a press with the
      count its arm took, so a stop in that pause cancels it at the re-arm's
      unlock. What is left is a stop and its lock that both land between
      the client's last read and the write after it. A count that moves by
      more than the client's own one request across its stop write holds
      another writer's request too, and is kept as moved: the next look
      cancels. Past
      4 GiB of payload the engine's 32-bit byte counter is unwrapped
      against the feeder's own count of what it wrote. A last update later
      than one whole interval relights in the last ramp interval: 96 % of
      speed at the kernel's default ramp, the one a cloud job runs at (the
      client writes it at its start). The beam never comes back on
      past where a lead of everything the first backward run retraced would
      end, but for one case: a pause that lands inside an earlier resume's
      laser-off lead (a second press on the resume, or a hold that begins
      there). The ground up to where that lead ends was cut before the
      earlier pause, so the new resume keeps the beam off up to the same
      point rather than cut it a second time. A pause in a print's first moments therefore retraces a little
      and leads a little; one whose history is shorter than the lead, whose
      backtrack is refused, on two reads of the history, whose resume
      window still needs more than was retraced after the extra backward
      run (or whose history cannot hold that run), whose lead does not
      reach, even after the extra backward run (or with a history that
      cannot hold that run, or with that power byte more than 32 KiB
      behind), the last power byte before an overlap that holds one, or
      whose tick cannot be read, cancels the print at the pause, before anything
      is asked of the operator. For a stream with no power bytes, that is a pause in about
      the first 139 ms of a 10 kHz print, or about 279 ms at 28160 Hz. A
      pause key stored outside 500 to 30000,
      or one that is not a number, is ignored and its default used, as the
      control panel shows it unset. A live-fed print pauses
      exactly like a preloaded one, because the ring's retained gap is
      history whether the job was preloaded or is being fed. That gap bounds
      a live feed's history: `max_backtrack` is the gap less the
      deceleration tail, so by the kernel's arithmetic a live-fed print's
      pause cancels the print above about 49.7 kHz at the default
      `ramp_rate`, for a lead with no power bytes; power bytes in the lead
      lower it. No cloud job reaches that tick: the header band ends at
      28160 Hz. The latch is
      locked for the stop and the backward run and unlocked again once the
      retrace is over and the kernel idle, so FIRE stays high-impedance
      through both; the lock spends the press that paused the print, and
      the press that resumes it is taken after the unlock (a press made
      during the stop and the retrace does not count). While the kernel
      refuses that unlock (the cooling engine holds its own lock), the print
      waits paused as under a verdict's lock: the button solid amber, a press
      resuming nothing, and the unlock tried again while the verdict is
      clean (`resume_ok` with `fire_ok`). The armed window
      stays open through the pause for its grace, the shared
      `laser_disarm_s` (60 s by default, the GRBL controller's own;
      HV_ENABLE drops by itself when the stream stops, and the resume lead
      covers its re-arm). A print still paused at the grace's end, or
      re-armed after a verdict's hold and still waiting for its press, is
      locked and disarmed (the engine's session stays open on the run's
      fans) and stays paused, the button breathing green. One press after
      that arms the laser again and resumes the print: the press re-arms
      the session, and under a verdict that permits fire (`resume_ok` and
      `fire_ok`) the latch is unlocked on the next pass, ahead of the
      engine's acknowledgment, as at the first arm. A press still down at
      that unlock clears the hardware button latch, so it is the resume's
      press as well: the button turns solid green, and the print resumes
      once the engine acknowledges the new window (`armed`). On the bench
      reference the unlock follows the press by about 15 ms, and a press of
      60 ms resumes the print. A press that ended before the unlock leaves
      the button latch set and resumes nothing: the button blinks green,
      and the next press resumes the print. A lock after the press (a
      verdict's, or the grace's) spends it, and a new press is asked for.
      The re-armed wait has the same grace: a window the engine does not
      acknowledge inside it is locked and disarmed again. Lid, interlock,
      or a service cancel while paused cancel the job from where it stands.
      A cooling
      verdict that locks the latch under the pause, inside the grace, turns
      the button solid amber; a press then resumes nothing (it turns the pause into the verdict's
      hold). The lock is released once the verdict permits fire again, the
      button blinks green from then, and the press that resumes is taken with
      the latch unlocked. Motions and
      hunts do not pause. Both tick counts are `forgefirm.conf` keys.
    - **A live feed that wedges holds the job the same way.** A feeder with
      room in the ring in front of it and no progress behind it is not
      feeding, and left alone it ends one way: the ring plays out what it
      holds, tens of minutes at the print tick, and then goes dry, which is
      an underrun, a position no longer trusted, and a job that cannot be
      picked back up. Thirty seconds of that is enough to stop the machine
      cleanly and retrace, which is done while there is still history to
      retrace over; at a print tick slow enough that one 256 KiB chunk takes
      longer than that to drain (under about 9.6 kHz), the bound is 1.1
      times the chunk's drain time, so a healthy feeder waiting for room is
      never taken for a stalled one. The watchdog leaves a job held on the
      cooling verdict alone (the engine is idle there and cannot run the
      ring dry) and starts over when that hold resumes. A print's latch is
      locked before the stop, as the button pause locks it, a second gate
      over the kernel's park of FIRE as the deceleration starts. If the feed moves
      again within a minute the job resumes
      over ground it already cut, seam hidden, `print:paused` and
      `print:resumed` reporting it exactly as the button pause does; a
      print resumes on a new press, as after a verdict's hold (the lock
      spent the press: the latch is unlocked, the button blinks green, and the
      press resumes it); if it
      does not, the job is canceled rather than left stopped in the
      material. A feed that stalls repeatedly is canceled on its fourth
      stall rather than cut in pieces, and a full ring is never mistaken for
      a stall. A press during a hold is not lost: pausing a stopped job is
      not a thing the machine can do, so the press is read once the job is
      moving again.
    - **A job longer than the ring is declared a live feed** before the run
      (`cnc/streaming=1`, read back after the write) and the declaration is
      withdrawn once every byte is enqueued, so the device tells a starved
      ring from the job's end ([The pulse-feeder contract](pulse-feeder-contract.md#streaming-protocol)).
      A declaration that does not land cancels the job before it starts,
      and a live-fed run that ends with bytes still in the feeder's hands is
      canceled, never completed: the service is never told a print
      completed that did not.
- An exception inside a run (a switch read, a position read or a lamp
  write that fails) locks the latch and then writes the stop before it
  goes on, so the program does not play on through the unwind. On every
  way out of a job, the cancel paths and an exception included, the latch
  is locked and the armed session closed before the feeder's stop (a join
  of up to 5 s), the park and the cool-down. Post-action cleanup always
  locks the laser latch and drops the pulse-device registration, including
  when an action crashes.
- A job larger than the ring runs anyway: the client holds the compressed
  body in memory, fills the ring before the button is asked for, and tops it
  up as it drains, so the ring is a window onto the job rather than the
  place the job lives. The ring size caps how much of a job is buffered at
  once (~56 min at the print tick), not how long a job may be.
- What does have a ceiling is the memory that body sits in. The client
  refuses a job whose declared length is past `pulse_reject_threshold_bytes`,
  before it takes a byte, and abandons a download that runs past it whatever
  was declared, because a service that declares nothing (or declares
  wrongly) must not be handed all the memory there is. A refusal is logged
  as `refusing the job:` with the size and the limit, so it reads
  differently from a transport failure, and the print is reported canceled
  like any job that never moved. `pulse_warn_threshold_bytes` only logs. Both
  are memory guards and neither is a ring guard: they say nothing about how
  long a job may be. The defaults (32 MiB warn, 128 MiB refuse) are reasoned
  rather than measured, because at the compression the service actually
  uses 128 MiB of body is days of cutting and nothing has come near it;
  every job logs the body it arrived as and the program it played, so the
  ratio the guards are sized against is on record should a job ever get
  close.
- The download must keep moving, and a stop reaches it. The body is read as
  it arrives, and on every receive the client asks whether the action was
  canceled or the client is shutting down, and whether the body has averaged
  16 KiB/s past a 30 s grace counted from the answer's head; either ends
  the download, and the job is
  reported canceled. Each read, the head's and the body's, waits up to 15 s,
  so a body that pauses for less is taken. Getting the answer takes up to
  five attempts, each with 5 s on the connect and 15 s per read, and waits
  of 1, 2, 4 and 8 s between them; no attempt starts or waits past 60 s,
  and an attempt under way is bounded by its own timeouts. Only an attempt
  that got no answer is tried again, and a stop is read before every attempt
  and through every wait.

On the wire, a canceled or refused print is reported as `:cancelled`; a job that never moved ends that way too, never as `:completed`. <!-- style: ignore -->

### Header enforcement

Every pulse file opens with a header: the job's operating envelope, a flat
list of 4-character tags. The tag table and each tag's disposition are on
[The factory firmware](../machine/factory-firmware.md). What ForgeFIRM does
with it:

- **Refuses on** `MCsn` (the serial the job is locked to: a nonzero serial
  that is not this machine's, or a header with no `MCsn`; 0 locks the job to
  no machine, [The factory firmware](../machine/factory-firmware.md)) and `PDfm` (the
  pulse-data format), both checked before a byte reaches the ring. A
  mismatch is `refusing the job:` in the log and a cancel to the service.
- **Applies** the step frequency, the stepper currents (running and idle),
  the decay and microstep modes, and the Z mode. The microstep mode is the
  header's, the service's own ×8, whatever the `xy_microsteps` setting says:
  the service plans every stream at ×8 for this machine type, so cloud mode
  runs at that scale, and a header at any other mode is **refused** with the
  serial and format checks, before a byte reaches the ring (`refusing the
  job:` in the log, `:cancelled` to the service): a stream at a finer mode <!-- style: ignore -->
  is one this machine has never run in cloud mode, and the report of such a
  refusal is what starts that work.
- **Hands the run-phase fan duties** (`AArd`, `EFrd`, `IFrd`) to the
  forgectrl cooling engine as the per-job profile, on the scale the service
  uses (air assist 0 to 1023, exhaust and intake 0 to 65535). While the laser
  is armed the engine raises any of them to its configured run duty, so a
  print's fans never run slower than the cut profile, while a hunt's `0`
  duties stand and the hunt is measured, not judged.
- **Passes through** the coolant window (`CMrx`, `CMrn`) and the tach floors
  (`EFrx`, `IFrx`, `AArx`) on every `POST /cool/state` while the job is
  loaded. The engine applies each only where it is stricter than its own
  configured value, never looser, and never to a gate the operator turned
  off. A sentinel or an absurd value is dropped.
- **Logs** the lifecycle keys (`CFrh`, `CCwp`, `CCrp`, `CCup`) in every job's
  log line; they drive nothing, which is what the factory does with them.
- **Counts the rest.** Each job names its lifecycle keys, counts the keys
  with no applier, and splits that count into *declared ignored* (a
  decision with a reason) and *undecided*: `N of M header keys have no
  applier here (D declared ignored, U undecided)`, the undecided ones named
  at debug level. The undecided count is the one that should be zero.

Thermal policy is the cooling engine's, on purpose: it runs its own coolant
ceiling and critical line, airflow gates, emission
witness, and silence timeout, and a remote service can tighten those limits
for a job and never loosen them ([The cooling engine](cooling-engine.md)).
The client applies no coolant temperature limit of its own. For the
coolant, it refuses a print, a motion, or a hunt's pulse file before it
starts only when the upstream sensor gives no reading. The client takes
these as no reading: a count of 0, a count of 1023 or more (the converter's
10-bit rail, or a count past it, which the 16-bit attribute can carry), a
value under 0 °C, and a value over 100 °C. By the circuit, an open or
unplugged sensor reads at or near the rail (1023 is about -3.5 °C), and a
loop under 0 °C is not fit to run either. A shorted sensor reads 0 or a few
counts over it, which convert to hundreds of degrees (3 counts is about
371 °C); 100 °C is 30 °C over the critical line's highest setting. The
refusal's log line names the case and the raw count. A hunt the check
refuses moves nothing, the lens included. The conversion is on
[Sensors](../machine/sensors.md#coolant-temperature-picwater_temp_1-picwater_temp_2).

**The body is checked on its way to the ring.** A stream must carry a laser
power byte before its first FIRE byte, because every run starts at zero duty
([The pulse-feeder contract](pulse-feeder-contract.md#power-bytes)), not at
the power the job meant.
The feeder checks each chunk before it writes it, so the offending byte never
reaches the ring: before the run the job is refused, with the payload offset
in the log; past the primed window the feed stops short of the byte and the
run ends on a starved ring.

### The warm-up and the rest

ForgeFIRM holds twice around a print, as the factory does, and for the same
reason: the two periods, what they are for, what the factory was measured
doing, and why the pulse header's lifecycle keys are not their source are on
[The factory firmware](../machine/factory-firmware.md#a-prints-warm-up-and-its-rest).

`MOTION.WARM_UP_DELAY` and `MOTION.COOL_DOWN_DELAY` carry the seconds and
default to 3 s and 10 s, a little under the factory's measured periods. 0 skips either, deliberately, and a
skipped period says so in the log rather than passing in silence: a
configuration that carries explicit zeros keeps them until someone changes
them.

## Firmware-update policy

ForgeFIRM **never downloads or installs factory firmware.**

- The `update_check` action is answered with `update_check:completed`, which
  is what a factory machine sends once it has started its updater, without
  the hand-off that would install a factory image over ForgeFIRM. A version
  probe that fails answers `update_check:failed`, the one honest failure
  here: the check itself did not happen.
- On connect (when `FACTORY_FIRMWARE.CHECK` is set) a read-only
  `GET /update/current` probe records
  `{latest_gf_version, tested_against_gf}` to
  `FACTORY_FIRMWARE.STATUS_FILE` (`/data/forgefirm/gf-latest.json`).
- forgectrl reads that file and shows a **compatibility warning** whenever
  the version the live service publishes differs from the tested baseline,
  with a link to the System tab to check for a ForgeFIRM update; it does not
  look for a newer release itself. The factory `.fw` is never offered.
- `tested_against_gf` is `FACTORY_FIRMWARE.FW_VERSION` from the client's
  configuration: the factory firmware version this build advertises as
  `MCov` and is tested against. There is no separate release-side field: the
  value travels from the config to `gf-latest.json` to forgectrl's status
  (`gfsvc`) to the panel banner.
- One caveat on that probe: `/update/current` comes from the 1.x-era client
  and appears nowhere in the 2.6.0 application, which reaches its updater
  through the service action instead. The endpoint answering is an
  assumption, not something the current factory firmware demonstrates.

The two refused actions, `factory_reset` and `head_firmware_update`, and
what the factory does with all three unprompted actions, are on
[The factory firmware](../machine/factory-firmware.md).

## Configuration

The operator's procedure for the credentials and the panel fields is on
[Cloud mode](../../usage/cloud-mode.md). The files and keys:

| Where | Keys |
|---|---|
| `/data/forgefirm/gfhome.conf` (seeded from `/etc/gfhome.conf.sample`) | `SERVICE.*` (server and status URLs, and `USER_AGENT`: the User-Agent the service sees, default `ForgeFIRM/<version>` with the version from `/etc/forgefirm-version`), `FACTORY_FIRMWARE.CHECK` / `STATUS_FILE`, `FORGECTRL.URL`, `LOGGING.SAVE_SENT_IMAGES` (default off) and `LOGGING.CAPTURE_DIR` (default `/data/forgefirm/captures/<app>`), `MOTION.*` (including `WARM_UP_DELAY` and `COOL_DOWN_DELAY`). No `THERMAL` key is read: the coolant limits are the cooling engine's. |
| `/data/forgefirm/forgefirm.conf` (managed from the forgectrl UI) | `controller_mode` (`grbl` / `cloud`, read by the forgectrl supervisor, which spawns exactly one controller at boot and on every mode switch; the init scripts defer to it), `homing_mode`, identity overrides `gf_serial` / `gf_password` (a serial override re-derives the hostname), the pause pair `cloud_pause_backtrack_ticks` / `cloud_resume_lead_ticks`, the cooling-hold bound `cloud_hold_max_s`, the download guards `pulse_warn_threshold_bytes` / `pulse_reject_threshold_bytes` (bytes of compressed body held in memory, unset = 32 MiB warn and 128 MiB refuse, 0 lifts either), and the log levels `log_gfcloud_disk` / `log_gfcloud_remote` and `log_gfhome_*` (each `off`..`debug`; read when the process starts: gfcloud's at each start, so a mode switch or a respawn applies them, and gfhome's at every `$H`). |

### The gfutilities configuration file

The library and its emulator are driven by an INI-style configuration file.
Configuration is parsed by
[`gfutilities/configuration.py`](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/configuration.py):
section and option names are upper-cased into flat `SECTION.OPTION` keys, the
literal strings `True`/`False` become booleans, and `%(name)s` interpolation
is supported within a section.

| Section | Key | Purpose |
|---|---|---|
| `[SERVICE]` | `server_url` | HTTPS API base (default `https://app.glowforge.com`). |
| | `status_service_url` | WebSocket control URL (`wss://status.glowforge.com`). |
| | `user_agent` | The User-Agent the service sees (default `OpenGlow/<fw_version>`). |
| `[MACHINE]` | `serial`, `password` | **Credentials** the machine signs in with (below). |
| | `hostname`, `head_id`, `head_serial`, `head_firmware`, `pic_id` | Optional identity overrides reported in the settings report. Without one, the machine reports what it reads: the head's `info` and the PIC's ID word (`PCid`); a PIC ID the start cannot read leaves `PCid` at its default, 19795. |
| `[FACTORY_FIRMWARE]` | `check` | Whether to query the advertised firmware version. |
| | `fw_version`, `app_version` | Optional reported-version overrides. |
| `[EMULATOR]` | `base_dir` | Root for the emulator's resource folders. |
| | `image_src_dir` | Canned camera images (`HOME_1..4.jpg`, `HEAD_*.jpg`; an optional `LID_IMAGE.jpg` overrides `HOME_4.jpg` as the plain bed image). |
| | `motion_dl_dir` | Where each job's `.info` file (its header and statistics) is written; the emulator keeps no program. |
| | `bypass_homing` | Experimental: start with the homing cycle skipped. |
| | `material_thickness` | Selects which canned head image to return. |
| `[LOGGING]` | `file`, `level`, `console_level` | Log file path and log levels (the example's handlers). |
| | `save_sent_images`, `dir` | Optional debug capture of uploaded images, written under `dir` (off by default). On the machine the clients set `dir` from `LOGGING.CAPTURE_DIR`, whatever the file says. |
| `[MOTION]` | | Additional tunables read from the config file. |

### The machine credentials

`serial` and `password` are derived from the i.MX6 OCOTP fuses on a real
Glowforge: the serial from `HW_OCOTP_MAC0`, and the password from
`HW_OCOTP_SRK0..7` (the eight SRK words concatenated as 8-digit
hexadecimal). ForgeFIRM reads them through the kernel's nvmem interface
([Boot and storage](../machine/boot-and-storage.md)), or from
`/sys/fsl_otp/` under a factory kernel; the cloud client takes them from
`/etc/gfhardware-id.conf` (`[MACHINE]` `serial` and `password`) on a
machine whose fuses cannot be read. The hostname is the identifier shown
at the command prompt, in capitals. Reading them needs
[serial access](../../install/serial-access/index.md) to the board. On a ForgeFIRM
machine the clients read the fuse identity themselves, and `gf_serial` /
`gf_password` in `/data/forgefirm/forgefirm.conf` override it.

!!! danger "Never share your serial or password"

    They cannot be changed. Keep them secret.

## The offline service

`gfcloud.py --offline`, or a start while the marker file
`/run/gfcloud-offline` exists, runs the machine under gfutilities'
`OfflineService` instead of the web service: no sign-in, no WebSocket, no
network. A UNIX socket, `/run/gfcloud-offline.sock`, takes the service's
action messages exactly as the service would send them (one JSON object per
line: `id`, `action_type`, `status`, `motion_url`, `settings`) and hands
back every event the machine would have sent the service, one per line, to
every connected client; each event is also logged (`offline event: ...`).
The session the machine is given serves `file://` URLs, so a `print` whose
`motion_url` names a local pulse file loads it through the same header
check, pulse source, and run loop a service job takes, and sinks any upload
(an image capture completes without reaching anywhere). Everything
downstream of dispatch is the object graph the service drives; the service
itself is what is absent.

This is the lever the acceptance tests use to exercise the machine's print
behavior (the lid and interlock aborts, a print longer than the ring)
without an account, a
network, or a job designed in the app; the service protocol is proven
separately, by a real print and by the emulator
([Acceptance](../../developers/acceptance.md)). The marker is under `/run`,
so a reboot never comes up offline by accident, and the log carries
`OFFLINE service` while the client runs this way.

## The emulator in this machine's identity

`gfcloud.py --emulate`, or a start while the marker file
`/run/gfcloud-emulate` exists, runs the real service session with
gfutilities' `Emulator` in place of the hardware machine. The serial,
hostname, and password come from the fuses (or the shared config's
overrides) exactly as for the real client, the session signs in and opens
the WebSocket exactly as the real client does (the same `ForgeFIRM/<version>`
User-Agent), and every action the service
sends is answered the way the emulator answers it: canned frames for the
captures (the dev image's gfutilities fixtures under
`/usr/share/gfutilities/emulator/`, captured on a machine of this type with
the head at its home position), the pulse file downloaded and parsed
through the same path a job takes, and a print reported running and complete
without a button wait and without moving anything. A job the machine would
refuse ends canceled on the wire, as the machine ends it. Of a job, only its
header and its statistics are kept (an `.info` file in the work directory),
never its program. Nothing is armed and
nothing moves; the pulse device is never opened. Like any controller under
forgectrl it reports its job state to the cooling engine, idle and unarmed
for as long as it lives, so the supervisor's mode switch completes on the
report the way it does for the real client.

This is the lever the acceptance tests use to prove the service protocol
(sign-in, the firmware check, the WebSocket, the hunt, the image uploads, a
print's download and lifecycle as the app sees them) with nobody at the
machine: only the app has to be driven. What it cannot prove is the machine's
side of a print (progress, the button wait, the pause, the aborts); those are
the real print and the offline tests. The real client must be down before
the emulator signs in (the service holds one session per machine), so the
tests stop the controller, set the marker, start it, and restart it without
the marker when done. Same marker rule as the offline service: under `/run`,
one start, never a persisted setting.

## Starting without the connect-time hunt

`gfcloud.py --no-hunt`, or a start while the marker file
`/run/gfcloud-nohunt` exists, sends the first settings report in the
reconnect form (no values). The service answers that form by keeping the head
position it already has instead of sending its connect-time hunt, which is
what the factory client does on every reconnect within a session
(gfutilities does the same: only a process's first report carries the
values). The log carries `NO-HUNT:` at the start. It is for a restart where
the service already knows where the head is, which is what the acceptance
tests do between tests that do not home; a fresh boot, the homing tests, and
the one real print report the values and get the hunt, because a print placed
on a stale head position can run the gantry into a rail. The offline service
has no hunt to skip and the emulator keeps its hunt, so the marker is ignored
under either. A cloud client that follows a controller of another kind gets
the hunt whatever asked for the marker: forgectrl records the kind of every
controller it spawns (`/run/forgefirm/last-controller`, written before the
fork), and removes the marker before a cloud spawn whose last controller was
not a cloud client, no record (the first spawn since the boot) included. So a
switch to cloud mode from GRBL always hunts, whichever way it comes: a mode
switch, the cloud wizard's, a daemon start with cloud mode saved, a standby's
takeover.

The three markers share one rule: under `/run`, so a reboot never comes up
with one; read by the client that starts, and taken down by it, so a marker
applies to that one start and never to a respawn after it.

## Safety

The factory-experience client runs behind the same kernel latch, charge-pump,
backstop, and dead-man rules as GRBL mode ([The kernel module](kernel-module.md)).
The precomputed pulse file it loads is subject to the same FIRE gating as
the live stream. The button wait arms the laser on a press taken with the
latch unlocked, as in GRBL mode
([The grblHAL driver](grblhal-driver.md#the-armed-window)), and forgectrl
relocks the latch on every transition out of a running client
([forgectrl](forgectrl.md)).

While a print is armed the cooling engine's emission witness takes its
armed report as the window it tolerates, so the client runs a witness of
its own over that span: once a second, while the kernel is not running and
from 3 s after it was last seen running (the sample window's lag behind a
lit run and its deceleration), it reads `cnc/laser_on_sampled`, and a count
above 0 (energy no run commanded: in the arm's waits, the button wait, the
warm-up, a pause or a hold) locks the latch, writes a stop and cancels the
print, with no unlock, resume or park after it. Three reads in a row that
fail are met the same way. The print disarms (the latch locked, the engine
told) as soon as its run is over, before the step accounting's settle and
the feeder's stop, so the engine's own witness watches from there.

The reporter thread reports to the engine once a second on its own timer.
While a print is armed that timer reports only with a fresh heartbeat (3 s)
from the client's control loop: every loop that runs while armed (the arm's
verdict wait, the button wait, the warm-up, the run loop, its wait for a
stop's ramp) beats on every pass. A control loop that hangs therefore goes
silent to the engine, whose hung-controller dead-man stops the kernel and
locks the latch 5 s after the last report
([The cooling engine](cooling-engine.md#job-state-reports)). The reports the
action thread makes itself (the arm, the disarm, a mode change) are sent
whatever the heartbeat. One report is on the wire at a time, built and sent
in one piece, so the engine never takes an older armed state after a newer
one. A report that fails is logged once per streak with its HTTP status
(403 for a refused secret), and the recovery once.

## The gfutilities library

### Running the emulator standalone

Off the machine, the bundled
[`examples/gf-machine-emulator.py`](https://github.com/openglow-org/Glowforge-Utilities/blob/master/examples/gf-machine-emulator.py)
ties the library together into a runnable emulator. It responds to the
service with canned camera images and the downloaded motion files, so a full
homing, motion, and print cycle completes without any hardware attached.

Copy the sample configuration and edit it, then run from the `examples/`
directory so the relative `_RESOURCES` paths and the
`gf-machine-emulator.cfg` file resolve correctly:

```bash
cd examples
cp gf-machine-emulator.cfg.sample gf-machine-emulator.cfg
python gf-machine-emulator.py
```

The entry point parses `gf-machine-emulator.cfg`, configures logging, then:

```python
from gfutilities.configuration import parse
from gfutilities import GFUIService, Emulator

parse('gf-machine-emulator.cfg')
service = GFUIService(Emulator())
service.connect()   # sign in, probe firmware, open the WSS channel
service.run()       # dispatch service actions until interrupted
```

### The emulator's action sequence

Once connected, the service drives the machine through a sequence of
actions. The emulator handles each and replies with the appropriate events
(the factory sequence itself is on
[The factory firmware](../machine/factory-firmware.md)):

| Action | Emulator behavior |
|---|---|
| `settings` | Sends the full machine settings report (below). |
| `update_check` | Answered as the machine answers it: the service's current firmware is probed, and the action answered `update_check:completed`, or `update_check:failed` when the probe fails; nothing is installed. |
| `hunt` | Downloads the focus-homing pulse file; emits `hunt:starting` / `hunt:completed`. |
| `lid_image` / `head_image` / `lidar_image` | "Captures" a canned JPEG and **uploads it to the presigned storage URL** supplied in the action's `endpoint` field; emits `:capture:*` and `:upload:*` events. |
| `motion` | Downloads and parses the motion pulse file; emits `motion:starting` / `motion:completed`. |
| `print` | Downloads the print pulse file, waits for the button, then emits the warm-up, running, return-to-home, and completed events. |

### Project layout

```
Glowforge-Utilities/
├── gfutilities/
│   ├── __init__.py            # exports GFUIService, Emulator, BaseMachine
│   ├── _common.py             # LOGGER_NAME, MachineSetting namedtuple
│   ├── configuration.py       # INI config parsing, get_cfg / set_cfg
│   ├── service/
│   │   ├── authentication.py  # machine sign-in (HTTPS)
│   │   ├── dispatch.py        # dispatch_action: the action table both services share
│   │   ├── gfuiservice.py     # GFUIService: connect + action dispatch loop
│   │   ├── offline.py         # the offline service: a local socket in place of the web service
│   │   └── websocket.py       # WSS client, HTTP helpers, image upload, pulse download
│   ├── device/
│   │   ├── basemachine.py     # BaseMachine abstract base + action threads
│   │   ├── emulator.py        # Emulator: canned-image / pulse-file machine
│   │   └── settings.py        # MACHINE_SETTINGS schema + settings report
│   └── puls/
│       ├── pulsedata.py       # decode_all_steps, generate_linear_puls
│       └── source.py          # PulseSource: a pulse file's header and body, inflated in bounded steps
├── examples/
│   ├── gf-machine-emulator.py         # runnable emulator entry point
│   ├── gf-machine-emulator.cfg.sample # configuration template
│   └── _RESOURCES/                    # IMG/ MOTION/ FW/ LOG/ assets
├── requirements.txt
├── setup.py
├── LICENSE
└── README.md
```

### Library overview

| Component | Responsibility |
|---|---|
| `GFUIService` ([service/gfuiservice.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/service/gfuiservice.py)) | Top-level connector: authenticates, probes firmware, opens the WSS channel, and runs the action-dispatch loop. |
| `authenticate_machine` ([service/authentication.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/service/authentication.py)) | Signs the machine in over HTTPS (connect errors retried with back-off) and stores the auth and WS tokens. |
| `WsClient` + helpers ([service/websocket.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/service/websocket.py)) | `websocket-client` control channel plus HTTP helpers: `firmware_check` (version probe only; factory firmware is never downloaded), `img_upload`, `load_motion`, `send_wss_event`. |
| `BaseMachine` ([device/basemachine.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/device/basemachine.py)) | Abstract base implementing the action lifecycle and threading; concrete machines override the `_initialize`, `_head_image`, `_lid_image`, `_hunt`, `_motion`, `_button_wait`, and `_shutdown` hooks. |
| `Emulator` ([device/emulator.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/device/emulator.py)) | The reference `BaseMachine` implementation used by the example. |
| `settings` ([device/settings.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/device/settings.py)) | `MACHINE_SETTINGS` schema and the `send_report` settings-report builder. |
| `puls` ([puls/pulsedata.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/puls/pulsedata.py)) | `decode_all_steps` (motion statistics from a pulse stream) and `generate_linear_puls`. |

`load_motion()` downloads a pulse file, parses the header (buffering across
chunks so headers larger than one read are handled), writes the body, and
returns header data plus computed motion statistics. `decode_all_steps()`
decodes a pulse byte-stream into per-axis step counts and converts them to
millimeters and inches. `generate_linear_puls()` produces a simple
trapezoidal-profile linear move. The file format itself is on
[The factory firmware](../machine/factory-firmware.md).

**Extending.** `BaseMachine` is the extension point: subclass it (as
`Emulator` does, and as the ForgeFIRM hardware machine does) and implement
the hardware hooks to back the cloud protocol with something other than
canned assets.

### Machine settings

`MACHINE_SETTINGS` in
[device/settings.py](https://github.com/openglow-org/Glowforge-Utilities/blob/master/gfutilities/device/settings.py)
is the catalog of 4-character setting codes the machine exchanges with the
service (`<2-char subsystem><2-char field>`, for example `EFid` = exhaust-fan
idle duty, `HTvl` = head-temperature value). `send_report()` serializes the
reportable entries into the settings report the service requests at startup.
Each entry is a `MachineSetting(type, in_report, min, max, default, ...)`.

### Logging

The library logs through the standard `logging` module under the logger name
`openglow`. The example configures both a console handler and a file
handler; set `[LOGGING] level` / `console_level` to `DEBUG`, `INFO`,
`WARNING`, `ERROR`, or `CRITICAL`. On the machine, `gfcloud` and `gfhome`
emit to syslog instead ([Logging](logging.md)).

### Compatibility

- Python 3.8 or newer (developed and tested on 3.14), with
  [`requests`](https://pypi.org/project/requests/) 2.31 or newer,
  [`urllib3`](https://pypi.org/project/urllib3/) 2 or newer, and
  [`websocket-client`](https://pypi.org/project/websocket-client/) 1.7 or
  newer.
- Exercised against Glowforge production firmware **`2.6.0-2228`**.

Because the protocol is undocumented and changes without notice,
compatibility with any given service or firmware version is **not
guaranteed**.

## Outstanding items

The `cloud.*` acceptance tests cover mode switching, service homing, the lid
and interlock aborts, the button-wait cancel, a hunt with the lid open, pause
and resume, a paused print canceled by the lid, and a print longer than the
ring with the cancel from the app. What is left:

- **8 MP ("HD") machines:** an OV8856 machine captures 3264x2448, not the
  2592x1944 a 5 MP machine sends. Whether the service accepts a larger image
  for its focus analysis is unknown; no 8 MP machine has been available for
  a test.
- **Coolant control per job:** the forgectrl cooling engine holds the pump
  on as part of its idle posture; the `WPon` pulse-header key has no
  applier. If per-job pump control is ever wanted, it belongs in the engine's
  per-job profile (the `/cool/state` report), not here.
- **Microstep modes finer than 8:** the service plans every stream at ×8
  and says so in every header, whatever the machine reports (the machine
  reports 1, as the factory firmware does). GRBL mode runs at 8, 16 or 32
  from the `xy_microsteps` setting; cloud mode runs at the header's 8 and
  refuses a header at any other mode. A finer mode in cloud mode would take
  either the service planning finer or a local expansion of its ×8 stream
  in the feeder, and waits, by decision, for a user's report of such a
  refusal.
