---
title: forgectrl
---

# forgectrl

forgectrl is the machine-services daemon of ForgeFIRM. It runs on the
factory i.MX6 control board and serves HTTPS on port 443 and HTTP on port
80. This page is the
machine-services contract: the switch map, the safety-chain readbacks,
telemetry, mode supervision, pulse-device ownership, the clocks rule, and the
hardware ownership table. The source is
[openglow-org/forgectrl](https://github.com/openglow-org/forgectrl). This page
is the machine-services contract.

## The contract

Three things touch the non-motion hardware of the Glowforge factory board:

- **forgectrl**, the machine-services daemon: web control panel, camera
  service, machine settings, telemetry, diagnostics, logging.
- The **GRBL controller**,
  [grblHAL-glowforge](https://github.com/openglow-org/grblHAL-glowforge):
  motion and laser in GRBL mode ([grblHAL driver](grblhal-driver.md)).
- The **cloud client**, `gfcloud`, built on
  [Glowforge-Utilities](https://github.com/openglow-org/Glowforge-Utilities)
  and [python3-gfhardware](https://github.com/openglow-org/python3-gfhardware):
  motion and laser in Glowforge-cloud mode ([Cloud mode](cloud-mode.md)).

Exactly one controller mode is active at a time. Kernel attribute semantics
(ranges, units, the feeder contract) are owned by the kernel pages
([Kernel module](kernel-module.md),
[Pulse feeder contract](pulse-feeder-contract.md)); this page does not
restate them except where a conversion or a polarity is needed by every
consumer. Where the pages disagree, the kernel pages win for kernel behavior
and this page wins for the userspace division of labor.

Parts of the contract live on their own pages:

| Part | Page |
|---|---|
| Sensor conversions | [Sensors](../machine/sensors.md) |
| The cooling service: gates, job-state reports, the verdict file | [Cooling engine](cooling-engine.md) |
| Logging | [Logging](logging.md) |
| The camera privacy gate and the camera sensors | [Video pipeline](video-pipeline.md) |
| The update manager | [Install and update](install-and-update.md) |
| The control panel, as the operator sees it | [Control panel](../../usage/control-panel.md) |
| The machine settings keys | [Settings](../../usage/settings.md) |

## What forgectrl owns

- **Controller-mode supervision.** The selected controller runs as a direct
  child; `POST /mode` switches modes live (idle-gated), a crashed controller
  is respawned after the machine is safed, and forgectrl itself runs under a
  respawn wrapper. forgectrl's stop ends its controller first, the
  deliberate way, busy or idle; a controller dies with a daemon that
  crashes; the respawned daemon probes motion and starts its own
  ([Mode supervision](#mode-supervision)).
- **The pulse-device broker.** forgectrl holds `/dev/glowforge`
  (exclusive-open) for its lifetime and controllers inherit the fd, so mode
  switches, homing handovers, and respawns never close the device or cycle
  the 40 V motor rail. The supervisor is the writers' dead-man.
- **The motion-liveness gate.** The stepper drivers can come out of a rail
  power-up unserviceable while every counter runs normally, so before each
  session's first controller spawn the supervisor commands a small probe
  move and verifies it *physically happened* via the head accelerometer,
  with a rail-off recovery ladder and an explicit `motion-fault` state. The
  lens takes its hall-edge reference in the same window, and fails to the
  same state; every controller exit drops that reference, and the lens is
  swept onto its edge again before the next GRBL controller starts. The
  probe moves the gantry, so with a lid or the interlock
  open the gate waits instead of starting a controller unverified: `/mode`
  says `waiting` and what is open, and the button blinks amber until the
  enclosure closes.
- **The cooling engine.** The single owner of fans, pump, TEC, and the
  loop heater for both modes; its opt-in coolant flow watch borrows the
  heater when the engine does not need it ([Cooling engine](cooling-engine.md)).
- The **web control panel**, **camera service**, **telemetry**,
  **diagnostics**, persisted **machine settings**, the **logging** tree, and
  the A/B **update system**.
- **Setup.** The first run, the login, and the gate that
  holds every controller until the setup's required steps are done
  ([below](#setup-and-the-gate)).

## HTTP API

forgectrl runs two listeners. HTTPS on port 443 serves every route. Its
certificate is self-signed, made at the first start, and kept under
`/data/forgefirm/` across updates. `GET /settings` reports its SHA-256
fingerprint as `tls_fingerprint`; the panel's Setup card and
`GET /cert` show the same fingerprint. HTTP on port 80
serves only the read-only routes to the LAN. Those are `GET /status`, the camera routes and the
mjpg-streamer aliases, `/settings`, `/grbl/settings`, `/mode`,
`/motion/state`, `/events`, `/job`, `/extensions`,
`/cool/status`, `/cool/flow`, `/diag/status`, `/curve/status`,
`/curve/ladder.gcode`, `/slots`, `/update/status`, `/cert`, `/cert.pem`,
`/licenses`, `/system/licenses` and its `/manifest`, `/wiz`,
`/wiz/advisories/press`, `/wiz/dark`, `/wiz/shot`, `/wiz/sheet.svg`,
`/wiz/sheet.gcode`, and `/advisories/<id>`. A state-changing route over HTTP answers a loopback
client only; every other client is redirected to HTTPS. The console banner
(`/etc/issue`) prints the addresses, and the DHCP request carries the
machine's own name, `forgefirm-<xxxx>`, from the last four hex digits of its
MAC address (`forgefirm-hostname`); there is no mDNS responder on the image.

The HTTPS listener chooses the cipher, not the client: a browser on a
desktop CPU lists AES-GCM first, and the board's Cortex-A9 has no AES
instructions. ChaCha20-Poly1305 comes first, then AES-128-GCM and
AES-256-GCM, then the rest of GnuTLS's `NORMAL` cipher set, so every client
that connected before still connects. The records are sealed in the
kernel: after the handshake, GnuTLS hands the connection's keys to the
socket (kernel TLS, [Image and BSP](image-and-bsp.md#kernel-configuration)).
There ChaCha20-Poly1305 runs in NEON, and AES-GCM runs its AES on the CAAM
crypto engine with its GHASH in NEON. A cipher kernel TLS does not take
(AES-256-CCM, the CBC suites) stays in GnuTLS.

On the bench reference, with the head camera's MJPEG stream at about
1.36 MB/s over Wi-Fi, the whole CPU was busy for:

| Transport | CPU busy |
|---|---|
| HTTP | 25.5 % |
| HTTPS, ChaCha20-Poly1305 sealed in the kernel | 27.2 % |
| HTTPS, AES-128-GCM sealed in the kernel (AES on the CAAM) | 28.2 % |
| HTTPS, ChaCha20-Poly1305 in GnuTLS | 29.0 % |
| HTTPS, AES-128-GCM in GnuTLS | 51.1 % |

The kernel on this board cannot change a connection's keys (TLS 1.3 key
update needs Linux 6.14), so a client that sends a key update has that
connection closed; browsers do not send one. The release acceptance test
`forgectrl.tls-records` checks the choice and the sealing from the outside.

Every state-changing call is behind forgectrl's auth layer: the panel
token plus origin checks, and, once the setup has created the account, a
login session. The session is a cookie, HTTPS only. The daemon ends a
session left idle for 12 h, and the cookie is set once, at the login, to
last 12 h, so a browser's session ends 12 h after the login however
active it is. A session belongs to the address that logged in: the same
cookie from another address is no session, so a browser that changes its
address (from Wi-Fi to a cable, or to a new temporary IPv6 address) logs
in again. Its times run on the board's monotonic clock, so setting the
wall clock (the setup's "set it from this device", or the first time
sync) ends no session and no login lock. The sessions are kept in a
root-only file under `/run/forgefirm`, so a
restart of the daemon keeps you logged in and a reboot does not; the login
page returns to the page that sent you to it, and to the panel when the
address it names would leave the machine. Five wrong attempts from one
address lock the login for 30 s, and 30 wrong attempts from all addresses
together within a minute lock every login for the rest of that minute. A
password longer than 128 bytes is refused without being hashed. The
same name and password open SSH. The token is
`/data/forgefirm/panel.token`, sent as `X-ForgeFIRM-Token` (never in a
URL), and the panel page carries it. A script on the machine writes with
the token alone; so does any client on a development image. A client on
the network needs the session too, with one exception, the window before
an account exists (below). A scoped token sent to a write route over plain
HTTP from another host is refused with 403, and the log names the token to
revoke; a file upload over plain HTTP from another host stages nothing.
The read-only routes answer any LAN client while `panel_open_reads` is 1
(the default, and what a settings file with no such key means); 0 closes
them to sessions, loopback, and the panel token where it may write. A
settings file that cannot be read, or a value other than 0 or 1, closes
them too.

**Before an account exists.** On the first run, and after a password reset
until the account step, the setup page and its token are served to anyone
who reaches the machine. The token alone then writes on the routes that
page calls before it has an account and on no other: the documents
(`POST /wiz/advisories/accept`), the press (`POST /wiz/advisories/press`,
`.../press/take`, `.../press/cancel`), the account step
(`POST /wiz/account`), and the log bundle the page offers when a step
stops (`POST /logs/export`, the sanitized bundle alone: `sanitize=0` is
403 until the account exists). Every other write answers 403 "make the
account first": the settings, scoped tokens, the camera key, packages, the
boot slot, the factory return, and the setup's checks, which come after
the account. The press is bound to the browser that asks for it: one
request stands at a time, the browser that made it holds a cookie
(`ffpress`) no other has, and a second browser's request, take, cancel or
account step is refused with 409 while it stands. A request lasts 600 s
from its first ask, however often its holder asks again, or 30 minutes
once its press is taken; a cancel ends it, and so does a restart of the
machine, which the refusal says. A wait for the press belongs to the
request it was started for: it ends when that request ends (its 600 s,
the account step, a cancel), though its own timeout would run longer,
and a browser's ask never joins a wait another request or this machine
started: the ask ends that wait and starts its own. Asks are taken one at
a time, so of two browsers asking at once one makes the request and the
other is refused. A browser whose request ended is told so at its next
poll, and not to press for that page until it asks again. The press is taken by
`POST /wiz/advisories/press/take`, by the holder alone; `GET
/wiz/advisories/press` only reports it. With no account, the account step
takes the browser whose press was taken in this run of the daemon and no
other: the acceptance a reset leaves on record is no press for the new
account. The owner at the machine cannot tell whose request the breathing
button answers, so a refusal on the owner's own page means another browser
asked first, and the page says not to press. The machine's own processes
(loopback) are held to none of this: loopback carries the firmware's own
clients, and an extension package cannot reach it, because the sandbox's
network rules refuse every packet a package's account sends through `lo`
([The operator's destinations](extensions.md#the-operators-destinations)). An account made
from none revokes every scoped token, rotates the camera key and ends
every session, so nothing made before it outlives it. The account the
setup makes can reach root (`su`), so the first setup and a password reset
belong on a network you trust. An account record that cannot be read, or
a missing one while the setup record names an account, is a fault and not
a machine without an account: the token alone writes nothing there, the
account step included, and the refusal says to hold the machine's button
through a restart, which resets the account.

Six routes additionally take a press of the physical button made for
them: an unsigned or downgrade firmware install (`POST /update/apply` with
`confirm_unsigned=1` or `downgrade=1`), `POST /system/reset`,
`POST /restore/factory-return`, `POST /ext/key`, `POST /ext/install` of a
package nobody the machine trusts signed, and `GET /fuse-identity`. A job
would take the press as its own, so each of the six is refused with 409
before any press is taken: "a job waits for the button press: cancel it
first" while the running controller's last report says it is armed or the
GRBL controller waits for the press, "a job is in progress (the controller
reports it running or paused)" while that report says mode `run` (a cloud
print paused past its grace, its window closed, among them: a press would
re-arm it; a GRBL controller also reports `run` while its coolant output
is on, so an M8 a Grbl sender leaves on at idle refuses these routes until
an M9 or a restart of the controller), "a job is running or paused: finish
or cancel it first" while the GRBL controller's state is `Run` or `Hold`
(`job_takes_button` in `main.c`), and "the GRBL controller's state cannot
be read, so a job could be waiting for the button press" while a live GRBL
controller's state file is not current ([Controller state
reports](#controller-state-reports)). The controller's last report counts
whatever its age, until the next report or the controller's stop: a
controller gone silent in its wait for the press still holds that job.
With no job left to cancel, the way out is the controller's stop then
start (`POST /controller/stop`, then `POST /controller/start`), a mode
switch, or a power cycle; a restart from the panel is refused meanwhile. A
report that passed its check as its controller was stopped stores
nothing.
The firmware installs, the reset and the factory return ask more before
the press: the kernel idle, no Grbl sender connected, and no restart
already scheduled ("the machine is restarting": a reboot, the reset or the
factory return scheduled one: a reboot that was scheduled and never came,
its command failed, keeps these refused until forgectrl restarts); the
reboot route and the reset hold the
machine's lease from that check to the reboot's schedule, as the factory
return's job does, so no update job starts in between. The press the
reset takes is its consent's, used once: a firmware install that names
the reset's consent is refused, whether the reset's reboot is pending or
not.

The press is the panel's consent (`btnres.c`): one press for one guarded
action, of one session, for one thing. The button's level when a request
arrives is never a consent.

- **The dialog registers it.** The panel's hold dialog, and the setup
  page's way back to the factory firmware, take
  `POST /button/reserve?on=1` when they open, under a name of their own
  (`id`), with what the press is for (`for`: `install`, `key`, `firmware`,
  `factory`, `fuse`, `reset`) and what exactly, from the parameters the
  action will carry: an install the digest of the archive it was shown
  (`digest`), a key its `name` and `key`, a firmware install its `file`,
  `slot`, the archive's `sha256` and what it skips (`confirm_unsigned`,
  `downgrade`), the factory return its `slot`; the fuse view and the reset
  are bound to their kind alone. It renews it every second while it
  stands, and `on=0` ends it when it closes. The consent belongs to the
  asking session, or, for a client with no session, to the address it
  comes from.
- **One stands at a time.** A consent registered while another holder's
  stands refuses both, and the log names the two; the same holder's next
  dialog replaces its own. A consent's name is never registered again once
  it has ended, so a renewal on its way when the dialog closed opens
  nothing. A package's ask for a press that stands when a consent is
  registered ends, and its reservation stands 5 s more: a press made for
  the package's prompt in that time is nobody's.
- **Its press.** A consent comes in force once its reservation has stood
  1 s in the published verdict and it has stood 1 s itself, with no other
  prompt's reservation beside it (another consent's press, 5 s after it,
  among them) and nobody else waiting on the button (a job that waits for
  its press, runs or is paused, or that the running controller reports in
  progress; this daemon's own wait for the Setup page's press; the
  machine's lease in anybody's hands). The press counts from a release
  read once it is in force: the button is read every 40 ms, and a press is
  two readings down in a row, so a press of 0.25 s counts and a button held
  down from before does not. Who else waits is asked again at the press; a
  press somebody else takes is not the consent's. The answer says `ready`
  while the next press is the consent's, and `pressed` once the daemon has
  read it. The press is the consent's whoever makes it: a press made with no
  dialog of one's own, while another session's consent is in force, is that
  consent's press.
- **The action takes it once.** The request names its consent
  (`consent=<id>`) and takes the press for the same kind, subject and
  holder: 403 while the consent stands with no press yet (the reset, the
  firmware installs and the factory return answer `"button": "not pressed"`,
  on which the panel's dialog stays open), 403 with no consent named for
  the fuse view, the reset, the firmware installs and the factory return (an
  install with none goes on without the press, and one that needs it is
  refused with 409 in its own words; a key with none is refused with 409),
  409 for one that is not
  standing or has ended, and 409 for one given for another kind, subject or
  holder, which ends it and is logged with the peer. A press taken, or a
  refusal that ends the consent, needs a new consent and a new press.
- **It ends** when its dialog closes, 10 s after its last renewal, 120 s
  after it was registered however often it is renewed, and when the button
  cannot be read. Its reservation stands 5 s after a press, whatever ends
  the consent then, so a second press made for the dialog arms no job and
  is no other consent's.

While a consent's reservation stands, a press is off the event stream
([The event stream](#the-event-stream)), no package is told of it, and the
Setup page's ask for its press is refused; a consent registered while the
Setup page's wait is in force leaves the next press to nobody, and one
registered before then ends that wait, unpressed, and takes the press.
A client with no browser and
no session uses a scoped token ([below](#scoped-tokens)).

The HTTP surface carries accept-side caps: 64 connections in total and 16
per client address (`MHD_OPTION_CONNECTION_LIMIT` and the per-IP limit), so
a flood is bounded before it reaches a request thread. Clients on other
hosts hold at most 48 of each listener's 64 connections; one past that is
closed as it opens, so the machine's own clients (the controllers' cooling
reports, the extension host, the init scripts) find one while the network
holds its share: their reserve is 16, one address's limit, and a
connection past the share holds a slot for the moment it takes to close
it. A connection that sends and receives nothing for 420 s is closed: the
longest route found to answer late, a package from the catalog, takes up
to 360 s (the host's index, the fetch and the inspection), and a stream
writes far more often (the event stream's keep-alive is 5 s). A form body
is bounded before any route or guard runs: a field longer than 16 KiB (a
key sent more than once counts as its values joined), fields that
together pass 64 KiB, or more than 256 fields end the request
with no answer, and no field is ever cut short (the image's ulfius,
patched). The license bundle streams from its file, two downloads at a
time (503 for a third), and its manifest is read from the bundle once.
Every answer carries `X-Content-Type-Options: nosniff` and
`Referrer-Policy: same-origin`, and every page `frame-ancestors 'self'`,
so no page of another origin frames the panel. HTTPS takes TLS 1.2 and 1.3 alone,
whatever the GnuTLS build allows. The camera pipeline's
setup children (`media-ctl`, `v4l2-ctl`) run in their own process groups
under a 10 s deadline and are killed past it, so a wedged V4L2 pipeline
costs one bounded error, never a pinned thread.

| Route | Purpose |
|---|---|
| `GET /` | The control panel ([Control panel](../../usage/control-panel.md)); the setup until the guided run ends |
| `GET /login`, `POST /login`, `POST /logout` | The login page, the login (`name`, `password`), the sign-out |
| `GET /setup`, `GET /wiz`, `GET /wiz/record`, `GET /advisories/<id>`, `POST /wiz/advisories/accept`, `POST /wiz/advisories/press`, `GET /wiz/advisories/press`, `POST /wiz/advisories/press/take`, `POST /wiz/advisories/press/cancel`, `POST /wiz/account`, `POST /wiz/preferences`, `POST /wiz/machine`, `POST /wiz/cloud`, `POST /wiz/complete` | The setup ([Setup](../../usage/setup.md#the-routes)); an advisory's `ETag` is its hash; `GET /wiz` carries the what-changed menu (`changes`) |
| `GET /wiz/record?download=1`, `GET /wiz/record.html`, `POST /wiz/changed` (`what`) | The record as a download named after the sheet id; the printable summary (`recordhtml.c`: one page, no script, every value escaped, the steps in catalog order with the sentence, the settings written with their values before, and the numbers); a replaced part or a service mapped to the steps it recommends again (`setup.c`: the table of changes, each naming the steps that measure or prove the new part; a run of a step clears its flag). The record routes take a login session or the token |
| `POST /wiz/<id>/start`, `POST /wiz/<id>/answer` (`seq`, `value`), `POST /wiz/<id>/abort`, `POST /wiz/<id>/takeover`, `GET /wiz/dark`, `GET /wiz/shot?cam=lid` or `?cam=head` | The checks (the dark wizards) and the laser burns (the live wizards): one runs at a time on a worker thread; the status carries the phase, the progress, the time so far, the log, the open prompt with its sequence number and how long it waits (`timeout_s`, `since_s`), the result (a burn's carries a `summary` sentence), the settings the wizard wrote with their values before (`applied`), and the run's ownership (`owned`: a login session drives it; `mine`: the requester's); the login session that started a run answers and aborts it, another session is refused (409) until it takes the run over, and a requester with no session (a tool with the token) is never held back; the shot is the cameras check's last snapshot. `tests/host_ext.sh` proves `owned`, `mine`, the 409, and the takeover on a host |
| `GET /wiz/sheet.svg?card=<id>`, `GET /wiz/sheet.gcode?card=<id>` | A laser burn's preview (the drawing the daemon streams) and its program body, for `laser.focus` and `laser.floor`; the live wizards stream their programs through the daemon's own sender (`jobstream.c`: lines in flight up to half the controller's RX ring, ok per line, a $ command, M102 and the program end sent alone as barriers, the emission witnesses sampled at 25 Hz) in loopback posture, with the lens referenced on its hall sensor first; each program's frame and tail are under [The setup burns and the lens](#the-setup-burns-and-the-lens), and the focus burn's result is the focus model in the lens's own half-steps ([The motion hardware](../machine/motion-hardware.md#the-lens-and-its-travel)) |
| `GET /status` | Machine operational status as JSON: state, position with `homed_axes` naming the axes that carry a reference and `home_source` naming what set it (`gfcloud`, `manual`, or `startup` for the lens reference alone), `motors_released` (the release marker stands, [Homing](homing.md#the-motor-release)), `lease` (who has the machine, [The machine lease](#the-machine-lease)), `sender_out` (the package that keeps the Grbl sender out, and the notice when one stopped while it did, as `GET /motion/sender` answers), fans, coolant, switches, `gates_off`, `temps`, `sys`, the `grbl` block ([Telemetry](#telemetry)), and `indication`, what the running controller's light on the button says ([The indication](#the-indication)) |
| `GET /settings` | Current settings as JSON, plus `machine_id` (the fuse-derived identity), the firmware version, `tls_fingerprint`, and the `gates` table: range, recommended band, off end, and state per gate setting |
| `POST /settings?key=value&...` | Set any subset of known keys. An empty value clears a key to its built-in default. Refused (409) unless the machine is idle. `cloud_enabled=1` from 0 takes `phrase=I UNDERSTAND` (400 without it); `cloud_enabled=0` takes `homing_mode` to `none` and `controller_mode` to `grbl` when they point at the cloud. The stored mode is the mode that runs: a write that would select cloud mode is refused (409, `POST /mode` makes that switch), and one that leaves cloud mode (`controller_mode=grbl`, or `cloud_enabled=0`) first switches a running cloud client to GRBL as `POST /mode` does, refused (409) with that switch's reason |
| `GET /mode` | Supervisor state: mode, controller (`running`, `stopped`, `standby`, `waiting` with `why` naming what is open, `motion-fault`, or `gated` with `why`), pid, motion verdict, `stepper_fault` (a motion fault stands and the kernel reads `fault`), and `why` behind an unverified or faulted verdict (the probe's own words) |
| `POST /mode?controller=grbl` or `=cloud` | Live idle-gated mode switch; also the retry lever after a motion fault |
| `POST /controller/stop`, `POST /controller/start` | The manual emergency lever ([Mode supervision](#mode-supervision)) |
| `GET /events` | The machine's events as server-sent events ([The event stream](#the-event-stream)). 503 with the reason when every stream is taken |
| `GET /motion/state` | The GRBL controller's own state through [the controller port](controller-port.md): the Grbl state name, `sender`, `port_jog`, `released`, `mpos`, `homed`. 409 while no GRBL controller runs |
| `POST /motion/jog?x=&y=&z=&feed=` | One relative jog in millimeters, with `feed` in mm/min (3000 when absent). Bounded per request, because the bound is what a client that vanishes leaves behind: X and Y 100 mm, Z 5 mm, feed 10 to 12000. It works with a Grbl sender connected and never displaces it; the sender goes first. 400 for a value that is not a number or is past a bound; 409 with the reason in words when the controller refuses (the sender is sending, a program runs, the laser's armed window is open or an arm waits, an alarm, the motors are released, the soft limits); 503 when the port does not answer. A package's jog (from the extension host, or from a package's page through the panel's bridge, which adds `page=<id>`) is refused here with 409 while the controller reports its armed window open |
| `POST /motion/cancel` | Cancels the jog in progress, if it is the port's. The panel's own cancel ends any port jog; a package's (from the host, or from its page) ends only a jog that package started, and is 409 otherwise |
| `POST /motion/release`, `POST /motion/energize` | The X and Y motor release and its end (`$MD`, `$ME`, [Homing](homing.md#the-motor-release)); the energize ends a manual home's release in the home. The panel's own: these and the next route are outside the operation set a jog client can reach ([The controller port](controller-port.md#three-operation-sets)) |
| `POST /motion/home` | A manual home (`$H`), accepted only while `homing_mode = manual`, where it releases the motors for the home, or with them released (or with `manual_home_release` off) declares it: that moves nothing, or only the jog to the origin a manual home offset asks for. 409 under every other method: a homing session is a Grbl sender's to start |
| `POST /motion/tray?tray=in\|out` | The crumb tray's mode (the port's `tray` op, [The grblHAL driver](grblhal-driver.md#the-crumb-tray)): moves nothing, 409 unless the controller is Idle. The panel's own, like the two above. `/status` reads the mode from the controller's marker as `lens.tray`, with `lens.tray_offset_mm`, and moves `lens.reach_min` and `reach_max` up by the offset on the lens step grid while the tray is out. A change of `tray_offset_mm` is refused (409) while the tray is out, and so is every setup card (`POST /wiz/<card>/start`) |
| `GET /motion/sender`, `POST /motion/sender` | Keeping the Grbl sender out ([A package keeps the Grbl sender out](extensions.md#a-package-keeps-the-grbl-sender-out)). `GET` answers `{"holder": {"id", "for_s"} or null, "notice": {"id", "why": "stopped"} or null}`. The operator's `POST`: `out=0` lets the sender back in, `notice=clear` clears the notice. Only the extension host names a package (`id`), 403 for anybody else: `out=1` keeps the sender out for it and `out=0` ends that, both answering `{"out", "released"}` as `GET` with `id` does; 409 in words when the controller refuses (the machine is not idle, the sender is sending), another package holds it, the lease is taken, or the operator let the sender back in on this package's claim. No scoped token reaches the route (403) |
| `POST /cool/state` | Controller job-state report, level-triggered at ~1 Hz, with the cloud client's indication (`lamp`, `why`); a loopback peer that presents the secret the supervisor handed the running controller, and nobody else ([Cooling engine](cooling-engine.md#job-state-reports)) |
| `GET /cool/status` | Cooling-engine state: phase, verdict, `fire_ok`, `hold`, `resume_ok`, temps, report age, `gates_off`, the effective `limits`, `fan_gates`, `fire_watch`, `accel_watch`, `quiet_hold`, `armed`, `window` (the open window's identity), `ack_wait`, `attention`, `notices` ([The operator's attention](cooling-engine.md#the-operators-attention)) |
| `POST /cool/attention/ack` | The operator's acknowledgment of a failure that blocks firing after its verdict has gone (the verdict `ACK`); no button press needed. 409 "the failure still stands" while its cause is live ([The operator's attention](cooling-engine.md#the-operators-attention)) |
| `POST /cool/notices/dismiss?upto=<seq>` | Removes the notices of faults that cleared on their own, up to and including `seq`; every one when `upto` is left out |
| `GET /cool/flow` | The coolant flow watch ([The cooling engine](cooling-engine.md#coolant-flow)): `watch` (`wait`, `rest`, `hold`, `suspended`, `off`), `halted` (stopped until forgectrl restarts), `why` (what keeps it from holding: the engine's reason for taking the heater, "the cooling engine stopped ticking", "the sampler gives no readings", or the halt), the hold's `duty` (the duty commanded, 0 while the readings are lost) and `duty_10s` and the idle reference `ref` in percent, the fall detector's `fall` (a share; null while it is blind), `rest_c`, and the settings in force: `hold_c`, `duty_min`, `duty_max` |
| `POST /cool/quiet?on=1` or `=0`, with `pump=1` | The quiet hold for a listening to the head accelerometer (the bench tools; the setup finder uses the same hold inside the daemon): every fan off, and with `pump=1` the coolant pump and the TEC too, the machine silent. Taken only from an idle machine (409 "machine is not idle") in the engine's idle phase with no diagnostic running (from the diagnostic's start), so it never stands over a run session's duties, a smoke clear, a cooldown, or over-temp's cooling airflow: never while a run session is open, a warm-up and a run included (409 "a run session is open"), nor while over-temp's cooling airflow stands (409 "the coolant is over its temperature limit and the fans are cooling it: try again once it has cooled"), nor in a smoke clear, a cooldown or a diagnostic, with or without `pump=1` (409 "the cooling engine is not idle (a job's smoke clear, its cooldown, or a diagnostic): the fans stay on"); while it stands the verdict blocks fire (`QUIET`); the engine releases it itself when a run session opens, when the coolant crosses its ceiling, or 600 s after the request ([Cooling engine](cooling-engine.md#what-the-fans-do-and-when)) |
| `POST /button/reserve?on=1` or `=0`, `id=<name>`, `for=<kind>` and its subject | The panel's consent ([above](#http-api)): the machine's button reserved for one hold dialog that asks for it ([The reserved button](cooling-engine.md#the-reserved-button)), under the caller's own name (`id`, 1 to 32 of letters, digits, `-` and `_`), for what its press is for (`for` and its subject: `digest` for `install`, `name` and `key` for `key`, `file`, `slot`, `sha256`, `confirm_unsigned` and `downgrade` for `firmware`, `slot` for `factory`, none for `fuse` and `reset`). Each `on=1` registers or renews that one for 10 s; `on=0` ends that one and no other. Answers `{"reserved", "ready", "pressed", "waits"}`: `ready` while the next press is the consent's, `pressed` once the daemon has read it, `waits` who else waits on the button. 400 for an `on`, an `id`, a kind or a subject with no such form; 409 for a consent that has ended, one renewed for another kind, subject or holder (it ends), another holder's consent standing (both end), when every slot is taken, and for a request that names a package (`pkg`): a package's page reserves nothing |
| `POST /button/ask?id=<package>`, with `end=1` | A package's ask for a press of the button, carried by the extension host in the package's name ([A package asks for a press](cooling-engine.md#a-package-asks-for-a-press)); the host's credential alone (403 for any other caller). Answers `{"state"}`: `waiting`, `ready`, `pressed` (once), or `ended` for `end=1`. 409 with who holds the button while anybody else waits on it, 400 for an `id` that is no package id |
| `POST /diag/aa-offset-calibrate`, `POST /diag/abort`, `GET /diag/status` | The diagnostics runner ([Diagnostics](../../usage/diagnostics.md)) |
| `GET /fuse-identity?consent=<id>` | The machine's fuse identity ([Control panel](../../usage/control-panel.md#access)), on a press of the machine's button made for its own dialog's consent ([above](#http-api)); 409 while a job could take the press |
| `GET /grbl/settings` | The controller's `$$` view, verbatim; 404 with no live controller |
| `POST /curve/record`, `GET /curve/status`, `POST /curve/stop`, `GET /curve/ladder.gcode` | The dose-curve recorder ([below](#the-dose-curve-recorder)) |
| `GET /extensions` | The built-in extensions ([below](#built-in-extensions)): what each provides, whether it is on, and which of its providers is selected. Read-only class |
| `GET /tokens`, `POST /tokens` (`name`, `caps`), `POST /tokens/revoke` (`id`) | Scoped tokens ([below](#scoped-tokens)): the list, a new token (answered once, as `{"id", "token"}`), a revoke. Write class; no scoped token reaches them |
| `GET /ext/status`, `POST /ext/package` (`id`, `action`) | Extension packages ([the operator's door](extensions.md#the-operators-door)): what is installed and how the extension host is doing, and one action on one package (`enable`, `disable`, `remove`, `remove-keep-data`, `hold-required`, `hold-advisory`), answered with the new status. `disable` and the two removals end the package's ask for a press and refuse its next ones from the request on: while the host is asked, and, once the host has taken the action, until `enable` or a new install through these routes; a host that refuses or does not answer lifts that refusal, and the error then ends "the package is still on" (409) or "the package may still be on" (502); a package turned on again by the host's command line stays refused until it is turned off and on here ([A package asks for a press](cooling-engine.md#a-package-asks-for-a-press)). The logged-in operator's and no scoped token's; taken at any time, a job included. `400` for an id or an action that has no such form, `409` with the host's own words when the host refuses, `502` when the host cannot be asked. |
| `POST /ext/upload` (multipart file), `POST /ext/install` (`grants`, `phrase`, `digest`, `consent`), `POST /ext/upload/discard` | Installing a package ([the operator's door](extensions.md#installing-through-the-panel)): the upload stages one archive (32 MiB at most) and answers with the extension host's `inspect` of it, its `digest`, and the `consent` its tier takes (`login`, `typed`, `button`); the install names the capabilities the operator grants, as a comma-separated list, the digest of the archive it was shown, and the consent (for `button`, its dialog's consent, [above](#http-api)). It installs that archive or nothing. The machine idle and no lease in the way, as for a firmware upload. `400` for an archive the host will not take (it is not kept), for grants that have not the form of capability names, for a digest that is not 64 hex digits, and for a missing phrase; `409` for a staged archive that is not the one shown ("upload it again"), for the host's refusal, for a press not made for this install, for a job that could take the press (whatever the package's tier, [above](#http-api)), and with nothing staged. The log names each install's package, version, digest and peer. |
| `POST /ext/dest` (`id`, `action`, `dest`), `GET /ext/ui`, `GET /ext/settings`, `POST /ext/settings`, `POST /ext/call` | A package's operator-named destinations, and the panel's own routes for a package's page, its settings, and its page's calls to its service ([the operator's door](extensions.md#the-operators-door)) |
| `GET /ext/catalog`, `POST /ext/catalog/refresh`, `POST /ext/catalog/get` (`id`) | The catalog ([the operator's door](extensions.md#the-catalog)): the signed index the extension host keeps, judged against this firmware, a fresh one fetched and verified, and the version of one listed package that the host offers fetched into the staging file, held to the size and SHA-256 the index names, and answered with the host's `inspect` as an upload is. Only these reach the network, and only when the operator asks. `502` when a fetch fails, `409` for the host's refusal, for bytes that are not the listed archive, for a package with no version this firmware runs, and with no index kept, `404` for an id the index does not list. |
| `POST /ext/key` (`name`, `key`, `consent`), `POST /ext/key/remove` (`name`) | The owner's keys ([the operator's door](extensions.md#the-owners-keys)): a key is added only on a press of the machine's button made for its own dialog's consent ([above](#http-api)), as unsigned firmware is installed, with the machine idle and no lease in the way, and it is written through the extension host, which parses it before it lands. `400` for a name or a key with no such form, `409` under a lease, on a machine that is not idle, for a press not made for this key, for a job that could take the press ([above](#http-api)), and for the host's refusal. The log names each key added, its id and the peer. Both answer with the new status. |
| `POST /job`, `GET /job`, `POST /job/abort` | The job runner ([below](#the-job-runner)): a G-code program run with the daemon as the machine's one sender |
| `GET /logs`, `GET /logs/tail`, `POST /logs/export` | The logging tree ([Logging](logging.md)) |
| `GET /cam/stream`, `GET /cam/snapshot`, `GET /cam/status`, `GET /cam/h264`, the mjpg-streamer aliases | The camera service ([Video pipeline](video-pipeline.md)). `background=1` on a snapshot marks a capture nobody is waiting for: it is refused with 409 while a stream has a client, because a snapshot borrows the mux and stutters a running stream, and refused with 409 while a job is armed, because a capture costs kernel-side work beside the step stream that a thread priority does not cover. An operator's own snapshot is unmarked and still wins. `background=1` on a stream (a package page's) is refused with 409 while a job is armed, and the stream ends at the frame after a job arms; the operator's own live view is unmarked. `fps` (1 to 15) paces one stream viewer and `lamp` (0 to 1023) lights the camera while streams watch. A request with the panel's credential or the extension host's is a local viewer, which has the head camera with the lid open ([the privacy gate](video-pipeline.md#the-privacy-gate)) |
| `GET /slots`, `POST /boot`, `GET /update/release`, `POST /update/check`, `POST /update/dismiss`, `POST /update/download`, `POST /update/apply`, `POST /update/upload`, `GET /update/status`, `POST /restore/factory`, `POST /restore/factory-return?confirm=1`, `POST /system/reboot` | The update manager ([Install and update](install-and-update.md#the-update-manager)) |
| `GET /system/ssh`, `POST /system/ssh?enable=0` or `=1` | SSH state, and the switch that turns it on until the next reboot; off at every boot, kept on by a development image |
| `POST /system/reset?confirm=1&consent=<id>` | Every setting back to a fresh install: on a press of the machine button made for its own dialog's consent ([above](#http-api)), an idle machine, no lease and no update job, it leaves `reset-requested` in `/data/forgefirm` and reboots; the boot step `forgefirm-data` carries it out ([Image and BSP](image-and-bsp.md#the-read-only-root-filesystem)); what the operator keeps and loses is on [The control panel](../../usage/control-panel.md#system). The 409 refusals are answered before any press is taken, in this order: a lease, a machine that is not idle, a job that could take the press ([above](#http-api); the panel says so for a job that waits for the press before it asks for the press), an update job, and a next boot set to another slot than the one booted, "the next boot is set to the other slot: set it back to this one first", since the request is the next boot's to carry out. That rule holds for every boot, a boot from the SD card included, and an inventory (`ffboot -l`) that names no booted slot refuses, "the next boot cannot be read". Then the press: 403 with none made for its consent yet, the answer carrying `"button": "not pressed"`, on which the panel's dialog stays open, and 409 for a consent that is not this reset's ([above](#http-api)). At every start forgectrl withdraws a request that no boot carried out and logs `update: a reset of every setting was requested and not carried out at this boot; the request is withdrawn`; one it cannot withdraw (a read-only data folder) is logged as an error, `... and it cannot be withdrawn (<error>): a later boot of this data folder carries it out` |
| `GET /cert`, `GET /cert.pem`, `GET /licenses`, `GET /system/licenses`, `GET /system/licenses/manifest` | The certificate page and the certificate in PEM form, and the licenses page, the license bundle and its manifest: read routes, on plain HTTP too ([above](#http-api); [Licenses](../../developers/index.md#licenses)) |
| `GET /system/camera-key`, `POST /system/camera-key?rotate=1` | The per-machine camera key (`/data/forgefirm/camera.key`, 128 bits) with the stream and snapshot URLs that carry it, and its rotation. A valid key, as the `key` query parameter or the `X-ForgeFIRM-Camera-Key` header, authorizes any read-only route on either listener, origin checks included, and never a write |

Settings persist in `/data/forgefirm/forgefirm.conf`, shared with the grblHAL
controller (re-read on every `$H` and at every run start) and the gfhome
homing runner (read at session start), so changes apply without restarts.
The one exception is `xy_microsteps`, which the controller reads at its
start only: a change of its stored value restarts a running GRBL
controller after the write (the machine is idle by the gate below), and
any other controller picks it up at its next start.
Writes are refused (409) unless the machine is idle, because the controller
and the homing runner both read this file mid-run.

**Idle**, for every gate on this page, means the kernel reports no program in
progress: `idle` (the steppers energized) or `disabled` (the steppers off).
`disabled` is the state a machine holds from power-on until something
energizes the steppers, which for a machine out of the box is its first
controller spawn, after the setup ([Setup and the
gate](#setup-and-the-gate)). `running` is not idle, `fault` and
`underrun` are not idle until each is acknowledged, and a state that cannot
be read is not idle either: the gates fail closed
([The kernel module](kernel-module.md#state)).

**Never poll the Grbl TCP socket for status.** A connection there takes the
session from an idle Grbl sender, and is refused while one is at work. Position comes from the kernel step
counters anchored through `/run/grblhal.homed`, written by the controller.
The anchor carries the three coordinates and the axes they reference, so a
lens reference anchors Z alone and a completed home anchors all three; an
anchor written without that field references all three. Controller-side facts reach forgectrl only
through pushed state: the `/run` anchor files, the job-state reports, and
the `grbl.state` file below.

### Scoped tokens

The panel token authorizes every write, and needs a session behind it. A
scoped token (`tokens.c`) is the credential of a client that has neither a
browser nor a session: the operator makes it in the panel with a name and a
set of capabilities, sees it once, and can revoke it.
[The remote API](remote-api.md) is the page for whoever writes such a client:
the capabilities and the routes each reaches, how the token is sent, and
what the machine answers.

- **The token** is `fft_` and 32 hex digits, 128 bits from `/dev/urandom`;
  the prefix keeps it apart from the panel token wherever either is read. The
  store, `/data/forgefirm/tokens` (mode 0600, written whole through a
  temporary file and a rename), holds each token's id, its SHA-256, its name,
  its capabilities, and two wall-clock times for display. It never holds a
  token. Sixteen at most.
- **The capabilities are a closed list** in `tokens.c`, the ones a route
  serves today. Nothing outside it can be granted, so no token exceeds what
  an unprivileged package may hold.
- **The capability of a route is a column of the route table** in `main.c`,
  and most rows have none. Every route is called through a wrapper that
  tells the guards which route the request is on (the capability, and
  whether it came over plain HTTP) for the length of the route's callback,
  on the request's thread. The `/job` file sink runs before any callback and
  names its capability itself.
- **A request that presents a scoped token is judged by it alone**, in
  `auth_read_ok()` and `auth_write_ok()` before anything else: a live token
  that holds the route's capability passes, with no session and past the
  origin checks, which exist for browsers. Anything else is 403 with the
  reason in words, and it never falls through to the rules for a request
  with no token. A token is read from `Authorization: Bearer`, from
  `X-ForgeFIRM-Token`, and on a camera route from `?key=`; never from
  `?token=`. A token that arrives in a URL must hold camera capabilities and
  nothing else: a URL ends up in histories and logs, and a token that can
  move the head is never taken from one.
- **HTTPS only.** The write routes already are, for anyone but this host. A
  token presented on a read route over plain HTTP from another host is
  refused, and the log names its id.
- **Last used** is kept in memory and written at most every ten minutes, and
  at a create, a revoke, and the daemon's exit: a client that polls with its
  token must not wear the flash.

Host tests: `tokens_test` (the closed list, the token's shape, a store that
holds a hash and never a token, the judgment in every shape of wrong, the
deferred last-used write, a reload, a revoke, sixteen at most, a damaged
store, the extension host's credential written 0600 holding exactly its
two capabilities), `auth_scoped_test` (the guards with real requests from a
LAN peer on a machine with an account and no session: a held read and write,
a capability not held, a route with none, the capability gone once the
route's callback is over, plain HTTP from the LAN and from this host, the cameras,
`?key=` from a camera-only token and from one that holds more, a stranger's
token, the sink's silent form, closed reads, and the loopback peer check),
and `test_routes`, which holds every route's capability column to the closed
list. forgectrl's `tests/host_routes.sh` runs the daemon on a host: a token
is refused a route it was not given while the route's own token is served,
the list and the store (mode 0600) hold neither token, and the extension
host's credential, minted into a file of its own, takes a package's jog as
`ext:<id>` while that package keeps the sender out and is refused a camera.

### Built-in extensions

An extension is a part of the machine the operator turns on: it has an
enable, a consent, a place in the panel, settings of its own, and roles it
provides. Cloud mode has always been one, with each of those in a different
file. `builtin.c` says it in one table, and `GET /extensions` serves the
table with the state:

```json
{"extensions": [{
  "id": "cloud", "name": "Glowforge cloud mode", "summary": "...", "builtin": true, "enabled": true,
  "enable_key": "cloud_enabled", "consent": "The cloud step of the setup, with its typed acknowledgment.",
  "setup_step": "cloud", "tab": "gfcloud",
  "settings": ["cloud_*", "gfcloud_*", "gf_serial", "gf_password", "log_gfcloud_*"],
  "roles": [
    {"role": "homing", "provider": "gfcloud", "kind": "runner-fd",
     "select_key": "homing_mode", "fallback": "none", "active": true},
    {"role": "controller", "provider": "cloud", "kind": "supervised",
     "select_key": "controller_mode", "fallback": "grbl", "active": false}]}]}
```

A built-in is image content: compiled in, under release acceptance, its
panel tab panel code. The table moves no behavior. The enable is the
settings key the cloud step writes, the consent is that step's typed phrase,
and the step and `POST /settings` both ask the table two things:

- **A provider whose extension is off does not exist.** A request that
  selects one (`homing_mode=gfcloud`, `controller_mode=cloud`) is refused
  with 409 and the role's words. The request's own value of the enable
  counts, so the pair in one request is judged as it would stand.
- **An extension that goes off takes down what pointed at it**: each role
  whose provider is the one selected falls back (`homing_mode` to `none`,
  `controller_mode` to `grbl`), unless the request sets that key itself.
  The fallback is never `manual`: a manual home asserts a position the
  machine cannot verify, and only the operator chooses it.

`active` says a role's provider is the one selected, and is never true for
an extension that is off. A provider that belongs to no entry is core and
always exists: homing `none` and `manual`, the `grbl` controller. The
provider kinds (`runner-fd`: the driver forks a runner that inherits the
pulse device; `supervised`: the supervisor's own controller) are
compile-time words of the image.

The host test is `builtin_test` (the table over a real settings file: the
cloud entry, a cloud selection refused while the cloud is off, the request's
own enable, the sweep and what it leaves alone, the list in each state).
forgectrl's `tests/host_setup.sh` proves the same refusals through the
running daemon's routes, `POST /settings` and `POST /mode`.

### Setup and the gate

The first run of the panel is the setup: the advisories, the account, the
preferences, the machine facts, the cloud decision, and the intake fan
count, then the checks and the focus burn
([Setup](../../usage/setup.md)).
It is served at `/` until the guided run ends, finished or set aside
(`POST /wiz/complete`, which takes an open gate), and at `/setup` at any
time. The advisories step ends with one press of the machine's button,
requested by `POST /wiz/advisories/press`; the button breathes teal while
it waits. A document that changes in a later release must be accepted
again: the record keeps the hash each advisory was accepted at, and a
new hash is asked again at the gate, so the page can ask for the press
with a controller running. The
ask is refused with 409 while a job waits for its press, runs or is paused
(`job_takes_button`, in the words of the routes that take the button
held), and it reserves the button for its whole wait
([The reserved button](cooling-engine.md#the-reserved-button)): each poll
of the asking page (`POST /wiz/advisories/press/take`) renews it for 10 s,
so a page that stops polling loses it and the wait ends with it; the page
withdraws the wait when its step is left, also when it is left before the
ask was answered. The button breathes teal, and
the poll's `ready` is true, only once the reservation has stood in the
published verdict for 1 s and the wait has run 1 s (a reservation another
wait left on file does not bring the teal back at once); a press counts
from a release read after that.
`ready` is false again while a job would take the press (a controller's
armed session reported meanwhile). Who else waits on the button is asked
again when the reservation comes in force and at the press: a job named
there ends the wait unpressed, and the poll's `why` names it. However the
wait ends, the teal it lit goes out, and no poll lights it again; the
reservation stands 5 s after a press, a press the wait ends unpressed
included (a job named at it, or its request ending or its reservation
lapsing as it is read), and ends with any other end. An ask
made in the instant an old wait ends can read that wait's end (after a
timeout or a cancel the page offers Ask again; a press that wait took is
taken by the asking page as its own), can be answered 500 ("cannot start
the button wait"), or can leave the reservation standing with no wait
for up to 10 s, at once or at the unpressed end of a fresh wait that
carried the old wait's linger, every job kept from firing meanwhile.

The record is `/data/forgefirm/setup.json`. It holds the advisories
with their hashes and acceptance times, the account name, and the machine
facts. It also holds each wizard's completed version with its results and
applied settings, and the flags. A completed run of a step in the image's
step table is recorded at the table's version when that is higher than the
wizard's own (`setup_wizard_done`), so a step that ran never reads as
undone to the gate or to the recommended list, which compare the record
with the table. The sheet id is derived from the serial with the salt in
`/data/forgefirm/sheet.salt`; it never reveals the serial. The account
record is `/data/forgefirm/users`. The record grows with every result, so
its routes hand out a malloc'd dump, never a fixed buffer; the sanitized
log export carries it as `system/setup.json`
([Logging](logging.md)).

**The seed.** A `setup.seed` beside no record (the dev image's SD card
carries one, [The bench](../../developers/bench.md#the-sd-card)) becomes
the record at the daemon's start, before anything reads it
(`setup_seed`): what a finished first run leaves, in this build's terms.
Every first-run document is accepted at its current hash with the method
`seed`, the press is recorded, the account is the one the account record
holds, the consent and account steps and the table's required steps are
done at the table's versions with the result `{"seeded": true}`, and the
run is complete. The recommended steps stay recommended. The record
carries `seeded` with the time, and the printable summary says "seeded" for
each document and "(seeded, not pressed)" after the press's time. The seed
is removed once read, whether a record was made or one was already there;
a record that cannot be written keeps the seed for the next start. The seed
is made at build time and the record at the start because the hashes and
the step versions are the running build's. Only a dev image honors a seed:
a release image leaves it where it is and logs
`setup: a setup seed on a release image is ignored`, so a release root
filesystem written to a dev card never starts as a finished setup with a
published login.

**The record's machine.** The record keeps the machine it was made on, as
its sheet id (`machine.machine_id`), never the serial. At every start
(`wiz.c`, `check_machine`, before the head check) the record is compared
with this machine. A record with no machine facts, as a seeded one is,
takes this machine's. A record made on another machine (a card moved to
another board) has its machine step taken out, so the step is asked again;
it is required, so the controller gate closes until it runs. The facts
become this machine's, the lens window measured on the other machine is
cleared, and the steps a head change names are recommended again, since
each was measured elsewhere. The log says
`wiz: the record was made on another machine: the machine step is asked again, and the lens window measured there is cleared`.

The button LED during the setup (`led.c`; [The button's light](#the-buttons-light)
has every light and what puts it there) is forgectrl's own light, which
shows wherever the running controller's lamp is `off`:
breathing teal for the acceptance press; solid white while a wizard holds
the machine with the controller stopped (`wiz_controller_stop` in
`wizdark.c` sets it, `wiz_controller_start` releases it before the spawn);
blinking amber
while a check waits for the lid to close (`wiz_led_attention`), and for the
password reset hold; solid green when `POST /wiz/complete` ends the guided
run with nothing recommended (a run set aside with steps left does not
light it), out when the panel is first served.

The gate (`setup.c`): the supervisor spawns no controller for a sender until
the advisories are accepted at their current hashes with the press
recorded, an account exists, the step table's required steps
(`preferences`, `machine`, `cloud`) are done at the
versions it names, and `cool_intake_fans` has a value (the Intake fans
step, the airflow check, or the operator wrote it). Nothing else is in it.
A release that bumps a required step's version holds the gate again until
the step runs, and `GET /wiz` lists the required steps the gate waits for
as `missing`, from which the setup page opens the first; a flag on a
required step (a different head flags
`machine`) recommends it and leaves the gate open, and the setup page (`wizard.js`) counts a
required step that ran as done whatever its flag, so a flag never holds the
guided run. `GET /mode` reports `controller: gated` with `why`
naming the first of them missing (`the advisories are not accepted`, `no
account exists`, `setup required:` with the steps not done, `the intake
fans are not counted`), and the panel's Status tab shows a banner. A
wizard's own controller (local posture, loopback only) passes. A gate that closes on a running controller stops it once the
machine is idle, never mid-job. The `setup.flag` event reports the gate
opening and closing ([The event stream](#the-event-stream)).

The supervisor's controller gate holds one more case, ahead of the setup's
(`super.c`, `controller_gate_open`): a dev image booted from an SD card
whose data partition is there but not in use (`card-failed`,
[Image and BSP](image-and-bsp.md#the-read-only-root-filesystem)) runs on
the eMMC's settings, read-only, so no controller runs on it. The gate
reads the boot's one word in `/run/forgefirm-data.state` and opens for
`emmc`, `card`, and `card-none` alone: any other word holds the
controllers, and so does a record that is missing or cannot be read, since
a dev image that cannot tell whose settings it runs on starts nothing on
them. A release image is never held here. `GET /mode`
reads `gated` with the why that
[The bench](../../developers/bench.md#the-sd-card) quotes, and a
mode switch is refused with `controllers are gated:` and the same words.

Every other step is recommended, never required. `GET /wiz` lists
`recommended`, each entry an `id` and a `reason`. The image's step table
names the steps it tracks, each with the version it wants, and marks the
required ones: a
step that is not required reads `not run yet` when it has not run and
`this release asks for it again` when it ran at an older version, and a
conditional step (the cloud header) counts only where its fact holds.
Three steps are not in the table, so none of them is recommended for not
having run: the laser floor (`laser.floor`) and the bed size
(`motion.envelope`), which are offered; and the intake fan count
(`airflow.intakes`), which the gate holds by the `cool_intake_fans`
setting instead. The
flags add what the machine asks for itself, each with its reason: the
cooling engine's (a fan that runs within 10 percent of its floor in a job,
once for each fan in a run session), the head check at boot, and `POST /wiz/changed`. A completed run of
a step clears its flag, and a flag on a step this build does not have is
left out. The panel's **Setup not finished** banner shows the list
([The control panel](../../usage/control-panel.md#the-page)).

The head check at boot (`wiz.c`) compares the head's serial hash with the
record's. A different head raises the head change, the steps
`POST /wiz/changed` names for `head`. It also clears the lens window the
old head measured (`lens_stop_below_steps`, `lens_stop_above_steps`), so
the lens keeps the fallback window until Lens travel runs on the new head
([The motion hardware](../machine/motion-hardware.md#the-lens-and-its-travel)),
and it writes the new head's facts into the record, so the change is
applied once. A head change named through `POST /wiz/changed` does the
same: the steps, the lens window, and the head facts, so the next boot
does not apply it again.

`cloud_enabled` (0 or 1, default 0) is set by the cloud step. While it is
0, the GF Cloud tab, the Factory cloud button, and the gfcloud homing
choice do not exist. `controller_mode=cloud` and `homing_mode=gfcloud`
are refused, and nothing contacts the Glowforge service. `POST /settings`
takes `cloud_enabled=1` only with `phrase=I UNDERSTAND`, the step's typed
acknowledgment, and `cloud_enabled=0` takes `homing_mode` and
`controller_mode` off the cloud as the step does. Which settings point at
the cloud, the words of each refusal, and what each falls back to come from
the table of [built-in extensions](#built-in-extensions).

#### The setup burns and the lens

The hardware wizards are the checks (the dark validation) and the laser
burns (the live wizards). The laser floor burn turns `laser_floor_density`
and `laser_dose_curve` off for its rungs, the originals kept in
`/data/forgefirm/curverec.saved` so a daemon restart puts them back.

A burn (`wizlive.c`) puts the lens on its hall edge (`lenshome.c`), which
writes the reference marker the controller takes its Z frame from, and
then starts the controller in loopback posture. Each program declares its
origin at the head's home with the lens on that edge
(`G92 X0 Y0 Z<edge>`). Its tail brings the lens back to the edge and the
head home, clears the origin (`G92.1`), and ends (`M2`). The controller
stores a G92 offset and restores it at its next start, where it shifts a
sender's own work offsets, so the origin ends with the program.

A session that does not play its program to the end, an aborted one
included, clears the origin itself, best effort (`$X`, then `G92.1`, each
answer waited for in its own 5 s, after an abort too), and logs a line
when it cannot. Only an `ok` or an `error:` line answers `$X`: an `ALARM:`
line is the controller's own, pushed as it enters an alarm, so one read
inside the wait is passed over and the wait goes on within its 5 s. A `$X`
with no answer in its 5 s leaves an answer in flight that `G92.1`'s read
would take as its own, so `G92.1` is not sent and the origin is logged as
not cleared.
Then, with the pulse engine idle and the controller stopped, it puts the
lens back on its hall edge before the controller restarts. The Lens travel
check does the same on every exit, because an abort stops its stop finder
wherever the lens stands. A hunt that cannot find the edge leaves no
marker, and the controller holds Z unreferenced (Z moves are refused,
[The grblHAL driver](grblhal-driver.md#the-lens-z)) until the lens is
referenced again: a camera home, a burn or a Lens travel check whose hunt
finds the edge, or the sweep before the next GRBL controller
([Homing](homing.md#the-lens-reference-at-every-start)). A controller that
does not stop in the supervisor's grace, or an engine that does not go idle,
keeps the lens where it stands: the session steps nothing, drops the marker
the same way, and hands the machine back; this holds for the burns and for
every exit of the Lens travel check. An exit's rehome runs after an abort
too, and the daemon's own stop ends it between two steps, ahead of the
shutdown's bound on the session: the lens motor goes back to its hold
current and the marker stays absent. The Motion check drops the marker when
its five lens passes do not all run and agree, since the lens may then
stand anywhere. Each leg of the Motion check's and a burn session's lens
passes stops at the lens reference's bound, 25 full steps
([Homing](homing.md#the-lens-reference-at-every-start)); the Lens travel
check's own passes stop at 200, since it measures the window of any head.
A manual home keeps Z as it stands.

forgectrl's `tests/host_setup.sh` drives the checks on a host as the page
drives them, on scripted readings: the sensors check (a judge that fails
ends it with no result; at rest it asks nothing and writes no setting), the
intake fans step (both tachs turning count two; a silent intake 2 asks for
the count), the intake-count prompt holding with the daemon's wall clock
an hour behind, the page's count with it, and expiring by itself on the
monotonic clock with its reason (a preloaded clock stand-in), the cameras
check (each shot served as captured; a lid nobody closes ends it with its
reason), the bed check (refused unhomed; homed, a lid nobody closes ends it
with its reason before the envelope opens; the keys the ends less 1 mm; a
Grbl sender's line ends it with nothing written; a jog the port hangs up
on, and one that holds past its 60 s wait, each end it with its reason and
nothing written), a controller that exits over a stepper fault (a motion
fault named a stepper fault; the Cloud header step is skipped under it with
cloud mode off and refuses with it on, a burn refuses, the Motion check
starts over it), an operator's stop (the Motion check and a burn refuse
under it; it stands after the Lens travel check's hand-back), the Motion check with a stand-in head
accelerometer (its probe passes; ended during its lens passes it is
followed by a fresh sweep before the controller; run whole it reaches the
crash watch's borrow, refused on a host, and hands the machine back from
its loopback posture), the Lens travel check (the fallback window written,
since a host has no accelerometer bus; with the pulse engine busy at its
end, the lens stays where it stands and the marker goes), and the daemon's
stop during a check's lens rehome over a stuck sensor (the rehome ends
short of its bound, the motor at its hold current).
It runs the floor burn with no laser fired: refused without Focus on the
record; a thickness outside the lens window is not stored and is asked again, with no
program line streamed, nothing armed, and the floor unwritten; the floor and
the dose curve are off for the rungs and back after them; and a pick of 8
writes the floor 10. A prompt's options are text: the page shows each as
written and binds its button to the value it carries, never building a
handler from it, so an option a package's check writes (`wizpkg.c` passes
anything printable) is posted back as written and runs as nothing.
`tests/wizard_walk.py` walks the first-run page twice. Once as bundled, in
headless Chrome against the dev server's mock, from the documents to
**Start using the machine** landing on the panel; on its way it answers a
prompt whose options include one shaped like code and one with quotes, each
shown as written, the code-shaped one posted as written and never run. On
the panel it then starts a diagnostic in five cases. The mock refuses a
start as the daemon refuses one before the cooling engine's tick takes the
thermal hardware back (409, `machine is not idle`; while the over-temp
cooling airflow stands the daemon refuses with words of its own, which the
page shows at once). Refused once, the start
goes again a second later, and the page shows the diagnostic started and
never the refusal. Refused twice, the page shows the refusal after the
second start and sends no third. Refused because a diagnostic runs (409,
`a diagnostic is already running`), the page shows the refusal at once and
sends no second. Refused once and pressed again, the start goes once: the
press cancels the first press's second start. Refused once, with the
diagnostic started by another client and aborted by the operator, the
first press's second start never goes, and the Abort clears the press's
starting text. Over a motion fault the mock names a stepper fault, the
Retry beside the controller's state goes through `POST /controller/start`,
never `POST /mode`, and the controller comes back. And once, from
`tests/host_setup.sh`, against the page
the daemon serves,
through a relay of the walk's own (`--daemon`), the button pressed by the
switch word: `GET /wiz`
must carry the first-run fields the page reads, each with its type, the
page's required steps must be the setup's, the run ends on the panel with
the setup complete, and the login's session is read back from `GET /wiz`.

### The Extensions advisory

A fifth document, `extensions`, is on demand. It is no part of the first
run: `GET /wiz` does not list it, `POST /wiz/advisories/accept` refuses it
(400), and an owner who never turns extensions on is never asked about it.
`GET /advisories/extensions` serves it like the others. `POST /settings`
takes `ext_enabled=1` from 0 only with `advisory=<the document's current
hash>` (409 without it or with a stale one: the text that was read is the
text that is agreed to) and `phrase=I UNDERSTAND` (400). The acceptance is
recorded in `setup.json` under `on_demand.extensions` with the hash, the
time, and the method, once the whole request has been found good; it
leaves the first-run documents and their press as they are. Sending 1
while it stands, or 0, asks for nothing. `ext_enabled` is read by the
[extension host](extensions.md#the-extension-host).

A package's account walks through `/data/forgefirm` to its own files under
`ext/`, as an operator account walks through it to its home. The directory
has the search bit for group and others from `forgefirm-users`, at every
render of the accounts
([Image and BSP](image-and-bsp.md#the-read-only-root-filesystem)); with the
acceptance, and at every start while `ext_enabled` is 1, forgectrl puts it
there too if it is missing. Nothing is taken away and nothing in the
directory becomes listable: what is private in it is closed file by file,
and landlock keeps a service out of all of it but its own two directories.

## Switches and button

All switch inputs surface as **EV_SW events on `/dev/input/event0`**
(gpio-keys, per the device tree). Current state is readable at any time via
`EVIOCGSW`; edges arrive as input events. Bit set = switch active. An
`EVIOCGSW` read also drops the switch events still queued on the descriptor
it is made on (the kernel's `evdev_handle_get_val`), so a reader that takes
both the edges and the levels reads them through two descriptors. Every
reader opens the device only when it reports the device tree's name for it,
`switches`, as the [grblHAL driver](grblhal-driver.md) does: an input device
of another name at that path is not read, and the switches read as
unreadable (the lid not closed, no press, the enclosure treated as open).

| EV_SW code | Label (device tree) | Meaning when ACTIVE |
|---|---|---|
| 0 | `door1` | door/lid switch 1 closed |
| 1 | `door2` | door/lid switch 2 closed |
| 2 | `button` | the big button is pressed |
| 3 | `doors` | both door switches closed (the series combination the safety chain sees) |
| 4 | `hv_enable` | the safety chain's HV_ENABLE output is asserted (readback); see below |
| 5 | `interlock` | **remote-interlock loop OPEN**; see below |
| 6 | `interlock_latch` | interlock latch set (LASER_ON blocked in hardware); the kernel sets it while bit 5 reads open and releases it when the loop closes |
| 7 | `head` | head-attention line, **not** a head-present indicator; see below |

**The interlock sense is inverted relative to the door and button
switches.** Bit 5 ACTIVE means the regulatory 2-pin remote-interlock loop is
*open* (lockout engaged = the laser must not fire). Basic and Plus machines
ship the connector factory-jumpered, so the bit stays inactive there, that
is, satisfied; the Pro brings the connector out for an external lockout
chain. Any UI or gate expression must treat `interlock_ok = !bit5`.

**Bit 4 (`hv_enable`) is a readback, not an input.** It mirrors the safety
chain's HV_ENABLE output (`DOORS_OK · WDOG_ALIVE`,
[Safing chain](../machine/safing-chain.md)): inactive at idle, active only
while a run feeds the charge-pump watchdog with the lid closed, and it drops
about 0.45 s after the last pulse. It is telemetry: `/status` reports it and
the control panel shows it, and nothing gates on it. The beam and the HV
supply are already governed by the chain it reads back.

**Bit 7 (`head`) is not head presence.** A gen2 head connected and answering
I²C (`head/info` returns id and serial) reads bit 7 INACTIVE. The line
pulses while the head MCU reboots (hence its 60 ms debounce in the device
tree). Detect head presence via the head driver having probed: the
`/sys/glowforge/head/` group exists (`head/hall_sensor` readable), never
this bit. `/status` `switches.head` reports that presence. The GRBL
controller refuses to arm without it (no lens, no air assist, no beam
detector, and the hardware safety chain does not include head presence).

Who reads what:

- **forgectrl** polls `EVIOCGSW` for `/status`, the events stream, and the
  camera lid gate through one descriptor it keeps open (no exclusive grab).
  Every close of an evdev descriptor waits out an RCU grace period, about
  30 ms on the bench reference, so a hot path never opens the device per
  read. A failed read drops the descriptor and reads once through a fresh
  one; a read that still fails reports no switch active, which the lid
  gate takes as open.
- **The active controller** reads the button directly (the GRBL arm flow
  waits on code 2; the cloud client's event loop does the same in its mode).
  Button *meaning* is mode-specific by design; the reads stay in-process for
  latency. Outside the arm wait the button is the job pause/resume toggle in
  both modes. In GRBL mode a press while running is a feed hold and a press
  while held is a cycle start. In cloud mode a press is a controlled stop
  plus a laser-off backtrack, and the next press resumes with a laser-off
  lead (the `cloud_pause_backtrack_ticks` and `cloud_resume_lead_ticks`
  settings, factory 2000 and 1950). A held button has no further meaning
  during a job.
- **The active controller also reads bits 3 and 5 for its own motion
  gate**, and each mode decides for itself what they mean. In GRBL mode they
  become the core's safety-door signal, under the `lid_policy` setting
  ([the grblHAL driver](grblhal-driver.md#lid-interlock-and-button)). The
  cloud client reads the same bits itself and reaches the same behavior by
  its own route ([Cloud mode](cloud-mode.md#how-a-job-runs)), and reports
  every lid event to the service. Bit 4 gates nothing in either mode; it is a
  readback of the chain itself.
- **No process takes `EVIOCGRAB`** on the device, the cloud client's reader
  included. Exclusivity of button *meaning* comes from mode selection, and a
  grab starves every other reader of events.

### The button's light

The button's RGB LED
([`button_led_1` to `_3`](kernel-module.md#button_led_1-button_led_2-button_led_3))
says what the machine wants from the operator. This page owns what each
light means and what puts it there; the operator's pages give the short
version ([The button](../../usage/index.md#the-button), and
[What the button says](../../usage/setup.md#what-the-button-says) for the
setup's colors).

**forgectrl is the one writer of the LED** (`led.c`). A controller never
touches it: it says what its job is doing, in words
([The indication](#the-indication)), and forgectrl shows the light for the
word. The light is one function (`led_pick`) of five inputs, highest first:
the cooling engine's red flash; the running controller's lamp, when it is
not `off`; forgectrl's own light (setup, the motion check, the password
reset hold); the release of the X and Y motors; the smoke clear. It is the same in GRBL mode and cloud mode.

| The light | What it says | What puts it there |
|---|---|---|
| Dark | Nothing is asked of the operator | None of the five inputs has a light. A job held with the button reserved for a prompt ([The reserved button](cooling-engine.md#the-reserved-button)) says `off` |
| Solid white (red 200, green 255, blue 255) | The head is moving and the laser is not armed | The lamp `run`: the GRBL controller in a cycle, a jog, or homing with the armed window closed, and while the lid policy cancels a job; the cloud client in a run with the laser locked. forgectrl's own light while the motion check moves the head, and while a setup check holds the machine with the controller stopped |
| Breathing green (0.8 s up, 0.8 s down) | The laser is not armed, and a press of the button arms it and starts the job, or arms it and continues a held one | The lamp `press`: the GRBL controller's arm wait ([The armed window](grblhal-driver.md#the-armed-window)), and a held job whose window has closed; the cloud client's button wait, and a print paused past the grace ([Cloud mode](cloud-mode.md#how-a-job-runs)) |
| Solid green | The laser is armed: the press was taken, and the job runs or is about to | The lamp `armed`: either controller from the press it takes, through the wait for the cooling engine's acknowledgment and the whole run, to the moment the armed session ends |
| Blinking green (0.24 s on, 0.24 s off) | The laser is armed and the job is paused: a press starts the motion again | The lamp `resume`: either controller while a job is held inside its armed session and a press resumes it |
| Solid amber (red 255, green 110, blue 0) | The job is stopped and waits on the machine; it goes on by itself, and a press does nothing | The lamp `wait`: the GRBL controller while a cooling hold holds a job; the cloud client while a print waits out a cooling hold before its button wait, and while the cooling verdict or the pulse feed holds a print |
| Blinking amber (0.35 s on, 0.35 s off) | Something is wanted somewhere other than the button, and a press does nothing: the lid, the Grbl sender, the control panel | The lamp `act`: the GRBL controller while a job is held with the lid open, with no Grbl sender connected, by an M-code that failed or did not answer, or with the cooling service not heard. forgectrl's own light while a check or the motion check waits for the lid, and for the password reset hold at start |
| Red, flashing slowly (1 s on, 1 s off) | A fault; the control panel names it | The cooling engine, over everything else: a live cause of `FLAME`, `BUMP`, or `SENSOR`, a failure that waits for its acknowledgment, or a motion fault ([The operator's attention](cooling-engine.md#the-operators-attention)) |
| Red, flashing fast (0.24 s on, 0.24 s off) | A fault that is a danger while it lasts | The cooling engine, over everything else, while a cause of the fail tier (`FIRE`, `CRASH`, `EMISSION`, `AIRFLOW`, `CRITICAL`) stands. Once the cause has gone and the failure waits for its **Acknowledge**, the flash is the slow one |
| Solid red | The controller is in an alarm, cleared from the Grbl sender | The lamp `alarm`: the GRBL controller in an alarm or an emergency stop |
| Blinking magenta (red 255, green 0, blue 255; 0.24 s on, 0.24 s off) | The X and Y motors are released: the lid closing or a press of the button energizes them, and ends a manual home's release in the home | The GRBL controller's release marker, `motors.released` in the run directory ([Homing](homing.md#the-motor-release)), read every 50 ms by the thread that hands over the controller's lamp, with a controller running or none. The controller's own word for the alarm a release holds is `off` |
| Solid sky blue (red 0, green 128, blue 255) | A job has ended and the fans are clearing its smoke | The cooling engine, through the smoke clear that follows an armed session ([What the fans do, and when](cooling-engine.md#what-the-fans-do-and-when)), in either mode, under every other light |
| Breathing teal | The setup's press | forgectrl's own light, for the press that accepts the advisories ([Setup and the gate](#setup-and-the-gate)) |
| Solid green (red 0, green 255, blue 40) | The setup is done | forgectrl's own light, when the guided run ends with nothing recommended |

**One light fades straight into the next.** The LED is written only when
the light for the five inputs changes, so a pattern's pulse is never
restarted under it. Every solid light, and dark, fades at the LED
trigger's fastest rate (speed 160), and a pulsing light swings each lit
channel between dark and its own level, so the color keeps through the
pulse ([LEDs](kernel-module.md#leds)). The white is the
factory firmware's white
([Factory firmware](../machine/factory-firmware.md#the-factorys-button-lights)).
Nothing reads the LED back.

**The controller's lamp reaches the light within 50 ms.** A thread hands
the running controller's lamp to the light every 50 ms. A lamp of `off`
that follows a light is handed over once it has stood for 200 ms: a
controller says `off` for an instant between two lights (the end of a move
and the arm wait that follows it, an armed session that ends under a held
job), and the button shows neither dark nor the smoke clear's blue in
between. The sky blue follows an armed session without a dark moment for
the same reason: the engine counts the smoke clear as due from the report
that ends the session.

**Armed, on the light, means the press was taken.** The solid green comes
with the press, ahead of the cooling engine's acknowledgment of the job,
and the motion starts once the fans have answered
([The armed window](grblhal-driver.md#the-armed-window)). The breathing
green starts as the job asks for the press, with the report that turns the
fans up, and never waits for them.

#### The indication

Each controller says in words what its job is doing and why, the
indication. The lamp is one of `off`, `press` (breathing green), `armed`
(solid green), `resume` (blinking green), `run` (solid white), `wait`
(solid amber), `act` (blinking amber), and `alarm` (solid red). The why is
empty or one of:

| Why | Lamp | Said by | The job |
|---|---|---|---|
| `arm` | `press` | Both controllers | Waits for the press of its first laser-on |
| `pause` | `resume` | Both controllers | Is paused or held inside its armed session, and a press resumes it |
| `pause` | `press` | Both controllers | Is paused or held with the armed session ended, and a press arms the laser and resumes it |
| `cooling` | `wait` | Both controllers | Is held by the cooling verdict |
| `feed` | `wait` | The cloud client | Is held while the pulse feed catches up |
| `lid` | `act` | The GRBL controller | Is held with the lid open |
| `sender` | `act` | The GRBL controller | Is held with no Grbl sender connected |
| `mcode` | `act` | The GRBL controller | Is held by an M-code of its own: a package's command that failed or did not answer ([A package's M-code](extensions.md#a-packages-m-code)), or a crumb tray switch that did not take ([The crumb tray](grblhal-driver.md#the-crumb-tray)) |
| `service` | `act` | The GRBL controller | Is held with the cooling service not heard: its reports unanswered, or no fresh verdict |
| `alarm` | `alarm` | The GRBL controller | The controller is in an alarm |

The GRBL controller publishes its indication in its state file
(`"indication":{"lamp":"..","why":".."}`,
[Controller state reports](#controller-state-reports)); the cloud client
sends it as `lamp` and `why` on every job-state report
([Job-state reports](cooling-engine.md#job-state-reports)), which refuses a
word outside the vocabulary with 400. forgectrl reads the indication of the
controller the supervisor runs (the GRBL controller's from its state file,
when the file is current; the cloud client's from its last report, while
that is under 5 s old) and carries it in `GET /status` as
`"indication":{"lamp":"..","why":".."}`: `off` and an empty why with no
controller running, a state nobody vouches for, or a stale report. The
control panel shows a banner over every tab for `wait`, `act`, and `alarm`
that says what the job waits for and what the button shows. While a fault
stands, the fault's own banner speaks for a job the cooling engine holds
(`wait`, and `act` with the why `service`), and this one stays away. The
sound player reads the same indication ([Sounds](#sounds)), and the setup's
laser burns read it to prompt the press (the lamp `press`).

### Sounds

forgectrl's sound player says the machine's state out loud on the speaker,
through the kernel module's sound device
([/sys/glowforge/sound](kernel-module.md#sysglowforgesound)). It runs on a
thread of its own every 100 ms, reads the cooling engine's attention, the
supervisor's motion fault, and the running controller's indication
([The indication](#the-indication)), and never blocks anything else. The
sounds, highest first; a rule that is active silences the plays of every
rule below it, and a fault silenced by a press stands over them all the same:

| Sound | When it plays |
|---|---|
| Siren (a tone swept up and down, twice) | While a cause of the fail tier (`FIRE`, `CRASH`, `EMISSION`, `AIRFLOW`, `CRITICAL`) stands, and after it, until the failure is acknowledged: every 5 s, start to start, at full level whatever `sound_volume` says |
| Alarm (two tones alternating, four times) | While a cause of `SENSOR`, `FLAME`, or `BUMP` stands: every 15 s, start to start |
| Buzz (two low buzzes) | Once, when a motion fault comes, or when the controller's lamp becomes `alarm` |
| Double (two short beeps) | When the lamp becomes `act` for anything but the lid, or becomes `press` straight from `wait` (a job that waited on the machine asks for the press): at once, then every 60 s, three plays in all, while the lamp and the why stay |
| Falling (two tones, high then low) | Once, when the lamp goes from `armed` or `run` straight to `wait`: a job comes to wait on the machine |

**A press of the button silences the fault.** A press while the siren or
the alarm sounds stops the sound at once and silences both for the rest of
that fault, until it is acknowledged or ends by itself. The red flash
stays. A fault silenced below the fail tier that rises to it sounds the
siren again, and so does another fail-tier cause that rises, or takes over
from the one that stood, while the silence lasts. The player reads the press from the switch word and takes it
from no other reader: what a press does elsewhere does not change.

**The volume** is the `sound_volume` setting, a whole number from 0 to 100,
default 60 ([Settings](../../usage/settings.md#general-keys)), read within
a second of a change. 0 silences every sound but the siren, which plays at
full level whatever the setting.

**The device.** A sound plays only while no run plays
([A sound and a run never play together](kernel-module.md#a-sound-and-a-run-never-play-together)).
A play the device refuses as busy at its start is asked again at each tick
for 5 s, then dropped; a play a run start silences loses the rest. With no
sound device (no sound driver, or no stepper driver loaded) the machine is
quiet, and the player looks for the device again every 10 s. The host
tests move the device with the test hook `GF_SOUND_DEV`.

## Safety-chain readbacks

Laser-safety enforcement is the hardware AND-gate
([Safing chain](../machine/safing-chain.md)); everything below is
**monitoring**, plus the one kernel lockout latch. The attribute details are
on [Kernel module](kernel-module.md).

- `cnc/interlock_circuit`: raw safety-chain GPIO bitmask, bit 0 `LASER_ON`,
  1 `LASER_ENABLE`, 2 `BUTTON_LATCH`, 3 `LASER_LATCH`, 4
  `INTERLOCK_LATCH_RESET`, 5 `CHARGE_PUMP_ALIVE`. forgectrl's `/status`
  reports bit 3 as `laser_locked`.
- `cnc/laser_latch` (write): the kernel laser lockout, 1 = the SDMA stream
  cannot enable the laser. The controller's hold, written by the active
  controller; locked whenever no job is in progress, and automatically on
  the final close of `/dev/glowforge`.
- `cnc/laser_latch_cooling` (write): the cooling engine's own hold on the
  same latch. While it holds, every controller unlock is refused. The
  holder rules are on [Kernel module](kernel-module.md#laser_latch).
- `cnc/laser_on[_sampled]`, `laser_pgood[_sampled]`: the gated-output readback
  (the emission witness) and the supply's power-good readback (a supply-fault
  witness), for telemetry.

What forgectrl itself does for laser safety:

- It holds `/dev/glowforge` for its lifetime (the pulse-device broker) so
  controller handovers never close the device, and **relocks the latch
  (`cnc/stop` + `cnc/laser_latch=1`) on every transition out of a running
  child**: unexpected death, mode switch, restart.
- The **cooling engine** is the sole owner of the thermal hardware and
  publishes the fire verdict the controllers enforce; on a FIRE-class
  verdict it writes `cnc/stop` and its own latch lock itself
  (`cnc/laser_latch_cooling=1`, then `cnc/laser_latch=1`), a hold no
  controller unlock undoes
  ([Cooling engine](cooling-engine.md#the-engines-latch-hold)).
- The **motion-liveness gate** refuses to hand a controller a machine whose
  drivers may have wedged (counters running, motors dead), a laser-safety
  corollary of "counters are not motion".
- `/status` reports the switch map and `laser_locked` (`interlock_circuit`
  bit 3) for the panel and telemetry; nothing in forgectrl reads the Grbl
  socket for machine state. The panel's latch row is labeled *commanded*,
  with the sensed emission row beside it.

## Telemetry

`GET /status` on forgectrl is the machine-state source for every
latency-tolerant consumer: the control panel, the cloud client's reporting,
and anything external. It carries:

- motion state and position (homing-anchored kernel counters);
- fan RPM, coolant temperatures, pump and TEC state;
- the board temperatures (`temps`): `chassis_c` from the LM75, `soc_c` from
  the i.MX6 on-die monitor, `supply_raw` from `pic/pwr_temp` as the count,
  and `soc_throttle`, the kernel's CPU-frequency cooling state (0 at full
  speed); each `null` when absent; watched, not gated;
- the SoC load (`sys`): `cpu_pct`, busy percent from `/proc/stat` over the
  interval since the previous status read that moved the counters (`null`
  until one has; a read inside the same scheduler tick as the previous
  read, which concurrent readers produce, repeats the last percent), and
  `mem_pct`, used percent from `MemTotal` against `MemAvailable`;
- the sampled laser evidence, faults, HV, and lid IR values;
- the switch map above.

### The PIC readings

Four readers take the PIC's sensor values: the cooling engine's tick (the
lid IR at the [fire watch](cooling-engine.md#the-fire-watch), the coolant
at its gates), the setup burns' witness (the tube current and the lid IR,
25 times a second), `GET /status`, and the sensors logger. Each takes one
round of readings at a time from the kernel sampler's
[`pic/snapshot`](kernel-module.md#snapshot), the newest read of every
register in one binary read, when that read is current by forgectrl's own
clock: no more than 100 ms old when it is taken (five periods at the
sampler's default rate, where the kernel's own refusal waits a second), and
not the read the same reader took last, so no read is judged twice. Every
other round reads each value's own attribute, one PIC read each, as a
machine with no sampler does: the kernel's refusal (`ENODATA`, the sampler
off or behind), a read that fails or is short, no `pic/snapshot` at all, a
read older than 100 ms, and a read taken already. A reading is so at most
100 ms old when its round takes it, dark or under fire, whatever the
sampler's lag. The engine's tick takes its round at the tick's start and
judges each reading later in that same tick, after the tick's other reads
and writes before it: a few milliseconds more, more on a tick that
overruns. The snapshot holds `water_temp_2` as read inside the sampler's full
transaction, under one count lower than its attribute read alone (the
kernel page's [sampler](kernel-module.md#the-sampler)). `GET /status`
judges nothing, so each request is a round of its own. `tests/picsnap_test.c`
holds the rule; `cool_engine_test` ("D8") and `jobrun_test` ("snapshot")
show the engine's tick and the witness judging the snapshot while it is
current and the attributes once it is 200 ms old.

### The event stream

`GET /events` is a server-sent event stream (`text/event-stream`): a line of
state when something changes, in place of a client polling for it. It is in
the read-only class, like `GET /status`. It reports changes only: a client
reads `GET /status` for where things stand and the stream for what happens
next. The first event is `hello`, with `max_streams`; each later event
carries an `id` that counts up, and a comment line keeps an idle stream alive
every 5 s.

| Event | Data | When |
|---|---|---|
| `lid` | `closed` | The lid switches (both, in series) change |
| `interlock` | `ok` | The remote interlock loop opens or closes |
| `mode.changed` | `mode` | The selected controller mode changes |
| `controller.started`, `controller.stopped` | `mode`, `state` | The supervised controller starts, or stops running; `state` is the `GET /mode` word (`stopped`, `standby`, `waiting`, `gated`, `motion-fault`), and a move between two of those is a `controller.stopped` as well |
| `cooling.verdict` | `verdict`, `fire_ok` | The cooling engine's verdict changes |
| `job.arming` | | The GRBL controller waits for the button |
| `job.armed` | | The armed window opens (either mode: it is the controller's own report) |
| `job.paused` | `reason`: `lid`, `cooling`, or `hold` | The GRBL controller enters Hold or Door inside the window |
| `job.resumed` | | It leaves the hold and runs on |
| `job.ended` | `result`: `ended` or `alarm` | The armed window closes |
| `alarm` | `code` | The GRBL controller raises an alarm |
| `homing.started`, `homing.completed`, `homing.failed` | `source`, `axes` on completed | A homing session starts and ends. A manual home has no session, so it is a `homing.completed` alone |
| `motors.released`, `motors.energized` | | The X and Y motor release and its end |
| `lease.changed` | `owner`, or `null` | The machine lease's innermost holder changes ([The machine lease](#the-machine-lease)) |
| `button` | `pressed` | Not on the extension host's stream: no package is told of the button ([A package asks for a press](cooling-engine.md#a-package-asks-for-a-press)). The button is pressed or let go, and nothing else is waiting for it: not while a job arms or runs, not under the machine lease (a wizard, a diagnostic), not while this daemon waits for a press itself (the setup's) or a consent of the panel's reserves the button, 5 s after its press included ([above](#http-api)), and not while a live GRBL controller's state is not known ([Controller state reports](#controller-state-reports)). The button is looked at 25 times a second, so a short press is not lost |
| `update.available` | `version` | The release check finds a release newer than the installed version, or one newer yet |
| `setup.flag` | `gate_open`, `reason` | The setup's gate on the controllers opens or closes; `reason` is the gate's `why` while it is closed |
| `telemetry.tick` | `phase`, `verdict`, `fire_ok`, `down_c`, `up_c`, `state`, `lid` | Every 10 s: what the daemon already holds (the cooling engine's last word, the controller's state, the lid), with no sensor read of its own |
| `bye` | `reason`: `replaced` | This stream is ending because the same address opened a newer one |

An edge detector reads state the daemon already holds (the supervisor, the
cooling engine's last tick, the controller's report and the markers in the
run directory, the switch word, the setup's gate, the last release check)
five times a second, and the switch word alone 25 times a second for the
button, **and only while a stream is open**. It reads no sensor. The first listener after a quiet
spell starts from a fresh baseline, so nothing that happened while nobody
listened is replayed. A client that falls more than 64 events behind gets a
comment line saying how many it lost, and then the oldest event still held.

**The streams are capped: three in all, one per peer address**, plus one
slot kept for the extension host, counted apart from the camera streams. The daemon is thread-per-connection with a
ceiling of 64 connections and 16 per address, and an event stream holds its
thread for hours: without a cap, a few dashboard tabs beside a camera
viewer could stall the settings, arm, and mode routes during a cut. A client
past the total gets 503 and the reason. One per address is kept by
replacement: a new stream from an address ends that address's older one,
which gets `bye` and then the end of the response. A client that went away
is only noticed at the daemon's next write to it, so refusing the newer
stream would turn every page reload into an error, and a browser's
`EventSource` does not retry an error status. A client that wants more than
the cap allows reads one stream and fans it out off the machine. The control
panel does not use the stream; it polls.

The extension host's subscription is the slot beside those three. It is one
stream that fans out to every package that holds `events`
([the extension API](extensions.md#the-extension-api)), so without a slot of
its own each such package would want one of the three, and one `curl` on the
machine would blind them all at once. A client claims it by asking for it by
name, with the header `X-ForgeFIRM-Client: extension-host`, **and only from a
loopback peer**: a pool account cannot reach a loopback address at all
([the extension sandbox](image-and-bsp.md#the-extension-sandbox) refuses
everything it sends through `lo` before any allowlist is read), so a loopback
claim is this firmware's own software or somebody who is already root on the
machine. A LAN client that asks for it is admitted, or refused, as any other
client. A second host stream replaces the first, which is what a restarted
host is, and the host's slot is never given to an ordinary client when it
lets go.

The host test is `events_test` (the cap, every row of the table above as a
state step, the stream over a scripted state, a slow reader, the idle
sampler, the shutdown, and the extension host's own slot), and forgeext's
`run_test.py` proves a package's subscription through the host: one stream
while a package wants events, and none when no package does.

### Controller state reports

The GRBL controller publishes its own state as two files under
`/run/forgefirm` (the directory of the cooling verdict file), written
atomically on change from the controller's protocol thread:

- `grbl.settings`: the `$$` view, rewritten when a setting changes or the
  derived floor moves. forgectrl serves it verbatim at `GET /grbl/settings`
  (404 with no live controller).
- `grbl.state`: one JSON object with `ts_mono` for age, the machine state
  and alarm code, the sender session (connected, generation, seconds
  connected, peer address), the laser's armed window, arming wait, dose
  model and floor, the indication of the button's light
  (`"indication":{"lamp":"..","why":".."}`,
  [The indication](#the-indication)), the exact `[GC:...]` modal report,
  the feed and rapid override percents, and the driver version; rewritten on change plus a 5 s
  heartbeat. forgectrl echoes it in `GET /status` as
  `"grbl":{"age_s":...,"report":{...}}` only while the supervisor holds a
  live GRBL controller. A dead controller, a torn body, or an absurd age all
  read as no block.

  Every reader that decides something on the file reads it whole and
  current (`jobstream_grbl_state`): a file that is missing, torn (no
  closing brace, or longer than 1 KiB), carries no `ts_mono`, or is older
  than 10 s on `CLOCK_MONOTONIC` says nothing, since a live controller
  rewrites it at least every 5 s. A live controller whose state is not
  known that way could be hiding a job that waits for the press, runs, or
  is paused, or a connected sender, so it refuses a run of the daemon's own
  (the job runner and the Switches check), refuses every route that takes
  a press of the button ([above](#http-api)), and keeps the button off the event
  stream ([The event stream](#the-event-stream)).

Position stays out of these files by design: it changes per segment and is
served from the homing-anchored kernel counters.

### The job runner

The job runner (`jobrun.c`, over the sender `jobstream.c`) runs one job at a
time with the daemon as the machine's Grbl sender. It is the daemon's one use
of the Grbl socket: local, ok-per-line flow control, the controller's RX ring
half full at most. A job is a sender like any other. Every arm gate stands,
the first laser-on line waits for the press on the machine, and there is no
emission path here that a Grbl sender does not have. While a job plays, the
sender samples the emission witnesses (`pic/hv_current`,
`head/beam_detect_analog`, `cnc/laser_on_sampled`, the lid IR quartet), and
the job's record carries what they saw. A job that lit the tube logs them
at its end: the tube current peak, the LASER_ON samples, and the beam
sensor's dark level, peak, and rise. Nothing requires the beam sensor but
the dose-curve recorder, so the log is where a head that reads differently
shows.

Every run takes the [machine lease](#the-machine-lease) as a `sender`: it is
refused while a Grbl sender is connected and while anything else holds the
machine, in the holder's words, and it gives the lease back on every way out.
It then keeps the Grbl socket to this host for as long as it plays, through
the controller port's `sender out` ([The controller
port](controller-port.md)), which only an idle machine takes (Idle, not in
an alarm; no program, nothing planned, no jog, no M-code wait, no armed
window or arming wait, no open envelope, the kernel idle) with a sender
quiet for 2 s: a sender still
inside its quiet time is asked again for up to 3 s, and a busy machine
refuses the start at once, so a sender that left with a line still running,
or a job of its held, never meets the run. The socket is given back on every
way out, before the runner takes the next run. It is asked under a
package's claim too: the claim is this daemon's record, and a controller
started since keeps nobody out until it is told; one that keeps them out
already answers at once. An `ok`
that answers no line of the run's (a line a departed sender left running)
is not counted, and is logged once. The controller's answers are read to the
run's end, its dark wait included, so an alarm there fails the run too. A
reset the controller reports (its banner a second time on the run's
connection, as a lid cancel or a lid opened during the arm sends it) ends
the run at once, failed, with no soft reset of the runner's own: the
controller has stopped the run, and a reset now would cut short the cancel's
return move. The reason is the controller's warning just before the reset
("the controller reset the job: lid opened - job canceled, returning to the
job start"), or "the controller was reset" when it gave none (a sender's
`^X`); its information and debug lines are not the reason. An arm the
controller ends by its timeout or a refusal reports `ALARM:3` before its
reset: the run fails at the alarm, with the warning in its reason ("the
controller answered ALARM:3 on line 2 (M3 S400): laser arm timed out waiting
for the button"), and the runner's soft reset goes into a controller already
in its alarm, at rest. A run whose connection the
controller closes fails too, and sends its soft reset on a connection of its
own, so what it planned stops. A connection the controller turns away at the
accept (no welcome banner came) fails the run with the controller's words
("the controller refused the connection: ..."), and no soft reset goes out:
the run never had the machine.
Three things run through it:

| Run | Lease owner | Started by |
|---|---|---|
| The dose ladder | `recorder` | `POST /curve/record` ([below](#the-dose-curve-recorder)) |
| A laser burn's program | `job:<wizard id>`, under the wizard's own hold | The laser burns ([Setup](../../usage/setup.md#the-laser-burns)) |
| A posted program | `job:<name>` | `POST /job` |
| A package's job while it keeps the Grbl sender out | `job:<id>`, under the package's own `ext:<id>` | `POST /job` from the extension host, in the package's name |

`POST /job` is a multipart form:

| Part | What it is |
|---|---|
| `program` (file) | The G-code, at most 16 MiB, streamed to a staging file in the run directory as it arrives; the runner opens it and removes its name before the first line goes out |
| `name` | Who sends the job, 1 to 63 of letters, digits, `.`, `_`, `-`. The job holds the machine as `job:<name>` |
| `lit_within_s` | Optional, 0 to 3600. Above 0, the program must show a discharge within that long, the press included, or the job fails |
| `timeout_s` | Optional, 0 to 86400. The whole run's budget; 0 or absent is 86400 |
| `unlock` | Optional. `1`: the runner sends `$X` itself ahead of the program's first line, only while the alarm its own soft reset left still stands (below) |
| `page` | Set by the panel's bridge on a package page's job (the package's id): the program is a package's, and is checked as one (below) |

The program is checked whole before a line of it goes out, and a failed check
is a 400 that names the line: no `$` line (the controller's system commands
are not a job's to send), no realtime character (`?`, `!`, `~`) outside a
comment, no byte that is not printable ASCII, no line over 250 characters
once its comments are gone. Comments (`(...)` and `;...`) are stripped as the
lines go out. A package's program, the extension host's or one a page's
`page` part marks, is also refused inches (`G20`) and a word that changes
what the controller keeps for later jobs, and an `M103` other than the
tray's mode in force, read from the tray marker at the post and again as
the line is about to go out (a mode changed since ends the job there, the
line not sent)
([A package's job](extensions.md#a-packages-job)).
The runner ends the program with `M2` if the program does not:
the controller acknowledges `M2` only once every buffered motion has played,
so every line acknowledged means the planner is empty; the runner then
waits for the pulse engine to play the last of its ring (`cnc/state` idle)
before the record says `done`. A `fault` or an `underrun` ends the wait at
once and is logged in its own words; a state that cannot be read is not
idle, and the wait runs to its 5 s limit, logs that, and the record then
says `done` all the same. The
ladder's and the laser burns' witnesses are sampled at 25 Hz, and so are a posted
program's when it sets `lit_within_s`: it is judged by them, and at a lower
rate a burn shorter than a sample period could read dark. Any other posted
program is sampled at 5 Hz, since it may run for an hour and only the summary
is read; `emission.samples` says how many samples the summary rests on.

`GET /job` (read-only class) is the record of the job that plays, or of the
last one, whoever started it:

```json
{"state": "running", "owner": "job:panel", "program": true, "lines": 412,
 "sent": 96, "acked": 81, "elapsed_s": 14, "lit": true,
 "emission": {"samples": 70, "hv_max": 431, "laser_on_samples": 118, "thermopile_delta": 2210, "lit_s": 9.6},
 "reason": ""}
```

`state` is `idle`, `running`, `done`, or `failed`, with the reason in words
(the controller's error with the line that drew it, a timeout, `aborted`).
`program` says whether the run is a posted program's. `POST /job/abort`
with `id` (the extension host's always names the package, and the panel's
bridge names a package's page) stops only that package's own posted
program, `job:<id>`, and is `409` for another party's. The name is the
whole of it: a program another client posts named with a package's id is
stopped by that package's abort too. The extension
host's with no `id` is `400`. With no `id` (the operator's) it stops
whatever posted program runs. It stops it with a soft reset
([the grblHAL driver](grblhal-driver.md#faults)), and waits for the run to
end; the ladder and a laser burn are stopped where they were started, and
the route says so. `POST
/controller/stop` remains the operator's stop under any holder. An aborted
job leaves the controller in its alarm state, as a Stop from any sender
does, and a program may not carry the `$X` that clears it: the caller asks
for it with `unlock=1`. It clears the alarm the runner's own soft reset left
(an abort, a timeout, a failed witness, a lost connection) and no other. At
the end of a run that the runner's own soft reset stopped, and that the
controller took a line of (an `ok` to one of the run's lines), while the
run still keeps the Grbl socket, the runner reads the controller's
published state (`grbl.state`) for at most 1 s until it shows that stop:
`Alarm` with alarm 3 (the soft reset of a machine in motion) and no sender
connected. It keeps that document's sender generation, and the controller's
process, read before the state. The document also carries the driver's
count of the alarm-3 raises it made itself (`alarm3_raised`: its emission
witness, a refused arm), and the stop is marked only when that count is
where it was as the run began: a raise of the driver's under the run, or
inside the end's read, is not the runner's to clear. A run the controller answered no line of
leaves no mark: its controller may have been in an alarm 3 that stood
before the run, which a soft reset at rest keeps. A stop at rest raises no
alarm of its own, and so leaves no mark of its own; after a lost connection the alarm comes
once the controller has read the reset connection's `^X`, so the document
that shows it with no sender comes after that connection's drop. A home, a
release or an energize this daemon sends through the controller port
forgets the mark. The next program's `$X` goes out only when, once that
program keeps the socket, the state still reads `Alarm` with alarm 3, the
same sender generation, the same driver count and the same controller.
After a clean run, a run the
controller ended with its own alarm, its alarm lock (`error:9`) or its own
reset, a connection it turned away, a run it answered no line of, a stop the
controller did not show (at rest, another alarm, not seen within the
second), another alarm since (a soft limit), a
home, release or energize since, another sender's session since, a
controller started since, an alarm 3 the driver raised itself (under the
run, inside the end's read, or while the runner's stands, up to the next
program's check: its emission witness, which relocks the latch), or a state
that cannot be read, no `$X` goes out, and an alarm that stands meets the
program's first line. One raised between that check and the controller's
execution of the `$X` (the socket and one poll of the controller,
milliseconds) is cleared with it; the program then moves dark until a press
arms it.
Outside a package's claim the run's keep is refused on any alarmed
machine (the controller port's `sender out` takes only an idle one), so a
program with `unlock=1` is refused at its start there and its `$X` never goes
out: the unlock reaches the controller only under a package's claim. While
the X and Y motors are released the controller refuses that `$X`, and the job
ends at its first line.

While anything holds the machine (a log export aside), `POST /motion/jog`,
`/motion/release`, `/motion/energize`, `/motion/home`, and `/motion/tray` are refused in the
holder's name: a job's pauses are not the panel's to jog in. A package that
keeps the Grbl sender out is the one exception its own hold makes: the jogs
the extension host sends in its name pass.

The host test is `jobrun_test` (the program check and every offense with its
line number, a line of 251 characters refused and one of 250 with trailing
spaces taken, a program played as `job:<name>` with the lease held as a
sender, what is refused beside it, the runner's `M2`, its `$X` after its own
abort or a lost connection's reset while that alarm 3 stands (the stop shown
late in the read too), and not unwired, nor after a clean run, the
controller's alarm lock, alarm or reset, a run it answered no line of, a stop
the state did not show (at rest, another alarm, still connected, a controller
restarting inside the read, an alarm shown only once the socket was given
back), nor with another alarm, a home, release or energize, another session
or another controller since, nor with no state to read, a reset the
controller reports ending the run with no soft reset and in the controller's
words (its information lines left out), in either form of its banner, an arm
the controller ends failing at its alarm with its warning, a closed
connection's soft reset on a connection of its own, a connection turned away
at the accept failing with none, the window out held to half the ring and 32
lines, the controller's alarm ending a run, in its dark wait too, the abort and
its soft reset, a connected client's refusal with nothing sent, a run inside
a wizard's hold, the ready and done hooks of a started run, a program that
must light witnessed every tick, and the sender under it: an error that
stops a run at its line, a lit run's witnesses, the generator's pacing, the
witness rate against the ticks, the abort's soft reset, the Grbl socket
kept for a run and given back on every way out, an `ok` with no line of the
run's out not counted), `senderout_test` the keep itself (a busy sender
waited out, a busy machine refused, the keeper and a claim's end leaving
senders out while a run plays), and `curverec_test` the
recorder's run on it (the lease and the record in its name, the dose keys
overridden and restored, the abort route and a posted job refused, the
stop), and `jobpost_test` the `POST /job` reader (the form's parts reach the
runner's start, and a missing name, a `$` line with its line number, a
package's `G92` and a malformed boundary are refused with nothing
started, and a package's `M103` is taken with its `P` the tray's mode and
refused with the other mode or a mode that cannot be read);
`jobrun_test` reads each form of the words a package's program is refused,
and ends a package's run before an `M103` whose tray mode is no longer in
force goes out;
`tray_test` reads the tray's mode as a package's `M103` must state it. A package's job is
the reader's, and `tokens_test` holds the extension host's credential it
arrives with (written mode 0600, holding exactly the host's capabilities).
On the bench, the release acceptance tests `setup.focus` for the laser burn,
reading the kernel's LASER_ON count and the tube current from sysfs itself
beside the burn's own witnesses.

### The dose-curve recorder

The dose-curve recorder (`curverec.c`) measures the tube's own dose curve
from one panel press, with no new emission path. `POST /curve/record` starts
the ladder as a job of the [job runner](#the-job-runner)'s, so it is refused
while a Grbl sender is connected and while anything else holds the machine.
Once the machine is the recorder's, it saves
and clears `laser_floor_density` and `laser_dose_curve` (so the ladder
measures the raw response; both are restored on every end path), streams the
ladder (absolute from X0 Y0, one 100 mm line per rung, the operator's button
press starting the fire with every arm gate standing), and samples
`pic/hv_current` and `head/beam_detect_analog` at 25 Hz, segmenting on the
dark gaps when the ladder has played. It logs each rung's beam sensor rise.
A full-power rung that rises less than 100 counts as no output: the
recording fails with the notice that the beam sensor gave no output, the
curve in force stays, and the machine runs on it. `GET /curve/status` reports the state
(`idle`, `waiting`, `recording`, `done`, `failed`), the fitted density:light
points, and the ready `laser_dose_curve` value; `POST /curve/stop` ends or
aborts; `GET /curve/ladder.gcode` serves the exact job the recorder streams,
for inspection. The panel's Apply writes the fit through the ordinary
settings path. The dose model itself is on [grblHAL driver](grblhal-driver.md).

## Mode supervision

forgectrl owns the controller lifecycle: exactly one of the GRBL controller
or the cloud client runs at a time, spawned as a **direct child** of
forgectrl. The parent-child relationship carries the pulse-device fd under
the broker, and detects controller death the moment it happens: `SIGCHLD`
wakes the lifecycle thread, which safes the machine within milliseconds of
the exit. No runlevel starts the controllers' init scripts (the image
installs only their stop links, which take each controller down before
forgectrl at a halt or a reboot); they remain the manual emergency lever.

- `GET /mode` returns
  `{"mode":"grbl|cloud","controller":"running|stopped|standby|waiting|motion-fault|gated","pid":N,"motion":"verified|unverified|fault","stepper_fault":bool,"why":"..."}`.
  `why` names what holds the machine: the gate's reason beside a `gated`
  controller ([Setup and the gate](#setup-and-the-gate)),
  what is open beside a `waiting` one, and otherwise the probe's own words
  behind an `unverified` or `fault` verdict (empty when there is nothing to
  say). `stepper_fault` is true while a motion fault stands and the kernel
  reads `fault`, however the fault was found; the panel's Retry then starts
  the controller (`POST /mode` refuses a kernel in `fault`).
- `POST /mode?controller=grbl` or `=cloud` is the live switch: idle-gated
  (machine idle, no diagnostic), stops the active controller (SIGTERM to
  SIGKILL escalation on its process group), persists `controller_mode`,
  starts the other, and waits for its first job-state report to reach the
  cooling engine (a slow first report from the cloud client is logged, not
  fatal). A probe that ends in a motion fault ends the wait, and the switch
  answers the fault.
- `POST /controller/stop` and `POST /controller/start` are the manual
  emergency lever (the controller init scripts route here). Stop halts the
  active controller and HOLDS supervision suspended; it is deliberately
  **not** idle-gated, and the exit safing writes run as always. The lever
  writes the safing pair itself, then sends the controller its SIGTERM,
  and wakes the lifecycle thread, so the run in progress decelerates, FIRE
  is severed at the kernel and the controller's own stop begins the moment
  the lever lands, whatever the lifecycle thread is doing (a controller
  still before its exec is ended by the signal there: the stop signals are
  held across its fork and default in the child from its first instant);
  the lifecycle
  thread then escalates and reaps as at any stop. Beside an unmanaged
  controller (the daemon standing by) it answers 409 at once, the pair in
  (the run in progress stopped, the laser latched): its hold stands, and
  the lifecycle's takeover ends that controller once the machine is idle.
  A controller that has not exited 15 s after its signal answers 500 and
  the hold stands: the lifecycle ends it when it gets to it, and nothing
  starts until a start or a mode switch. Neither the standby's takeover
  nor a check's hand-back ends the lever's hold. An init script's stop
  writes the safing pair itself first, then asks the lever, so the run in
  progress is stopped and the laser latched whatever forgectrl answers and
  however long it takes to answer. A stop that forgectrl refuses (409, or
  any answer but 500) is reported, the pair in, never followed by a
  `pkill`, and the controller stays up. A program playing at that instant
  is stopped, which ends its job: a GRBL job as a stream fault
  (`ALARM:17`, [Faults](grblhal-driver.md#faults)), a cloud print
  canceled. A job that is
  not playing then (waiting for its button press, in a hold or a dwell, a
  paused print) is not ended: a stop does nothing
  at an idle kernel, the latch lock stands, and the job goes on at its
  next run with the laser off, until its controller next unlocks the
  latch itself (the GRBL controller at a re-arm after a hold past the
  window's grace) or the job ends; a cloud print armed when the stop lands
  (waiting for its press, in its warm-up, paused, or held for its feed or
  on a cooling hold) is canceled at its next look instead, by the kernel's
  count of stop requests ([How a job runs](cloud-mode.md#how-a-job-runs));
  one waiting for its press or warming up is canceled before any unlock,
  at the arm's look or at its run start.
  A park stopped short ends as a
  park. A backward run (a button pause's or a hold's) stopped short of its
  waypoint is a failed retrace: the cloud client cancels the print there,
  with no unlock, no resume and no park after it, so the script's lock
  stands. A stop that leaves a backward run whole (on the pause's or the
  hold's own stop ramp, late in a backward run, in the idle gaps between
  them and the unlock, or just before the pause or the hold, its ramp
  still playing) is seen by the kernel's count of stop requests: the
  client cancels the print the same way at its next look
  ([How a job runs](cloud-mode.md#how-a-job-runs) has what is left).
  With no forgectrl running, or one that does not answer, cannot
  be asked (the token unreadable) or answers 500, the script then sends
  its `pkill`: no signal from it comes without the pair before it. A
  forgectrl that took no hold (no answer, or not asked) counts that death
  unexpected and starts a fresh controller after its backoff, behind the
  enclosure check and, for the GRBL controller, the lens sweep. The
  script's own pair reaches a motion probe in flight (the probe after a
  daemon start, the Motion check's, or a motion fault's retry) before the
  lever does: a `cnc/stop` inside the probe's run start refuses the run, and the
  probe ends as a motion fault, which a start clears; and when the lever
  then does not land (no token, a refusal, no answer), a probe move cut
  short can read as no motion, which costs one 5 s rail-off rung before
  the next probe. The lever
  reaches a motion probe in flight too, its waits and its lens hunt
  included, and the lens sweep before a respawn: each ends between its
  steps with motion stopped, the probe's move unstarted when the lever
  lands before its run (the probe asks after its current settle, as a
  stop written to an idle kernel is lost), and stopped where it stands
  when the lever lands between that last look and the run (the probe asks
  again with every sample of its move, and writes its own `cnc/stop`),
  and the request returns once it is gone. A stop, or a check's takeover, that lands before the probe or
  the sweep has begun is followed by neither, and by no controller start;
  a check's probe under the stop's hold moves nothing. The daemon's own
  shutdown ends a probe or a sweep in flight the same way. A probe
  the lever cuts short decides nothing about the drivers: no rail-off rung
  follows it, and motion stays unverified. A setup check or a diagnostic
  that takes the machine hands back its own takeover and nothing else, so
  a stop made before or during it stands after it; a check that needs a
  controller of its own (the Motion check's loopback controller, a burn's,
  the Cloud header step's cloud client) refuses to start while the stop
  stands, and the burns and the Cloud header step while a motion fault
  does, each in those words (the Cloud header step only with cloud mode
  on: off, it is skipped). Start resumes supervision of the selected
  mode, and clears a motion fault (the retry). A bare `pkill` of a
  controller would just be safed and respawned seconds later.
- **Controller exit safing.** The supervisor safes the machine (`cnc/stop`,
  `cnc/laser_latch=1`) **before it signals a child to stop**, on **every**
  transition out of a running child (unexpected death, mode switch,
  diagnostics suspend, shutdown, the emergency lever), and again
  immediately after any SIGKILL escalation (a killed child runs no cleanup
  of its own). The pre-signal writes are what make the lever immediate:
  motion decelerates and FIRE is severed at the kernel the moment the stop
  is requested, whatever the controller then does with its SIGTERM (the
  GRBL controller treats a termination signal during motion as a `^X`:
  the latch relocked, the kernel's ramp, exit). Under the broker a child exit is
  not a final close of the pulse device, so these writes are the safing
  mechanism; both are harmless no-ops when the machine is already idle and
  latched. Each pair writes the latch lock first, which severs FIRE in
  every state of the kernel, then the stop. The safing writes are tried
  three times, 10 ms apart, before a failure is named, and the stop path
  repeats the pair once more after the signal. A stop the kernel refuses
  in its fault state (EPERM), where nothing plays and FIRE is parked
  already, is no failure: it is said at the informational level and not
  tried again. Every reap then writes `cnc/streaming` 0 right after the pair,
  never ahead of it, and so does the SIGKILL escalation after its own pair:
  the controller is gone and declares nothing again. The write takes down
  the live-feed declaration of a controller that died mid-stream, so the
  ring it left draining ends in `idle`, not in `underrun`, and the next
  holder does not start on a live feed it never declared
  ([Pulse feeder contract](pulse-feeder-contract.md#streaming)). Every reap
  then writes `head/safe`, after the pair: the measuring
  laser and the UV LED off, the lens driver disabled
  ([Kernel module](kernel-module.md#safe)); the head keeps its registers
  across a reset, so an emitter a controller left on would otherwise outlive
  it into the next boot. The daemon also writes it once at its start, before
  the motion probe and the lens sweep, for a controller nobody reaped (one
  that died with the last daemon); a daemon that finds an unmanaged
  controller at its start leaves that one's head alone, and writes it as
  the standby ends, before the probe and the sweep: as its takeover ends
  that controller, at the lifecycle's own retake once the machine is idle
  (the usual end) or at a mode switch, or at the mode switch itself when
  that controller has ended on its own. A head that did not probe has no
  `head/safe`: the daemon says so once, at notice level, and has nothing to
  make safe. Unexpected deaths additionally respawn with exponential backoff
  (1 s to a 30 s cap, reset after 60 s healthy). A respawn waits first for
  the GRBL controller's homing runner to be gone (a controller that dies
  during `$H` leaves it alive on the inherited fd; it is ended with SIGTERM,
  then SIGKILL after 5 s, the safing pair before each signal and once more
  after its end, so a homing move it queued stops whatever follows) and for
  the kernel to play nothing. An idle or
  disabled kernel lets the respawn go ahead; a disabled one (a disable
  written by hand since the probe passed) takes the probe's result with it,
  logged, and the probe that runs again enables the rail. After an oops the
  kernel lived on (the kernel's taint mask has `TAINT_DIE`), the module
  refuses every run until a restart while its state reads idle: forgectrl
  logs that once at the next spawn, and a motion probe the kernel refuses
  then names the restart, not the drivers' fault lines, since no Retry can
  clear it. A controller that outlives its SIGKILL for 5 s waits in the
  kernel, where no signal reaches it: that is logged once, and the kills
  and the safing pair go on every 5 s. The stop does not end until the
  controller does, so whatever asked for it (a mode switch, the operator's
  stop, the daemon's own shutdown) waits with it; a controller that never
leaves the kernel is ended only by a restart of the
  machine ends it. A kernel that reads `underrun`
  is acknowledged at once with `cnc/stop`, logged at notice level, and the
  respawn goes ahead in the same pass once the stop is taken. A stop the
  kernel refuses (a fault that landed after the read) holds the respawn,
  and the next pass reads the state again. A stepper fault ends the wait as a
  motion fault (below). A kernel still busy 10 s after the controller left
  is halted (`cnc/halt`) before the respawn, and the critical line names
  the state it read: `running`, or `unreadable`. An unexpected death also
  clears the engine's last report, so the hang dead-man does not count the
  silence of a controller that is already gone. A broker fd that cannot be
  locked, or a pulse device that cannot be opened, starts no controller: the
  supervisor tries again and says so once, rather than start a controller
  that opens the device itself.
- **Diagnostics takeover** rides the same machinery: suspend (controller
  down, mode unchanged) and resume. The controller that comes back is the
  selected mode's. The setup checks take the machine the same way. The
  hand-back ends the takeover alone: a stop lever pulled meanwhile, and a
  motion fault the check found or found standing, outlive it, so a failed
  Motion check leaves the machine with no controller until the operator
  retries, as at power-on.
- **forgectrl's stop ends its controller first.** The safing pair lands
  the moment the stop begins, from the stopping thread, before the
  listeners' join waits on any connection (the run in progress decelerates,
  FIRE is severed at the kernel); the same thread sends the controller its SIGTERM, nothing starts
  from then on, a probe or a sweep in flight ends between its steps, and
  the waits that would hold the stop (a mode switch's) end. The lifecycle
  thread finishes the stop the deliberate way, busy or idle (the pair
  again, SIGKILL 5 s after its own signal, and 5 s more), and ends only
  after the reap; then the broker closes and the cooling engine stops. One
  that does not get to the controller within 15 s is overtaken by the
  stopping thread's own stop. The stop's own bounds run one after another:
  a dark wizard's end (10 s), the connections' end (a snapshot's 15 s, an
  extension call's 60 s), a diagnostic's end (10 s) and the controller's
  (25 s, and 6 s more for a homing runner that outlived it), about a minute
  for these bounded waits; the joins of the lifecycle thread, of a posted
  program and of the cooling engine, and the cameras' close, have no bound
  of their own. Nothing
  moves and no controller starts before the daemon's HTTP listener is up,
  so a daemon that cannot start its listener leaves through the same stop
  having moved nothing. The init script's stop signals every process whose
  executable is the daemon's, so a child the daemon forked that is still
  before its exec (a controller, its output relay, a camera command, an
  extension host call, sshd's init script) ends there: every child starts
  with the stop signals at their default action. It then waits for the
  daemon to exit, up to 90 s, then kills it, and exits 1 if it is still
  there, so a restart's start never runs beside the old daemon. With an
  extension call in flight (60 s) the stop's bounds can add up to more
  than 90 s; a daemon killed there skips the cooling engine's last writes
  (the pump on, the TEC and the heater off) and the cameras' close, and
  its exit is the pulse device's last close, which makes the heat sources
  and the head safe and leaves the pump as last written (off under a
  quiet pump hold, until a daemon starts again)
  ([Kernel module](kernel-module.md)). The daemon starts with
  a fixed environment (the search path alone), and a controller inherits of
  it only the search path, the locale, the time zone and the daemon's port.
- **A controller dies with forgectrl.** Each controller is spawned with a
  parent-death signal (SIGKILL) tied to the lifecycle thread that forks it,
  which ends with the daemon; a child whose daemon is already gone before
  the signal is armed does not run. At a crash, or a stop killed before it
  got there, the signal finds a controller whatever it is doing, and its
  exit is the pulse device's last close, the kernel's dead man's switch,
  which halts the run, makes the heat sources and the head safe and locks
  the latch. A GRBL
  controller killed inside a settings write (a sender's `$` setting,
  written to its file a byte at a time with the checksum last) leaves a
  block whose checksum fails, and its next start restores every default
  and reports the failed read.
  The exception is a GRBL controller's homing runner, which the controller
  forks for a `$H` in a process group of its own: it holds the pulse device
  too and has no parent-death signal. forgectrl's stop ends it with its
  controller: the safing pair stops its move, and the controller's own
  stop ends its homing session (SIGTERM to the runner's group, SIGKILL 5 s
  later) before the controller exits. A runner that outlived its controller
  all the same (the controller killed at the end of its own 5 s while the
  runner still had its) is ended by the supervisor's stop once the
  controller is reaped, as before a respawn (SIGTERM, SIGKILL 5 s later),
  before the broker closes. After a crash, or a stop killed
  before it got there, it homes on (motion, the laser latched) to its own
  end or its deadline, and the device's last close is its exit. A
  supervisor that finds an unmanaged controller (one started by hand or by
  a legacy script, or a homing runner a crashed daemon's controller left
  behind) stands by and
  **retakes supervision automatically once the kernel plays nothing**: it
  stops the unmanaged controller by its signals (the safing pair before
  them and after them; no init script is asked, since its stop would ask
  forgectrl back), holds the pulse
  device, re-probes motion, and starts a supervised controller of the
  selected mode (a new process; the old one's inherited fd cannot be
  adopted). `POST /mode` remains the manual lever. An unmanaged
  controller holds no report secret, so the engine refuses its reports and
  publishes fire blocked until the takeover: it moves, and the laser does
  not fire.
- **Motion liveness gates the first spawn** of each broker session. The
  supervisor commands a small probe move through its own fd (+X first, then
  back; a cable lives at the end of left travel; laser latched, no axis
  masked, the run-current step settled before sampling) and verifies it
  physically happened via the head accelerometer. A dead verdict runs a
  rail-off recovery ladder (20, 25, 30 s; only a true power-off of a
  sufficient length recovers a wedged driver). If the ladder fails,
  controllers stay down and `/mode` reports `motion-fault` (retry via
  `POST /mode`, which the panel offers). Position counters advancing are never
  accepted as proof that the machine moved. What the probe reads, the
  thresholds it judges against, and why the drivers wedge are on
  [Motion hardware](../machine/motion-hardware.md#what-the-motion-witness-reads).
  Before its first rung the probe reads the kernel as the last holder left
  it: a program still playing (a controller that died mid-move) is waited
  for, up to 10 s, then halted and said so; an underrun is acknowledged
  (`cnc/stop`), since the enable is refused in it; a latched stepper fault
  is logged with its mask (`cnc/faults`), and the first rung's enable clears
  it once its lines have cleared, which is logged too. The ladder is for
  drivers that stop with no fault flagged: before each later rung the probe
  reads the state again, and a stepper fault there (the probe's own move
  can raise one) ends the probe at once as a motion fault naming the mask,
  with no rail-off and no enable; a state that cannot be read ends it the
  same way. The enable is written once and a refused one is never retried:
  at any rung, a kernel that refuses it (a fault line still asserted, a
  fault latched while the rail was off) ends the probe as a motion fault
  whose words name the state and the mask, with no further rail cycle. The
  enable gets none of the safing writes' retries, because an enable refused
  for a fault inside its own power-on has already taken the rail on and off
  ([Kernel module](kernel-module.md#enable)). A setup write the probe makes
  that does not land (the PIC refusing the run current, or the hold current
  after the move, an attribute that does not take its value), a pulse
  program or a run the kernel refuses, and a move that yields no
  accelerometer sample are motion faults too, named, with no rail cycle:
  each would make a live gantry read as dead. Only a
  missing head accelerometer skips the probe. The fans are not quieted for
  the probe: its thresholds sit twice away from what the bench reference
  reads with the fans at their idle duty.
- **A stepper fault and its way out.** The probe's enable is the only
  stepper-fault clear in GRBL mode (the GRBL controller writes `cnc/enable`
  only standalone, [Pulse-device ownership](#pulse-device-ownership)). A
  fault raised under a running controller leaves every move in alarm, and
  the way out is the Motion check
  ([Setup](../../usage/setup.md)), which runs over a stepper fault where every
  other check needs an idle machine: it takes the machine, its probe gives
  the fault its one enable and verifies the gantry, and the controller comes
  back once motion is verified. `POST /controller/start` does not reach a
  controller that is still alive: it neither stops it nor probes. A
  controller that exits over a stepper fault is not started into it: the
  supervisor holds the controllers down as a motion fault naming the mask
  (`stepper_fault` in `GET /mode`), with no halt. There, with no controller
  alive, `POST /controller/start` is the retry, and the panel's Retry
  sends it; `POST /mode` is idle-gated and refuses while the kernel reads
  `fault`. A stepper driver whose fault line stays asserted keeps the
  controllers down until the machine is restarted or power-cycled: the
  probe's one enable is refused over it, and nothing in the shipped
  firmware cycles the 40 V rail on a running machine to clear it. (An
  unload of the kernel module does take the rail off, over a fault too: it
  takes root with forgectrl stopped, and the bench drills that reload the
  module do it,
  [Kernel module](kernel-module.md#probe-bind-and-remove).) What the kernel
  does with a fault is on
  [Kernel module](kernel-module.md): a [`disable`](kernel-module.md#disable)
  changes nothing in one, whoever writes it, and an
  [`enable`](kernel-module.md#enable) refused for a fault inside its own
  power-on powers the steppers off again, which the operator's Retry then
  recovers. A restart is a way out because the rail and the drivers start
  again from off: every boot takes the 40 V rail off until the probe's
  enable and holds the drivers in reset until then
  ([`enable`](kernel-module.md#enable)), and the module reads the fault
  lines again when it loads. That a rail power-off, or the reset, clears
  the DRV8825's fault latch is from its datasheet, and is not verified on
  the bench reference. Under a
  motor release the probe is skipped, so a controller starts over a
  stepper fault the kernel holds, its moves refused, until the Motion
  check after `$ME`.
- **The gate waits for the enclosure.** The enclosure check runs before
  every spawn, respawns included: no controller starts while a lid or the
  interlock is open, or while the switch device cannot be read (fail
  closed), and the probe, once per broker hold, runs behind the same check.
  The supervisor then starts no
  controller: `/mode` reports `controller: waiting` with `why` naming what
  is open, the panel's Status tab shows a banner, the button blinks amber,
  and the log carries one line. The loop looks again five times a second,
  so the probe runs the moment the enclosure closes, the lens takes its
  reference, and the controller starts. A `POST /mode` made while the
  enclosure is open stores the mode and returns at once with the `waiting`
  state. The probe also reads the enclosure with every sample of its move:
  a lid or the interlock opening under the move, or switches that stop
  answering, stop it (`cnc/stop`), and the probe waits and runs again; the
  enclosure is read once more just before the run, so one that opened
  during the current settle starts no move. The stopped move leaves the
  head where the stop caught it, at most 15 mm toward +X of its start, and
  the next probe goes +X first from there; a move the stop lever stops
  under it does the same, and counts the same. Only a move that runs whole,
  out and back, ends that walk: a probe that moves nothing (the enclosure
  open before its move, a busy kernel, the lever before its move) leaves
  the count as it was. The third stopped move with no whole move between is
  a motion fault ("the probe's move was stopped 3 times"), so one episode
  leaves the head at most 45 mm toward +X of where it began; a retry after
  the fault starts a fresh count, the operator's choice. The lens hunt
  behind a passed probe waits for an open enclosure the same way, before it
  starts and between any two of its steps. A probe the machine cannot run for
  another reason (no head accelerometer) still lets the controller start,
  with `motion: unverified` and the reason in `why`.
- **A motor release is not ended from here.** While the GRBL controller's
  release marker stands (`motors.released` in the run directory,
  [Homing](homing.md#the-motor-release)), the supervisor does not run the
  probe, which would energize X and move the gantry under the operator's
  hands: it writes nothing to the rail or to X and Y, reports
  `motion: unverified` with the reason, and starts the controller, which
  takes the release over. A kernel it finds `disabled` (a module load, a
  drill's `cnc/disable`) stays disabled, since a rail power-up that no
  probe follows could leave the drivers wedged unseen: the controller's
  runs are refused in it (ALARM:17; no run starts, so nothing fires), and
  the log says that the Motion check is needed after `$ME`. The lens sweep
  before that controller still
  runs: the release leaves the lens motor at its hold current, the sweep
  steps Z alone, and it waits for the lid and the interlock to close like
  every start. `POST /mode` to `cloud` is refused while the marker stands,
  because cloud homing moves the head. The probe and that switch are the
  only two things the daemon originates that energize X or Y.
- **`FIRE`, `CRASH`, `EMISSION` and a coolant short end the controller.** On a lid IR fire signal,
  a head crash signal or laser emission with no armed window the cooling engine, after its own kernel writes, asks
  the supervisor to stop the controller the deliberate way (the safing pair
  before SIGTERM) and start it again at once
  ([Cooling engine](cooling-engine.md#the-fire-watch)). A coolant
  sensor's short in a run (`SENSOR`'s fail tier) does the same.
  `AIRFLOW` and `CRITICAL` take the same kernel writes and leave the
  controller running
  ([The engine's latch hold](cooling-engine.md#the-engines-latch-hold)).
- **The lens takes its reference behind the probe**, in the same window and
  before any controller exists: full steps at the drive current, away from
  the hall sensor until it releases and back until it trips, which leaves the
  carriage standing on the rising edge. The controller reads the focal height
  of that edge from `lens_hall_edge_z_mm` and references Z at its start
  ([Homing](homing.md#the-lens-reference-at-every-start)). A sweep that runs
  out its bound is a hard fault, not a fallback, and gates the spawn exactly
  as a dead gantry does: a wedged lens motor, a jammed carriage, or a dead
  sensor would leave every focal height a guess. The bound is the cloud
  client's, the same on every head
  ([Homing](homing.md#homing-in-cloud-mode)); a dead sensor can step the
  lens into a stop within it. The setup checks' own lens reference keeps
  its own bound.
- **The reference lasts until a controller runs.** A controller moves the
  lens (a sender's Z, a camera home's park, a cloud session's own homing),
  so every controller exit drops the reference marker, and before the next
  GRBL controller starts the supervisor sweeps the lens onto its edge again:
  behind the enclosure check, with no controller alive, any homing runner
  gone, and the kernel idle. Every respawn, restart, mode switch back to
  GRBL, settings restart, diagnostic and setup check therefore costs one
  sweep, a few seconds on a healthy head. A sweep there that cannot find the
  edge starts the controller with Z unreferenced (Z moves refused) rather
  than holding it down, since the lens is then declared nowhere, and no
  later start in the broker hold sweeps again (a sensor stuck clear would
  drive the carriage onto its stop each time) until a hunt finds the edge:
  a setup check's, a burn's, or the next hold's probe. A kernel that is not
  idle skips the sweep, with Z unreferenced the same way. A lid or the
  interlock opened during it, or switches that stop answering, end it
  between two steps and hold the spawn until they read closed; the stop
  lever, a check's takeover and the daemon's shutdown end it the same way
  and hold the spawn. A standing motor release does not skip it. The cloud
  client homes the lens itself and gets no sweep.

Switching modes is a live operation from the panel's Status tab, allowed
only when the machine is idle. The two modes side by side are on
[ForgeFIRM](index.md); the operator's view is on
[Modes](../../usage/modes.md).

## The machine lease

Diagnostics, the setup wizards, update jobs, the job runner, and the log
export each know whether they themselves are running. The lease is where
each of them asks about all the others. Whoever runs takes it; whoever wants
to start while another holds it is refused with 409, and the refusal names
the holder: `a diagnostic (aa-offset-calibrate) holds the machine`. The routes that
must not act under a holder ask it too.

An owner is a short name, `<what>:<which>`. A hold is one of five kinds:

| Owner | Kind | Taken by |
|---|---|---|
| `diag:<tool>` | `hardware` | A diagnostic: it stops the controller and drives the thermal hardware itself |
| `wizard:<id>` | `hardware` | A setup wizard, for as long as its check runs |
| `recorder` | `sender` | The dose-curve recorder, which is the Grbl sender for its own ladder |
| `job:<name>` | `sender` | The [job runner](#the-job-runner), for a posted program (`job:<name>`) or a laser burn (`job:<wizard id>`, under the wizard) |
| `update:<job>` | `system` | An update job: `download`, `apply`, `restore`, `factory-return` |
| `logs.export` | `export` | A log export, from its staging to the end of the download. It only reads the machine at rest |
| `ext:<id>` | `extension` | An extension package, for as long as it keeps the Grbl sender out ([A package keeps the Grbl sender out](extensions.md#a-package-keeps-the-grbl-sender-out)). The jogs and the job its service sends through the host pass it; its page's, which go under the panel's session, do not |

What asks the lease, and which holders refuse it:

| Request | Refused while |
|---|---|
| A diagnostic, a wizard, a recording, a posted job, an update job, a log export | Anybody else holds it |
| `POST /mode`, `POST /boot`, `POST /system/reboot`, `POST /system/reset`, `POST /update/upload`, `POST /restore/factory-return` | Anybody holds it |
| `POST /settings`, `POST /controller/start`, `POST /cool/quiet`, `POST /motion/jog`, `/motion/release`, `/motion/energize`, `/motion/home`, `/motion/tray` | Anybody but a log export holds it. An export only reads, and a settings write does not disturb it; an update job locks the controls like a diagnostic does |

**One owner may run under a holder.** The cooling wizards run a diagnostic
inside their own hold, and the laser burns a job: the inner owner names the
wizard it runs under, the lease lets it in under that holder and no other,
and it releases before the wizard does. A diagnostic started from the
diagnostics route while a cooling wizard holds the machine goes in under
that wizard the same way, refused only when an owner already runs under
the wizard (the lease holds two at most). A release takes the named owner
out at whichever level it holds: an outer owner that ends first (a
package's claim on the sender ended while that package's own job runs
under it, a wizard that ends while its diagnostic still runs) leaves the
inner one holding the machine alone until it ends, and letting the sender
back in does not end the job. The cloud wizard switches the controller mode inside its own
hold, which the mode switch allows for the holder and nobody else.

**What the lease does not hold, it still reports.** A Grbl sender holds TCP
23 outside any grant and cannot be revoked, and the X and Y motors may be
released; an operator asking why something will not start is asking about
these too. A `sender` hold is refused while a sender is connected; an
`extension` hold disconnects the sender instead, and is refused unless the
machine is idle and the sender quiet. `/status` carries:

```json
"lease": {
  "holder": {"owner": "diag:aa-offset-calibrate", "kind": "hardware", "for_s": 41,
             "words": "a diagnostic (aa-offset-calibrate)"},
  "observed": {"sender": false, "motors_released": false}
}
```

`holder` is `null` when the machine is nobody's, and `under` is present only
for an owner that runs under another. The event stream reports a change of
holder as `lease.changed`. The panel locks its controls, and says who has the
machine, under every holder but a log export.

**There is no timeout.** Every owner is a thread of the daemon, and each of
its exit paths releases. Revoking a hold would not stop the thread that has
the hardware, so a timeout would only make the lease say something untrue.

Each activity keeps its own idle check (`cnc/state`), which is about the
kernel and not about ownership: a wizard that has stopped the controller
leaves the kernel idle, which is exactly the case the lease exists for.

Host tests: `lease_test` (one holder and its refusal, an owner under a
holder and under no other, a release by the owner at either level with an
outer one that ends first leaving the inner one alone, the sender
kind beside a connected client, the `/status` document, sixteen threads
asking at once with one winner) and `super_test` case K (a mode switch refused
by a holder, allowed for the holder itself, refused for a caller that names
a hold it does not have). `tests/host_lease.sh` runs the lease against the
daemon on a host: the switches check held at its first edge, six requests
refused in its name, and `lease.changed` with the take before the free;
and a setup check and an update job each giving the lease back before
it reads ended, so a start in the gap after (held open by the test hook
`GF_RUN_END_GAP_MS`) finds it free, the same when its worker thread
cannot be started (the test hook `GF_THREAD_FAIL_FILE` fails one thread
start, and the failed start is refused).

## Pulse-device ownership

`/dev/glowforge` semantics (kernel details on
[Pulse feeder contract](pulse-feeder-contract.md)): the device is
**exclusive-open** (a second open fails EBUSY), the `flock` on it arms the
kernel dead-man (**final close of the open file description** mid-program =
emergency stop), and the final close locks the laser latch. The open itself has
no rail side effect; the 40 V rail moves only on `cnc/enable` and
`cnc/disable` writes. A client that disables and re-enables the rail around
its own open cycles it on every handover, and a fast off-on bounce can leave
the supply folded back (counters run, motors dead), which is why a
standalone GRBL takeover never cycles the rail (one that finds it off waits
out `rail_settle_s` before it powers it) and why the broker exists.

**The broker.** The forgectrl supervisor opens the device once (lazily, at
the first managed spawn) and holds it for its lifetime, flock'd. Every
controller it spawns inherits the fd, named by **`GF_PULSE_FD`** in the
child environment; exclusive-open then *enforces* that nothing else can open
the device. The GRBL `$H` homing handover needs no socket passing: the
driver forks the homing runner, so the same fd and environment flow down a
second generation. Writers write the pulse ring **directly** through the
inherited fd; the real-time feed path is never proxied.

- A writer that sees `GF_PULSE_FD` must **never close** that fd, never
  self-open the device, and skip its takeover rail settle (the device, and
  the rail's state, is continuous across handovers). The flock re-lock on
  the shared description is a harmless no-op.
- **Exactly one writer.** The supervisor runs exactly one controller and
  safes the machine before any respawn. Handovers happen only with the
  kernel idle (the driver's suspend gate).
- **Dead-man, re-plumbed.** A writer crash does not produce a final close,
  so the kernel dead-man does not fire on it. The supervisor is the dead-man
  for its writers (`cnc/stop` and `cnc/laser_latch=1` on every transition
  out of a running child, and again after a SIGKILL), and the cooling engine
  is the dead-man for *hangs*: a reporter silent past 5 s with the window
  armed or the kernel still running gets `cnc/stop` and the engine's own
  latch lock ([Cooling engine](cooling-engine.md#job-state-reports),
  [the engine's latch hold](cooling-engine.md#the-engines-latch-hold)). A controller the
  supervisor stops on purpose is a death, not a hang: the supervisor clears the
  engine's last report at the stop, so the liveness probe it runs next, the one
  program that plays with no controller alive, is not counted as a silent one.
  The broker fd is
  opened `O_CLOEXEC` and only the controller spawn clears the flag, so
  helper children (curl, fwup, media-ctl, ...) can never hold the device
  open past an exec and defeat the final-close backstop. Below that remain
  the kernel's own backstops (end-of-data forces the lines low; underrun
  faults; every fresh open starts with the flock dead-man disarmed) and the
  hardware AND-gate, the actual safety boundary. forgectrl dying with no
  writer alive closes the description and trips the kernel dead-man; dying
  while a writer runs takes the writer with it (its parent-death signal), so
  the writer's exit is the final close: the kernel backstop either way. A
  homing runner, the controller's own child, keeps its copy until it exits.
- **Rail policy.** `cnc/enable` and `cnc/disable` are forgectrl's writes
  (the liveness ladder, diagnostics under its takeover rules). The ladder's
  off periods are its own (5, 15 and 30 s); `rail_settle_s` is the GRBL
  controller's, a bench setting observed only on a standalone takeover that
  finds the rail off, and forgectrl does
  not read it (the panel labels the field so). **The rail stays up while
  the machine is on; there is no idle-rail-off policy.** The stepper drivers
  can come out of any power-up unserviceable, so each cycle is a fresh
  gamble and the cheapest policy is not to cycle. With a brokered fd in play
  no client cycles the rail: no client drops it on a handback or a takeover,
  takeover settles are skipped because the rail never went down (an
  emergency halt may still disable it deliberately), and the GRBL controller
  writes `cnc/enable` at init and at homing resume only when it runs
  standalone, on a device it opened itself (listed in the ownership table
  below). The cloud client, `gfcloud.py`, writes `cnc/enable` once at its
  start, on the brokered fd and standalone alike, and logs a stepper fault
  that write clears, with its lines. That write is not a rail cycle: it is
  never paired with a `cnc/disable`, and on a device already enabled it
  changes nothing ([Kernel module](kernel-module.md#enable)). A cloud client
  writes `cnc/disable` at its shutdown only when it runs standalone. The
  `gfhome.py` homing runner writes no `cnc/enable` on the brokered fd: it
  starts only from an idle kernel ([Homing](homing.md#the-homing-session)).

### Watchdog scope

The i.MX6 hardware watchdog is a boot/system watchdog, not a laser-safety
watchdog. Nothing ties `/dev/watchdog` to controller liveness, motion
liveness, or the armed state, and it must not be mistaken for a beam stop (a
boot-enabled watchdog that userspace never opens is fed by the kernel
indefinitely; see
[Boot and storage](../machine/boot-and-storage.md#the-emmc)). The fast
beam-stop path on a feeder stall is the ring-drain chain
([Pulse feeder contract](pulse-feeder-contract.md#fast-beam-stop-on-a-feeder-stall)),
and the residual that chain leaves in cloud mode is covered by the cooling
engine's hung-controller dead-man.

## The wireless region

`wifi_country` is applied with `iw reg reload` followed by `iw reg set` at
daemon startup and on every change, and the same pass pins `wlan0 power_save
off` (a mains-powered machine gains only latency and dropouts from power save).

The reload matters: `cfg80211` is built as a module so it loads after the root
filesystem is mounted and finds the regulatory database directly. With the
database loaded and no user hint, it follows the country the access point
advertises in its 802.11d information element, and a user-set region overrides
that.

**The startup pass hints a region only when one is set.** Hinting the world
region `00` into a kernel that is already in its default world domain makes
`cfg80211` intersect world with world and report the alias `country 98`:
identical rules, a confusing label. `00` is hinted only to revert a live
region change.

## Clocks

At boot the wall clock is the later of the board's clock and the time the
last clean shutdown saved, and after a power loss it can be behind until
NTP's first correction steps it (`ntp.conf` carries `tinker panic 0` so it
may; what is known of the board's clock is on
[Image and BSP](image-and-bsp.md#the-read-only-root-filesystem)).
Every job, timeout, deadline, and freshness comparison in this stack is on
`CLOCK_MONOTONIC`: the verdict `ts_mono` and its 2 s freshness, the report
cadences, the button wait and disarm grace, the dead-man silences, the
supervisor's stop deadlines and respawn backoff, the liveness ladder.
Wall-clock time (`time()`, `CLOCK_REALTIME`) is for display and log stamps
only. **Never put a safety, job, or timeout decision on the wall clock.**

## Hardware ownership

Single-writer rule: each attribute group has exactly one writing process per
mode. Readers are unrestricted. This table is normative.

| Hardware | GRBL mode | Cloud mode | Diagnostics |
|---|---|---|---|
| `thermal/*` fans, pump, TEC, heater; `head/air_assist_pwm`; `head/purge_air` | forgectrl engine; the heater also the engine's coolant flow watch, when an owner turns it on and the engine does not need the heater ([Cooling engine](cooling-engine.md#coolant-flow)) (plus the controller's stale-verdict fallback for the fans) | forgectrl engine and its flow watch, the same way (plus fallback) | forgectrl runner, through the engine's guarded diag writes (take/release; fire blocked) |
| `cnc/*` motion, `/dev/glowforge` ring | GRBL controller, through the brokered fd | cloud client, through the brokered fd | none (controller suspended) |
| `cnc/enable`, `cnc/disable` (40 V rail) | forgectrl (a standalone controller, no broker, enables at init; rail policy above) | forgectrl (the cloud client enables once at its start; rail policy above) | forgectrl |
| `cnc/laser_latch` | GRBL controller (locked by forgectrl across handovers and on writer death; a camera home's runner locks it as its first write, and never unlocks it) | cloud client (same) | none |
| `cnc/laser_latch_cooling` | forgectrl engine | forgectrl engine | none (the engine's hold stands as the diagnostic found it) |
| Button LEDs (`/sys/class/leds/button_led_*`) | forgectrl (`led.c`, the one writer; the controller's indication chooses the light) | forgectrl (same) | forgectrl |
| Head emitters (`head/measure_laser`, `head/uv_led`; `head/white_led` for its off writes only) | the camera-home runner: all three off at its start and in its shutdown, the measuring laser lit from HCil for a head image and all three off on every exit of it and after every action; forgectrl: `head/safe` (the measuring laser and the UV LED off) at every reap, at its own start, and as a standby ends ([Mode supervision](#mode-supervision), [Kernel module](kernel-module.md#safe)) | the cloud client: the same; forgectrl: the same | none |
| Head and lid illumination (camera lamps) | forgectrl (`lamp` on snapshot, the cloud clients' only capture path); the lid lamp's idle level is the `lid_lamp_idle` setting (0 to 255, default 240, the level the cloud client's `LLvl` 132 shows through the LED trigger), asserted at daemon start, on a settings change, and at every controller spawn | the cloud client drives the lid lamp while it runs (its `LLvl`); forgectrl re-asserts the idle level at the next spawn | forgectrl |
| Cameras (V4L2, MIPI mux) | forgectrl; the lid camera only with the lid closed, the head camera with the lid open for a local viewer only ([privacy gate](video-pipeline.md#the-privacy-gate)) | forgectrl, same gate | forgectrl, same gate |
| `/data/forgefirm/forgefirm.conf` settings | read (re-read per `$H` and run start) | read | read; forgectrl writes (409 while busy) |
| `/run/grblhal.homed` anchor | GRBL controller writes | none | none |
| `/run/forgefirm/cooling.state` | forgectrl writes, controllers read | forgectrl writes, controllers read | forgectrl writes |
| `/data/log/forgefirm/**` log files | rsyslog writes; every process emits to `/dev/log` only | same | same |

On a kernel dead-man trip (and on module removal) the kernel itself
de-energizes the heat sources, the loop heater and the TEC, and touches
nothing else: the pump, the exhaust and intake fans, and the head airflow
stay with the engine, which keeps circulation and airflow running over a hot
tube. A heater that forgectrl stops writing goes off on its own at the end
of the kernel's lease ([Kernel module](kernel-module.md#heater_pwm)).

Diagnostics ownership: forgectrl stops the motion controller, writes the
marker file `/run/forgefirm-diag.active`, and recovers on the next start. The
method is on [the cooling engine](cooling-engine.md#diagnostics);
the operator's tools are on [Diagnostics](../../usage/diagnostics.md).

## Verification status

The contract is checked against the device tree (`glowforge.dts` gpio-keys
node), the kernel pages, and a live-board spot-check:

- Attribute inventory: every attribute named in this contract exists under
  `/sys/glowforge/{cnc,head,pic,thermal}`.
- hwmon: `hwmon0` is `imx_thermal_zone` (the CPU die) and `hwmon1` is
  `lm75b`, which is why the chassis sensor is resolved by name, never by
  index ([Sensors](../machine/sensors.md)).
- Switch bits 0 to 3, 5, and 6 are verified against physical state; bits 4
  and 7 are characterized from live readings (see the switch section).
- Sensor conversions are verified against live raws: the coolant beta-3380
  output matches the `/status` values; `tec_temp` reads as
  [Sensors](../machine/sensors.md#power-supply-and-tec-temperatures-picpwr_temp-pictec_temp)
  describes; the tach periods produce plausible RPM in all three
  unit and pole variants. `pwr_temp` stays a raw count by decision: its
  heatsink cannot be reached with a thermometer while the machine runs, so
  the conversion is not verified, and it is never published as degrees.
- The gates: the coolant ceiling, the floor, the warm-up gate and the
  critical line trip with the reading past them and turn off by value; a
  fan floor no fan meets trips after the grace and three ticks, and a
  floor of zero is off; with one intake fan set, intake 2 is published not
  fitted and never judged while intake 1 still trips: `cool_engine_test`,
  with the settings' cross-checks in `cool_gate_test`, host tests in
  forgectrl's CI. On the bench, a hunt with its fans off is measured and
  not judged (`cloud.mode-switch`), and the header's limits reach the
  engine on a live print (`cloud.pause-resume`): acceptance catalog tests
  ([Acceptance](../../developers/acceptance.md)).

The channels and the ownership rules are drilled on hardware, operator
present:

- **Cooling channels.** The idle, run, and cooldown postures hit the exact
  factory duties; a silent controller blocks fire immediately and stands
  down through smoke; an engine killed mid-flood leaves the run fans held,
  the heater dropped by the client, and the sender warned, with the posture
  rebuilt from level-triggered reports within about 2 s of restart;
  over-temp hold and auto-resume inside a running cycle.
- **Armed windows.** The fallback rewrites the run duties when the verdict
  goes stale while armed; a controller killed mid-fire drops FIRE with the
  kernel ring's in-flight bytes (tens to about 170 ms, always riding real
  motion) and the supervisor relocks the latch in the same window.
- **Supervision and broker.** Live mode switches both ways, crash respawn
  after safing, diagnostics suspend and resume returning the selected mode,
  and `$H` homing handovers with no device open or close and no rail
  movement.
- **Cloud mode** runs the full stack as an engine client over a multi-hour
  signed-in session, including reconnects and clean stops.

Each of those drills was run on the bench reference with the operator
present; the acceptance catalog carries the ones that are repeatable
([Acceptance](../../developers/acceptance.md)).
