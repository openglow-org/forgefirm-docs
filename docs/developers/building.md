---
title: Build
---

# Build

ForgeFIRM is built with [kas](https://kas.readthedocs.io/). kas manages the
Yocto layers and pins their versions. The `forgefirm` repository is the base
of the build: it controls the build, and the images land in it. All the
commands on this page run in that repository.

## Baseline

| Item | Value |
|---|---|
| Yocto release | Scarthgap 5.0 LTS |
| Kernel | linux-fslc 6.12 (mainline LTS, from meta-freescale) |
| Machine | `glowforge` (the i.MX6 Solo SOM in the Basic, the Plus, and the Pro) |
| Distro | `forgefirm` |
| Images | `forgefirm-image` (the release image) and `forgefirm-image-dev` (the dev image, which the bench runs) |

## Prepare the host

A Linux host is necessary. WSL2 on Windows is also possible; Yocto supports
it officially.

!!! note "WSL2"

    Keep the full tree on the native ext4 file system of WSL2, not on a
    Windows drive mount. The Windows mount breaks case sensitivity and
    permissions, and it is very slow for Yocto. Give the WSL2 VM sufficient
    RAM and disk in `.wslconfig`.

On Ubuntu or Debian (WSL2 included), install the Yocto host packages and kas:

```console
sudo apt-get install -y gawk wget git diffstat unzip texinfo gcc build-essential \
  chrpath socat cpio python3 python3-pip python3-pexpect xz-utils debianutils \
  iputils-ping python3-git python3-jinja2 python3-subunit zstd liblz4-tool file \
  locales libacl1 lz4 rsync
sudo locale-gen en_US.UTF-8
pipx install kas        # pipx, because Ubuntu 24.04 (PEP 668) blocks "pip install --user"
```

For other distributions, see the
[Yocto Project Quick Build](https://docs.yoctoproject.org/brief-yoctoprojectqs/index.html).
Do not build as root. The Yocto sanity checks refuse it.

## Get the sources

The convention for work on the project is one base working directory,
`openglow-forgefirm`. Every source repository of the project is checked out
into it, as a sibling of the others. The directory itself is not a
repository. The bench build scripts, and the development form of the kas
configuration, depend on this layout: they refer to the siblings by
relative path.

Make the directory, then clone the one repository that a build needs:

```console
mkdir openglow-forgefirm && cd openglow-forgefirm
git clone https://github.com/openglow-org/forgefirm.git
```

kas gets the layers itself: the upstream Yocto layers, and `meta-openglow`
from GitHub (branch `scarthgap`) into `forgefirm/layers/meta-openglow`, each
at the commit the lockfile names
([Lock the layer versions](#lock-the-layer-versions)). Each recipe gets its
ForgeFIRM source repository from GitHub at a pinned revision. Thus a build
needs no other checkout. For work on the BSP, clone `meta-openglow` beside
`forgefirm` and switch the configuration to it (below):

```console
git clone -b scarthgap https://github.com/openglow-org/meta-openglow.git
```

For work on a component, clone its repository into the same directory. The
build scripts in `forgefirm/scripts/bench/` find it there, and a local
`externalsrc` bbappend can point to it ([Build one
component](#build-one-component)).

```
openglow-forgefirm/            the base working directory (not a repository)
├── forgefirm/                 the base repository; the build runs here
│   ├── kas/
│   │   └── forgefirm-glowforge.yml   the build entry point
│   ├── meta-forgefirm/        the ForgeFIRM layer
│   ├── layers/                the layers that kas clones, meta-openglow included (gitignored)
│   ├── build/                 the bitbake output, images included (gitignored)
│   └── downloads/ sstate-cache/      the caches (gitignored)
├── meta-openglow/             the Glowforge BSP layers, for work on the BSP (optional)
├── forgectrl/                 a component checkout, for work on it (optional)
├── grblHAL-glowforge/         the same
├── kernel-module-glowforge/   the same
├── python3-gfhardware/        the same
├── Glowforge-Utilities/       the same
└── forgefirm-docs/            this site (optional)
```

The configuration takes `meta-openglow` from its pinned-remote block: the
GitHub repository, branch `scarthgap`, cloned to `layers/meta-openglow` at
the commit in the lockfile. Thus the `forgefirm` repository is fully
self-contained. The file carries the local-sibling form beside it,
commented out, as the development alternative: `path: ../meta-openglow`
with no `url`, so kas performs no git operations and the build uses your
in-place edits to the BSP. Switch to it for a build of BSP work, and back
before you commit ([Release flow](release-flow.md)).

## Build the images

Run the commands from the root of the `forgefirm` repository, so that the
outputs land in it:

```console
cd forgefirm
kas build  kas/forgefirm-glowforge.yml     # get the layers, then a full build
kas shell  kas/forgefirm-glowforge.yml     # an interactive bitbake environment
kas dump   kas/forgefirm-glowforge.yml     # show the resolved configuration
```

`kas build` builds the kas target, `forgefirm-image`. A build for the bench
makes both images in one bitbake run. The bench runs the dev image, and the
two images from one run have the same manifest identity ([Test](testing.md)):

```console
kas shell kas/forgefirm-glowforge.yml -c 'bitbake forgefirm-image forgefirm-image-dev'
```

kas clones the upstream layers into `forgefirm/layers/`, builds in
`forgefirm/build/`, and writes the images to
`forgefirm/build/tmp/deploy/images/glowforge/`:

```
forgefirm-image-glowforge.rootfs.wic.gz         the release image, for an SD card
forgefirm-image-dev-glowforge.rootfs.wic.gz     the dev image, for an SD card
forgefirm-image-glowforge.rootfs.ext4           the release root filesystem
forgefirm-image-dev-glowforge.rootfs.ext4       the dev root filesystem
```

The dev image's card image carries a data partition of the card's own
beside the root filesystem ([The bench](bench.md#the-sd-card)); the release
image's carries the root filesystem alone.

## The source variant

A release publishes the source of the software in the images that it
publishes, the release image and the dev image. The
overlay `kas/source-bundle.yml` turns on the Yocto archiver, and the build
writes the source of each recipe to `forgefirm/build/tmp/deploy/sources/`:

```console
kas build kas/source-bundle.yml
```

The release pipeline merges this overlay into the release build, so the
source and the image come from one build. `scripts/source-bundle.py` packs
the archives into the release asset. [Release flow](release-flow.md), "The
source bundle", has the whole procedure.

## The debug-kernel variant

One dev image carries a kernel with the lock-correctness options
(`DEBUG_MUTEXES`, lockdep, `DEBUG_ATOMIC_SLEEP`). Build it with the debug
kas config after the normal build:

```console
kas build kas/forgefirm-glowforge-debug.yml
```

The debug kernel has a different config signature. bitbake rebuilds the
kernel and the dev image under it. The other images stay in the deploy
directory. The debug image lands beside them as
`forgefirm-image-dev-debug-glowforge.rootfs-*.wic.gz`, version string
`(dev-debug)`. Its manifest marks the platform `kernel_debug`, so every
acceptance fingerprint on it is its own: a result recorded there is never
inherited by another build
([Acceptance](acceptance.md#domain-fingerprints-and-inheritance)).

Do not ship the debug image. The options make the kernel slow. Boot the
debug image one time to run the debug-kernel drills
(`scripts/bench/debug_kernel_drills.py`) and the stepper fault path drill
(`scripts/bench/fault_inject_drill.py`, which needs the module's
`cnc/inject_fault`), then flash the real image. The
drills cycle the 40 V rail, so the machine must be idle.

`forgefirm-image-dev` is a strict superset of `forgefirm-image`. The debug
features are in `forgefirm-image-dev.bb`, not in the kas configuration. Thus one build gives a hardened release image and a debug dev image.
What the dev image adds, and how the rootfs lint and `release.sh` hold the
release image to its root policy, are on
[Image and BSP](../technical/forgefirm/image-and-bsp.md#the-images).

!!! note "The U-Boot binary"

    The build also writes `u-boot-glowforge.imx` to the deploy directory.
    It is for reference only. Each supported install and boot flow keeps the
    factory bootloader on the eMMC. Its environment configuration agrees with
    the factory layout (0x80000 primary, 0x82000 redundant), but no install
    path uses it. Do not flash it.

### Build in a container

kas can run the build in its own container (Docker or Podman), for a
reproducible host:

```console
cd forgefirm
kas-container build kas/forgefirm-glowforge.yml
```

### Lock the layer versions

The configuration follows the `scarthgap` branch of each layer it clones,
`meta-openglow` included. To lock each layer to an exact commit:

```console
kas lock kas/forgefirm-glowforge.yml      # writes kas/forgefirm-glowforge.lock.yml
```

kas loads the lockfile automatically on the next runs. The lockfile is
committed. Refresh it only when you decide to.

### Build-time facts

- The kas configuration sets `ACCEPT_FSL_EULA = "1"` for the NXP firmware
  the i.MX6 BSP installs; what the EULA covers and where its text goes are
  under [Licenses](index.md#licenses).
- Each `LICENSE` string in the layers (`meta-forgefirm`, `meta-glowforge-bsp`,
  `meta-openglow-core`) is an SPDX identifier, except `TI-TSPA`, TI's
  license for part of the `wlconf` sources, whose text the BSP layer carries
  in `files/custom-licenses/`. A recipe for a third-party
  component with more than one license (`wlconf`, `python3-gfhardware`)
  declares each license with a checksum of its license text.
- The kernel is `linux-fslc`. The device tree, the configuration fragment,
  and the layer patches are in
  `meta-openglow/meta-glowforge-bsp/recipes-kernel/linux/`. The bbappend
  header lists the patches, and `glowforge.cfg` describes the configuration.
  The bootloader recipe is `u-boot_2020.01.bb` in `recipes-bsp`.
- The parallelism in the kas configuration is for a build VM with 12 cores
  and 16 GB (`BB_NUMBER_THREADS = "8"`, `PARALLEL_MAKE = "-j 8"`). Increase
  it on a larger host. The download cache and the sstate cache are in the
  `forgefirm` checkout.

## Write the image to an SD card

```console
cd build/tmp/deploy/images/glowforge
sudo zcat forgefirm-image-dev-glowforge.rootfs.wic.gz | sudo dd of=/dev/sdX bs=1M
```

The bench boots the dev image from an SD card. A whole card starts its
settings over; the root filesystem alone, written to the card's first
partition, keeps them ([The bench](bench.md#the-sd-card)). To
install ForgeFIRM on the factory eMMC, use the
[installation instructions](../install/index.md).
The installer puts ForgeFIRM in the unused A/B slot, and it archives the
factory firmware first.

## Build one component

The recipes build the components. For fast iteration on one component, you
have two options:

- Bump its pin for each iteration ([Release flow](release-flow.md)).
- Add a local, untracked `externalsrc` bbappend that points to a working
  checkout. Never commit it. If you do, released images no longer agree
  with the pins.

A build from a local checkout is a bench build. Its manifest lists the
working tree the build compiled and marks the component `local_source`
(and `dirty` when the tree differs from its commit), so an acceptance
result recorded on that image is never inherited by another build and the
release gate refuses it ([Acceptance](acceptance.md#campaigns)): the
campaign that authorizes a release runs on the pins-only image. A local
exclude file (`.git/info/exclude`, a global excludes file) does not keep
the bbappend out of a build: bitbake reads every file its globs match, the
layer content hash counts it, and `release.sh` refuses a checkout with such
a file where the build reads.

The sections below are the builds of the components outside Yocto.

### grblHAL-glowforge

```sh
cmake -B build && cmake --build build      # host build: null-sink mode, for the tests
```

On a host, the driver runs in null-sink mode (no `GFSINK`). The host tests
and the CI harnesses use that build ([Test](testing.md)). The board binary is
a cross-compile with the i.MX6 toolchain. `scripts/bench/build-glowforge.sh`
in the `forgefirm` repository does this in the Yocto build environment, with
the toolchain of the recipe and the image's build flags, for the bench. The
image's binary is the recipe's build. The controller is a userspace program. To deploy a new
binary on the bench, replace the binary on the board, with the rootfs
remounted writable for the copy ([Bench](bench.md#the-bench-machine)). An
image flash is not necessary. forgetest compares every component's
installed file with the hash the image was built with, and every running
program with the programs the image carries, so an acceptance result
recorded while a deployed controller or daemon runs, in place or from
elsewhere, is never inherited and never authorizes a release
([Acceptance](acceptance.md#campaigns)).

Under the ForgeFIRM image, the driver runs as a supervised child of
forgectrl. It receives `/dev/glowforge` as an inherited file descriptor
(`GF_PULSE_FD`). Standalone, it opens the device itself:

```sh
GFSINK=/dev/glowforge grblHAL_glowforge -p 23 -e /data/forgefirm/EEPROM-glowforge.DAT
```

| Variable | Meaning |
|---|---|
| `GFSINK` | The pulse device. Unset = null-sink test mode. |
| `GFSINK_RATE` | A test hook, honored in a null-sink run only. A machine tick override. The default is the XY microstep mode's: 28160 Hz at 8 (the travel-move tick of the factory firmware), 56320 at 16, 112640 at 32, from `xy_microsteps` in the shared config. Accepted range 1000 to 165000; the driver holds `$110`/`$111` under what the tick carries. |
| `GFSINK_DEPTH_MS` | A test hook, honored in a null-sink run only. The queue depth of the shipper. Default 200 ms, which is the feed-hold latency. Minimum 20. Maximum: half the stream ring at the selected rate. |
| `GFSINK_LEAD_MS` | A test hook, honored in a null-sink run only. The lead of the producer over the ship cursor. Default 10 ms, range 2 to 10. The per-run debug line reports the measured minimum margin against it. The ceiling is enforced: above it a cycle that resumes while the kernel still drains keeps production ahead of the wall cursor, the re-base onto that cursor is skipped, and the overshoot is inherited by every cycle after it as dark pad the machine still has to play. |
| `GFSINK_DUMP` | A test hook, honored in a null-sink run only. The file that receives the pulse stream. The CI harnesses read it. |
| `GFSINK_ATTR_LOG` | Null-sink mode only. A null-sink controller writes no sysfs attribute; with this set it appends each write it would have made, as `<attribute> <value>`, to the file. The manual-home and lifecycle harnesses read it. |
| `GF_PULSE_FD` | The inherited pulse-device descriptor, under the supervision of forgectrl. |
| `FORGECTRL_PORT` | The port the cooling client reports to. |
| `GFHOME_CONF` | A test hook, honored in a null-sink run only. The shared settings file that the controller reads its keys from, in place of `/data/forgefirm/forgefirm.conf`. The host harnesses point it at a file of their own. |

The driver reports a value that is out of range and uses the default. With
`GFSINK` set, as on a machine, the test hooks are ignored: an environment that
reaches a machine's controller cannot change its tick, its depth (the lit tail
a disarm leaves in the kernel) or its settings file. The
`FFLOG_*` variables are the same as for forgectrl (below).

As it starts, the controller logs one notice,
`environment overrides in force:`, naming every variable it reads that is
set, names only; when none is set, it logs no notice. With `GFSINK` set the
controller reads no test hook, so the notice names none. The three
variables that the supervisor sets on every spawn (`GFSINK`,
[`GF_PULSE_FD`](../technical/forgefirm/forgectrl.md#pulse-device-ownership),
[`GF_REPORT_SECRET`](../technical/forgefirm/cooling-engine.md#job-state-reports))
are left out, so a log from a machine shows whether the controller ran
under any override, as long as its disk level, `log_grblhal_disk`, is
`notice` or more verbose: rsyslog keeps in the machine's log only the lines
that the disk level lets through
([Levels](../technical/forgefirm/logging.md#levels)). Three
overrides keep the notice out of the machine's log: an `FFLOG_LEVEL` less
verbose than `notice`, an `FFLOG_CONF` file whose two levels for the
controller are both less verbose than `notice`, and an `FFLOG_SOCK` that
names another socket. `serial_test` runs the controller's entry point to
hold the notice to its names, one line or none, and holds the two lists in
`src/main.c`, `ENV_OVERRIDES` and `TEST_HOOKS`, to the sources: the
sources read each test hook in the environment only through one gate,
`gfio_test_hook`.

**Test hooks.** These exist so the host harnesses can drive edges that need
hardware on a machine. The controller honors them only in a null-sink run,
that is with `GFSINK` unset or empty. With `GFSINK` set, as on a machine,
it ignores them, and each reader takes its default. Nothing on a machine
sets them.

| Variable or key | Purpose |
|---|---|
| `GF_SWITCH_DEV` | The switch device's path, in place of the one the device tree names `switches`, so a host test can hand the controller another input device ([the grblHAL driver](../technical/forgefirm/grblhal-driver.md#lid-interlock-and-button)). |
| `GF_SWITCH_FILE` | A file-backed `EV_SW` word, so a harness can drive the lid, interlock and button edges. Read only when no switch device opens. |
| `GF_VERDICT_FILE` | A cooling verdict file the harness writes, in place of the engine's. |
| `GF_LED_ROOT` | The LED class, default `/sys/class/leds`, so a host test can read what the controller writes to the button lamp. |
| `GF_STATE_DIR` | The state directory, default `/run/forgefirm`: where the controller publishes `grbl.state` and `grbl.settings`, opens its control socket `grbl.ctl`, reads the lens marker `lens.home` and keeps the release marker `motors.released`. |
| `GFSINK_PROTO_STALL_MS` | Milliseconds (at most 2000) that the protocol thread sleeps, once, a second into a cycle, so a harness can run the planner dry in the middle of a block. |
| `gfcloud_home_cmd` | The homing runner to spawn for `$H`. |
| `laser_power_model`, `laser_floor_analog` | Select the retired analog rendering and its duty floor, which exist only as the harness's conservatism reference ([the grblHAL driver](../technical/forgefirm/grblhal-driver.md#laser-control)). |

The other variables the controller reads are the stand-in engine's
`GFSINK_STALL_MS`, `GFSINK_WRITE_STALL_MS`, `GFSINK_DRAIN_MS` and
`GFSINK_LATCH_LOG` ([Test](testing.md#the-null-sink-controller)).

### forgectrl

forgectrl builds with CMake. It links against ulfius, libmicrohttpd,
jansson, GnuTLS, libcrypt, libjpeg, and zlib. The
target needs Linux with imx-media, the coda VPU driver, and v4l-utils
(`media-ctl`, `v4l2-ctl`). The `meta-forgefirm` recipe builds it for the
image and installs the sysvinit script from `init/`.
`scripts/bench/build-forgectrl.sh` in the `forgefirm` repository
cross-compiles it in the same way as the controller, with the toolchain
from the work directory of the recipe. After a clean, run `bitbake forgectrl`
to make that directory again.

```sh
cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build
```

`.devcontainer/` packages the host build for VS Code (Dev Containers, with
Docker or Podman). The container is Ubuntu 24.04 with the build
dependencies. The build and the CI unit tests run in it. The task "panel: dev
server" starts the dev server of the panel when the folder opens, and port
8081 is forwarded. Interactive shells in the container export `.env`. Thus
the bench tools see `GF_HOST` and `GF_TOKEN` too.

| Variable | Default | Purpose |
|---|---|---|
| `FORGECTRL_PORT` | 80 | The HTTP port: the read-only routes, loopback writes, and the redirect to HTTPS |
| `FORGECTRL_TLS_PORT` | 443 | The HTTPS port: the login, the panel, every state change |
| `FORGECTRL_STREAM_Q` | 75 | The JPEG quality of the stream (1 to 100) |
| `FORGECTRL_STREAM_FPS` | unset | The frame-rate ceiling of the stream (frames/s). Unset or 0 = the sensor maximum |
| `FORGECTRL_LAMP` | 132 | The illumination level during capture (0 to 1023) |
| `FORGECTRL_NO_VPU` | unset | Force the libjpeg software encoder |
| `FORGECTRL_NO_NEON` | unset | Force the scalar demosaic |
| `FORGECTRL_NO_CACHED_BUFS` | unset | Force uncached capture buffers and a bounce copy |
| `FORGECTRL_NEON_CHECK` | unset | A one-shot NEON/scalar equivalence check (logged) |
| `FORGECTRL_NO_GPU` | unset | Force the processor demosaic (no GPU) |
| `FORGECTRL_GPU_CHECK` | unset | A one-shot GPU/processor demosaic equivalence check (logged), with a tighter stats cadence and the render-versus-copy split |
| `FORGECTRL_GPU_PASSES` | unset | Limit the GPU render passes per frame, for tuning |
| `FORGECTRL_NO_H264` | unset | Serve no H.264 stream; `/cam/h264` answers 503 and MJPEG remains |
| `FORGECTRL_H264_KBPS`, `FORGECTRL_H264_GOP` | engine defaults | The H.264 bit rate and GOP length |
| `FORGECTRL_NO_HW_SKIP` | unset | Encode every frame; no CSI hardware frame skipping |
| `FFLOG_LEVEL` | from the settings | Override the emit level (`off` to `debug`) |
| `FFLOG_STDERR` | unset | Echo the log lines to stderr, also when stderr is not a terminal (for harnesses) |
| `FFLOG_CONF`, `FFLOG_SOCK` | `/data/forgefirm/forgefirm.conf`, `/dev/log` | The settings file and the syslog socket (for host tests) |

Every other `GF_*`, `GFCOOL_*`, and `FORGECTRL_*` variable the daemon reads
is a seam for its host tests or a bench override. The seams are the machine
paths (the data and run directories, the settings file, the sysfs root, the
switch device and a switch word file, the pulse device, the LED tree, the
lens hunt's cadence, the iio devices the motion probe finds the head
accelerometer among), the two controllers and sshd's init script,
the release and catalog URLs, the extension host and its files, the log
tree, and the host tests' stand-ins (the host-test switch, curl, the
setup's snapshots, the fuse serial, the license bundle, the controller
port, `/proc/stat`). The bench overrides are the `GFCOOL_*` tunables of the
[cooling engine](../technical/forgefirm/cooling-engine.md), and
`FORGECTRL_FLAG_EVERY`, a drill of the
[video pipeline's frame health](../technical/forgefirm/video-pipeline.md#frame-health).
The `GFCOOL_*` tunables are honored on a machine, as root's tuning path
([what they bypass and what is logged](../technical/forgefirm/cooling-engine.md)).
Nothing on a machine sets one: the daemon and its controllers start with a
fixed environment
([forgectrl](../technical/forgefirm/forgectrl.md#mode-supervision)), and a
host-test run passes everything to the host tests' stand-ins. The seams
that `TEST_HOOKS` in `src/main.c`
names are test hooks, honored only in a host-test run
(`FORGECTRL_HOST_TEST=1`). Each moves a machine path (the module's sysfs
tree, the lens hunt's included, the extension host's status and staging
files, the catalog URL, the switch device, the pulse device, the sound
device (`GF_SOUND_DEV`, [Sounds](../technical/forgefirm/forgectrl.md#sounds)), the run
directory, the cloud client's no-hunt marker, the dev-image marker, the boot's data record, the LED class, the
iio devices, the Grbl port the daemon's streamers dial, the CPU counters),
changes what the daemon reads or how it moves (a switch word file in place
of the switch device, the lens hunt's step cadence, how long the Cloud
header step retries its switch back to GRBL), or stands in for a
program a host test must not run (the slot inventory, the reboot, the
extension host, curl, the setup's snapshots). The
binary overrides of the two controllers are taken only as absolute paths,
and the data directory's only when it holds letters, digits, `/`, `.`,
`_` and `-` alone. The sources read the test hooks only
through one gate
(`src/testhook.h`); in any other run each reader takes its machine path,
and the daemon logs a warning, `test hooks set and ignored, not a
host-test run:`, naming them. As it starts, the daemon logs one notice,
`environment overrides in force:`, naming every override that is set and
every test hook in force, names only, so a log from a machine shows whether
it ran under any override, as long as its disk level, `log_forgectrl_disk`,
is `notice` or more verbose: the `FFLOG_*` variables act on this notice as
on the controller's (above). When none is set, the daemon logs no notice.
The two lists in `src/main.c` (`ENV_OVERRIDES`, `TEST_HOOKS`) are held to
the sources by `tests/test_routes.py`.

`FORGECTRL_SSHD_INIT`, which the SSH switch runs in place of
`/etc/init.d/sshd`, is run as a program with no shell and only as an
absolute path of letters, digits, `/`, `.`, `_`, and `-`; any other value
runs nothing and is refused in the log. `GF_PULSE_DEV` must be an absolute
path: the broker refuses any other form as it refuses a pulse device that it
cannot open ([Mode supervision](../technical/forgefirm/forgectrl.md#mode-supervision)).
`GF_SWITCH_WORD_FILE` must be an absolute path: any other form reads as a
switch device that cannot be read, which the
[motion-liveness gate](../technical/forgefirm/forgectrl.md#mode-supervision)
takes as open.

#### Work on the control panel

The panel is a plain static page under `src/ui/`:

- `index.html`
- `theme.css`: the OpenGlow theme. Each color is a token, for light and
  dark, mapped onto the component variables of Bootstrap.
- `help.js`: the help text, one entry for each "?" button, each with its
  link to the documentation.
- `forms.js`: the shared dirty set, the save bar, the tab guard, the theme
  toggle, and the toasts.
- `panel.js`: the tabs, the telemetry rendering, and each action.
- `vendor/`: Bootstrap, pinned, with its license. There are no external
  assets and no build tools other than CMake.

The build bundles these files into one self-contained page, gzips it, and
embeds the compressed bytes in the daemon (`src/ui/embed.cmake`, run by
CMake). The bundled page also lands in `build/ui/index.html`. The daemon
decompresses the page once, at the first request, and puts the token in it.
Thus the page that ships is one plain response. The page is compressed in
the binary because the rootfs is raw ext4: bytes in `.rodata` are bytes on
the image.

`tools/devserver.py` (Python 3, standard library only) serves the files as
they are, with live reload. The browser sees the real file names and line
numbers. The open tab reloads when you save a file under `src/ui/`. The
option `--bundle` serves the page inlined, in the same way as the daemon. The
API calls from the page go to one of two backends:

- **A real machine.** Set `GF_HOST` (an IP literal, with `:port` when the
  machine does not listen on the default port) and `GF_TOKEN` (the panel
  token, `/data/forgefirm/panel.token`
  on the machine). Put them in the environment, or in a git-ignored `.env`
  at the root of the repository. `.env.example` is the template, and the
  server reads the file again when it changes. The server embeds the token
  in the page in the same way as the daemon. It proxies the requests with the
  address-literal `Host` of the machine, and the MJPEG stream passes through.
  Thus the panel shows live data, and its actions reach the hardware.
- **The built-in mock** (`--mock`, or automatically without `GF_HOST`):
  in-memory settings, status, diagnostics, slots, logs, and a placeholder
  camera. The mock does the same token check as the daemon on the
  state-changing calls. Its tables and reply shapes are copies of the
  daemon's, kept by hand, so they can fall behind the daemon's.

```sh
cp .env.example .env            # then fill in GF_HOST / GF_TOKEN
python3 tools/devserver.py      # http://127.0.0.1:8081
python3 tools/devserver.py --mock
python3 tools/devserver.py --dump > panel.html   # the bundled page
```

The page of the acceptance tool shares `theme.css` and the vendored Bootstrap
with the panel, byte for byte. `scripts/check-ui-vendor.py` in the
`forgefirm` repository does that check, and CI runs it ([Test](testing.md)).

### kernel-module-glowforge

The recipe builds the module against the kernel of the image, and the module
ships in the image. Do not build it by hand for the board. The
kernel-independent parts have host tests (`make -C tests check`). CI
cross-builds the module against linux-fslc 6.12 with the BSP overlay and the
patches applied ([Test](testing.md)). A `.ko` change is validated on the
image that ships it ([The bench](bench.md)). After an edit under the overlay
of the kernel recipe, the module loads only from a full image flash.

### The Python components

The recipes install `gfhardware` (with its `_cam` extension), the cloud
applications in `forgefirm-app/`, and `gfutilities` from the pinned
revisions. `gfutilities` is also on PyPI (`pip install gfutilities`). For
work on the emulator, install it from source with `pip install -e .`.
