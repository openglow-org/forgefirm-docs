---
title: G-code reference
---

# G-code reference

This page lists every G-code, M-code, `$` command, `$` setting, and realtime
byte that the controller takes in GRBL mode, and what each one does on this
machine. The controller refuses a code that is not listed here with
`error:20`.

Some codes are taken only so that the headers of common programs run. They
change nothing on this machine, and the tables mark them **No effect here**.
How a job runs, how the laser is armed, and how a job stops are on
[GRBL mode](grbl-mode.md). Where a code needs more than a line, its row links
to the page that explains it.

!!! note "Checked against the controller"

    The lists on this page are the controller's own answers. Its build asks
    the controller every code and every setting, and the documentation build
    checks that this page names each one ([Test](../developers/testing.md)).

## What carries from one job to the next

A new connection from a Grbl sender is not a reset: what the last sender set
stays set. To start from a clean state, send a soft reset (`^X`, your
sender's Reset button).

| State | Set by | `M2` or `M30` | Soft reset (`^X`) | A new sender | Controller restart |
|---|---|---|---|---|---|
| Motion mode, plane, distance mode, feed mode | `G0`-`G3`, `G17`-`G19`, `G90`/`G91`, `G93`/`G94` | reset to `G1 G17 G90 G94` | reset | kept | reset |
| Units | `G20`/`G21` | kept | back to `G21` | kept | back to `G21` |
| Work offset in use | `G54`-`G59.3` | back to `G54` (`$60`) | back to `G54` | kept | back to `G54` |
| Work offset values | `G10 L2`, `G10 L20` | kept | kept | kept | kept (stored) |
| `G92` offset | `G92` | kept | kept | kept | kept (stored, `$384`) |
| Tool length offset | `G43.1` | kept | kept: `$G` then shows `G49`, and the offset still applies | kept | cleared |
| Scaling | `G51` | kept | cleared | kept | cleared |
| Feed, rapid and power overrides | the override bytes | kept (`$60`) | back to 100% | kept | back to 100% |
| Block delete, single block, optional stop | `$B`, `$S`, `$O` | kept | off | kept | off |
| Check mode | `$C` | kept | off | kept | off |
| Laser | `M3`, `M4`, `M5` | off | off | off: the armed window closes | off |
| Cut airflow | `M8`, `M9` | off | off | kept | off |

A `G43.1`, `G51`, `G92` or `G10` offset on Z moves every focus height that
follows. If a job cuts at the wrong size, in the wrong place, or out of
focus after another sender's job, send `^X` and check `$#` and `$G`.

## G-codes

| Code | What it does here |
|---|---|
| `G0` | Rapid move (X, Y, Z). Never fires. Z moves the lens: the focus height. |
| `G1` | Feed move at F: the cut. Fires under `M3` or `M4` with an S above 0. |
| `G2`, `G3` | Clockwise and counterclockwise arc in the plane in use (`I J K` or `R`, `P` for whole turns). Fires as `G1` does. In `G18` or `G19` the arc moves the lens. |
| `G4` | Dwell for P seconds, after the moves before it end. A dwell longer than the disarm grace closes the armed window ([The armed window](../technical/forgefirm/grblhal-driver.md#the-armed-window)). |
| `G5` | Cubic spline in the XY plane (`I J P Q`). Fires as `G1` does. |
| `G5.1` | Quadratic spline in the XY plane (`I J`), `G17` only. Fires as `G1` does. |
| `G10 L2`, `G10 L20` | Writes work offset P (`P1`-`P9` are `G54`-`G59.3`, `P0` the one in use). `L20` sets it so that the current position reads the values given. Stored: it survives a restart. `$486` can lock `G59.1`-`G59.3`. |
| `G10` | With no L word, read as `G10 L0`, a tool table reload. This machine has no tool table, so it clears the `G43.1` offset and nothing else. After a T other than 0 it answers `error:87`. |
| `G17`, `G18`, `G19` | The plane for arcs and drilling cycles: XY, XZ, YZ. No effect on straight moves. |
| `G20`, `G21` | Inches, millimeters. |
| `G28`, `G30` | Rapid, without fire, to the position stored by `G28.1` or `G30.1`, through the point given. With no axis word, all three axes move, the lens included: to X0 Y0 Z0 when no position was stored. Both also cancel `G51` scaling. |
| `G28.1`, `G30.1` | Stores the current position for `G28` or `G30`. Stored: it survives a restart. |
| `G40` | Cutter compensation off. **No effect here**: there is no compensation. |
| `G43.1` | Tool length offset: adds the value given to every position on the axes named. On Z it moves the focus by that much, inside the lens's range, with no alarm. `M2` and `^X` keep it; `G49` or a controller restart clears it. |
| `G49` | Cancels the `G43.1` offset. |
| `G50`, `G51` | `G51` scales the axes named about the work origin; the axis word is the factor (`G51 X2 Y2` doubles the job). `G50` cancels it. `M2` and a new sender keep it; `^X`, `G28` and `G30` cancel it. |
| `G53` | With `G0` or `G1`: this line in machine coordinates. |
| `G54`, `G55`, `G56`, `G57`, `G58`, `G59`, `G59.1`, `G59.2`, `G59.3` | Selects a work offset. |
| `G61` | Exact path mode. **No effect here**: it is the only mode. |
| `G65` | Built-in macro P. `P1 Q<n>` reads setting n; with an S word the write is refused ([A G-code line writes no setting](../technical/forgefirm/grblhal-driver.md#the-xy-scale)). `P2` reads a tool offset: `error:38`, there is no tool table. `P3 I<n>` reads numbered parameter n, or with Q writes it (in memory only, `#1`-`#5060`). `P4` reads the machine state. `P5` selects a probe: no effect, there is none. `P6` skips the next laser on or off delay (`$394`, `$539`). |
| `G66`, `G66.1`, `G67` | Modal macro calls: `G66` calls macro P after each `G0` or `G1` move, `G66.1` makes every line that follows a call (a line with other words answers `error:36` and ends it), `G67` ends them. Only the `G65` built-ins exist. |
| `G73`, `G81`, `G82`, `G83`, `G85`, `G86`, `G89` | Drilling cycles: in `G17` the lens moves to Z and back to R. They never fire and have no use on a laser ([Laser control](../technical/forgefirm/grblhal-driver.md#laser-control)). |
| `G80` | Cancels the motion mode. |
| `G80.1`, `G80.2`, `G80.3`, `G80.4`, `G80.5`, `G80.6`, `G80.7`, `G80.8`, `G80.9` | Not codes: the parser takes each one as a malformed `G80`. After one, a line with axis words answers `ok` and moves nothing, but the controller counts the position as reached, so the moves after it start from the wrong place. Do not use them. |
| `G90`, `G91` | Absolute, incremental distances. |
| `G91.1` | Arc centers incremental. **No effect here**: they always are. |
| `G92` | Sets the position so that the current point reads the values given. Stored: it survives a restart (`$384`) ([Homing, and running unhomed](grbl-mode.md#homing-and-running-unhomed)). |
| `G92.1` | Clears the `G92` offset, the stored copy too. |
| `G92.2` | Clears the `G92` offset and keeps the stored copy. |
| `G92.3` | Puts back the stored `G92` offset. |
| `G93`, `G94` | Inverse time (an F on every move), units per minute. |
| `G98`, `G99` | Drilling cycle retract to the start height or to R. No effect outside drilling cycles. |

## M-codes

| Code | What it does here |
|---|---|
| `M0` | Pauses the job (a feed hold) until `~`. The disarm grace counts during the pause ([The armed window](../technical/forgefirm/grblhal-driver.md#the-armed-window)). |
| `M1` | Pauses as `M0` does, only while optional stop (`$O`) is on. |
| `M2`, `M30` | Ends the program: resets the state the [table above](#what-carries-from-one-job-to-the-next) lists, and closes the armed window, so the next job asks for the button. |
| `M3`, `M4` | Laser on: constant power, or power that follows the speed. The first laser-on of a job waits for the button ([Laser mapping and power](grbl-mode.md#laser-mapping-and-power), [Arming](grbl-mode.md#arming-the-button-press-is-part-of-every-job)). |
| `M5` | Laser off. |
| `M6` | Tool change: ignored. Its T is taken as the current tool. |
| `M8`, `M9` | Cut airflow on and off ([Fans](grbl-mode.md#fans)). |
| `M48`, `M49` | Turns the feed and power overrides on, off. `M2`, `M30` and `^X` turn them back on. |
| `M50` | `P0` turns the feed override off, `P1` on. |
| `M51` | `P0` turns the power override off, `P1` on. |
| `M53` | `P1` keeps feed hold on. `P0` is refused: feed hold cannot be turned off ([Pausing, stopping, and faults](grbl-mode.md#pausing-stopping-and-faults)). |
| `M60` | Pauses as `M0` does. |
| `M61` | Sets the current tool number to Q. Shown in `$G` only. |
| `M70`, `M71`, `M72`, `M73` | Saves the modal state, discards the saved state, restores it, saves it to restore at the end of a macro (here the same as `M70`). |
| `M98` | Subroutine call P. There is no program storage, so only `P1`-`P7` answer: the `G65` built-ins, with no arguments. |
| `M102` | Reloads the laser keys from the machine's settings ([Laser control](../technical/forgefirm/grblhal-driver.md#laser-control)). |
| `M103` | The crumb tray: `P1` out, `P0` in ([The crumb tray](grbl-mode.md#the-crumb-tray-m103)). |
| `M160`-`M179` | Extension M-codes: refused unless an installed package answers the number ([M-codes an extension answers](grbl-mode.md#m-codes-an-extension-answers)). |

## `$` commands

| Command | What it does here |
|---|---|
| `$` | Prints a help line. `$HELP` lists help topics. |
| `$$` | Lists every setting. `$<n>` prints one, `$<n>=<value>` writes one ([Settings](#settings)). |
| `$+` | Lists every setting value. |
| `$SED` | `$SED=<n>` prints setting n's description. |
| `$ES`, `$ESG`, `$ESH`, `$EA`, `$EAG`, `$EE`, `$EEG`, `$EG`, `$E*` | Lists the settings, alarms, error codes, and setting groups, for senders that read them. |
| `$G` | Prints the parser state: the modal codes in force. |
| `$#` | Prints the work offsets, `G28` and `G30` positions, `G92` and the tool length offset. `$#=<n>` prints numbered parameter n. |
| `$I` | Prints the build information. `$I=<text>` stores text shown in it. `$I+` prints more. |
| `$J` | `$J=<move>` jogs, without fire. After a home, a jog past the bed stops at its edge ([GRBL mode](grbl-mode.md#pausing-stopping-and-faults)). |
| `$H` | Homes by the homing method set on the machine ([Homing](homing.md)). |
| `$HX`, `$HY`, `$HZ` | Single-axis homing: refused with `error:5`. `$H` homes the machine. |
| `$HSS` | Prints the home switch states. The machine has no switches. |
| `$X` | Clears an alarm. Refused while the motors are released. |
| `$MD`, `$ME` | Releases the X and Y motors, holds them again ([Homing](homing.md)). |
| `$C` | Check mode: lines are checked, nothing moves and the laser does not arm. `$C` again, or `^X`, leaves it. |
| `$B` | Turns block delete on and off: lines that start with `/` are skipped. |
| `$S` | Turns single block on and off: the job pauses after each line until `~`. |
| `$O` | Turns optional stop on and off (`M1`). |
| `$N` | Lists the startup lines. `$N0=<line>` and `$N1=<line>` set them: modal codes only ([Startup lines](../technical/forgefirm/grblhal-driver.md#the-xy-scale)). |
| `$RST=$` | Settings back to their defaults, then a soft reset. Refused while the armed window is open. |
| `$RST=#` | Clears the work offsets, `G28`/`G30` positions and `G92`, then a soft reset. |
| `$RST=*` | Everything back to its default: settings, offsets, startup lines, build text. Refused while the armed window is open. |
| `$RST=&` | A soft reset: this build has no driver settings to restore. |
| `$TLR` | Sets the tool offset reference. **No effect here**: there is no probe. |
| `$SPINDLES`, `$SPINDLESH` | Lists the one "spindle": the laser. |
| `$SLP` | Sleep: the laser and airflow off; only `^X` leaves it, into an alarm. Works only with `$62` set to 1. |
| `$LEV` | Prints the last control signal events (the lid). |
| `$LIM` | Prints the limit inputs. **No effect here**: there are none. |
| `$PINS`, `$PINSTATE`, `$PORTS` | List pins and ports. **No effect here**: they print nothing useful. |
| `$DWNGRD` | Marks the stored settings for an older grblHAL. **No effect here**. |

## Settings

A setting is written with `$<n>=<value>` at Idle. The controller holds some
settings itself:

- **Set by the machine:** a write answers `ok`, is put back, and a message
  says so ([The XY scale](../technical/forgefirm/grblhal-driver.md#the-xy-scale)).
- **Bounded:** a write past the bound is refused with `error:52`.
- **Locked in a job:** a write is refused with `error:8` while the armed
  window is open. The laser power settings take effect at the next button
  press, or at `M102`.

| Setting | Default | What it does here |
|---|---|---|
| `$0` | 8.9 | Step pulse time. **No effect here**: the pulse is fixed. |
| `$1` | 25 | Step idle delay. **No effect here**: the motors stay powered. |
| `$2` | 0 | Step pulse invert. **No effect here**. |
| `$3` | 0 | Direction invert. **No effect here**. |
| `$4` | 7 | Stepper enable invert. **No effect here**. |
| `$5` | 0 | Limit input invert. **No effect here**: no limit inputs. |
| `$9` | 1 | Laser output options. Leave it at 1. Without bit 0, the laser fires nothing after the next controller restart. |
| `$10` | 511 | Which fields a status report carries. |
| `$11` | 0.010 | Junction deviation: how fast the head takes corners. Larger is faster; too large can lose steps. |
| `$12` | 0.002 | Arc tolerance (mm): how closely arcs are cut into lines. |
| `$13` | 0 | 1 reports positions in inches. |
| `$15` | 0 | Coolant output invert. **No effect here**. |
| `$18` | 0 | Limit pull-up disable. **No effect here**. |
| `$20` | 0 | Soft limits. **No effect here**: the machine sets its own limits ([Homing](homing.md)). |
| `$21` | 0 | Hard limits. **No effect here**: no limit switches. |
| `$22` | 0 | Homing options. The homing bits are set by the machine. Bit 10 stops the startup lines (`$N0`, `$N1`) from running. |
| `$23` | 0 | Homing direction. **No effect here**. |
| `$24` | 25.0 | Homing locate rate. **No effect here**. |
| `$25` | 500.0 | Homing seek rate. **No effect here**. |
| `$26` | 250 | Homing debounce. **No effect here**. |
| `$27` | 1.000 | Homing pull-off. **No effect here**. |
| `$28` | 0.100 | `G73` retract per peck (mm). |
| `$29` | 0.0 | Step pulse delay. **No effect here**. |
| `$30` | 1000 | The S value of full power. Locked in a job ([Laser mapping and power](grbl-mode.md#laser-mapping-and-power)). |
| `$31` | 0 | The S value of the power floor. Locked in a job. |
| `$32` | 1 | Laser mode. Set by the machine. |
| `$33` | 5000.0 | PWM frequency. **No effect here**: the laser drive's timing is fixed. Locked in a job. |
| `$34` | 0.0 | Laser off value. Set by the machine. |
| `$35` | 10.0 | Power floor (percent). Loaded from `laser_floor_density` at every button press; do not type it. Locked in a job. |
| `$36` | 100.0 | Power ceiling (percent). Locked in a job. |
| `$37` | 0 | Steppers kept enabled. **No effect here**. |
| `$39` | 1 | Realtime characters (`?`, `!`, `~`). At 0, inside a comment or a `$` line they are text. |
| `$40` | 0 | Jog limits. **No effect here**: after a home, a jog stops at the bed's edge anyway. |
| `$41` | 0 | Parking. **No effect here**: parking never runs on a laser. |
| `$42` | 2 | Parking axis. **No effect here**. |
| `$43` | 1 | Homing passes. **No effect here**. |
| `$44` | 4 | Homing cycle 1. Set by the machine. |
| `$45` | 3 | Homing cycle 2. Set by the machine. |
| `$46` | 0 | Homing cycle 3. Set by the machine. |
| `$56` | 5.0 | Parking pull-out. **No effect here**. |
| `$57` | 100.0 | Parking pull-out rate. **No effect here**. |
| `$58` | -5.0 | Parking target. **No effect here**. |
| `$59` | 500.0 | Parking rate. **No effect here**. |
| `$60` | 2 | What `M2` and `M30` reset. Bit 1 (on): back to `G54`. Bit 0 (off): the overrides back to 100%. At the default the overrides carry into the next job; 3 resets both. |
| `$61` | 0 | Lid options. Bit 0: `$X` clears an alarm with the lid open. Bit 1: the cut airflow stays on while the lid holds a job. |
| `$62` | 0 | Sleep. At 1, `$SLP` works, and the controller sleeps by itself after 5 minutes idle with the laser or airflow on, ending a held job. |
| `$63` | 3 | Feed hold actions. Set by the machine. |
| `$64` | 0 | At 1, the controller starts in an alarm that `$X` clears. |
| `$100` | 213.333 | X steps per mm. Set by the machine (`xy_microsteps`). |
| `$101` | 213.333 | Y steps per mm. Set by the machine. |
| `$102` | 2.922 | Z steps per mm. Set by the machine. |
| `$110` | 12000 | X maximum rate (mm/min). Bounded: 12000 at most. |
| `$111` | 12000 | Y maximum rate. Bounded: 12000 at most. |
| `$112` | 300 | Z (lens) maximum rate. Bounded: 300 at most. |
| `$120` | 700 | X acceleration (mm/s²). Bounded: 350 at least. |
| `$121` | 590 | Y acceleration. Bounded: 295 at least. |
| `$122` | 50 | Z acceleration. Bounded: 25 at least. |
| `$130` | 495 | X travel (mm): the bed's far edge at the next home while `envelope_x_mm` is unset ([Setup](setup.md#bed-size)). A changed value drops the X limit until the next home. Nothing holds it to the machine: never set it past the real travel. |
| `$131` | 279 | Y travel, as `$130` for Y (`envelope_y_mm`). |
| `$132` | 12.32 | Z travel. **No effect here**: the lens's range is measured. |
| `$341` | 4 | Tool change mode. Set by the machine. |
| `$342` | 30.0 | Tool change probing distance. **No effect here**. |
| `$343` | 25.0 | Tool change locate rate. **No effect here**. |
| `$344` | 200.0 | Tool change seek rate. **No effect here**. |
| `$345` | 200.0 | Tool change pull-off rate. **No effect here**. |
| `$346` | 1 | Tool change options. **No effect here**. |
| `$384` | 0 | At 1, a `G92` offset is not stored and a restart clears it. |
| `$392` | 4.0 | Laser on-delay after the lid. **No effect here**. |
| `$393` | 1.0 | Airflow delay (seconds) when a job the lid held resumes with `M8` on. |
| `$394` | 0.0 | Wait (seconds) after a laser-on. Leave it at 0: the wait counts toward the disarm grace, and a wait that runs it out closes the armed window, so the rest of the job runs without the laser. |
| `$398` | 100 | Planner blocks. Takes effect at the next controller restart. |
| `$481` | 0 | Status reports every this many milliseconds, unasked. Takes effect at the next controller restart. |
| `$485` | 0 | At 1, the tool number survives a restart. |
| `$486` | 0 | Locks `G59.1`-`G59.3` against `G10` writes. |
| `$539` | 0.0 | Wait (seconds) after a laser-off. Leave it at 0: a long wait closes the armed window, and the next laser-on asks for the button mid-job. |
| `$673` | 0.0 | Airflow on-delay. Set by the machine. |
| `$676` | 15 | What a soft reset clears: bit 1, the work offset in use and the tool length offset mode; bits 2 and 3, the rapid and feed overrides. |
| `$680` | 0 | Delay (ms) before a move after the motors idle. |
| `$703` | 0 | MPG report interval. **No effect here**. |

## Realtime bytes

A realtime byte acts the moment it arrives, even in the middle of a line.

| Byte | What it does here |
|---|---|
| `^X` (`0x18`) | Soft reset ([Pausing, stopping, and faults](grbl-mode.md#pausing-stopping-and-faults)). |
| `^C` (`0x03`) | Soft reset, as `^X`. |
| `0x19` | Stop ([Pausing, stopping, and faults](grbl-mode.md#pausing-stopping-and-faults)). |
| `!` (`0x21`), `0x82` | Feed hold. |
| `~` (`0x7E`), `0x81` | Cycle start. |
| `?` (`0x3F`), `0x80`, `^E` (`0x05`) | Status report. |
| `0x87` | Status report with every field. |
| `0x83` | Parser state, as `$G`. |
| `0x84` | Safety door: ignored. The lid is the door. |
| `0x85` | Jog cancel. |
| `0x88` | Optional stop on and off, as `$O`. |
| `0x89` | Single block on and off, as `$S`. |
| `0x8C` | Unasked status reports on and off, when `$481` is set. |
| `0x90`, `0x91`, `0x92`, `0x93`, `0x94` | Feed override: 100%, +10%, -10%, +1%, -1%. |
| `0x95`, `0x96`, `0x97`, `0x98` | Rapid override: 100%, medium, low, extra low. |
| `0x99`, `0x9A`, `0x9B`, `0x9C`, `0x9D` | Power override: 100%, +10%, -10%, +1%, -1%. |
| `0x9E` | Laser off and on during a feed hold. |
| `0x9F` | Soft e-stop ([Pausing, stopping, and faults](grbl-mode.md#pausing-stopping-and-faults)). |
| `0xA0` | Cut airflow on and off, as `M8`/`M9`. |
| `0x8A`, `0x8B`, `0xA1`, `0xA2`, `0xA4` | Fan, MPG, mist, PID report, probe connection. **No effect here**. |
| `0x06`, `0x14` | Ignored. |
