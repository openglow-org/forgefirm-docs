---
title: The controller port
---

# The controller port

The Grbl socket is one session: a second sender takes it only from an idle one. The
controller port is the second channel beside it, the way the machine daemon
jogs the head and reads the controller's state while the Grbl sender stays
connected. It carries no program and no laser command, and it never becomes
the sender.

- The routes that reach it, and who may call them, are on
  [forgectrl](forgectrl.md#http-api).
- The motor release and the manual home it carries are on
  [Homing](homing.md#the-motor-release).

## The socket

`/run/forgefirm/grbl.ctl` is a Unix stream socket the GRBL controller creates
at start, mode 0600, so root alone can open it. It is served from the
protocol thread's own poll set: the port adds no thread and no lock to the
controller.

It takes **one client**, and forgectrl is that client. A second connection
is refused and never displaces the first. A client that closes and connects
again at once is served: the controller looks for the old connection's
hang-up before it judges the new one.

**The client is the jog's dead-man.** When the client's connection closes,
a port jog in progress is canceled. forgectrl therefore holds one connection
for as long as the controller lives, and connects again after a controller
restart. Its cancel uses that: a cancel that finds another request waiting
on the port cuts the connection instead of queuing behind it, and the
request it cut is not sent again.

**Every new connection of forgectrl's begins with a fence.** The status of a
line the port injected goes to whichever client holds the port when the line
ends, so a request forgectrl gave up on (no answer within 6 s) can answer on
its next connection. Such an answer is never the state's JSON, which is
answered at once and never injected, so forgectrl sends `state` first on a
new connection and drops every line before its JSON; only then does its
request go out. A reply longer than the caller's buffer, and a `state` reply
that is not one whole JSON object, are no answer.

## Requests and replies

A request is one line, and so is its reply. The port reads nothing more
while a line it injected waits for its status, so replies keep the order of
the requests. A reply goes to the client that asked: a client that hangs up
while its line waits gets none, a client that connects meanwhile gets none
of it, and a jog the gone client asked for is canceled as it starts.

| Request | Reply | What it does |
|---|---|---|
| `state` | One JSON object | `state` (the Grbl state name), `sender` (a Grbl sender is connected), `port_jog` (the jog in progress is the port's), `released` (the X and Y motors are released), `mpos` (machine position, mm), `homed` (the homed-axes mask), `envelope_open` (the bed check's envelope is open), `mcode` (the M-code a job waits at, `{"seq", "code", "words"}`, or `null`), `sender_out` (senders from the network are kept out), `tray` (the crumb tray's mode, `in` or `out`) |
| `jog <words>` | `ok`, `error:<n>`, or `busy:<why>` | Runs `$J=<words>`. `<words>` is held to the characters a jog needs (capital letters, digits, `.`, `-`, `+`, and spaces); anything else answers `error:invalid`. Refused while the laser's armed window is open or an arm waits (`busy:armed`) |
| `cancel` | `ok` | Cancels a port jog in progress. It does nothing to a sender's own jog |
| `release` | `ok`, `error:<n>`, or `busy:<why>` | `$MD`: releases the X and Y motors. Like `energize` and `home`, it takes a jog's sender checks (`busy:sender`), and is refused while a job waits at a package's M-code (`busy:mcode`) |
| `energize` | `ok`, `error:<n>`, or `busy:<why>` | `$ME`: energizes them, and ends a manual home's release in the home |
| `home` | `ok`, `error:<n>`, `error:mode`, or `busy:<why>` | `$H`, only while `homing_mode = manual`, where it releases the motors for the home, or with them released (or with `manual_home_release` off) declares it: that moves nothing, or only the jog to the origin a manual home offset asks for, and answers once the head has stopped. Under every other method it answers `error:mode`: a homing session is a Grbl sender's to start |
| `envelope open\|apply` | `ok`, `error:homed`, or `busy:state` | The Setup page's bed check: `open` sets X's and Y's far edges to the axis travel plus 30 mm, and `apply` sets them from `envelope_x_mm` and `envelope_y_mm` again, without a home ([Homing](homing.md#the-far-edges)). Both need X and Y homed (`error:homed`), and the machine Idle with no armed window (`busy:state`). `open` also takes a jog's sender checks (`busy:sender`) |
| `tray in\|out` | `ok`, `error:saved`, `error:invalid`, or `busy:<why>` | Runs `M103 P0` or `M103 P1`, the crumb tray's mode ([The grblHAL driver](grblhal-driver.md#the-crumb-tray)), which moves nothing, and answers once the Z frame has changed. Needs Idle (`busy:state`), takes a jog's sender checks (`busy:sender`), and is refused while a job waits at a package's M-code (`busy:mcode`). `error:saved` means the mode could not be saved, and did not change |
| `mcodes <list>` | `ok` or `error:invalid` | The M-codes packages answer now: `-` for none, or numbers from 160 to 179, each once, comma separated. A list with any other form leaves the table as it was ([A package's M-code](extensions.md#a-packages-m-code)) |
| `mcode_result <seq> ok\|fail [<words>]` | `ok`, `error:stale`, or `error:invalid` | The answer to the M-code `state` names under `seq`. The words are printable, with no brackets, at most 96 bytes; they go to the Grbl sender in a `[MSG:]`. An answer under another `seq`, or a second one, is stale |
| `sender out` | `ok`, `busy:state`, or `busy:sender` | Disconnects the Grbl sender and keeps every sender from the network out, only on an idle machine ([below](#keeping-the-sender-out)) |
| `sender in` | `ok` | Lets clients from the network connect again |

`error:<n>` is the core's own status for the injected line (`error:15` for a
lens jog past its range, or a jog that does not bring a head outside the
bed back inside on that axis, `error:9` in an
alarm; an X or Y jog past the bed after a home stops at its edge, as the
[driver](grblhal-driver.md) says). `error:aborted` means the
controller was reset before the line's status came back. The `busy` reasons:

| Reply | Meaning |
|---|---|
| `busy:released` | The X and Y motors are released. The core would refuse the jog as well (the release holds the alarm state); this reply says why |
| `busy:state` | A jog needs Idle, or a port jog already in progress. `release`, `energize`, and `home` need Idle or Alarm; `tray` needs Idle |
| `busy:armed` | The laser's armed window is open, or an arm waits for the press or the cooling engine's acknowledgment: a job can sit at Idle there (a dwell, a stalled sender, the grace after its last move), and its next cut would start where a jog left the head. For a jog |
| `busy:sender` | The Grbl sender sent a line with something in it within the last 0.3 s, has such a line waiting, is in the middle of one, or has one running (a dwell, a button wait, an M-code wait). For a jog, `release`, `energize`, `home`, `tray`, and `envelope open`. For `sender out`: the sender is in the middle of a line, has one waiting or not yet answered, or sent one within the last 2 s |
| `busy:mcode` | A job waits at an M-code a package answers: it is Idle there, and it is still the job. For a jog, `release`, `energize`, `home`, and `tray` |

Every port jog puts `[MSG:Panel jog]` on the Grbl sender's console, and
`$MD`, `$ME`, and `$H` report there as they do when the client sends them.

## Three operation sets

`state`, `jog`, and `cancel` are the **package set**: what the panel's Jog
card, a scoped token, or any other client of forgectrl's motion routes can
reach.
`release`, `energize`, `home`, `envelope`, and `tray` are the **panel set**: they
belong to the operator's own control panel and to nothing else.
`mcodes`, `mcode_result`, and `sender` are the **daemon set**: forgectrl's
own M-code relay and its keep-out manager say them, and no route reaches
them.

The port itself does not tell the sets apart, since it has one client.
forgectrl does, in one place (`grblport.c`): each route names the set it
speaks for, and an operation outside that set is refused before anything is
written to the socket. An argument that carries a line break is refused the
same way, because it would be a second request that had passed no check.

## Why the only motion is a jog

Under an open armed window, with `M3` modal and `S` above zero, an injected
`G1` would fire. A jog cannot, on two counts: the core plans a laser jog at
zero power, and the stream engine masks FIRE for as long as the core is
jogging ([The grblHAL driver](grblhal-driver.md)). So the port's only motion
line begins with `$J=`, and `G0`,
`G1`, `G2`, `G3`, `S`, `M3`, and `M4` are not in any set. The one g-code
line it forms besides is `tray`'s `M103 P0` or `P1`, which moves nothing and
carries no laser word.

## The sender goes first

A port operation is never a sender change, and it never takes the machine
from the Grbl sender, with one exception, `sender out`
([Keeping the sender out](#keeping-the-sender-out)):

- A port jog is refused while the sender is active (`busy:sender`).
- The first byte of a line from the sender that arrives while a port jog
  runs cancels the jog. A status poll (`?`) and the other realtime characters
  are not a line: they are served as always and cancel nothing.
- **An empty line is not the sender speaking either.** Some Grbl senders
  poll `?` with an end of line behind it, on a timer. The `?` never reaches
  the input ring; the end of line does, as an empty line, which the core
  answers `ok` in every state. It does not refuse a port jog, it does not
  cancel one, and it passes the hold: it is answered during a port jog as at
  any other time, so the sender's `ok` count never lags. A port line that
  finds only such empty lines in the ring waits (at most 0.1 s) for the core
  to read them instead of answering `busy:sender`.
- A sender's line with something in it waits, unread, until the core is idle
  again, and then runs: the sender sees a short delay and its own `ok`, never
  the `error:9` a line draws during a jog.
- The cancel is the core's motion-cancel flag, not the jog-cancel command.
  The core answers that command by flushing its input ring, which would
  discard the sender's waiting line without a status.
- A sender's own jog is untouched: the port neither cancels it nor chains
  onto it.
- **An open envelope is the port's jogs' alone.** While the bed check's
  envelope is open, the sender's lines wait as they do during a port jog,
  and the first one closes it (the far edges it had before it was opened)
  before the core reads the line, with `[MSG:Bed check envelope closed: a
  sender line]` on the sender's console; a port jog it meets is canceled
  first. A status poll and an empty line leave it open. A soft reset, a
  home, and the port's client going away close it as well. No program ever
  runs in the widened envelope.

## Keeping the sender out

The one exception to the sender going first. An extension package that
moves the head for its own reasons, as the alignment tool does, leaves it
where no job should start, so while it uses the machine the Grbl sender is
disconnected and kept out
([A package keeps the Grbl sender out](extensions.md#a-package-keeps-the-grbl-sender-out)
has who may ask, and how the claim ends).

`sender out` takes the machine only when nothing is under way. It answers
`busy:state` unless the core is Idle with nothing planned, no port jog, no
M-code wait, no armed or arming laser, no open envelope, and the kernel's
motion idle; and `busy:sender` while the sender is in the middle of a line,
has one waiting or not yet answered, or sent one within the last 2 s. A
connected sender that is only polling `?` is quiet, and is disconnected.

Otherwise the sender reads
`[MSG:The machine is in use: senders are kept out for now]` and is
disconnected, and every sender that connects from the network is sent the
same line and closed, with no banner and no change of session. A sender
from this machine's own addresses (the loopback) connects as always: the
machine daemon's own job runner is one, and a package's job runs through it.
The keep-out holds until `sender in` or a controller restart, whatever
happens to the port's client; forgectrl keeps it and tells a restarted
controller again. `state` reports it as `sender_out`.

## Verification

Host tests on the null-sink controller build, in the driver's CI:

- `ctlport_test.py`: every reply routed to its source with the Grbl sender's
  response count exact (CR LF clients and empty lines included); the
  sender-goes-first hold; **a sender polling `?` with a CR LF behind it:
  every port jog accepted, a 60 mm port jog run whole,
  one `ok` per poll, and a real line still canceling a port jog**; the
  refusals; one client, and a reconnect right after a close; the dead-man;
  the port across a soft reset; and **every operation of both sets under an
  open armed window with `M3` modal and `S500` ships no FIRE tick**.
- `manual_home_test.py`: the panel set's `release`, `energize`, and `home`,
  with each energize written exactly once, and a `home` with an offset
  answering with the head at the origin.
- `mcode_test.py`: the daemon set's `mcodes` and `mcode_result`, and the
  wait at an M-code a package answers
  ([A package's M-code](extensions.md#a-packages-m-code)).
- `envelope_test.py`: the far edges from `envelope_x_mm` and
  `envelope_y_mm` (their bounds are the driver's `lens_home_test`), the
  panel set's `envelope open` and
  `apply` and their refusals, and **the sender's first line (never a status
  poll or an empty line) closing an open envelope before the core reads
  it**, as a soft reset and the port client going away do.
- `tray_test.py`: the panel set's `tray`, with the Grbl sender's response
  count exact and the sender told the mode, and its refusals during a
  program and at a package's M-code.
- `ctlport_test.py`'s keep-out: `sender out` refused during a dwell, within
  2 s of a line, and while a program moves; the quiet sender disconnected
  after the message; the keep-out outliving the port's client; and
  `sender in` letting the network back in. The driver's `serial_test` holds
  the peer classification, the drop, and a sender from the network turned
  away with the session unchanged while one from the loopback is admitted.

forgectrl's side is `grblport_test` in forgectrl's CI: the sets, a
refused operation leaving the socket untouched, one kept connection, a
controller restart, and a port that never answers; `mcode_test` holds the
daemon set to its one caller, and `senderout_test` the keep-out's claim.

That the port ships dark under an open armed window is a host test:
`ctlport_test.py`'s `test_port_dark`, against the null-sink controller in
grblHAL-glowforge's CI. A lit cut leaves the window open with `M3 S500`
modal. Then every port jog is refused with `busy:armed` and moves nothing: a
short one, a long one, and four carrying injected words (`G1`, `S900 M3`,
`M4`, `G2`). The release is refused, the tray operations run, and the home
closes the window; the jog after it runs. None of it adds a FIRE tick.

forgectrl's `tests/host_routes.sh` runs the jog, cancel, release, and
energize routes against a stand-in for the port: each needs the token, a jog
that is not a number is refused before anything reaches the port, and each
route sends its one line; its `grblport_test` holds the jog's bound. On the
bench, the release acceptance test `motion.release`
([Release acceptance](../../developers/acceptance.md)) keeps the physical
currents. The keep-out is proven on a host: forgectrl's
`senderout_test` holds the claim, the GRBL controller's `serial_test` the
keep-out at the port, and forgeext's `run_test.py` a package's claim kept by
the extension host.
