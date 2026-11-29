---
title: Acceptance
---

# Release acceptance

A ForgeFIRM release is signed and published only when the acceptance
catalog passes on the bench machine, and the result is committed with the
release. This page is the contract. It says what the gate is, how a campaign
runs, how a result stays valid across builds, and what the release pipeline
checks. The coverage rule and the tests of the tool itself are on the
[Test](testing.md) page. The bench diagnostics page and the bench actuator
hardware are on [The bench](bench.md) page. The pipeline is on the
[Release flow](release-flow.md) page.

## The pieces

| Piece | Where | What it does |
|---|---|---|
| **forgetest** | `forgetest/` in the `forgefirm` repository; on the dev image, a daemon on HTTP port 8090 of every address of the machine | Runs the catalog against the machine from a self-contained web page. Keeps the append-only result log under `/data/forgetest/`. Exports the release artifact. Serves the bench diagnostics page. Never on a release image. |
| **The image manifest** | `/etc/forgefirm-manifest.json` in each image (`meta-forgefirm/classes/forgefirm-manifest.bbclass`, `forgefirm-image-manifest.bbclass`) | The inputs of the build. For each component: the revision of its checkout, and one `[path, blob-id]` pair for each source file the build compiled; the kernel's entry (`linux-fslc`) carries its pinned revision and the hash of the configuration built. Plus the platform identity: the machine, the kernel modules directory, the device tree hashes, the layer content hashes, the text of the kas configuration, and a mark on the debug-kernel image. A build section outside the identity records the state of each layer checkout and the hash of each file the components installed. |
| **The artifact** | `releases/v<version>/acceptance.json` (with `acceptance.md`), committed to the `forgefirm` repository and attached to the GitHub release | The export of forgetest. For each catalog test: the PASS that counts, the fingerprint it ran under, whether it was inherited, and every other result on that fingerprint (each FAIL, ERROR, and ABORTED run, and each leftover charged to it, with the disposition that answered it). The last invalidate-all, with its place in the log. Signed with the bench key (below). |
| **The gate** | `scripts/acceptance-gate.py`, called by `scripts/release.sh` | Checks the bench key's signature. Computes the fingerprint of each test again, from the manifest in the release rootfs. Requires that the recorded PASS agrees. |

