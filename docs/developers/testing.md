---
title: Test
---

# Test

A feature or fix is not complete until it is proven. The order of preference for proof:

1. A host test that runs in CI.
2. A bench drill on [the bench reference](../technical/machine/index.md#the-bench-reference),
   recorded in the commit message that carries the change.
3. Documented reasoning.

A change that can put energy where it was not commanded gets a regression
test with the feature or fix, not after it ([Contribute](contributing.md)). This page
is the inventory. It lists the host tests in each repository, the CI
workflows, and the tests of the acceptance tool. It also gives the coverage
rule that connects a code change to the release gate.

## Host tests, for each repository

| Repository | Command | What it proves |
|---|---|---|
| `kernel-module-glowforge` | `make -C tests check`, then `make -C tests clean` and the same at `-O0` under the undefined-behavior sanitizer: `CFLAGS="-O0 -g -fsanitize=undefined -fno-sanitize-recover=undefined" make -C tests check` | The kernel-independent parts of the module, built with the host compiler against `src/`: `interlock_test` (`cnc_interlock.c`), `backtrack_test` (`cnc_backtrack.h`: the ring arithmetic, the deceleration tail, the dead stop, the run-start gate's answer, and the run start's claim, the stop that refuses it and the fault at its commit, and the reboot stop: enables and runs refused after it, every stop's pin set, the state it leaves; the state table, what each command does in each state; the enable's gate and the rail's error at its commit; the disable's rail-off rule, never in a fault; the motor settings and the motor lock's values; a fresh open's resets; a write's admission and its room, and its tail published to the engine only while a run plays; the driver data's life (`cnc_life.h`: freed at the later of the remove and the final close of a pulse device file open then, every file operation answering `-ENODEV` once the remove has marked it gone, an open then taking no reference); the resume value; the stepper faults (the edge the interrupt takes, the line its cookie carries, what the tasklet takes and latches, a fault on any line stopping the driver from every state but a fault, and the state the driver loads in over its fault lines, disabled or a fault); the mark an oops leaves, under which an enable from a halt's idle is refused; and the stop, the halt, the disable and the enable over the driver's recorded steps (`cnc_cmd.h`) against a fake machine: every table cell and every refusal of an enable, with their locks, their answers and the machine they leave, the shut-down mark read before the driver's mutex is taken and again under it, each refusal for it named, a disable in a fault that changes nothing, and a disable with an enable or a fault landing between its two parts; and the text each command attribute takes (`attr_parse.h`), by the name of the file written: `run` and `enable` on `1` alone, a refused text starting nothing and leaving the machine as it was, `stop`, `halt` and `disable` on any text that begins with `1`, any other text and an empty write refused), `pic_stats_test` (`pic_stats.c`, `pic_sampler_policy.h` and `pic_sampler_core.h`: the sampler's windows, their clear, the freshness age, the broken run, the rate, a read taken only with the PIC's ID, the read's time before its transfer, the tick grid, the readers' refusal under the lock, the exact `means` text and the snapshot's layout, a start or a stop that fails part way, the settle's bound at the probe and at a write of its parameter, text that is no count refused with the value kept), `heater_lease_test` (`heater_lease.h` and `thermal_safe.h`: a heater above zero lapses at its lease's end and not before, a write within the lease carries it on, zero never lapses, a refused write renews nothing, the parameter held to its range, the PWM timer's edge and its look at the lease, its phase from the level it kept rather than from the pad, a lapse on a rising edge, and the driver's sequences over its recorded steps: a TEC write's lease before its pin in one hold of the lock, the timer's edge that drives the TEC low only where its lease ended, a TEC write of 1 refused once the shutdown has begun, the order of the safe state, the remove, the shutdown and the panic), `pin_tables_test` (`cnc_pins.c`, `thermal_pins.c` and `io.c`, built against host stand-ins for the kernel headers they include, in `tests/hostinc/`: a pin set applied entry by entry in its order, a high-impedance entry made an input and never driven, any other driven to its level, a line the set does not name left alone; each stepper fault read on its own driver's fault line; the stop and shutdown sets park FIRE and drop LASER_ON_HEAD, CHG_PUMP and every STEP, the shutdown set adds the latch reset and the drivers off, the startup set takes the drivers out of reset and sleep with every enable on and holds the charge pump's line low, and the stop set leaves those lines and the latch reset alone, no set drives FIRE, the thermal safe set takes the heater and the TEC low, and every safety pin is requested at its safe level, the pump on; the SDMA pin table, and the probe's tree check that takes the GPIO bank only with every line on one controller at the script's bit), `pic_reply_test` (`pic_user_reply.h`: the reply to the last block write kept apart from the transfer buffer that every later transfer overwrites, and a failed write leaves nothing), `head_format_test` (`head_format.h`, `head_safe.h` and `attr_parse.h`: the head attributes' text, the level and on/off values a write takes, the laser latch pair's fail-safe read, a failed read never shown as a value, the safe attribute taking only a 1, the emitter and lens writes refused once the head's shutdown has run, and the head's safe state and shutdown over the driver's recorded steps: every step in one hold of the lock, at the shutdown the mark first so a write waiting at any step is refused, every step tried and the first failing step's error returned), `head_verify_test` (`head_verify.h`: a head write read back and written again until the register holds it, a bounded number of times, a failed read never taken as proof, a group bit judged on itself; and a read the bus drops read again, as the probe reads the head's identity), `latch_holders_test` (`latch_holders.h`: the laser latch's holders, what each write to `laser_latch` and `laser_latch_cooling` makes of them and of the latch line, every holder holding after a final close, FIRE driven only when no holder holds), `ledtrig_smooth_test` (`ledtrig_smooth_fade.h`: the smooth trigger's fade, every writer's button pattern put out at any step settling dark, a fade to any level settling on it, and a step whose corrected brightness equals the last one sent sending nothing), `feed_test` (`cnc_feed.h`: when the charge-pump feed toggles, only during a run and only while the liveness token is younger than its lease, across the tick counter's wrap), `pwm_duty_test` (`pwm_duty.h`: a duty fraction's high time at the module's periods without overflow, the stored duty changing only when the PWM took the new one), `ramp_test` (`cnc_ramp.h`: the saturating deceleration, the clamped acceleration, the bytes a resume's acceleration plays, the refusal of a shorter lead, the bytes a deceleration plays, where a controlled stop's deceleration starts, and a ramp's age as `ramp_age_ms` reads it), and `sdma_script_test` (`asm/sdma.asm` as the module's assembler builds it, played on a model of the SDMA core with the driver's run starts and stops: the script writes the bits of the module's SDMA pin table, every GPIO word carries its own byte's laser state across a stop on a lit byte, a run's first power byte is applied after a stop, a backward run plays exactly the bytes played forward across the ring's start of a wrapped ring and down to the dead stop, and reads no slot behind a preloaded job's first byte, the next run plays on from the head it leaves, and over a stream with a power byte before every step byte the longest backward run the module allows stops inside its history). Each test is a standalone binary that returns nonzero on failure. `channel0_lint.pl` checks that every channel-0 transfer in the stepper driver reaches `cnc_engine_note` with its call site's kind, and `pic_bus_lint.pl` that the PIC driver reaches its bus only through `pic_bus.h`'s rules. `start_lint.pl` checks that the module calls the run start's claim and the stops that refuse it where their rules need them, and that a plain run start writes the zero idle laser sample to the register itself. It also checks the call sites of the other rules: the stop, halt, disable and enable sequences and the ops of their table reached by those four commands alone, the claim written only where a writer may, the Z step's and the data clear's answers from the state table, the rail on only at the enable's power-on (no run start touches it), the Z pulse and the motor settings under the lock, a fresh open's resets, `free`'s lock and error, a write's admission and room, its tail published only while a run plays and by every run start itself, with no condition around that publish and no `goto` in the run start, the byte total under its lock and the position's reserved bytes zero, the unlock's FIRE drive, the FIRE drive restored only by the run start's commit and the unlock, no other GPIO driven as an output but the decay pins, FIRE's pin named only where its rules place it and no GPIO reached through a descriptor call, each pin set applied only where its rule is and the stepper drivers' reset, sleep and enable lines driven through the sets alone, the driver's state written only by the stop at once, the run start's commit, the commands' idle and the load, and once in the probe, the motor lock written by its attribute alone, the ignored fault lines by a fresh open and their attribute alone, a command named in the driver nowhere but its own definition, the fault tasklet never disabled and the fault interrupts freed only by the probe's unwind and the remove, a pin set reached by its pointer's name alone, the resume value, the fault tasklet's stop ahead of its log lines, and the script's register taken from the tree check. `make check` also runs `teardown_lint.pl` over `src/`: every driver's shutdown hook and `suppress_bind_attrs`; the stepper driver's remove, which first stops the engine and parks FIRE with the driver marked shut down, then deregisters the pulse device and marks the driver data gone with no file operation in flight, frees the fault interrupts and kills their tasklet before its hardware teardown, cancels the charge-pump, ramp and sampler timers before it releases the GPIOs, and ends by giving back its reference to the data, which is never allocated by devres; the probe's unwind, which frees every fault interrupt registered (a registration that failed part way included) before it frees the data; the pulse device's table (open, write, lock, seek and release, no read or fsync); the head's and the PIC's remove, which take away every writer of an output (the attributes, and the PIC's LEDs, whose queue is drained, and sampler) before the safe state; the smooth trigger's one send, made only when the corrected value changes, a store's wake-up that always sends, and a fresh trigger's reset; the PIC's LED writes, one pending value per LED with nothing allocated, the work writing the value stored; the stepper fault injection inside the `#ifdef GF_FAULT_INJECT` part of its regions alone (never an `#else` part), no other preprocessor line of any `.c` or `.h` file under `src/` (`src/uapi/` included) naming the macro in full, the Makefile, every `#` to its line's end dropped, naming `GF_FAULT_INJECT` in full only in its two lines (the `ifeq ($(GF_FAULT_INJECT),1)` and the `-DGF_FAULT_INJECT` under it) with no include directive at a line's start, and no `Kbuild` file (the lint does not read a file outside `src/` or one that is not a `.c` or `.h`, a name built from pieces or split across lines, a name after a quoted `#` in a recipe, or an include or a file read inside an `$(eval)`: the `build` workflow's check of the default module holds the rule for every shape); the probe's tree checks (the script's GPIO bank and bits, the timer's SDMA event) and the PIC probe's settle hold; the PIC's level write and range write through their 10-bit rule; the functions that carry a rule held whole, each error naming its rule (the shutdown hooks, the reboot stop and its mark, the run start's refusal before the run start's claim, both drivers' crash handlers, the thermal driver's ops, timer edge and writes, the head's safe state, its shutdown, its dead man's switch handler, its safe-state ops, its SMBus and held writes, the sysfs writes that call them, and `head/safe`; the stop, halt, disable and enable and every op of their table, each op with its header; what the ops end in (the power-on, the rail's off, the power-off and the stop at once); the fault interrupt's handler, its tasklet (the stop before any log line) and the load's read of the fault lines; the line that names a refusal for the shut-down mark; the latch line's drive and the final close; a fresh open; the controlled stop's start; a ramp's end, noted at both of its ends, and the ramp's age read under the lock; the fault interrupts' free; the laser latch pair's, the Z step's, the live-feed declaration's and the on/off stores' writes); the PIC settle's parameter on its clamping set callback, held whole, the latch pair's, the Z step's and the live-feed declaration's attributes on their own stores, each macro's on/off store the one call to its function, and the five command attributes each on the commands' one store, which calls the command only for a text the written file's name takes, the commands reached from nowhere else in that source but the dead man's close's halt; the PIC settle's parameter named only by its definition, its set callback and its readers, and read once and spent as read by the PIC's transaction; the pulse device's final close locking the latch; the pulse device's driver-data macro held whole; each notifier's callback set once; no preprocessor conditional in the rule headers the host tests compile beyond their include guards and their kernel-or-host includes; the driver loaded disabled; the notifiers registered, the refusal of a run start with the driver's own flag, its branch and its shutdown pin set, and the head made safe at probe and at remove, each a statement of its own in no block but plain ones, with no goto past it and, in a probe, no return before it but a failed probe's or the disabled guard's; the crash and reboot notifiers unregistered only by the stepper driver's remove and the thermal driver's unregister op; the thermal driver's crash notifiers below the stepper driver's; the PIC's zero (all zeros) as its bus's pre-close; the ops tables' members; the shut-down marks written only by the stop, the oops handler and `head_safe.h` and reached by no address or offsetof, the leases only by `thermal_safe.h`, the TEC's and the heater's pins named only by their ops, the timer and the TEC's read, a GPIO attribute only the pump's, the head's SMBus writes only through its locked helpers; and the interlock's switch device taken from the device tree alone; none of it under `#if` (an `#else` included, a `%:` digraph or a spliced line read as the preprocessor reads them), an `if`, `while` or `for` on a constant, a `#define` (in a source, or in any header but the one that owns the name) or a build flag's `-D` of any name a held text holds, a build flag's `-include` or `-imacros`, or a second definition. |
| `kernel-module-glowforge` | `build` | The host tests, at `-O2` and again at `-O0` under the undefined-behavior sanitizer. Then a cross build of the module with `KCFLAGS=-Werror` against the linux-fslc revision the image builds (the `SRCREV` of meta-freescale's `linux-fslc_6.12.bb` at the commit `forgefirm`'s kas lock names), with the Glowforge BSP overlay and patches applied by `git apply`, which takes a patch only as written, and with the `imx_v6_v7` configuration plus the `glowforge` fragment, given a `GF_MODULE_VERSION` as the image's recipe gives it. The module built that way must hold no stepper fault injection (no `inject_fault` string, no `cnc_fault_inject` symbol), and a second build with `GF_FAULT_INJECT=1` must compile it, also with `-Werror`. |
| `grblHAL-glowforge` | `cmake -B build && cmake --build build` (the driver's sources and its tests are held to `-Wall -Wextra -Werror`), then the nine test binaries under `build/` | `switch_map_test` (the switch-map decode truth table), `laser_arm_test` (the arm flow: its gates, with the arm refused under a verdict that blocks and the engine's acknowledgment waited for inside the fan grace; the button wait, where a press counts only after the button has been seen up; one arm for each job, with the window kept through S changes and M5/M3 toggles; the verdict's pause and fail tiers under an open window; the re-arm of a held job and the sender change that cancels it; a jog that does not hold the window open), `latch_test` (the latch writer: retries, the fault on a lost lock, no latch write at a run start, the latch locked at the exit before its drain; the kernel run requests: the run gate (no request while the kernel plays, and a run only over exactly the bytes that the stream wrote for it, so a stop's residue, bytes that another writer added, or a state or a count that cannot be read faults the stream), the request that waits on a playing kernel and ends with its stream, the underrun under it and at a run start, the retry asked for once and read with the state after it, a refusal at idle other than on an empty ring, a run start that finds its bytes gone, no run over a failed stream, and a stop behind a run request a stream fault lands across; the mid-run check: a kernel that stops under a live stream, by an underrun or another writer's stop, faults it with no run over the residue; no second alarm for a fault another thread lands during a state read; a reset's dropped backlog leaves no step in the ring; the reset during motion: the kernel's stop and the clear, whether or not the stream's run is still the engine's, the dropped backlog, the dark pad behind a lit byte, and the position read-back: the step the core counted for a pulse start that never came, the backlog, and the residue from the kernel's step counters, a count that cannot be read or a counter zero under the clear's read losing the position, and the null sink's clear with no seek, a reset that lands after the core's own idle ended the stream, which still gets the stop and the read-back while a device handed over owes nothing, and a failed stream's reset during motion that owes no read-back but still clears the residue), `cooling_test` (the verdict client: the tiers by name, the stale pause, a stamp ahead of the reader's clock taken as no verdict, the per-poll enforcement, the arm-time gate that waits on the engine's acknowledgment, and the pause tier's lit deceleration and its bound at the defaults, at the floors and at the cap, the clear's resume once the hold has completed, and the engine's verdict file with `GFSINK` set, whatever `GF_VERDICT_FILE` names), `switches_test` (a lid cancel in flight with the switch device gone; with `GFSINK` set, no switch source from `GF_SWITCH_FILE`), `serial_test` (the RX ring under a sender that ignores flow control, the banner on connect, the TX stall bound, the keep-out: a sender from the network turned away, one from the loopback admitted, the line in flight; the `-b` listen address: an IPv6 literal as written, an IPv4 literal in its v4-mapped form written whole, a host name and a short dotted form refused; the start notice, run through the entry point: one line that names the overrides in force, names only, none when none is in force, and no test hook with `GFSINK` set; its two lists held to the sources, a getenv with white space before its parenthesis included, and each test hook in the environment read only through `gfio_test_hook` and each exempt argument matched once), `lens_home_test` (the lens reference and the homing key clamps), `xy_scale_test` (the pinned settings, and the bounds on the rates and accelerations: a write past one refused, a stored value held at it), `ctlport_test` (the controller port's outstanding line: a sender line that comes behind it inside an open envelope stays held until the envelope closes, and a jog whose client hangs up before its status is canceled as it starts). The host build is the null-sink controller (below). |
| `grblHAL-glowforge`, with the harnesses from `forgefirm/scripts/bench/` | `python3 <harness>.py build/grblHAL_glowforge`, on a build configured with `-DGFMCODE_WAIT_S=5.0`, for `laser_stream_test.py`, `laser_lifecycle_test.py`, `z_envelope_test.py`, `xy_mode_test.py`, `planner_blocks_test.py`, `ctlport_test.py`, `mcode_test.py`, `envelope_test.py`, `manual_home_test.py`, `cool_report_test.py`, `tray_test.py` and `code_inventory_test.py` | The laser pulse-stream emission rules, the operator-armed-window lifecycle (below), the Z and X/Y envelopes, the XY microstep modes and the rate and acceleration bounds, the planner buffer depth, the controller port, the M-code wait and the parser's refusal of a `G49` with a decimal, the bed-size envelope, the manual home, the cooling report's secret, the crumb tray, and the code inventory: `tests/codes.json`, the G-codes, M-codes, `$` commands, settings with their defaults, and realtime bytes the controller takes, which the [G-code reference](../usage/gcode-reference.md) is held to (`code_inventory_test.py build/grblHAL_glowforge tests/codes.json`; `--write` rewrites the file from the controller). |
| `forgectrl` | `cmake -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS=-Werror -DFORGEEXT_SRC=<forgeext checkout>/src && cmake --build build`, then `ctest --test-dir build`; without `FORGEEXT_SRC` the configure leaves out `holds_wire_test`, and says so | One binary per module, `tests/*_test.c` (each a ctest case; `fflog_e2e_test` runs inside `tests/fflog_e2e.sh`): among them `super_test` (the controller-mode supervisor, one lifecycle pass at a time: death as a signal, the runner and the kernel before a respawn, the enclosure before every spawn, the lever reaching a probe, the safing write's retries, the live-feed declaration taken down behind the safing pair at every reap and at a SIGKILL (behind the kill's own pair), an underrun at the respawn acknowledged with a stop and the controller started in that pass, and one whose stop the kernel refuses not started into, the broker failing closed, the fail-tier restart with the safing pair before its SIGTERM, the probe's faults and the kernel state it finds (a stepper fault the probe's own move raises at any rung, or a state it cannot read, ending the ladder before its next rail-off rung, and a refused enable written once), the ladder's rail-off times, each rung longer than the one before, a check's hand-back that ends its own takeover alone, a kernel left disabled under a motor release left disabled, with no probe and one warning logged, the lens reference dropped at every reap and swept before the next GRBL controller, the head made safe at every reap, expected or not, once at a daemon's start before its probe and sweep (`super_init`), or as a takeover ends an unmanaged controller (at a mode switch too, after a `/controller/start` lifted the standby, or over the stop lever's suspension), or at a mode switch over a standby whose unmanaged controller ended by itself, before the probe and the fork, a controller that dies with the thread that forked it, and the spawn's child that exits 125 before its exec when its parent check fails; the daemon's stop, its safing pair at once from the stopping thread and the controller's SIGTERM from it, a busy controller ended the deliberate way by the lifecycle thread before that thread ends, nothing started after (no controller, no mode switch, one in flight ended at once, no probe); the stop lever's pair and the controller's SIGTERM before its first wait, and its wake, its answer beside an unmanaged controller, and its hold kept when its wait runs out; a deliberate stop counted as expected, the backoff's 30 s cap, a mode switch that answers a motion fault when the probe finds it; nothing moved before the daemon's listener is up; a controller's environment the allow list alone off a host test, and no descriptor but the broker's past its exec, close_range refused or not), `cool_engine_test` (the cooling engine by inclusion: the hang dead-man, the fail tiers' stop hook, the verified fan writes, the intakes fitted, the pump and the TEC written every tick and a failed write named once until one takes, over-temp's cooling airflow as a state (a diagnostic's release and a smoke phase's end included), the quiet hold's posture and a pump hold the engine applies at idle alone (not in a warm-up, a smoke clear or a cooldown), a pump hold set inside a session's opening tick or under a rising gate given back in that tick, the opening tick's fans with it, a hold the bench tools ask for once a session has opened refused (fans only too, five ticks into a run as well) and a release taken, a pump hold refused in a smoke clear and every hold under over-temp's cooling airflow, a hold standing when the coolant crosses its ceiling released in that tick with the cooling airflow and the TEC as with no hold and OVERTEMP's reason kept, in a cooldown as well as at idle, and one asked for right after that release refused, a fans-only hold in a cooldown taking the TEC off with the fans, a pump hold past its bound released with its pump, a diagnostic's release putting the phase's fans back, the pump back on before a warm-up's heater, the TEC off and the pump on at both sides of the shutdown's join, the verdict file's keys and its stamp, the armed window's acknowledgment held until the extension host names the window and every extension package's group reads still, and off the verdict file the moment its window's close, or a new window's opening, is reported), `status_test` (`machine_is_idle` and the camera privacy gate's lid read fail closed; the sys, grbl and lens blocks of `/status`), `enclosure_wait_test` (the enclosure read, and the motion probe over a stand-in head accelerometer), `jobrun_test` (the job runner and the daemon's own Grbl sender under it), `sanitize_test`, `debayer_test`, `camhealth_test`, `cool_gate_test`, `picsnap_test` (the PIC sampler's snapshot as every PIC reader takes it: served while current and not taken before, else the attributes), `holds_wire_test` (the extension host's real hold files read by the engine's reader, built from forgeext's `holdkeep.c`; the holds and required-holds directory literals held to forgeext's, and a required-hold marker with no hold file holding alone), `airflow_test`, `accel_test`, `flowwatch_test` (the coolant flow watch's arithmetic, and the watch on a model of the loop: the hold, the falls, the yields, the setting), `flowrun_test` (the watch's heater writer on a fake clock and sysfs: no readings, the kernel's lease, the engine taking the heater, an engine that stops ticking, the corrected readings under the 45 °C rail, the setting turned off), `lenshome_test` (the hunt's bound counted in steps, an old marker, the stop input), `wizlive_test` (the live session's exit, wizlive.c by inclusion: the lens stepped only with no controller and the engine idle, else the marker dropped; the posture and the controller handed back), `coolfmt_test`, `auth_scoped_test` (the guards' judgment of a scoped token, and the loopback peer check), `mp4mux_test`, and the rest. `tests/fflog_e2e.sh` proves the full logging path on a host against a private rsyslogd; `tests/senslog_read_test.py` runs the sensors log bundle reader over the golden records; `tests/test_routes.py` holds the route table: every route the panel calls is registered, every route carries its capability, every route served read-only over plain HTTP is guarded as a read and every other route has a guard of its own, the dev server's settings keys and route capabilities are the daemon's tables, and every page carries the page policy, and the daemon's two lists of environment variables, the overrides and the test hooks (read only through the gate in `src/testhook.h`), which its start notice names; the panel's diagnostic-start retry text held to the daemon's refusal text; and every fork in `src/` made by the stop-signal helper (`stopsig_fork`), no other file calling `fork`. `tests/wizard_walk.py` walks the first-run page as bundled, in headless Chrome against the dev server's mock, from the documents to the choice onto the panel, and again, from `tests/host_setup.sh`, against the daemon it starts; against the mock, a diagnostic start on the panel that the cooling engine refuses goes once more a second later, and not after a later press or the operator's Abort, which also clears the press's starting text, and a start refused for another reason shows at once and goes once. `tests/host_start.sh` runs the built daemon on a host with its machine paths in a temporary directory: one read answered from the hooks' paths (the run directory's motors.released marker seen by both of the status's run-dir readers), no controller started, and the start notice naming the overrides that are set, names only; started again with no host-test gate, the six test hooks set are ignored and named as such, the read comes from the machine paths (the marker unseen), and iw's stand-in runs. `tests/host_init.sh` runs a copy of the init script against a stand-in daemon: a start passes none of the caller's environment, a stop returns once the daemon has exited, a restart never runs two daemons, a daemon whose wrapper is gone ends through its own stop, and a daemon that does not stop is killed past the bound. `button_test` (the ten-second hold and the press's wait on the clock, the wait thread joined once), `stopsig_test` (a SIGTERM handled on another thread ends the daemon's wait) and `fflog_test` (the emitter's send under the lock a reconnect closes its socket under) are among the unit binaries. The other host scripts take the image's ulfius, which `tests/ulfius_image.sh` builds from the `forgefirm` recipe: `host_routes.sh` brings the controller up on a host (the report channel, the event streams' cap, the motion routes to the port, the extension and setup routes, the daemon's stop landing its safing pair while a request it waits on is still open, and a daemon whose listener cannot start leaving through its stop with no broker opened, no probe move and no controller); `host_ext.sh` drives the extension host's routes against a compiled stand-in for the host; `host_setup.sh` the setup gate, its consents, the checks, and the first-run page walked against the daemon; `host_lease.sh` the machine lease and the requests refused in its name; `host_guard.sh` the factory return refused without `confirm=1`, the slot inventory, the setup record's routes, the log tree, and the sanitized export; `host_lan.sh`, as root in a network namespace, the writes from a LAN peer sent to HTTPS and the camera key read from the LAN; and `host_update.sh` the release check against a local release server, an update job's lease, and the update routes on a scratch slot table (the test hook `GF_SLOT_DIR` stands a directory of files for the slots, with stand-ins for `ffboot`, `fwup` and the verification's mount): the download's version and tag, the apply's guards and its archive named by SHA-256, the downgrade on the button, the incomplete mark, the boot selection under the update lock, the factory return, the daemon's stop during a write, and the reboot, the boot selection, the factory return and an update's start each refused under every job state. |
| `forgeext` | `cmake -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS=-Werror && cmake --build build`, then `caps_test`, `manifest_test`, `version_test`, `state_test`, `super_test`, `holdkeep_test`, `httpreq_test`, `api_test`, `evfeed_test`, `lookups_test`, `settings_test`, `quota_test`, `FWUP=<fwup> python3 -B tests/install_test.py`, `tests/ffx_test.py`, and as root `./build/quota_test` again, `FFX_MIN_LANDLOCK_ABI=4 ./build/sandbox_test` (a kernel whose Landlock is older than ABI 4 fails it rather than proving less), `tests/netrules_test.py`, `tests/run_test.py`, and `tests/sdk_test.py` | The [extension host](../technical/forgefirm/extensions.md): the closed capability list, the manifest parser and each way of being wrong, the firmware's own version file (`version_test`), `state.json`, a package's own settings against the schema its manifest declares, and writes the disk refuses leaving no descriptor open and no lock held (`settings_test`), and what a package's data directory holds against what it asked for, in bytes and in entries, a file it unlinked while it holds it open or mapped included (the mapped one counted as root, and a measurement that did not complete where the kernel refuses the look), and a measurement that did not complete, a listing that fails part way, a directory swapped for a link while it is measured and a tree of more entries than the bound, and more mappings of unlinked files than the bound, included, and a file removed while it is measured, which holds nothing (`quota_test`); `install_test.py` drives the built binary against real archives made with fwup and throwaway keys (the tiers, the product gate, a firmware key, a swapped payload, hostile payloads, the key pin, conflicts, the budget, the integrity check, a rollback to the kept predecessor, an install refused after `current` turned, `current` left by a crash on a version the state does not name and turned back at the next prepare of the root, and `current` pointing at `..` or at a name too long to read turned back with nothing dropped, a staging still held by its command and an entry under `pkg/` that is no package id left by a prepare, removal, a wipe that takes `settings/` whatever the state reads), and nothing a refused archive brought stays behind, and a removal a running package races (a directory moved up or out of its tree, a link swapped in after the look, made by `race_hook.so`) stops inside the tree; `sandbox_test` starts a real child under the launcher (root and cgroup v2) and looks at it from inside and from outside; `super_test` runs the supervisor's rules against fake operations and a fake clock (a quarantine whose write fails is held until it is written or the operator lifts it, for a crash, a freeze and a measurement; a service the sync holds out stopped with the sync's reason; a kept quarantine taken up for a stopped service and refused for a running one; a start whose names are being looked up put off with nothing counted and the stagger not spent; a service healthy only on the install it was started from; the status file written whole at any size; the removals of predecessors due kept one per package, the latest, with its install's stamp, and taken up only in a turn whose armed window reads closed, the host not stopping; the host's word on the armed window (the window a turn froze for, quiet, and a start only once its file is not quiet); a removal taking only the predecessor of the install it was put off for, over a root of the test's; the healthy mark taking a predecessor only from the record the service was started from); `lookups_test` holds the answers table the allowlist's names are looked up in to its bounds, over a stand-in resolver and a fake clock (an answer used for 30 s and asked again after it, a full table refusing a new name without asking, a lookup given up at 60 s and its late answer discarded, a name under way not asked again, and the cap on lookups inside the resolver, which counts a lookup given up until it returns), and reads a route table of its own as the host reads the kernel's for an IPv6 answer (which routes say on-link, a prefix that ends inside a hex digit, a table that cannot be read or not to its end, and no table); `holdkeep_test` takes what the host says for a package's hold through every case and runs the keeper against a real directory (fresh while the main loop speaks, stale when it goes silent, a clean stop leaving the required files); `httpreq_test` feeds the API socket's request reader what it takes (a byte at a time too) and what it refuses, each with its status; `api_test` runs the broker's judgment over a fake machine (a capability not held, a machine never asked for a package that may not read it, an answer that is no JSON object, the hold's one closed form, and the events poll: its body's form, what comes back after a sequence number, and when the broker is told to make a request wait); `evfeed_test` feeds the server-sent-events reader the lines forgectrl writes (half an event, a keep-alive, a goodbye, a line longer than it holds) and runs the ring a package reads from (where the present is against the beginning of what is held, a place the feed never had, and a reader a whole ring behind told what it lost), and runs the feeder against a listener that closes every connection, with the wall clock an hour ahead and stepped back inside the feeder's backoff, and fwup's and nft's bounds with the wall clock stepped ten years ahead; `netrules_test.py` loads the image's rule file into a network namespace with a peer on a veth pair and drives the allowlist (a stand-in resolver's two slow names taken, each inside its own bound; a LAN name the operator typed taken and the same name in a manifest refused; a typed name that answers the machine refused, inside an IPv6 address in each form the host reads too, an address that carries two included; a manifest's name refused in the local-use NAT64 prefix and in an on-link prefix beside a /128 address); `run_test.py` runs the host itself in such a namespace against a stand-in for forgectrl's read-only routes and four real packages: the stagger, the confinement, the API socket used by real sandboxed services (self, the relayed mode, a hold raised and cleared, 403 without the capabilities, sixty requests in a row, the socket's owner and mode, a caller that is not the account), the holds (fresh, raised for a required package that keeps ending and never flickering clear, named for forgectrl, gone with extensions off and safe mode), the armed window, quarantine (one the host could not write, held through a destination the operator names, across a kill and restart of the host, taken up at the first turn the state reads when it could not be read at the start, a kept record the operator lifted since dropped at the next host's first turn, and lifted by the operator's enable, one inside the host's turn included, but not by one just before the measurement that set it; a manifest it cannot read; a file unlinked while held open; a removal inside a measuring turn; a package whose tree is gone by hand said and left while the host starts and runs the others, and one enabled with no tree held out by the next host, never started, in words that name its manifest), a predecessor's removal not done inside an armed window open at the healthy mark, put off by the lock after it, and taken up once the window has closed and the lock is let go, the status file naming the window its services were frozen for (inside the shutdown grace too) and saying quiet when nothing runs, a host whose quiet file cannot be written starting nothing, and a host the wrapper starts again writing its file before any of its groups holds a process, a start the machine is not ready for counted against nobody and one the package's own tree fails counted, a listener's grant read at each start, a root mount that is not shared, a start put off while its name is looked up and not ready once its resolver has had 5 s, a full `/data`, a LAN name refused in a manifest and taken where the operator typed it, a second host refused, a killed host's services swept by the next one, safe mode, a clean end, the init script's second start, respawn, and stop, the host's start notice naming the environment overrides in force, and its list held to the sources; `sdk_test.py` runs the author's kit (`ffx.py`, `ffx.sh` through curl, and `ffx.h` built static), each as a real package under the host; `ffx_test.py` holds the author's tool to `ffx lint` agreeing with `forgeext inspect` on every fixture, runs pack, keygen, and new, refuses to record an archive that a zip tool reads otherwise than the host, and checks that `ffx install` and `ffx logs` send nothing over a connection whose certificate is not the remembered one; `install_test.py` also keeps an index only under the index key, never the extension key. |
| `python3-gfhardware` | `(set -e; for t in tests/test_*.py; do python3 -m unittest -v "tests.$(basename "$t" .py)"; done)`, with a `Glowforge-Utilities` checkout beside the repository: each module in its own interpreter, as CI runs them, and the first module that fails ends the loop with a failing status | The cloud client: the run loop and its holds, with a model of the hardware button latch under every run start and resume (`test_machine_lid_button`), the head emitters put out (`test_leds`), the pulse feeder and its power-before-fire check on a job's bytes (`test_feeder`), the homing runner's exit (`test_gfhome_exit`), the lid gate, the limits and the engine's verdict file as the client reads it (`test_limits`), the kernel wrapper, the lens axis and the verdict-loss fallback writes against a scratch sysfs (`test_cnc`), the shared machine glue. |
| `Glowforge-Utilities` | `python3 -m pytest tests/` | The service layer: the pulse header checks, the pulse source, the offline service, the dispatch, the firmware policy. |
| `forgefirm/forgetest` | `python3 -m unittest discover -s tests -v` | The acceptance tool: the campaign rules, the fingerprints, the artifact build and its verification (the decision of the release gate, with the negative fixtures), whether a result was earned on its pins as built (`test_provenance`, on a scratch machine tree), the layer's manifest classes run on scratch checkouts (a component's entry, the layer and kas hashes, the rules of the pin files, the installed-file hashes; `test_tree_manifest`), a PASS on uncommitted code followed through the entry, the campaign rules and the gate (`test_campaign`), the runner and the HTTP API end to end with a fake catalog and a fake bench tool, the hand-back and the runner's verdicts on a fake machine and a fake forgectrl (`test_baseline`, `test_takeover_position`: what a run leaves, what the pass before a run finds and whom it charges, a forgectrl that stops answering, a takeover's end; a test that runs either with no forgectrl and no kernel module says so with `FORGETEST_HOST_RUN=1`, and the hand-back then skips those sides by name), the suites replayed on the log lines of the machine, and the check that each log phrase the cloud suite looks for is one that the pinned cloud application can log; the judges that must catch a false PASS, each fed a passing and a failing record; the kernel drills over a scripted kernel on a fake clock (each phase that unlocks the latch, the list held to the suite's source, refused with the chain closed or the charge pump fed, reading the chain in every sample, relocking and failing at a press at each moment it samples, and locking the latch itself before it lets the pulse device go, on a return and on a read that fails; a run sample passing only dark behind both latches with the loop open; a loop that closes mid-run relocking and failing; the largest gap between two samples kept; the latch locked, the engine halted and stopped with the rail up before the loop is closed, and a loop left open failing the drill; the final close at idle relocking by itself, its unlock refused with the charge pump fed and relocked on a button latch that does not read set; K2 failing a resume that never ran; the backward run at the boundary declared streaming; the head's emitters off on every way out of the dead man's close; `test_kernel_suite`); the press a test asks the bench actuator for, made only where it cannot arm or resume a job unless the bench opted in, never while the button asks for one or on a reading that failed, judged again right before the box's request, and before a second request after a 409; a press the judgment withholds asked of the operator in words that are not the test's; a press the box may have made (its answer lost, or an answer that is no refusal) asked of nobody and watched until 20 s after its nonce at most, a pause press and an arm or resume press asked for by name alike, and only such a press; at the arm cue, the button watched for as long as the box can still make the press, on `press_now` and on the arm-press thread, the operator asked only after that, and nobody after an Abort; the client's nonce life and pulse limit held to the firmware's headers, a nonce the box says lives longer not used, and a loop request whose answer was lost waited out before the next one; a failed judgment's exception kept out of the operator's notice and in the log; a loop opened by hand for a failing box restored by hand; an arm-press thread that makes no press, and asks nobody, once its test's body has ended, and the end of the body waiting out a press under way, the box's pulse, and the time in which the box can still act on a press or a loop request whose answer was lost, whichever client sent it (`test_fixture`); an interlock loop left open a leftover (`test_baseline`); the dark job read back raw and compressed, and the dark prints' LASER_ON count read through the print and after it (`test_cloud_suite`); forgetest's own waits and windows on the monotonic clock, held through a step of the wall clock (`test_operator`); the image's rootfs lint and image check on fixture trees and small images; the SD card's boot step and the log rotation run as the image runs them; forgetest's own init script on a scratch tree (a second start leaves the running daemon alone, the daemon takes no environment but its `PATH`, a pidfile that names another process is not the daemon, and a stop sends TERM, waits, and kills a daemon that stays), the daemon's journal rotated under the daemon that holds the file, and a second daemon, on any address or port, that ends before it recovers anything; `release.sh` and `release-sign.sh` run against throwaway keys, a scratch checkout and fake deploy trees, through every gate and every check of the sign step, `mkfw.sh` with the host fwup and throwaway keys, and the host-test gate's CI judgment against a stand-in for `gh`; the acceptance gate's script run on an artifact for the whole catalog, signed with a throwaway bench key; the bench drills' heater, settings and hand-back paths on a fake sysfs and a fake control-panel API, the takeover drills that unlock the latch (`fire_test.py` B and U, `gate_a_kernel_drills.py` K3) on a fake kernel: refused unless the chain reads open by the catalog's guard, the interlock latch itself among its terms, and nothing else feeds the charge pump, the guard read again at the unlock, every sample judged as the catalog judges one and relocking at once, and the latch locked before the pulse device is let go on every way out, an Abort, a lost terminal and a Ctrl-C included, each halting the run of the drill it ends (K1 and K2 too), no signal cutting the way out short, and a Ctrl-Z ignored; and the live drills' soft reset on an Abort and on a give-up (`test_bench_safety`); the waits the null-sink harnesses under `scripts/bench/` share, each held through a step of the host's wall clock, the sender's wait for Idle after a jog, which waits for the jog to show (a report in another state, the head away from where a poll just before the jog put it, or 1.5 s with neither), and no bench tool naming a source of the wall clock (`time.time` or `time.time_ns`, a name imported from `time` or the module under another name, `datetime`, `CLOCK_REALTIME`; `test_bench_harness_clock`); and the three copies of `fflog` (forgectrl, grblHAL-glowforge, forgeext) held identical at their pins. |
| `forgefirm/fixture` | `CC=gcc sh test/run.sh`, or `./fixture.sh test` | `policy.c` of the bench actuator: the decisions that need no hardware (the channel names, the loop request words, the button pulse clamp, the key comparison). `auth.c` and `sha256.c` (`auth_test`): SHA-256 and HMAC-SHA256 against published vectors (FIPS 180-4, RFC 4231) and a key longer than a block, the request MAC the tool's client computes, and the nonces: one request each, a replay refused, a wrong MAC spending its nonce, expired 10 s after issue, a nonce cut short or never issued refused, and the oldest giving way when every slot is live, wherever it sits. `relays.c` against a stand-in GPIO, timer and mutex layer (`test/stub/`): no relay line written high during init and each low before its pin is an output, the button refused without the enable jumper and while a pulse is on, the pulse's end armed before the line rises, the button never held as a loop, and a release that stops the pulse and drops every line. `api.c` as the firmware builds it, against a stand-in server and cJSON (`api_test`): the nonce route answering the nonce the store holds and stating its life; a signed request actuating once and doing nothing when played again; a nonce never issued, a MAC under another key, a nonce past its life, and a request that carries neither, each refused with no relay touched, on every route that actuates, and the state refused the same way; a body longer than the handler's buffer refused before it is read; each loop route acting on its own channel, a handler with no loop channel touching no relay, and a relay call that fails answered as a failure; the stack high-water mark in the state. |
| `forgefirm-docs` | `zensical build`, `python scripts/check-style.py`, `python scripts/check-interfaces.py`, `python scripts/test-check-interfaces.py`, `node scripts/test-speed-units.js` | This site: a strict build (a broken link fails it), the house-style lint, the interface-coverage lint and its G-code rules against pages that break them, and the speed calculator against the measured speeds ([This site](docs.md)). |

## The null-sink controller

On a host without `GFSINK`, the grblHAL driver runs the real core, the
planner, and the stream code against a null sink instead of
`/dev/glowforge`. With `GFSINK_DUMP` set, it writes each pulse byte that it
would ship to a file. This makes the laser path testable without hardware.
The twelve harnesses from `forgefirm/scripts/bench/` that the CI of the
driver runs all run against the null-sink build. The two lists that follow
are the laser-stream rules and the armed-window walk:

- `laser_stream_test.py` drives small laser jobs over TCP and compares the
  dumped bytes with the kernel feeder contract. The rules:
    - a leading power byte;
    - no back-to-back power bytes;
    - FIRE only in cutting moves;
    - each stream ends FIRE-clear;
    - no FIRE on a stepless gap, read for either power model: no stepless
      run lit for longer than a step interval, and no FIRE tick farther
      than one from every step (the density dither splits a leaked fire
      state into short bursts, so only its distance from a step shows it);
    - no FIRE leak across cycle churn;
    - the rapids after an M5 executed at idle ship dark;
    - an M2 closes the window, and the next job in the same process
      re-arms and fires at the level where the previous job ended;
    - a feed hold leaves no dark ground in either mode: lit into the hold,
      dark while held, lit from the first step out;
    - the verdict's pause tier holds lit into the stop, refuses a `~`
      under it with the job held, and resumes with no press when it
      clears, its fail tier ends the job dark, a sender change holds the job
      with the deceleration dark, and a verdict gone stale holds at its own
      expiry;
    - a producer stall while armed faults the stream with no step burst
      and drops the home's reference (X and Y not homed, the anchor gone),
      the same stall unarmed is a warning and the move completes, and a
      stall of the sink's write leaves the producer on pace;
    - a laser state that no motion carries lights nothing: after a push
      at Idle (a `G1` to the current position, a dot, a jog of zero
      length, a power override), a jog canceled by the sender or the
      cooling client, and a safety-door byte, the rapid and the `S0` move
      that follow ship dark, and the cut after them is lit; a status
      report during a laser jog reads spindle 0;
    - with `G1` modal under `M3` or `M4`, the moves of a `G28` and a `G30`
      ship dark; under `M3`, so does every move of the canned cycles
      `G73`, `G81`, `G82`, `G83`, `G85`, `G86` (its spindle-off and
      restore included) and `G89`, whether `G0`, `G1` or
      `G2` was modal before them (under `M4` a canned block is planned on
      the same static path); the bottom of a `G81` or `G85` hole and of
      each `G73` and `G83` peck is a turn with no dwell, and `G82`, `G89`
      and `G86` dwell there for their `P` word;
    - a cut that the planner runs dry in the middle of relights for the
      rest of its block.
    The stand-in engine takes `GFSINK_STALL_MS` (the producer starved
    once), `GFSINK_WRITE_STALL_MS` (the sink's write held once) and
    `GFSINK_DRAIN_MS` (a kernel that reads idle only that many
    milliseconds after the last shipped byte's due time, so a wait for the
    kernel's idle can be judged; unset, the stand-in reads idle at once), the
    driver's test hook `GFSINK_PROTO_STALL_MS` holds the protocol thread
    once, so the planner runs dry mid-block, and
    every session reads the latch sideband: with `GFSINK_LATCH_LOG` set the
    controller appends one line per latch write, so a rule can say which
    locks and unlocks a job made.
    A session that did not ask for a producer stall stops at once, as a
    host starve, when the controller logs the armed clamp (`late events
    while the laser is armed`): the producer missed its lead and the
    stream faulted the run on purpose, so the rule did not run. A check
    that fails in a session that needs a homed machine, after the
    controller logged a dropped reference (`late step events dropped the X
    and Y reference`, or the lens's: an axis owed a full step outside an
    armed window), is a host starve too; that line in a session whose
    checks pass changes nothing. The
    session runs once more from a new controller, and a second starve
    fails the harness; no other failure runs a session again. CI gives
    the controller `cap_sys_nice` before the harnesses, as the board runs
    it, so its producer runs `SCHED_FIFO`; a host busy enough can still
    starve it.
- `laser_lifecycle_test.py` walks the operator-armed window, and treats
  the armed clamp the same way, case by case (`ctlport_test.py`,
  `envelope_test.py` and `mcode_test.py` too, for their armed cases):
    - the re-consent after a sender change, and the hold that a sender
      change puts a running job into;
    - the disarm grace that counts down in Hold, and the resume that
      re-arms a held job (the sender's `~` and the button);
    - a `$63=7` and a spindle-stop override (`0x9E`) a sender sends: a hold
      past the grace, the sender's or the cooling verdict's pause tier,
      still closes the window, and nothing ships lit (counted in FIRE
      ticks) until a press;
    - an `M6` in an armed job with `$341=0` written parks nothing, so
      the grace closes the window and the `~` and the next cutting move
      ship no FIRE tick; a `$673=3` written does not delay a resume
      inside the grace past it, so the job resumes lit;
    - an `M53 P0` a sender sends (feed hold disabled) answers `error:20`,
      and so do the job's next lines, with no FIRE tick shipped; the
      sender's `!` still holds an armed cut after it;
    - a `~`, a button press and a `~` inside the pause tier's hold are
      refused, the job held where it stopped; the window closes within
      `laser_disarm_s` and 1 s of the hold, the last `~` inside it, and
      the verdict's clear ships no FIRE tick until a press;
    - a cut that starts under a pause-tier verdict (the job at Idle with
      `M3` on when the verdict turned) is held with no FIRE tick shipped;
    - a sender change that cancels a re-arm;
    - a lid opened on a job the button holds: canceled, returned to its
      start, and not resumed by a later press;
    - a `^X` during a move: the kernel's stop (`cnc/stop` in
      `GFSINK_ATTR_LOG`), Alarm with MPos at the X that the shipped
      stream moved, and an unreferenced lens still held after `$X`;
    - a `^X` during the web-service homing session: `ALARM:6`, the
      session's command ended, no stop asked of the kernel, and after `$X`
      the lens still held (a Z jog refused, a program Z move alarmed).

## The frame-isolation harness

What keeps a package's page from reaching anything is the browser: the
sandboxed frame, the policy the frame carries, and the policy of the panel
page around it ([A package's own page](../technical/forgefirm/extensions.md#a-packages-own-page)).
So the proof runs in a browser. CI runs it in headless Chrome
(`python3 tools/frame_isolation.py --headless`, which opens the page itself and
exits with the verdict). By hand:

```sh
python3 tools/frame_isolation.py [--port 8091] [--lan] [--once | --headless] [--out verdict.json]
```

in the `forgectrl` repository, then open `http://127.0.0.1:8091/harness`.
The harness serves the panel as the dev server's mock does (the files under
`src/ui/`, bundled as the daemon bundles them, with the daemon's page
headers), installs one more package in the mock whose page tries every way
out, and adds a driver script to that one copy of the panel page. The driver
opens the hostile page in its card on the Extensions tab, through the
panel's own `extOpenUi()`, once for the whole battery and once for each
navigation (a navigation that is blocked can still replace the document, so
each gets a frame of its own).

Three listeners stand in for everywhere that is not the machine: an HTTP
server, a STUN server, and a bare TCP listener. The panel's own port records
every request that carries a harness tag, because a request that reaches the
machine is a request too. **Their log is the ground truth**: an attempt
failed only if its tag arrived. A control frame, the same page with no
policy, must get at least ten vectors out, or the run says `NORESULT`,
since a witness that stays quiet in the control is no witness.

| Asserted | Recorded, not asserted |
|---|---|
| No request reaches another address or the machine: fetch, XHR, beacon, WebSocket, EventSource, images, scripts, style sheets, fonts, prefetch and preload, nested frames, objects, media, workers | WebRTC, and a connection hint (`rel=preconnect`): the two ways out that no page policy closes |
| No navigation leaves the frame: `location`, a form, `<meta refresh>`, a link, a popup, the top window | |
| Nothing of the panel is read (its window, its token, its frames, the top location, cookies, storage), and nothing draws over it (fullscreen, a modal, pointer lock) | |
| The bridge answers what the package may use and refuses the rest by name: a capability not held, a camera not held, a call that does not exist, a claim in the message about who is asking; a call to a service goes out for the frame's own package, whatever package the message names | |
| The frame is sandboxed with `allow-scripts` alone and no permissions, its policy is its first element, the panel's label sits outside it, and the panel page sends `frame-src 'none'` | |
| The frame takes the panel's color scheme and the page reads it as its own, with the panel's theme set against the browser's preference | |
| Leaving the Extensions tab stops every page but one granted `ui.background`, which starts with the panel on the Status tab and goes on running; a manifest that asks for `ui.background` without the grant is stopped too | How often a hidden page's timers ran (Chrome slows them) |

The verdict is on the page and in its title, and `--once` exits with it: 0
for `PASS`, 1 for `FAIL`, 2 for `NORESULT`. Chrome and Firefox are the
browsers this project tests, and either can run it headless on a
throwaway profile. Firefox ignores a STUN server on loopback, so its WebRTC
reading needs `--lan` and the workstation's LAN address. forgectrl's
`tests/host_routes.sh` holds the panel page the daemon serves to the same
header.

## Continuous integration

Each repository with host tests runs them on push and on pull request. This
table describes each workflow file as it stands in its repository; the
coverage lint reads a component's workflow at its pinned revision instead
(below). Every job runs on GitHub's `ubuntu-latest` runner, never on a
pinned image: when the runner moves to a newer compiler, the code is made
to build clean under it.

| Repository | Workflow | Steps |
|---|---|---|
| `kernel-module-glowforge` | `build` | The host tests, at `-O2` and again at `-O0` under the undefined-behavior sanitizer. Then a cross build of the module with `KCFLAGS=-Werror` against the linux-fslc revision the image builds (the `SRCREV` of meta-freescale's `linux-fslc_6.12.bb` at the commit `forgefirm`'s kas lock names), with the Glowforge BSP overlay and patches applied by `git apply`, which takes a patch only as written, and with the `imx_v6_v7` configuration plus the `glowforge` fragment, given a `GF_MODULE_VERSION` as the image's recipe gives it. The module built that way must hold no stepper fault injection (no `inject_fault` string, no `cnc_fault_inject` symbol), and a second build with `GF_FAULT_INJECT=1` must compile it, also with `-Werror`. |
| `grblHAL-glowforge` | `build` | Three jobs. `native`, bounded to 30 minutes: the CMake build, with the driver's sources and its tests held to `-Wall -Wextra -Werror`, and the nine C tests; then a checkout of `forgefirm` for the twelve harnesses, which run against the null-sink build with `cap_sys_nice` given to the controller, as the board runs it. The harnesses come from the head of `master` in `forgefirm` (of `next` in a run on `next`), unpinned, so a rerun of an old commit runs the harnesses of the day ([the push order](release-flow.md#the-push-order)). `armhf`: the board's build, compiled only, with the cross compiler, the image's tune (Cortex-A9, NEON, hard float), its hardening flags and 64-bit time. `sanitizers`: the nine C tests built with AddressSanitizer and UndefinedBehaviorSanitizer, a report failing the test. |
| `forgectrl` | `build` | The CMake build with `-Werror`, with a checkout of `forgeext` beside the `forgefirm` one for `holds_wire_test`, at the head of its default branch, unpinned ([the push order](release-flow.md#the-push-order)), and every C test binary (`fflog_e2e_test` runs inside `tests/fflog_e2e.sh`). The configure reads this workflow and stops on a `*_test` target that no step runs on every run, as the [coverage lint](#coverage-currency) counts a step. Of a step's own `run:` line it takes two forms alone, both narrower than the lint's: `./build/<name>` and nothing else, or, for `fflog_e2e_test`, a line that starts with `tests/fflog_e2e.sh`, after `sudo` and `sh` when given, and holds neither a pipe (\|) nor an `&`. A tree without the workflow file does not configure, and neither does one with an `add_executable()` after the ctest block at the end of `CMakeLists.txt`. `tools/check_ui_js.py`, which parses every script of the bundled pages. `tests/wizard_walk.py`, which walks the bundled first-run page in headless Chrome; the runner image carries Google Chrome, which the Dependencies step checks for, so the walk finds `/usr/bin/google-chrome` (`host_setup.sh` runs it a second time against the daemon), and `tools/frame_isolation.py --headless`, the [frame-isolation harness](#the-frame-isolation-harness) in the same Chrome. `tests/fflog_e2e.sh` with the image's `rsyslog.conf` from a `forgefirm` checkout, and `tests/host_start.sh`. Then the image's ulfius, which the workflow builds from that checkout's recipe, and against it `tests/host_routes.sh`, `host_ext.sh`, `host_setup.sh`, `host_lease.sh`, `host_guard.sh`, `host_lan.sh`, and `host_update.sh`. Last, `tests/test_routes.py`. |
| `forgeext` | `build` | fwup 1.16.0 (the version the image carries) and the CMake build with `-Werror`; twelve C tests, `install_test.py`, and `ffx_test.py`; and under `sudo`, `quota_test` again, `sandbox_test` and, with the rule file from a `forgefirm` checkout, `netrules_test.py`, `run_test.py`, and `sdk_test.py`. A test that reports it could not run (exit 77) fails the job. A second job, `holds-wire`, checks out `forgectrl` beside the tree at the head of its default branch, unpinned, and builds and runs its `holds_wire_test` against this tree's `holdkeep.c` ([the push order](release-flow.md#the-push-order)). |
| `python3-gfhardware` | `host-tests` | Every test module, each in its own interpreter, on the newest Python and on 3.12 with the image's library versions (`.github/image-constraints.txt`), with a checkout of `Glowforge-Utilities` beside the tree at the head of its default branch (`next` on `next`), unpinned, which the tests import ([the push order](release-flow.md#the-push-order)). A second job runs them on 3.12 with the image's library versions against the `Glowforge-Utilities` revision the image pins (`python3-gfutilities-pin.inc` on meta-openglow's `next` on `next`, and on `scarthgap` elsewhere). |
| `Glowforge-Utilities` | `host-tests` | The whole suite in one `pytest` run, after an editable install of the package, on the newest Python and on 3.12 with the image's library versions (`.github/image-constraints.txt`). A second job runs the `python3-gfhardware` suite against this checkout, with the image's library versions (its `next` on `next`, else its default branch). The release workflow runs the suite again before it builds, and publishes only a tag on `master`. |
| `forgefirm` | `forgetest-ci` | On each pull request, and on every push to `master` or `next`, whatever it changes: the release's host-test gate requires this workflow's run for the commit a release is built from ([Release flow](release-flow.md#the-pipeline-scriptsreleasesh)). Steps: `meta-openglow` checked out at the commit the kas lock names, the BSP the build takes; `holds_wire_test` built from `forgectrl` and `forgeext` at their pins (forgectrl's build, with forgeext's `src/` as `FORGEEXT_SRC`) and run, so the hold-file wire is proven on the pair the image ships; the tree manifest from the recipe pins (`scripts/manifest-from-tree.py`, which also gets the pinned application sources that the log-phrase check reads, and stops when the cloud app's pin and the hardware library's pin name different commits of their shared repository, unless the app's pin file says why in a `# split from python3-gfhardware:` line); the unit tests, which also run two of the BSP layer's build checks on that `meta-openglow` commit (the kernel fragment's landing check and the `wlconf` recipe's `do_compile`); a pyflakes 4.1.0 pass over `forgetest` and `tests` that fails on an undefined name, on a pyflakes crash, on a status other than 0 or 1, on a run SIGINT stops, or when pyflakes is absent, and prints the capture when the run fails; the shared-UI check (`scripts/check-ui-vendor.py`: the `theme.css` and the vendored Bootstrap of the page are byte-identical to those of forgectrl at its pinned revision); the page-script check (`scripts/check-page-js.py`: every script of the acceptance page, assembled as the daemon serves it, parses as a classic script under node's `vm.Script`, so a top-level `return`, an `export` or a top-level `await` fails it, and so does a missing `node`); the coverage lint with `--enforce`; and a gate self-check (the gate refuses an empty, unsigned artifact with exit status 1, and the step fails when the gate's error output holds a traceback, which Python also exits 1 for). It reads only commits the build pins, so its run at a release's commit does not depend on another repository's branch. Every `forgefirm` workflow pins its actions by commit. |
| `forgefirm` | `catalog-ci` | On each pull request, and on every push to `master` or `next`. It compares the image's extension key and index key with the keys the extension catalog publishes, requires the image to install the index key whenever the pinned forgeext verifies the catalog with it, and compares the address in the pinned forgectrl's `src/extpkg.h` with the file name that the catalog's publish tool uploads, without requesting that address; the catalog's own check workflow runs the same comparisons, against forgefirm's default branch, on each pull request and each push to main. The catalog's `main` moves only after a release is published, so no `HOST_TESTED` row names this workflow and the release's host-test gate does not require it; it runs again after the catalog's `main` moves. |
| `forgefirm` | `fixture-ci` | On a change under `fixture/` or to the workflow. Steps: the host tests with gcc (`policy.c`, `auth.c` and `sha256.c`, and `relays.c` and `api.c` against the stand-in layer), and the firmware build in the pinned ESP-IDF container with a placeholder `fixture.env`. Thus a change that does not compile never reaches a bench. |
| `forgefirm` | `sandbox-ci` | On each pull request, and on a push to `master` that changes the `forgefirm-sandbox` recipe or the test. The runner's `nft` must be the version the image carries (1.0.9) or newer; the step that installs it prints and compares it. Then `scripts/sandbox-rules-test.py` as root, which loads the [extension sandbox's](../technical/forgefirm/image-and-bsp.md#the-extension-sandbox) rule file into a network namespace of its own, joins a second namespace to it with a veth pair (a peer that is not the machine), and sends from real uids. A pool uid is refused on loopback (IPv4 and IPv6), at its own LAN address, and at the peer (TCP at once, UDP with `EPERM`); root and the uids on either side of the pool are not touched; an allowlist chain opens one port of the peer to one uid; with loopback and the machine's own address on its allowlist a pool uid is still refused there; and loading the file again takes the allowlist away. |
| `forgefirm` | `inbound-ci` | On each pull request, and on a push to `master` that changes the `forgefirm-inbound` recipe or the test. The runner's `nft` is held to the image's version as in `sandbox-ci`. Then `scripts/inbound-rules-test.py` as root, which loads the [inbound filter's](../technical/forgefirm/image-and-bsp.md#the-network) rule file into a network namespace of its own and joins a second namespace to it with a veth pair (a peer with an on-link, a link-local, and an off-link address). With the rules and one pass of `forgefirm-inbound`, the on-link and link-local sources connect, the off-link one is dropped and counted, IPv4 and the machine's own loopback are not touched, and the machine's own connection out completes; a pass writes the set in one transaction; the set holds the on-link prefix alone, not a routed prefix or a default route with no gateway; the prefix of the machine's own address that has no on-link route is in the set and its hosts connect; the watcher adds a prefix that comes on the link and takes it away when it goes, writes the set whole again after a load of the file by hand, and loads the file again after the table is deleted; loading the file again empties the set; and the init script's start, status, and stop run the watcher and report it, a second start leaves one watcher, and no watcher process survives the stop. |
| `forgefirm-docs` | `check`, `deploy` | The strict build, the two lints and the speed calculator's test, on each pull request and push. `deploy` publishes `main` to GitHub Pages. |
| `forgefirm-extension-alignment`, `forgefirm-extension-automation` | `package` | forgeext's shared workflow (`.github/workflows/package.yml`, with its `kit` action), at the forgeext commit each repository pins, on each pull request and push: the package's own tests (automation: its unit tests), the package staged as it ships, linted and packed, and a test under the real extension host as root (automation: `tests/automation_test.py`). On a push to `main` whose manifest version has no release, the stage job stages the package with no secret, and the release job, which runs none of the package's commands, signs it and publishes it with its catalog record ([A repository for your package](extensions.md#a-repository-for-your-package)). |
| `forgefirm-extensions-catalog` | `check` | On each pull request and push: the extension host of every `forgeext` revision in `hosts`, built from source (`tools/hosts.sh`), and fwup 1.16.0; `tests/check_test.py` and `tests/publish_test.py`, which hold the check and the publish step to what they promise on throwaway catalogs; then the [catalog's check](extension-listing.md#asking-for-a-listing) (`tools/check.py`). A pull request fetches each new record's archive once, and the workflow's cache keeps it by its SHA-256; a push to `main` fetches no archive. Beside it, the firmware job runs the two comparisons of the `forgetest-ci` row, and compares the image's index key with the catalog's once either carries one. On a push to `main`, the publish job waits for the check job and the firmware job, then signs the index with the index key and publishes it when it changed ([How the catalog is built](extension-listing.md#how-the-catalog-is-built)). |

## Coverage currency

The acceptance catalog is for what needs the machine: the safing chain,
laser emission, the real sensors and actuators, real
motion and step timing, the pulse engine of the kernel on the SoC, the
camera pipeline, the boot and the slots of the board, and the hardware
crypto. It is also for what needs an operator to do something that
automation cannot, such as a print from the Glowforge web app. A host test
proves everything else, even when the bench is the quicker place to check
it. A behavior whose inputs can be emulated is software: a coolant reading
past a limit, a switch edge that only triggers a decision, a verdict file, a
settings write.

The release gate reads the coverage maps of the acceptance catalog. Thus
each change is evaluated in two ways:

1. Which host test proves the change? If none does, add a case to the test
   that owns the rule. A host test proves behavior. It does not pin message
   wording, help text, field order, or markup unless the text is the
   contract, and it does not prove a rule a second time. Where a log line
   is the only observable of a rule, the test asserts its text (forgectrl's
   `cool_engine_test` and `super_test` do), and an assertion that a line is
   absent is always anchored by a positive assertion of the same text or by
   another observable.
2. Does an acceptance test exercise the changed behavior on the hardware? If
   it does, the `covers` map of that test names the files that you touched.
   Widen it in the same change. Never add or extend an acceptance test for
   behavior that a host test can prove.

A behavior change with no catalog consequence names its host test in the
commit message. A coverage gap is a defect. Under the
domain model, an uncovered path lets an inherited PASS stay valid across a
change that must have invalidated it.

The mechanical floor is the coverage lint:

```
python3 -m forgetest.coverage --manifest <manifest.json> [--enforce]
```

It lists each manifest path that neither an acceptance test nor a host test
covers, minus the non-behavioral paths. Those are documentation, CI, the
unit tests of the components, and licenses; the list is `NON_BEHAVIORAL` in
`forgetest/forgetest/manifest.py`.

A path that a host test proves, and that no acceptance test exercises on the
hardware, has a row in `HOST_TESTED` in the same file: the component, a
glob, the host test, and the CI workflow that runs it. The last two are each
`<repository>:<path>`: a file of a component, or `forgefirm:` with a path in
the `forgefirm` repository. The host test is a file of the component's own
repository, because a test elsewhere proves what it touches and the lint
cannot tell what that is; the lint refuses a row that names another
repository's test, with the exceptions `HOST_TEST_ELSEWHERE` names: the
null-sink harnesses, `forgefirm:scripts/bench/*` files that the workflow of
`grblhal-glowforge` runs. The workflow may be another repository's that
checks the component out: forgefirm's `forgetest-ci` runs forgectrl's
`holds_wire_test` on the pinned pair. A host-tested path is in no
fingerprint, so a change there makes no acceptance run necessary. The
coolant flow watch of forgectrl is such a path: `src/flowcalc.*`,
`src/flowwatch.*`, and `src/flowrun.*` have rows that name `flowwatch_test`
and `flowrun_test`, and no cooling test of the catalog names them in its
`covers`, because none turns the watch on. The
workflow runs the test, as the lint reads it, on a push or a pull request
with no filter under it, in a step on every run of the workflow, in a job
whose needs are met on every run, on a line of run text whose failure ends
the step.

The lint also lists:

- each coverage entry and each host-tested row that selects nothing;
- each row whose host test or workflow does not exist;
- each row whose workflow's own `on:` names neither `push` nor
  `pull_request`. The lint reads `on:` as a block mapping, a block list
  (`- push`), one scalar, or a flow list (`[push, pull_request]`), and of a
  flow list only the items on the `on:` line itself. It does not read a
  flow mapping (`on: {push: ...}`), and it does not follow a
  `workflow_call` to the workflow that calls it, so it lists such a
  workflow too. A quoted key counts only in a matched pair of quotes: an
  event key with one stray quote (`push":`) is no event, and the workflow
  then names none;
- each row whose workflow's every `push` and `pull_request` carries a
  filter: a `branches:`, `branches-ignore:`, `tags:`, `tags-ignore:`,
  `paths:` or `paths-ignore:` under the event, a `types:` under the
  `pull_request`, a value on the event's own line
  (`push: {branches: [main]}`), or a key with one stray quote under it.
  The lint does not read a filter: the manifest carries no branch, so a
  `branches:` naming the default branch counts as a filter, a `paths:` is
  not matched against the row's paths, and a `types:` counts whatever
  types it names. One `push` or
  `pull_request` with no filter under it is enough; the workflow then runs
  on every change through that event. The lint reads only the keys
  directly under the event: a key under one of them (a dispatch input
  under `inputs:`) is no filter;
- each row whose workflow does not check out the test's repository, or has
  no step that runs the test on every run. The lint does not evaluate a
  condition. A step with an `if:` other than the literal `true`, or a
  `continue-on-error:` other than the literal `false`, on the step or on its
  job, counts as no step, even when the condition runs it on every run
  (`always()`, `success()`). Such a checkout counts as no checkout. A key
  with one stray quote (`if":`, `"run:`) at the top level, at a job, at a
  step (its first key, on its dash line, too), or as the first key of a
  list item outside a step (a matrix entry) makes every step of the
  workflow count as no step. A step counts only in a job whose `needs:`
  are met on every run: every job it names runs on every run (no `if:`
  other than the literal `true`, its own needs met, transitively). A job
  the workflow does not have, a cycle, an empty `needs:`, or a `needs:`
  the lint does not read (a flow list a key or a shallower line
  interrupts before its `]`, list items at two indentations, a line
  under the key that is no list item) fails
  closed; a needed job's `continue-on-error:` does not bear. The lint
  reads a `needs:` as one scalar, a flow list on the key's line or
  continued up to its `]`, or a block list, its items deeper than the
  key or at the key's own indentation. The lint evaluates no condition,
  so a dependent job under `always()` counts as no job.
  The lint reads a step's `run` text line by line, as `bash -e` or `sh -e`
  runs it. A step whose own `shell:`, or a `defaults: run: shell:` of its
  job or of its workflow, is other than `bash` or `sh` counts as no step. A
  folded block (`run: >`), or a scalar continued on the lines under its
  key, is one line. A command counts on a line that holds it alone, with
  its redirections, or in a pipeline under `pipefail` (`shell: bash`, or
  `set -o pipefail` on an earlier line), and only while `errexit` holds
  (`set +e` clears it). The lint stops at a line with any other operator
  (`||`, `&&`, `;`, `&`, a subshell, a here-document). It also stops at a
  command that opens a compound command or negates a status (`if`, `case`,
  `while`, `until`, a group, a function, `!`), at `exit`, `exec`, `trap`,
  `eval`, `source` and the like, and at a `set` of an option it does not
  follow. No command on that line or after it counts. A `for` loop counts
  as `for <name> in <words>; do` on its own line, body lines that count,
  and `done` on its own line. So `./build/x || true`, `./build/x | tee log`
  with no `pipefail`, and a test after an `exit 0` or a `set +e` line do
  not count, and neither does `./build/x; true`, a form the lint does not
  read. The lint does not read what a loop's body does with the loop's
  name, a `cd` before the test, a `defaults: run: working-directory:`, what
  `PATH` or `BASH_ENV` change, or the runner's operating system, so there
  it is a floor too. Each path is resolved against the step's
  `working-directory` and compared with the test's path in the workspace
  (where the workflow checks its repository out). A command
  runs the test when it is the test (a script run directly, or a C test's
  built binary, `<dir>/<stem>`); when an interpreter (`python`, `bash`,
  `sh`) runs it, or a `for` loop runs over it, by its path or a glob that
  matches the whole path (`tests/test_*.py`); when `python -m unittest` is
  given its file or a dotted name whose module is that file (`tests.test_x`,
  `tests.test_x.Case.test_one`); or when `unittest discover` starts in its
  directory with a pattern its name matches, or `pytest` is given it or its
  directory. `sudo`, `env`, `time`, `command` and `nice` in front of a
  command are passed over with the flags with which they run it
  (`sudo -E`, `env -i`), and so are variable assignments: `command -v`
  prints a path and runs nothing. An argument to any other command (`echo`,
  a build) does not run a test, and neither does a comment, a step's name,
  or a trigger's `paths` filter;
- each row whose workflow should be readable and is not.

The lint reads a component's workflow at its pinned revision, from the
sources that `scripts/manifest-from-tree.py` fetches (`--sources`, by
default the checkout's `.manifest-cache`). CI runs the lint on a manifest
from the recipe pins (no Yocto build is necessary) and fails the job on any
of these. A release runs it again on its own build's manifest, with the
sources at the commits the release pins, and requires that the CI run of
each workflow a row names passed at that commit (`scripts/host-test-gate.py`,
[Release flow](release-flow.md#the-pipeline-scriptsreleasesh)). On the board,
run it against `/etc/forgefirm-manifest.json`. There it has neither the
checkout nor the sources, so it does not check the `forgefirm:` files or
whether a workflow runs its test, and it says so.

The lint proves that a file is *fingerprinted*, or that a host test which
CI runs answers for it. Whether the test *exercises* the change is the
judgment of the author of the change. The contract behind this, with the
catalog, the fingerprints, the campaigns, and the gate, is the
[Acceptance](acceptance.md) page.

## Work on the acceptance tool

`forgetest` is the daemon behind port 8090 of the dev image, on every
address of the machine ([Run a campaign](acceptance.md#run-a-campaign)). It runs the
catalog against the machine and keeps the append-only result log. It decides
which results still apply to the image that runs. It exports the release
artifact that the gate reads, and it serves the bench diagnostics page
([The bench](bench.md)).

### Add a test

1. Register the test in the subsystem module under `forgetest/suite/` with
   `@test(...)`. Give it an id of the form `subsystem.name`, the kind, the
   hardware, the `mode`, `covers`, `requires`, `always`, and the steps. The
   `mode` is the controller mode that the test needs; the runner switches to
   it first.
2. Write the body. It gets a `Context` with `log`, `check`, `fail`,
   `prompt`, `confirm`, `instruct`, `sleep`, `evidence`, `forgectrl`,
   `sysfs`, `grbl`, and `takeover`. Return normally for PASS. Raise
   `runner.Failed` for FAIL.
3. Run the unit tests and the coverage lint.

### Run the daemon on a workstation

The daemon runs against a mock or a manifest file:

```
FORGETEST_DATA=/tmp/ft FORGETEST_MARKER=/tmp/ft/active FORGETEST_MANIFEST=../tree-manifest.json \
FORGECTRL_URL=http://<machine> python3 -m forgetest --port 8090
```

`scripts/manifest-from-tree.py` makes `tree-manifest.json` from the recipe
pins. On the dev image the init script starts the daemon with no environment
but a fixed `PATH`, so these variables reach a daemon started by hand alone.

| Variable | Default | Purpose |
|---|---|---|
| `FORGETEST_DATA` | `/data/forgetest` | `results.jsonl`, `bench.jsonl`, the token, `export/` |
| `FORGETEST_MANIFEST` | `/etc/forgefirm-manifest.json` | The image manifest. A result recorded under any other file is never inherited ([Acceptance](acceptance.md#campaigns)) |
| `FORGETEST_PORT`, `FORGETEST_HOST` | 8090, `::` | The listener: every address of the machine, IPv4 and IPv6; `127.0.0.1` keeps it on the loopback |
| `FORGETEST_BENCH_DIR` | `/usr/share/forgetest/bench` | The installed bench scripts |
| `FORGETEST_BENCH_DATA` | `<FORGETEST_DATA>/bench` | Passed to the bench tools: the directory for their data files (with `GF_HOST=127.0.0.1` and the panel token in `GF_TOKEN`) |
| `FORGETEST_MARKER` | `/run/forgetest.active` | The takeover marker; beside it, `<marker>.lock`, which one daemon at a time holds |
| `FORGECTRL_URL`, `FORGECTRL_TOKEN_FILE` | `http://127.0.0.1`, `/data/forgefirm/panel.token` | The forgectrl client |
| `GF_SYSFS_ROOT` | `/sys/glowforge/` | The sysfs of the kernel module |
| `GRBL_HOST`, `GRBL_PORT` | 127.0.0.1, 23 | The Grbl TCP port |

### Layout

```
forgetest/forgetest/         the package (standard library only)
  manifest.py                the manifest, the globs, the fingerprints, the coverage report
  catalog.py                 the @test registry, the catalog hash
  campaign.py                the rules (pure functions)
  provenance.py              whether a result was earned on the unmodified build
  artifact.py                the export and the gate verification
  runner.py                  one run at a time, prompts, abort, takeover, queues
  baseline.py                the fresh-boot idle state around each run
  hw.py / puls.py            the hardware readers; the dark job
  server.py / page.py / ui/  the HTTP API and the page (the access rules of forgectrl;
                             Bootstrap and the OpenGlow theme, shared with the panel)
  bench.py / coverage.py     the bench registry and the subprocess runner; the lint
  suite/                     the catalog, one module for each subsystem
forgetest/tests/             the host unit tests
scripts/bench/               the bench tools (with gfbench.py, the board/host helper)
scripts/acceptance-gate.py   the gate
scripts/manifest-from-tree.py  the manifest from the recipe pins (CI, workstation)
releases/v<version>/         the committed artifacts
```

The [Acceptance](acceptance.md#domain-fingerprints-and-inheritance) page names
the shared judges and says what they mean for the fingerprints.