The manifest is content-defined. A component's entry lists what its build
compiled: the tracked files as the working tree holds them, and the
untracked files that the checkout's own `.gitignore` files do not ignore,
each as a git blob id, submodules included. A local exclude file hides
nothing from a build, so it hides nothing here. A clean checkout lists
exactly the ids of its commit, so `scripts/manifest-from-tree.py` computes
the same lists on a workstation, from the recipe pins. A working tree that
differs from its commit marks the entry `dirty`, and a build from a local
checkout (`externalsrc`) marks it `local_source`
([Build one component](building.md#build-one-component)). The dev image and
the release image come from the same tree in one `bitbake` run, so their
manifests have the same identity.

## The catalog

Each test declares, in code (`forgetest/forgetest/suite/*.py`):

- **kind**: `auto` (no operator), `operator` (prompts, no emission), or
  `live` (laser emission is possible). For a `live` test, the page requires
  the acknowledgment for eye protection, fire watch, and exhaust. The
  physical arm press goes through the normal path of the controller.
  The runner and the hand-back never unlock the laser latch. The kernel
  drills unlock it for their own run, inside a takeover with HV held off.
  Every hand-back locks it.
- **hardware**: `api` or `takeover`. With `api`, forgectrl and the controller
  stay up. With `takeover`, forgectrl is stopped for the duration, and a
  marker file makes a crash recoverable at the next start. The marker holds
  the kernel attributes that the takeover saved, and the next start hands
  the machine back before it starts forgectrl (see "The baseline").
- **mode**: the controller mode that must be live when the test starts
  (`grbl` or `cloud`), or none. The runner switches the machine to that mode
  before the test, through `POST /mode`, settled and with the Grbl port
  answering. It leaves the machine there. A test with no mode runs in the
  mode that it finds, or manages the mode itself. The `cloud.*` job tests
  do that through `enter_cloud`, which also waits for the service session.
- **covers**: the source paths that the test stands for, as
  `(component, glob)` pairs. A glob anchors at the root of the component
  repository (`forgefirm-app/gfcloud.py`, not `gfcloud.py`). A glob that
  selects nothing is a lint failure. Non-behavioral paths are outside each
  fingerprint: documentation, CI, the unit tests of the components,
  licenses (the list is `NON_BEHAVIORAL` in `forgetest/forgetest/manifest.py`).
  Thus a README edit makes nothing necessary again.
- **requires**: the tests that must be satisfied first. The emission tests
  require the motion and readback tests. This orders the runs. It is not a
  release condition of its own, because the release needs each test
  satisfied anyway. The **Ignore prerequisites** switch on the page lets any
  test start alone. A run that starts that way records the unmet
  prerequisites in its `evidence.prerequisites` and in its log, and the
  prerequisites stay required.
- **always**: membership in the **always-required core**. The core runs in
  each campaign, and it is never inherited. It holds image health, the
  kernel latch and safety readbacks, and one live emission witness with the
  armed-window disarm. The armed kill test (`laser.armed-kill`) stays in its
  domain: the emission witness already carries the core's live proof, and
  the kill path is forgectrl's supervisor, which the coverage map re-requires
  on each forgectrl change.
- **actions**: the machine actions that the test asks for by name (`lid`,
  `interlock`, `button`; see "The operator's part"). An `auto` test declares
  none. The page lists them before a start. A bench actuator that covers a
  channel can do them.
- **precheck**: a condition that the machine must meet for the test to start
  at all, and that the test cannot make for itself. `kernel.fire-line` needs
  no run feeding the charge-pump watchdog when it starts (the charge pump
  dead and the engine idle). That says only that no other run holds HV up:
  the drill's own runs raise it, which is why its phases run behind the
  opened chain ("The kernel drills that unlock the latch", below). A start
  that the precheck refuses is not a result. The page
  says why. A queue skips the test with the reason and continues. Nothing is
  recorded. A precheck names a setting the operator should change in one
  case: a machine whose own setup holds the controllers (the intake fan
  count not set, `intakes_counted` on the `setup.check-*` tests) is
  refused, since putting an unset count back would close the setup gate
  on every test after it. Otherwise a
  test that needs a setting, a record, or an account makes it itself and
  puts the found state back at the end, so every test starts from the page
  as the machine is, and a queue runs through.

Neither `actions` nor `precheck` is part of the definition that the gate
sees. `GET /catalog` on the tool lists the definitions. The page shows them
under the *details* of each test.

## Domain fingerprints and inheritance

The **domain fingerprint** of a test is a hash of three things:

- the `(component, path, blob-id)` triples that its coverage globs select in
  the image manifest;
- the platform identity;
- the hash of the implementation of the test. That is its own text, from
  its first decorator line through the end of its body, plus the shared
  text of its suite module, plus the shared text of every suite module that
  the shared text imports with `from .x import` or `from . import x`,
  transitively. An import inside a helper or a block counts. A suite
  module that the test's own function imports joins the hash of that
  test alone, with what it imports in turn. The text of the shared
  judges joins every hash:
  `runner.py` (the `Context` a test is handed, and the takeover), `hw.py`
  (the sysfs, LED, switch, and HTTP readers behind it), `baseline.py` (the
  idle state judged around every run), `fixture.py` (the bench actuator,
  which makes a test's presses and actions), `log.py` (how a result
  lands), and `puls.py` (the dark job the cloud and extension tests
  print). Every test runs through all of them but `puls.py`. A host test
  requires each package module that the runner imports to be on the list,
  or to be one of the few that judge nothing about the machine (the
  campaign rules, the artifact, the registry, the provenance check). The walk
  follows no import from the `forgetest` package itself
  (`from .. import`), so a package module that a suite module imports is a
  judge too, as `puls.py` is. The registry, `catalog.py`, is the
  exception: it judges nothing. A suite module imports the package and its
  siblings by the relative spellings alone (`from .. import`,
  `from .x import`, `from . import x`): the walk reads no absolute
  `forgetest` import, and a host test refuses one. The shared text of a
  module is every line outside its `@test` functions, so the test text of
  an imported module is not part of the hash. `implementation_sha` in
  `forgetest/forgetest/catalog.py` computes it, and `SHARED_JUDGES` there
  names the judges.

A PASS recorded under fingerprint F applies to each build whose recomputed
fingerprint is F. The same code computes it on the board and in the gate.

The consequences:

- A change to a covered file invalidates exactly the tests that cover it.
- A platform change (the kernel, the device tree, the content of a layer,
  the kas configuration) invalidates everything. Layer content is each file
  under `meta-forgefirm`, `meta-glowforge-bsp`, and `meta-openglow-core`
  that the checkout's own `.gitignore` files do not ignore, with three
  exceptions:
  documentation (`*.md`), the component pin files, and the release version
  file (`forgefirm-release.inc`, which carries `FORGEFIRM_RELEASE` and
  nothing else). All three are metadata rather than platform content: the
  version is already outside the identity, and the release gate proves the
  number against the rootfs stamp, the `.fw` meta-version and the tag, so
  hashing the file that holds it would make every version bump a platform
  change and invalidate the very campaign that authorizes the release. A
  pin file
  (`<recipe>-pin.inc`) holds only the `SRCREV` of a component and the `PV`
  that moves with it. A pin bump
  is the change of the component, and the component entry already carries
  it file by file. Thus it invalidates the tests that cover the component,
  not the bench. The build stops on a pin file or a version file that
  assigns anything else. A change in a recipe body is layer content, and it
  invalidates everything. That includes build flags, patches, configuration
  fragments, init scripts, and a third-party pin with no manifest entry. A
  pin written into a recipe body instead of its pin file also invalidates
  everything; that is the safe direction.
- The build variables outside the recipes are hashed as the kas
  configuration: the text of each file under `kas/` in the `forgefirm`
  tree, the lock file left out (the platform already carries what its
  commits pin: the upstream layers' revisions and the content of
  `meta-openglow`). Any
  `local_conf_header` line is a platform change: an `IMAGE_INSTALL`, a
  `PACKAGECONFIG`, a compiler flag, the thread count. The upstream layers
  (poky, meta-openembedded, meta-freescale, meta-freescale-distro) enter by
  revision. What no manifest hashes, a release refuses: a
  `build/conf/site.conf` or `auto.conf`, a repository kas takes from a local
  checkout, and an upstream layer checkout that differs from its commit
  ([Release flow](release-flow.md#the-pipeline-scriptsreleasesh)). A kernel
  configuration change also moves the kernel entry's `@config`, which the
  tests that cover `linux-fslc` fingerprint. The debug-kernel image marks
  its platform `kernel_debug`, so every fingerprint on it is its own.
- A change to the own text of a test invalidates the earlier passes of that
  test and no other. A change to shared text invalidates every test in that
  module, every test in a module whose shared text imports it, and every
  test whose own function imports it, counting an import that passes
  through the shared text of other suite modules. A change to a shared
  judge invalidates every test.
- "Touched" is computed from the content hashes in the image. It is never
  declared by hand.

## Campaigns

A **campaign** is bound to one image (the manifest content hash) and one
catalog (the catalog hash). The first Start on an image opens one. It stays
open until a **FAIL** (or a test that errors), an **invalidate-all**, an
explicit **reset**, or a different image or catalog. A reboot into the same
image continues it.

**What a FAIL costs.** A FAIL closes its campaign, so every core test runs
again in the next one. It also holds its own test: until the operator
records a **disposition** for that test and that fingerprint, with a reason
(*record a disposition* on the test's row, or `POST /disposition`), no PASS
on the fingerprint counts, in the open campaign or by inheritance. A rerun
that passes on unchanged code does not clear it, and neither does an
invalidate-all, so an intermittent failure is answered in words before the
release goes out. After the disposition,
the test needs a PASS newer than the FAIL. An ERROR that the test raised
costs the same, and so does an ERROR for a hand-back that could not be
judged. An ERROR that the bench actuator raised (the fixture could not
perform a step, so the test was not judged) closes the campaign and asks
for a rerun only, and so does an ERROR before the test ran (see "The
baseline": the laser's safety state found off before the run, or a machine
whose state could not be captured). An ABORTED run closes nothing and
blocks nothing, unless the pass after it finds the laser's safety state off
(the safety rule, below). Every run starts with a `start` record in the log, and a
run that cannot write it does not start. A run whose result the log could
not take is an ERROR too: the log gets a bare ERROR record that holds the
fingerprint like a FAIL. A start with no result after it (the log took
neither, or forgetest died mid-run) is the same ERROR, read from the log
after any restart, and the tool refuses every export until the campaign is
reset after it.

**The safety rule.** A leftover on the laser's safety state goes into the
log the moment a pass reads it, before the pass waits on anything after
that read. The laser's safety state is the latch (unlocked, as the kernel
or forgectrl reads it), the FIRE and LASER_ON readbacks (asserted), and an
armed window the cooling engine still shows past its tick. An armed window
counts because it is a session waiting for its press, and the client
unlocks the latch for that press: a test that leaves one has left the
laser's safety state wrong, whether or not the latch read unlocked at the
moment the pass looked. Found in the pass after a test's run, the leftover
is that run's: the run fails and asks for a disposition, whatever it was
otherwise, an aborted run included. Found in the pass before a run, or in a
bench tool's pass after it, it is charged to the newest run of this boot
that finished, whatever campaign it was in and whatever its result, looking
back past runs that never ended and past bench tools. Either way the
`leftover` record holds that test's fingerprint until the operator records
a disposition with a reason, and the test needs a PASS newer than the
record as well, as after a FAIL. A record the log refuses is tried again at
the end of the pass before a run, and one still refused stands on the
run's own result, where it holds the same way. One that nothing in the log
took (the record, the result and the run's bare record all refused, or a
bench tool's, which has no result) stays with forgetest's runner, which
tries it again before each start and each export and refuses both while it
stands.
A restart of forgetest loses it, as a process death loses a finding not yet
written. Every pass locks the latch at its start, whatever it reads there,
and reads it again at its end without forgectrl, locking it when it finds
it clear or cannot read it. It also reads the latch, and the cooling
engine's window, before everything it asks for that ends a controller's
session: a controller stop, mode change or controller start, a settings
write-back that can restart the controller, and a connection to the Grbl
port. forgectrl locks the latch on every controller exit, and a Grbl
connection ends another sender's window, so either would otherwise erase
an unlock unseen. A takeover reads both before its controller stop, which
ends the window when forgectrl stops the controller. A finding there is
charged as the pass before a bench tool charges it, or is the test's own,
and nothing else is taken over; a window read that forgectrl does not
answer refuses the takeover the same way, judged nowhere, and fails a
test's run. A refused takeover still makes its stop when its read of the
mode found a controller running or went unanswered, and says what the stop
answered. With no controller running there is no session to end, and it
makes none: a stop holds forgectrl's supervisor in standby, and one made
while the setup gate is closed would still hold it there after the gate
opens. The pass after the run starts a controller that the stop left in
standby. Each finding falls under the rule. The charge follows time, not cause: a client that arms
during a later test's run is charged to that later test, not to the test
whose client it was.

**What a leftover costs.** Any other leftover that the pass before a run
finds is charged to the test that ran last: the newest run in the log
before this one, when it ended in a PASS of the open campaign recorded in
this boot. Nothing is charged when that newest run is a bench tool's, or a
run that started and left no result. A `leftover` record holds that test's
fingerprint in the same way as a FAIL, until the operator records a
disposition with a reason; the test's row shows what was found. The
operator may have touched the machine between the runs, and the
disposition says so. After the disposition the PASS counts again. What the
pass could not judge is charged to nobody: a forgectrl that does not
answer, a kernel or a laser readback that cannot be read. It still stops
the run. When the operator aborts the pass, its waits end early, and
nothing more than the safety rule's records is charged.

The artifact carries every FAIL, ERROR, and ABORTED run on each test's
fingerprint, and every leftover charged to it, with the disposition that
answered it. A FAIL recorded by a version of the tool that did not ask for
dispositions holds nothing.

For each test, in this order:

1. A FAIL or ERROR on the current fingerprint that waits for a disposition,
   or a leftover charged to it that waits for one, holds the test: it is
   **required**, reason `disposition`.
2. A PASS in the open campaign, with the current fingerprint and newer than
   every leftover on the laser's safety state charged to it, satisfies it.
3. Otherwise, if the test is not core, the tool looks for the newest PASS in
   the history with the current fingerprint that was earned on its pins as
   built (below), with no FAIL, ERROR or safety leftover on the fingerprint
   after it. A PASS after the last invalidate-all is **inherited**. Its
   origin (run time, image, campaign) is kept and exported.
4. Otherwise the test is **required**. The reason is `always`,
   `never-passed`, `domain-changed`, `failed-since` (a FAIL, an ERROR or a
   safety leftover after the last PASS), or `not-as-built` (it passed on
   this fingerprint only on a build that was not its pins as built).

"After" and "before" are places in the result log, never the records'
clock times. Every record carries its place (`seq`) and the kernel's boot id
(`boot`). After a power cycle the clock can be behind until NTP sets it
([Image and BSP](../technical/forgefirm/image-and-bsp.md#the-read-only-root-filesystem)),
so a record written then can carry a time older than the records before
it. No two records share a place: a line that a power cut
left without its newline is ended before the next record is written, and a
whole record on it keeps its place. A disposition answers only a FAIL,
ERROR or leftover before it, on the page as at the gate.

**Release authorized** means: a campaign is open, each catalog test is
satisfied, and each PASS that satisfies one was earned on its pins as
built. There is no SKIP. A test that the bench cannot run means that the
release cannot be authorized. That is a catalog change, not a skip.

**A PASS is bound to what ran.** The fingerprint comes from the manifest,
which names the sources of the build, not the files on the machine. Every
result therefore carries a verdict (`provenance` in the record; the code is
`forgetest/forgetest/provenance.py`), checked before the run and again after
it, and the campaign record carries the one taken when it opened, with the
hash of each component program that runs. The verdict is clean only when:

- the manifest says the build is of its pins: no component marked `dirty`
  or `local_source` (the acceptance tool's own entry included, which is
  marked when its sources in the `forgefirm` checkout differ from their
  commit), no layer checkout and no kas configuration that differs from its
  commit, and not the debug kernel;
- the files are what the build installed: each file a component installed
  and each file under `/boot` (the kernel, the device tree, the boot
  environment) has the hash the manifest's build section recorded for it,
  and no listed directory carries a name the image did not put there. The
  listed directories are those that hold one of those files, the top of the
  root, the Python library and its `site-packages`, and the module loader's
  configuration, so a `.pth`, a `sitecustomize.py`, a bytecode file beside a
  source, an `/etc/ld.so.preload`, a user site under `/.local` and a
  module's options file each show;
- the kernel is what the build made: the running kernel's release and build
  ID are the image's, every loaded module is one the image carries, with
  the build ID it was built with, and a component's module (`glowforge`)
  keeps the parameters the check first read;
- what runs is what the build installed: every process runs a program the
  image carries (the build section names every program and shared object
  of the rootfs), from the read-only root and not a file deleted while it
  runs, and a component's program is the installed file; a shell's or
  Python's script is one the image carries (a component's file counts
  whatever its mode), read as the shell reads its arguments: busybox's
  `busybox sh` form, and an option's value (`-o errexit`) skipped. Python
  runs a module (`python3 -m`) only of a component's, from a working
  directory that holds nothing Python would import ahead of the image (a
  module, or a package with an `__init__`; forgetest's bare data directory
  in `/data` is neither), and no code from its command line (`-c`) or its
  input. Every executable mapping is code the image carries; and no
  process carries a variable that changes what runs: any override or test
  hook a component or the acceptance tool reads (`FORGECTRL_GRBL_BIN`,
  `GF_PULSE_DEV`, the `GFCOOL_*` thresholds, the controller's `GFSINK_*`
  knobs, `FORGECTRL_HOST_TEST` and its hooks, `FORGECTRL_URL`), or the
  loader's and Python's search paths and directories (`LD_PRELOAD`,
  `PYTHONPATH`, `PYTHONPYCACHEPREFIX`, `PYTHONPLATLIBDIR`). `SUBSTITUTES`
  names them, and a host test holds it to every variable the pinned
  components read. `GFSINK` passes only at the value forgectrl gives the
  controller, the pulse device. A process that execs while it is read is
  read again, as what it became. An extension package's processes, under
  the pool accounts, are data, not the image; a campaign's machine runs
  none of the operator's;
- the root filesystem is mounted read-only; no mount covers a path the
  build section records (a bind mount over the manifest, an installed file,
  a program or a listed directory, or a mount above one); and the manifest
  is the image's own `/etc/forgefirm-manifest.json`, not another file named
  with `FORGETEST_MANIFEST` or `--manifest`.

The build reads its own record back: the image check compares each listed
directory and each recorded hash with the ext4 it made, and stops the build
on a difference, so a pins-only image reads clean on the machine.

The checks are taken before each run and after it, and the campaign's when
it opens. What they cannot see:

- a program that both starts and ends between two checks, except through
  what it leaves: a variable in the environment of the process that
  started it, or a file changed under it;
- a file the image carries that is neither a component's, nor under
  `/boot`, nor a program or shared object, edited in place or under a bind
  mount of its own: a Python module of the standard library or of a
  third-party package, a data file. A third-party program or library
  replaced in place, under its own path, is run as a file the image
  carries; its content is not compared;
- what a shell runs from its command line (`sh -c`, which the image's own
  wrappers use) or from its input (an operator's login shell), and a file
  it reads with `.`: what it starts is checked as a process of its own,
  its own code is not;
- a process in a mount namespace of its own, which sees other files at
  the paths the check reads;
- the kernel command line. The boot environment the image carries
  (`uEnv.txt`) is hashed, but U-Boot's own environment is outside the
  image, so a module parameter given there (`glowforge.heater_lease_ms`)
  is the value the check first reads, and so is one a module reloaded
  before the acceptance tool starts was given;
- the reference itself: the manifest on the machine can be edited under a
  remount, and the release builds its images again, so their manifests'
  bytes (the dev image's version string is its build time) cannot be
  compared with the one the campaign was judged against. That takes a
  deliberate edit of the record, not a deploy.

A result whose verdict is not clean still shows on the page and satisfies
its test in its own campaign. It is never inherited, it never
authorizes, and the gate refuses it. A hot-deployed binary, a bind mount, a
build from a local checkout, and the debug image are all bench work: the
campaign that authorizes a release runs on the pins-only image, as built.

**Invalidate all** (in the page footer, with a reason) records that the
bench itself changed. Examples: a new tube, a driver swap, cable work, a
judgment call. It forces a full campaign. Nothing before it in the log can be
inherited, whatever time the board's clock gave either record. It answers no
FAIL: a FAIL before it still holds its test's fingerprint until a
disposition answers it.

**Inheritance is local.** The history that a bench inherits from is its own
results log. There is no import of a published `acceptance.json`. A second
bench, or one whose `/data` was wiped, starts with a full campaign, and with
a new bench key (below).

## Run a campaign

1. Boot the dev image (`forgefirm-image-dev`) of the pins-only build on the
   bench, as built, after a power cycle (see "The baseline"). Open
   `http://<the machine's address>:8090/`. The daemon listens on every
   address of the machine, and the page carries the token that every write
   needs, so anyone who can reach the page can drive the tool: the dev
   image is for a bench whose network you trust (its root SSH takes no
   password either).
2. Read the banner. It shows the image, the manifest identity, and *Release
   authorized*. Tests marked **required** must run. Tests marked
   **inherited** do not.
3. Start the required tests, one by one or through a queue (below). An
   `operator` test asks questions in the run pane. A `live` test needs the
   acknowledgment and the physical arm press. A `takeover` test stops
   forgectrl for the duration. A test whose prerequisites are not satisfied
   is locked until they are, unless the **Ignore prerequisites** switch in
   the Campaign card is on. That switch unlocks each Start. The browser
   remembers it, and a run started under it says so in its record.
4. When *Release authorized* reads *YES*, click **Export release
   artifact**. The export waits for a run in progress. Download
   `acceptance.json` and `acceptance.md`. Commit them as
   `releases/v<version>/acceptance.json` and `.md`.

**The bench key.** forgetest signs each export with an Ed25519 key of the
bench's own, which it makes at its first export as
`/data/forgetest/bench-key` (the private half, mode 0600, which never leaves
the board) and `bench-key.pub`. The export's message names the key's
fingerprint. The gate accepts an artifact signed by a key whose public half
`releases/allowed_signers` in the `forgefirm` repository holds, as a line of
`ssh-keygen`'s allowed-signers format:

```
forgetest-bench namespaces="forgetest-acceptance" ssh-ed25519 AAAA...
```

Read the public half in an SSH session as root, which checks the board's
host key (`cat /data/forgetest/bench-key.pub`), and commit the line once for
each bench key. The page is plain HTTP, so a key read from it could be
anyone's. A wiped `/data`, or another SD card, makes a new key, and
the gate refuses its exports until its line is committed.

What the signature proves, and what it does not: on the dev image root has
no password, root SSH is open, and forgetest runs as root, so anyone who can
reach the bench's SSH, and any root process on the board, can read the key
and sign an artifact that claims any result for any build. The signature
proves that the file came from someone with root on a listed bench and that
nobody edited it since. It does not prove that the campaign it describes
ran. It does stop an edit of the committed file: a self-hash alone would let
anyone who edits the file compute it again.

The raw log (`/data/forgetest/results.jsonl`, *Raw log* in the footer) is
the record of the bench. The artifact is the record of the release. The
events of the runner itself go to the **journal** (*Runner journal* in the
footer). Examples: a queue that opens, skips, or stops; a takeover
recovered at start-up; the leftovers that a baseline pass found. The
journal is the `daemon.log` of the daemon under the data directory, and
also syslog under the `forgetest` name. It includes the log of the run in
progress. These events never
go to the campaign card of the page. `daemon.log` rotates past 2 MB, three
compressed copies kept, with the logging tree's hourly rotation: the daemon
holds the file open, so the rotation copies it and empties it in place, and
a line written between the copy and the emptying is lost from `daemon.log`
while syslog still has it.

### Queues

**Run what is left** offers two queues:

- **Unattended** takes each `auto` test that the campaign does not count as
  satisfied. It needs nobody in the room.
- **Operator and live** takes the `operator` and `live` tests. It needs
  somebody at the machine, because it prompts and it fires the laser.

Each button says how many tests it would run, and it asks before it starts.
The live queue names the tests that fire, and it takes the acknowledgment
once, for all of them. A queue runs one test at a time, in prerequisite
order. It stops on the first result that is not a PASS, because a FAIL
closes the campaign. A test that it cannot start is skipped with the reason
on the page, and the rest continue. That is what occurs to an `auto` test
that waits on an `operator` test: run the attended queue, then the
unattended one again. **Stop the queue** cancels what still waits and lets
the run in progress complete. **Abort** ends that run too. The queue lives
in the runner, so a closed or reloaded page does not disturb the run.

### The cloud tests

The `cloud.*` job tests run **in cloud mode and stay there**. The first one
switches from GRBL mode, once, and waits out the connect-time hunt. The
following ones use the live session again. Nothing switches back after them.
The tests that need GRBL mode (`motion.*`, `laser.*`,
`cooling.fail-tier-stop`, `cloud.mode-switch`) declare it, and the
runner switches back when one of them starts. Thus the mode changes only
where the next test asks for it, never between tests of the same mode.
`cloud.mode-switch` is the one round trip. It carries the two motions that
the service drives. One is the connect-time hunt with the lid open. The
other is the web-service homing (`$H` with `homing_mode = gfcloud`) after
the switch back.

Cloud mode exists only while the `cloud_enabled` setting is on. When a test
declares cloud mode and the setting is off, the runner turns it on with
the phrase that the cloud step asks for, and says so in the run's log. The
setting stays on afterward, as a cloud job that the owner ran would leave
it: the runner changes it before the capture, so the hand-back keeps it.

A cloud test that fails, errors, or is aborted during a print ends that
print before the result is recorded. The offline service's print is
canceled as the app cancels one, a stop and a park, never a press of the
button, which during a pause resumes the print. The app's print, or a
print that the cancel did not end, ends with the controller's stop, and
the hand-back starts the controller again.

The cloud tests split by what they prove:

- **The service protocol** is `cloud.service-protocol`. It covers sign-in,
  the firmware check, the WebSocket, the hunt, and the image uploads. It
  also covers the download and the lifecycle of a print, as the app sees
  them. The cloud client is
  restarted as the emulator of gfutilities, in the identity of this
  machine, under the `/run/gfcloud-emulate` marker. It answers the real
  service with the canned frames of the dev image and runs the print from
  the app without hardware. Thus only the app must be driven, by a person
  or an agent, anywhere.
- **The service and the machine together** are `cloud.mode-switch` and one
  real print, `cloud.pause-resume`. The print covers the progress, the
  button wait, and the limits of the job that reach the engine.
- **The print behavior of the machine** runs under the **offline service**.
  That behavior is the lid and interlock aborts (`cloud.lid-interlock-abort`)
  and a print longer than the ring, with the cancel from the app
  (`cloud.oversize-stream`). The button-wait cancel and a paused print ended
  by the lid are proven by the cloud client's host tests; on the hardware, a
  paused job ended by the lid is GRBL mode's `laser.pause-resume-lid-cancel`.
  `enter_offline` restarts the cloud client with the `/run/gfcloud-offline`
  marker: no account, no network. The test hands it a synthesized job over
  `/run/gfcloud-offline.sock` and reads the events of the machine back (see
  `forgetest/puls.py` and [Cloud mode](../technical/forgefirm/cloud-mode.md)). Those jobs
  carry no laser command, so nothing is on the bed and nothing burns. The
  arm still unlocks the latch, so they stay `live`, and so does
  `exthost.armed-freeze`, which runs one. Each reads the kernel's LASER_ON
  count (`cnc/laser_on_sampled`) through its prints, twice a counting
  window, then for a window and a read after them, so the window under way
  when a print ends is read once it latches, and fails on any count: the
  press cleared the button latch, so a FIRE byte from the job or the client
  would be LASER_ON. The kernel samples LASER_ON 255 times a second, so the
  count sees a LASER_ON longer than about 4 ms. One of them,
  `cloud.button-latch`, reads the hardware button latch
  (`cnc/button_latch`) and the kernel's lock through a dark print: both
  set before the print; the lock released and the latch still set when
  the button is asked for; the latch cleared and the lock released in
  every sample taken while the kernel plays the job, on one press and no
  other; both set again after the job. Only the machine can show that
  latch ([The safing chain](../technical/machine/safing-chain.md#logic)).
  The dark print that `exthost.armed-freeze` runs checks the lock the
  same way: held before the print, released at the button and through
  the run, held again after it. The offline client is
  left in place. The next test that needs the service restarts it
  (`enter_cloud` does), as does a mode switch or a controller restart.
  A takeover is the exception: when it finds the offline service running,
  forgectrl's start at its end is made under the offline marker again, and
  the takeover fails the run unless the client that comes up listens on
  the offline socket.

**The coverage maps follow the split.** The protocol test stands for the web
session, the emulator, and its fixtures. The offline tests stand for the run
loop, the hardware it drives, the offline dispatch, and the pulse path.
`cloud.mode-switch` stands for the homing path: the session, the whole
hardware library, `gfhome`. Each of them stands for the common ground of the
client. That is `gfcloud.py`, `ffmachine.py`, the configuration, the
identity, the cooling reporter, and the core of gfutilities with its
transport helpers. The one
real print keeps the coarse maps, all three cloud components whole. It is
the integration, and the floor that the lint needs, so whatever the finer
maps leave out still makes the print necessary again. Thus a sign-in change
makes the protocol test and the print necessary again. A feeder change
makes the offline tests and the print necessary again. A camera change
makes the mode switch and the print necessary again.

**The connect-time hunt is paid only where it is the subject.** A cloud
client that the tool starts for anything else comes up under the
`/run/gfcloud-nohunt` marker. That includes the real client back after the
emulator, a controller that it restarts in cloud mode, and forgectrl's start
at the end of a takeover in cloud mode, but not a cloud client that follows a
GRBL controller: forgectrl removes the marker before that spawn, so it hunts
([Cloud mode](../technical/forgefirm/cloud-mode.md#starting-without-the-connect-time-hunt)).
A switch into cloud mode from GRBL mode, the runner's or the hand-back's,
therefore writes no marker and waits the hunt out (its end line in the
client's log, up to 180 s) before anything reads the machine. A client
started under the marker sends the reconnect form as its first settings
report, and the service keeps the head
position it has instead of a homing. The hunt tests (`cloud.mode-switch`,
`cloud.service-protocol`) get their hunt, and so does the one real print.
`enter_cloud` uses a running session again only when that client has hunted
the machine itself, never the emulator, never a no-hunt start. Otherwise it
restarts the client with the hunt. A print placed on a head position that
the service only believes can run the gantry into a rail. The same
holds outside the tool. A machine left in cloud mode by a campaign may not
have hunted since GRBL mode moved the head. Open and close the lid (the
service hunts again), or restart the controller, before a print from the
app. Each marker is one start: the client that reads it takes it down.

### The operator's part

The run card shows **what you will do** before anything is asked. It shows
the `steps` of the running test, or of the attended tests that still wait
in a queue. While the machine is idle, it shows the steps of the test whose
title you clicked. During the
run, those steps come in turn, in one of four forms:

- A **Ready** prompt announces a timed step. It says what occurs on the
  click, and what you do during it. Example: "On Ready the head starts an
  8 s move; press the button once while it moves." Nothing moves until you click.
- A **notice** is a standing instruction with no button. The test shows it
  and watches the machine for the result. A result is a reading of the machine. Examples: the lid
  switch reads open, the interlock loop reads open, the controller enters
  Hold after the press, the client writes its log line. It takes the notice down when it
  sees the result. There is nothing to answer and nothing to race.
- A machine **action** (`ctx.act("lid", "open")`, `("interlock", "close")`,
  `("button", "press", until=...)`) is a notice that the runner manages. The
  wording belongs to the action, and the test adds its context. The reading
  of the machine proves it done. `evidence.actions` in the result records
  each action, with who did it. This is the seam that the bench actuator plugs
  into ([The bench](bench.md), "The bench actuator"). A `fixture` that
  covers a channel does the action instead of the notice, and a test reads
  the same either way.
- A **confirm** is a yes or no that the evidence cannot answer. Three are
  left in the catalog. One is the mark that `laser.emission-witness` leaves on
  the scrap. That mark is the once-per-campaign calibration of the sensor
  witnesses: the beam detector of the head, the HV current, the LASER_ON
  count of the kernel. The others are the own display of the app: in
  `cloud.pause-resume`, and the completed print in
  `cloud.service-protocol`. Sensors replaced the other confirms. The head
  accelerometer answers "did the gantry move". The button LEDs answer "is
  the button dark". The lid lamp, toggled between two snapshots, answers
  "is the camera live".

With the bench actuator up, an `operator` test whose actions the actuator
covers runs in the unattended queue. A `live` test never moves: the fire
watch and the acknowledgment belong to a person. A test that opens an
armed window is `live` (`cooling.fail-tier-stop` and
`exthost.armed-freeze` among them), whatever its job fires.

**The kernel drills that unlock the latch.** `kernel.fire-line` (phases B,
U, R and K3) and `kernel.resume-lead` (phase L) unlock the latch with the
FIRE line in play under the HV their own runs raise, at zero duty. They run
with the safety chain held open at the remote-interlock loop: the kernel
drives the interlock latch's SET while the loop reads open, and that latch
blocks LASER_ON whatever the button does
([The safing chain](../technical/machine/safing-chain.md#logic)). The bench
actuator's interlock channel opens the loop, or a person does when the page
asks, and it is closed again at the drill's end. Each unlock is refused
unless the kernel holds the interlock latch set and the switches read the
loop open and that latch set. The button latch is read set right after
each unlock (under the lock it reads set whatever happened), and every
sample of the run reads it set, the loop still open, and LASER_ON off; a
reading that says otherwise relocks the latch and fails the test. The
largest gap between two samples of each sampling loop is kept in the
evidence (`sample_gap_ms`), as measured on the machine: between two
samples nothing judges the run. Phase R's backward run is also watched by
the FIRE pad's own edge detector (GPIO2 pin 30, set to latch a rising edge
with its interrupt masked, cleared once the stop has parked FIRE low, read
at the run's end and put back as found), which catches a pulse of a
microsecond that no sample can. Both are
`operator` tests with a person present (`hands`), so they stay in the
attended queue: every campaign needs the actuator's interlock channel or a
person for `kernel.fire-line`, which is core. Every kernel drill ends with
the latch locked, a halt and a stop, and the 40 V rail up; these two do so
before the loop is closed again, and a loop that does not read closed again
fails the test. `kernel.deadman-close` unlocks the latch too, at idle, with
nobody present and no opened loop: it starts no run, so nothing feeds the
charge pump and HV is off, and the unlock drives FIRE low. That unlock is
refused while anything feeds the charge pump, and the button latch is read
set after it, before the test proves that the final close of the pulse
device locks the latch by itself.

### The baseline

Each run starts from, and leaves, the fresh-boot idle state. The runner
brackets each test and each bench tool with a **baseline** pass
(`baseline.py`). Before the run, it examines the machine against the
fresh-boot idle state and restores what is off. After the run, on each exit
path (pass, fail, or abort), it restores again. There are two kinds of
item:

- **Fixed** resting values that the boot establishes. They are the defaults
  of the kernel module, the start-up writes of forgectrl, and the init
  writes of the GRBL controller. The kernel values: `motor_lock=0`
  ([the driver's lens](../technical/forgefirm/grblhal-driver.md#the-lens-z)),
  `x/y_mode`, `step_freq` and `ramp_rate` at the `xy_microsteps` setting's
  values (32, 112640 and 500000 at the default; the x8 base is 28160 and
  125000, doubled at 16 and quadrupled at 32), `x/y_decay=1`, `streaming=0`,
  `state=idle`, the latch locked, the hold currents. Also the head lamp and
  button LEDs off (a pulsing LED counts as on, since a pulse swings its
  target down to 0; while a fault stands, the engine's red flash is the
  machine's own state and is left alone), the TEC off, the heater off unless the coolant flow
  watch holds it (then within 2 percent, 1311 counts, of the duty
  `GET /cool/flow` reports), and the lid lamp at the `lid_lamp_idle`
  setting of forgectrl. On the head: purge air on, which is
  how the machine idles, and the lens motor at its hold current in half
  step. A check that borrows any of them hands them back, and the checks
  that take the lens and the one that measures the purge fan by switching
  it off are the ones that must. For forgectrl: the controller
  running with motion verified, no diagnostic, the camera engine and the
  cooling engine idle, no quiet hold left standing, and the coolant pump on
  while the engine idles in its own posture. The hand-back writes the pump
  on itself when it finds it off there
  ([One owner, two clients](../technical/forgefirm/cooling-engine.md#one-owner-two-clients)
  names the exception). It does not judge the fan duties: the engine keeps
  them ([Airflow gates](../technical/forgefirm/cooling-engine.md#airflow-gates-a-fan-that-is-not-moving-the-air)).
- **Preserved** state, with no resting policy, that a run must hand back as
  it found it: the position counters, the settings map, the controller
  mode, and the GRBL controller's `$` settings. A `$` setting the driver
  derives from forgectrl's settings
  ([The XY scale](../technical/forgefirm/grblhal-driver.md#the-xy-scale), and
  the laser floor of [Laser control](../technical/forgefirm/grblhal-driver.md#laser-control))
  is logged, not judged: the settings map is judged, and a job's arm moves
  the floor's. One that the driver pins, or a laser setting, that differs is
  a leftover and is not written. Any other is written back through the Grbl
  port, read back there, and is a leftover too.

The mode in force decides what the baseline owns. In cloud mode, the own
configuration of the cloud client is left to it. That is the init values of
the GRBL controller, which the client rewrites from each pulse header. It
is also the lid lamp, at its lid-image level, and the position counters,
which each service action re-zeroes. The safety readbacks, the latch, the ring, the module
defaults, and the engines of forgectrl are examined as always. The mode
itself is preserved, unless the run declared the change
(`ctx.mode_changed()`, the cloud tests that enter cloud mode) or the test
declared a `mode`. In that case the runner makes the switch in the pre pass,
before the preserved state is captured. The post pass keeps the mode that
the test asked for. The persisted `controller_mode` setting is never
written back as a bare setting; only the switch keeps it in step with the
live mode.

A campaign's machine is extension-free. What a test made and left behind
(a package under the `org.forgetest.` prefix, the owner key
`forgetest-*.pub` it was signed with) is removed by the baseline, and the
[extension host](../technical/forgefirm/extensions.md#the-extension-host)
stops its service on its next turn. A process that still runs under a pool
account after that belongs to the operator's own packages: it is reported
and never touched, and since it is found after every run it fails every
run, so extensions are turned off (or safe mode entered) before a campaign.
`image.health` refuses a machine with any package installed.

Each pass judges emission first, then motion. It reads the laser's
readbacks (the FIRE line and LASER_ON) before it waits for anything, and
before the lock, which changes what the FIRE pad reads
([`laser_latch`](../technical/forgefirm/kernel-module.md#laser_latch)).
Then it locks the latch, whatever it read. A latch found unlocked, or a
readback that cannot be read, is a leftover. Only after the lock does the
bench actuator let go of what it holds, since a lid or interlock loop it
held open closes the safety chain when it lets go; a release whose answer
cannot be read is a leftover too. A remote-interlock loop that still reads
open on the kernel side of the pass (`interlock_circuit` bit 4) is a
leftover a person clears: it blocks every fire until it is closed, and a
drill that opened it may not have been able to ask for it back (an Abort).
Then an armed window that is still open
past the cooling engine's next tick is named (the safety rule, above) and
ended, by a stop of the controller. With a controller running, a machine
that does not reach idle within 30 s is stood down the same way, and both
come before the pass waits on a diagnostic, the cameras, or the cooling
engine. A read that would show either and goes unanswered stands the
machine down as if it had; so does a later one forgectrl is asked after
that stand-down settled and does not answer. A window found armed later in
the pass, at any read of the cooling engine (its own, the pump's, the
kernel side's) or while the pass waits for a hold to clear, is named and
ended at once. A read in that wait that goes unanswered ends it at once
too, since a window could open behind it; a silence in a cooldown that
holds nothing is no state a run left, and is charged to nobody. Everything
the pass asks for that ends a controller's session comes after a read of
the latch and the window (the safety rule, above). While the supervisor is
still starting a controller, the head moves for the supervisor's own
checks, and that motion is waited out with the supervisor before the
machine is judged at rest. After a stand-down the pass judges the
supervisor by where the stand-down left it, reading `/mode` again past any
silence when the settle was cut short. When that read goes unanswered too,
the supervisor is read once more before it is judged: an answer then is
judged as any other, and with none the supervisor is named, judged nowhere
and charged to nobody, and nothing is started. A stand-down
in cloud mode brings the client back without the service's hunt. Each
check stands the machine down at most once a pass: the armed-window check,
the state check, the cooling engine's read and its waits, the pump's and
the kernel side's reads of a window, unplayed bytes in the ring, and the
last read of the window; the first three can come from an unanswered read,
and so can the last when a window was named before it. Each takes up
to about 30 s for the controller to stop and 150 s for the supervisor to
settle, plus request timeouts, and all of them come after the lock. The
GRBL controller's own values are judged in GRBL mode
only, and none is written while a program still plays. Near the end the
pass reads the window once more, when forgectrl answered at the pass's
start or the pass named a window: a window named before something that did
not end it (a settings write-back that restarts nothing) or one that opened
after the kernel side's read is still armed there, and is named and ended
the same way, as is one named before whose read goes unanswered. Last, the
pass reads the latch again, without forgectrl, and locks it when it finds
it clear or cannot read it (the safety rule, above).

A side that does not answer is never read as clean. Each pass waits once,
up to 60 s, for forgectrl to answer. A request that goes unanswered after
that is a leftover of its own, `forgectrl`, and so is a kernel whose state
cannot be read. One missed request silences forgectrl for 30 s, never past
its pass; forgectrl is asked again after that. The unit tests run the hand-back with neither,
by design: they set `FORGETEST_HOST_RUN=1`, and the hand-back then skips
those sides and says so in the log. Nothing on a machine sets it, and the
provenance check refuses a process that carries it.

Deviations are **leftovers**. They are logged in the run pane, kept in the
`evidence` of the result (`baseline.pre`, `baseline.post`), and shown in
the message line of the page. A leftover found before a run belongs to the
previous run and is charged to it (see "The safety rule" and "What a
leftover costs"). A leftover on the laser's safety state found before a
run, or a machine whose state the pass before it could not capture, stops
the run: the run would be judged on a machine that the pass has just
locked, or against nothing. The run is an ERROR that closes the campaign
and asks for a rerun only. A leftover found after a run that passed is a
defect of the run itself, **and it fails that run**; one on the laser's
safety state fails the run whatever it was. A
leftover the baseline put back fails it too: the restore is the bench
cleaning up after a defect, not the defect's absence. A pass after the run
that cannot finish (an answer of a shape it does not expect) has not judged
what came after the point it stopped, and the run is an ERROR, never a
PASS. A test passes only when the machine is handed back as it was found.

A restore that counts as a pass hides the defect from everyone but the
bench. The airflow check measures the purge fan by switching it off: a
version of it that walks away without switching the fan back on leaves the
machine with the purge fan off until the daemon next restarts. The first
job after that is held mid-cut by the airflow gate, judged against the
floor that same check wrote, and the operator meets the defect at the first
fire instead of the bench meeting it here.

A leftover is what a run left behind, not the machine part-way through its
own work. The cooling engine publishes its state one time each second. Thus
a read in the second after a run ends can show the last state of the run: the
hold of a diagnostic that has just released the hardware, or the hold of a
fail tier whose session ends on the next tick. The baseline reads an arm or a
hold again after that tick (2.5 s) before it judges. One that the next tick
cleared is not a leftover. One that a run left behind stays, because it holds
for a job that does not come back. A cooldown phase that ends by itself is
not a leftover.

The cooling engine's attention is judged first
([The operator's attention](../technical/forgefirm/cooling-engine.md#the-operators-attention)).
A failure that waits for its acknowledgment, its cause gone, blocks the
next job: the baseline acknowledges it (`POST /cool/attention/ack`),
records it as a leftover, `attention`, restored, and waits 1.5 s for the
engine to release its red flash at its next tick before the LEDs are read.
The notices of faults that cleared on their own block nothing and are not
leftovers. The baseline reads them before a run and leaves them standing,
since the panel's notices may be the owner's own. After the run it names
in the run's log each notice the run raised (one that is new, or one from
before that was counted again) and dismisses those. The engine dismisses
by sequence number, every notice up to one, so when a notice from before
the run still stands none is dismissed, and the log says so.

A takeover run
also captures the kernel attributes that the controller owns, on entry,
and keeps them in its marker. At its end it locks the latch, acknowledges
an underrun so that forgectrl starts on an idle kernel, and writes the
attributes back, before forgectrl restarts. A program still playing gets
a controlled stop first, and the attributes go back only once the kernel
is idle; a program that plays on keeps them, and forgectrl's probe halts
it. The probe writes the attributes that its own move needs, and the
controller writes its configuration at its start. An underrun or a
program found at the end, a forgectrl that does not start, and one that
does not answer after the start are leftovers of the run. When forgetest starts and finds a takeover that a
dead forgetest never ended, it writes the attributes back only to a
machine nothing else drives: with a process still holding the pulse
device, the kernel still running, or forgectrl already up, it locks the
latch and leaves the rest. The runner waits for the supervisor of
forgectrl to settle (motion verified, or the verdict of the ladder) before
and after each takeover.

**Power-cycle before a campaign.** forgetest takes a **fresh-boot
reference** once for each boot (`/data/forgetest/boot-<boot_id>.json`),
only in the first ten minutes after boot, after the supervisor settles. It
is the whole idle picture of this machine as the image boots it. The fixed
values (`FIXED_SYSFS` in `baseline.py`) are compared with it and each
difference is logged; a leftover is judged against the fixed values
themselves, not against it. Take
it after a **power cycle**, not after a warm `reboot`. The true fresh state
of the machine is the powered-on one. That state is the own lamp and sensor
defaults of the PIC, with the start-up writes of forgectrl on top.

A displaced head is jogged back along its own path, by the X/Y delta that
the kernel measured. The delta is bounded to 100 mm, and Z is never
touched. Beyond that,
the counters are reported and the run must be fixed. A run that re-zeroes
the counters on purpose (the connect of cloud mode) tells the runner so
(`ctx.counters_rezeroed()`) and hands the head back itself, by the travel
the cloud client logged for the service's motions. That jog runs with no
reference and so no soft limits, so it takes the same bound and the same
slow feed: past 100 mm on an axis the head is left where it stands and the
run fails.

## The gate

`scripts/release.sh <version>` builds the release image, reads
`/etc/forgefirm-manifest.json` out of the release rootfs, and runs:

```
scripts/acceptance-gate.py releases/v<version>/acceptance.json <manifest>
```

The gate requires:

- the signature of a bench key that `releases/allowed_signers` holds, over
  the artifact's self-hash, and the self-hash intact (it catches a damaged
  file; the signature is what an edit cannot make again);
- `authorized: true`;
- the catalog in the tree identical to the catalog of the artifact;
- for each test, a recorded PASS whose fingerprint equals the one
  recomputed from the release manifest;
- each recorded PASS earned on its pins as built, whether it was inherited
  or not: the release is a build of its own, so a PASS whose verdict is not
  clean, or that carries none, speaks for it no more than for another;
- inherited results not core. Whether a result was inherited is read from
  its record: a record from another campaign than the artifact's is
  inherited, whatever the artifact's flag says, and a flag that disagrees is
  refused;
- each recorded PASS after the last invalidate-all in the bench's log, by
  the place the artifact carries for each (`invalidate_epoch` holds the
  invalidate-all's, whether or not a campaign followed it);
- no FAIL or ERROR on a test's fingerprint that asked for a disposition and
  has none, and no leftover charged to it with none, whatever
  invalidate-alls came after it;
- each recorded PASS newer, by its place in the log, than every FAIL or
  ERROR on its fingerprint, and than every leftover on the laser's safety
  state charged to it, answered or not. A leftover record that names a
  safety item is one, whatever its own flag says.

Any problem stops the script before the sign step.
`FORGEFIRM_ACCEPTANCE_SKIP=1` bypasses the gate on purpose and prints a loud
warning; only the value `1` skips, and any other value stops the script. It
is never the default, and `--publish` refuses it. A build whose gate was
skipped is signed with the dev key, which no machine trusts, so it installs
only with the machine button pressed for it, on every machine, wherever it is
uploaded. When the gate accepted the artifact, it is staged and attached to
the GitHub release next to `forgefirm.fw`, and listed in `sha256sums.txt`
with everything else attached. When the gate was skipped, no artifact is
attached: the release carries `NO-ACCEPTANCE.txt` instead and is marked a
prerelease, so a rootfs no campaign authorized never travels with a proof
that reads as its own.

Because the dev image and the release image are built from the same tree in
one `bitbake` run, their manifests have the same identity. A pin bumped
after the campaign shows up as a fingerprint mismatch on exactly the tests
that cover it.

A path that no catalog test covers is in no fingerprint, so the gate cannot
see a change there. The pipeline's host-test gate answers for those paths on
the same manifest: the coverage lint runs on the release build's manifest,
and the CI run of each host test's workflow at the commit the release pins
must have passed ([Release flow](release-flow.md#the-pipeline-scriptsreleasesh)).
