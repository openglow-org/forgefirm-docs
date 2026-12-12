---
title: Image and BSP
---

# Image and BSP

ForgeFIRM is a Yocto image for the factory Glowforge control board. This
page describes what the image is made of: the layers, the distro, the two
images, the kernel and its configuration, the device tree, the reserved
motion-memory pool, and the design facts behind the real-time and camera
choices. How to build it is on [Build](../../developers/building.md).

## Layers

| Layer | Repository | What it holds |
|---|---|---|
| `meta-forgefirm` | [forgefirm](https://github.com/openglow-org/forgefirm) | The ForgeFIRM layer: the `forgefirm` distro, the two images, the ForgeFIRM components (`forgectrl`, `grblhal-glowforge`, `forgeext`, `forgefirm-app`, `forgefirm-keys`, `forgefirm-logging`, `forgetest`, `ffboot`, `slotmigrate`), the boot-time recipes (`forgefirm-sandbox`, `forgefirm-inbound`, `forgefirm-users`, `forgefirm-hostname`, `forgefirm-banner`, `forgefirm-persist`, `forgefirm-data`), the supporting recipes (`fwup`, `ulfius` with `orcania` and `yder`, `libmicrohttpd`, `gnutls`, `rsyslog`, `firmware-imx`), and the appends to `openssh`, the Python recipes (`python3-gfhardware`, `python3-gfutilities`, `python3-urllib3`), the kernel (`linux-fslc`) and `kernel-module-glowforge` |
| `meta-glowforge-bsp` | [meta-openglow](https://github.com/openglow-org/meta-openglow), branch `scarthgap` | Machine `glowforge`: the factory NXP i.MX6 control board (kernel, device tree, U-Boot, board recipes, the `kernel-module-glowforge` recipe, `python3-gfhardware`) |
| `meta-openglow-core` | [meta-openglow](https://github.com/openglow-org/meta-openglow), branch `scarthgap` | Distro-neutral recipes shared by the images built on it: the Glowforge service utilities (`python3-gfutilities`), base-files, networking |

Both `meta-openglow` layers target the Yocto `scarthgap` release and are
consumed by the ForgeFIRM build. The upstream layers kas clones are `poky`
(`meta`, `meta-poky`), `meta-openembedded` (`meta-oe`, `meta-python`,
`meta-networking`), `meta-freescale`, and `meta-freescale-distro` (which
provides `fslc-base.inc`, required by the distro). The build entry point is
`kas/forgefirm-glowforge.yml`; the debug-kernel variant is
`kas/forgefirm-glowforge-debug.yml`. The `kernel-module-glowforge` sources
are not a layer: the recipe fetches them at a pinned revision
([Release flow](../../developers/release-flow.md)).

The `meta-openglow` layers are experimental and are not supported or
endorsed by Glowforge.

## The distro

The distro is `forgefirm`, built on `fslc-base.inc`. It removes the
features the board has no use for (`3g alsa avahi bluetooth bluez5 ext2
irda nfc nfs pci pcmcia pulseaudio vulkan wayland x11 zeroconf`) and keeps
`opengl`: forgectrl's camera demosaic runs as GLES2 fragment shaders on the
GC880 (etnaviv) through surfaceless EGL, with no display stack. Mesa is
trimmed to that (`opengl gles egl gbm gallium etnaviv`: the etnaviv gallium
driver, GLES, EGL, GBM; no GLX, no X11 or Wayland platforms). The udev
hardware database is dropped (`eudev-hwdb`, 7.7 MB of USB and PCI
identities; the board has neither bus).

rsyslog replaces the busybox syslogd and klogd
(`VIRTUAL-RUNTIME_base-utils-syslog`), trimmed to `rsyslogd rsyslogrt klog
inet regexp`: the local socket and kernel inputs, file output, plain UDP and
TCP forwarding, and rainerscript filters; no TLS, database, HTTP, or signing
modules ([Logging](logging.md)).

## The images

Two images come from one bitbake run: `forgefirm-image` (the release image)
and `forgefirm-image-dev` (the dev image, a strict superset that the bench
runs). Both build on the BSP's `glowforge-image`. The dev image adds a root
login without a password (over SSH too), the Python modules `forgetest` declares beyond
the release image's (`mmap`, `ctypes`, and `statistics`), gdb and
strace, `i2c-tools`, the acceptance tool `forgetest`, and the bench tools; a release
image never has them (it does carry the interpreter and the modules the
cloud controller and the homing runner import). The release image's sshd
refuses root and an empty password ([The rootfs lint](#the-rootfs-lint)),
and `release.sh` refuses a release rootfs whose root entry carries a
password ([Build](../../developers/building.md)).

**The operator account is root-equivalent.** Root has no password. It
logs in at the serial console, the recovery path, and SSH refuses it. Two
set-uid `su` binaries are on the release image, shadow's (`/bin/su`) and
busybox's (`busybox.suid su`), and both give root without a password: to
the operator account at the console or over SSH, and, through busybox's,
which needs no terminal, to any local process that can run it. Anyone who
holds that account's password can therefore unlock the laser latch and
write the pulse device directly, outside every software check: the armed
window (one press for one job, the latch locked again once the job is
idle), the coolant fire gates, the holds, and the kernel's drive of the
interlock latch: root can hold INTERLOCK_RESET low, so that an opened loop
never sets the latch. An interlock latch already set still blocks in
hardware, and root cannot clear it without a closed loop. What holds in
hardware alone, whatever root does, is the lid, the button latch, and an
interlock latch already set. An open lid takes away the
supply's high-voltage enable and sets the button latch, and the button
latch, which the laser latch's lock also sets, is cleared only by a
person's press of the button, made with the lid closed after the lock was
last released
([The safing chain](../machine/safing-chain.md#what-each-condition-does-in-hardware-alone)).
A press made for any reason after that release arms what root streams
next. Root also reaches below the kernel module: it can write the SoC's
registers through `/dev/mem`, or load a module of its own in place of
`glowforge.ko` (modules are not signed,
[Kernel configuration](#kernel-configuration)), and no software gate
stands against either; the hardware chain does. Extension packages
cannot reach root: they run with
`no_new_privs`, which voids the set-uid bit
([The extension sandbox](#the-extension-sandbox)).

The release image installs, on top of the BSP base:

- `grblhal-glowforge`: the grblHAL motion controller (Grbl over TCP:23).
- `forgectrl`: the machine-services daemon (HTTPS :443, HTTP :80).
- `gfhome`: one-shot Glowforge web-service homing, invoked by the controller
  for `$H` when `homing_mode = gfcloud`.
- `gfcloud`: the full Glowforge web-service controller daemon, started when
  `controller_mode = cloud`; mutually exclusive with grblHAL. It pulls
  `python3-ffmachine`, the shared web-service machine glue.
- `v4l-utils`: `v4l2-ctl` for the imx-media pipeline (`media-ctl` is a
  package of its own, which forgectrl pulls in).
- `fwup`: applies signed `.fw` archives to the inactive rootfs slot.
- `ffboot`: boot-slot inventory and switching (also ships `fw_env.config`
  and the boot step `ffboot-sync`,
  [Install and update](install-and-update.md#slot-agnostic-images-and-ffboot)).
- `slotmigrate`: the boot-time reclaim of the legacy p4 layout.
- `forgefirm-logging`: renders the per-logger rsyslog rules from the
  settings before rsyslog starts, and drives size-capped rotation.
- Mesa GLES2 and EGL on etnaviv (`libegl-mesa libgles2-mesa libgbm
  mesa-megadriver`) for forgectrl's GPU demosaic, loaded with `dlopen` at
  runtime; without them forgectrl falls back to the NEON path.
- `firmware-imx-lic`: the NXP firmware EULA text at
  `/usr/share/licenses/firmware-imx/EULA`, next to the VPU blob.
- `forgeext` and `forgefirm-sandbox`: the extension host and what holds a
  package ([The extension sandbox](#the-extension-sandbox)).
- `forgefirm-inbound`: the inbound filter ([The network](#the-network)).
- `forgefirm-users`, `forgefirm-hostname`, `forgefirm-banner`,
  `forgefirm-persist`, and `forgefirm-data`: what the read-only root keeps
  on `/data` and sets at boot
  ([The read-only root filesystem](#the-read-only-root-filesystem)).

The image does not carry the factory cloud client `gfui-client` (it
connects to Glowforge's servers; its role is filled locally by forgectrl
and the controllers). The `python3` meta-package is removed; each Python recipe
declares the standard-library module packages it imports. `python3-asyncio`
is installed on top of those: no ForgeFIRM program imports it, and it is there
for extensions, which run on the image's interpreter. `nano` is trimmed
from the release image (8.7 MB, mostly libmagic) and kept on the dev image.
The BSP base leaves out what no program here uses: the D-Bus daemon (the
library stays, for `wpa_supplicant`), `glibc-utils`, `localedef`, the
`sftp` client, and `i2c-tools`, which the dev image adds back.

Both rootfs images must fit a 200 MiB factory eMMC slot (409600 blocks).
The image recipe deploys a raw ext4 beside the wic, sizes it as content plus
16 MiB (`IMAGE_ROOTFS_EXTRA_SPACE = "16384"`,
`IMAGE_OVERHEAD_FACTOR = "1.0"`), and hard-caps it at the slot size
(`IMAGE_ROOTFS_MAXSIZE = "204800"`): the build fails rather than emit an
unflashable image. The rootfs is read-only
([The read-only root filesystem](#the-read-only-root-filesystem)), so the
16 MiB holds the filesystem's own metadata and a little slack for a bench
hot copy, nothing more. The filesystem reserves no blocks for root and has
one inode per 8 KiB (`EXTRA_IMAGECMD:ext4 = "-i 8192 -m 0"`), and it keeps
its journal for the hot copy's writable window. The SD card images make
their root filesystem with the same options: the release image's from
`glowforge.wks` in meta-openglow, the dev image's from
`forgefirm-dev-sd.wks.in` in meta-forgefirm, which adds the card's own data
partition ([The bench](../../developers/bench.md#the-sd-card)). `scripts/mkfw.sh` packs the ext4 into the signed `.fw`
([Install and update](install-and-update.md)). Each image carries
`/etc/forgefirm-manifest.json`, the build-input identity the acceptance
tool and the release gate compare
([Acceptance](../../developers/acceptance.md)), and `/etc/forgefirm-version`.

The version also goes under the machine mark in the two files a person
reads: `/etc/issue`, the serial-console login prompt, and `/etc/motd`,
which every login prints, the network ones included. The mark keeps its
color in the motd, which a login writes out as it is. `/etc/issue` is
parsed by the getty that prints it, so a backslash or a percent sign in it
is written twice. There is no pre-authentication banner: a client that has
not logged in is told nothing about the machine.

## The rootfs lint

The last rootfs step of both images is `rootfs-lint.sh`, next to the image
recipe in `meta-forgefirm`. It checks the image content that is fixed at
build time, and a drift fails the build. The release image is held to it
too, and no campaign runs that image. The rules:

- **syslog**: rsyslog is the only logger ([The distro](#the-distro)).
  `/usr/sbin/rsyslogd` is on the image, the `syslog` init script starts it,
  and runlevel 5 starts that script. No `syslogd` or `klogd` is linked in a
  `bin` directory, and no init script runs one.
- **sshd**: each sshd configuration on the image (`sshd_config`, and
  `sshd_config_readonly`, which the read-only rootfs runs) takes passwords
  and sends no pre-authentication banner. On the release image it also
  refuses root and an empty password; the dev image allows both. No file in
  `sshd_config.d` sets these keywords, because an included value comes first.
- **dhcp-name**: the `wlan0` DHCP stanza sends the machine's name
  ([The network](#the-network)).
- **mdns**: there is no mDNS responder: no `/etc/avahi`, no `avahi-daemon`,
  no `libnss_mdns`, and no `mdns` source for host names.
- **init-order**: runlevel 5 starts forgectrl before forgeext, and runlevels
  0 and 6 stop each controller (grblhal, gfcloud) and forgeext before
  forgectrl. No runlevel starts a controller's init script: forgectrl's
  supervisor starts the controller ([forgectrl](forgectrl.md)).
- **logging**: a ForgeFIRM logging init script is on the image
  (`forgefirm-logging` or `forgefirm-logrotate`).
- **watchdog**: there is no userspace watchdog init script
  (`/etc/init.d/watchdog`); the kernel feeds the hardware watchdog.
- **read-only**: `/etc/default/rcS` sets `ROOTFS_READ_ONLY=yes`
  ([The read-only root filesystem](#the-read-only-root-filesystem)).
- **dhcpv6**: there is no DHCPv6 client (`udhcpc6`, `dhcp6c`, `odhcp6c`) in a
  `bin` directory, and no `/usr/share/udhcpc/default6.script`.
- **factory**: on the release image, no `/etc/fstab` line mounts anything
  under `/factory/`.
- **dev-only**: on the release image, nothing of the dev image's: no dev
  marker (`/etc/forgefirm-dev`), no `forgetest` init script, and no
  `forgetest` package in a Python library.
- **dbus**, **firmware**, **tools**: what the BSP leaves out stays out
  ([The images](#the-images), [The machine](#the-machine)). On either image,
  no D-Bus daemon (`dbus-daemon` in a `bin` directory, `/etc/init.d/dbus-1`),
  no SDMA RAM firmware (`/lib/firmware/imx/sdma/`), no i.MX6 Quad VPU blob,
  and no `wlconf` tool; on the release image, no I2C tool and no
  `localedef`.
- **data-order**: `forgefirm-data` is on the image, and rcS starts it after
  `mountall.sh` (which mounts `/data`) and `slotmigrate` (which needs `/data`
  unmounted), and before every other rcS script that reads
  `/data/forgefirm`, directly or through an `/etc/default` file (`bootmisc.sh`
  for its timestamp, `urandom` for its seed). `ffboot-sync`, which writes
  `/data/ffboot`, is on the image, and rcS starts it after `mountall.sh`.

## The image check

`image-check.py`, next to the image recipe, reads the built image back once
every image type is made (`do_image_complete`, on both images), and a drift
fails the build. It reads ext4 and the partition table itself. The rules:

- **size**: the raw ext4 that the `.fw` carries fits the slot (200 MiB),
  file and filesystem.
- **ext4**, **reserved**, **inodes**: ext4 with extents and its journal, no
  blocks reserved for root, one inode per 8 KiB within a tenth.
- On the dev image, its SD card image: two partitions, p1 the rootfs at the
  slot's size and labeled `root`, p2 the card's data at 1024 MiB and labeled
  `forgefirm-data`, both held to the ext4 rules; p1's `/etc/fstab` mounts
  nothing of the card's data (the boot step does); and p2 is seeded as a
  finished setup (`forgefirm/` 0711 and `log/` 0755, the import marker,
  `forgefirm/users` holding the seed account, `forgefirm.conf` and
  `setup.seed`, the three files 0600, every entry root's).

forgetest's `test_image.py` runs the lint on fixture trees and the image
check on small images it makes: one that holds every rule passes, and a
drift of each rule fails it. The acceptance
test `image.health` keeps the live half on the machine: what is running,
what is mounted, and what the boot rendered. `release.sh` reads the
release rootfs itself, whatever the build configuration told the lint
(the lint holds an image to the policy of the kind its recipe names): the
empty root shadow field, `/` mounted read-only in the fstab, the sshd host
keys under `/data`, no dev marker and no `forgetest` init script, both sshd
configurations refusing root and an empty password, and a dev image whose
Python modules beyond the release image's are only the ones `forgetest`
declares (a release program that imported another would pass every
campaign and fail on the release image).

## The read-only root filesystem

Both images mount the root filesystem read-only. The booted slot (eMMC p1
or p2, or the SD card on the bench) is never written while it runs. `/data`
(p3) is the one writable partition: the machine state, the logs, and the
staged updates ([Install and update](install-and-update.md#the-update-manager)).
It honors no set-uid bit and no device node (`nosuid,nodev`).
A boot from the dev image's SD card adds the card's data partition, which
holds ForgeFIRM's settings and logs in place of the eMMC's (the boot step
`forgefirm-data`, below).

The `read-only-rootfs` image feature of poky carries the mechanics. The
root line of `/etc/fstab` is `ro` (the BSP's `base-files` fstab), and
`/etc/default/rcS` says `ROOTFS_READ_ONLY=yes`. The volatile links are made
at build time: `/etc/resolv.conf` points into `/run`, and `/tmp`,
`/var/tmp`, and `/var/log` point into `/var/volatile` (tmpfs, empty at every
boot). The two tmpfs mounts are capped, so filling the world-writable
`/tmp` cannot take the machine's memory: `/run` at 32 MiB (the largest file
a daemon stages there is a posted job, 16 MiB at most) and `/var/volatile`
at 64 MiB, which, like `/data`, honors no set-uid bit and no device node.
From the first boot script on, `/var/lib` is a writable copy in RAM
(the ntp drift file, nothing that must last). A package whose post-install
step needs the machine fails the build. The packages a read-only rootfs
cannot use are dropped: `shadow`, `base-passwd`, `update-rc.d`, and
`update-alternatives`; the account files and the init links stay.

What must last a reboot, or change at run time, is handled file by file:

| What | Where | How |
|---|---|---|
| The operator accounts | `/etc/passwd`, `/etc/shadow`, `/etc/group`, `/etc/gshadow` | `forgefirm-users` renders the four files from the record `/data/forgefirm/users` into `/run/forgefirm/accounts` and bind-mounts each copy over its `/etc` file: at boot (S05, before sshd) and at every `reload` forgectrl asks for. The copies hold the image's own accounts plus the record's; a render writes through the mount, so a login that arrives mid-write is refused, never given a stale account. One render runs at a time: each takes a lock under `/run/forgefirm` and waits up to 30 s for it. An account's shadow line carries no aging (every field after the hash is empty), so no login reads its password as expired whatever the clock says. A record line that names root or a system account (one the image's files hold outside uids 1000 to 65533) is skipped, and while an account reset is pending (`users.reset`, until the new account is made) the record's accounts are left out. Until the first render the image's files are in effect, so root works at the console from the first second. The home directories are under `/data/forgefirm/home` (each `0700` and its account's; the directory of homes `0755`). An account walks through `/data/forgefirm` to get there, so every render gives that directory the search bit for group and others, whoever made it and under whatever umask: nothing is taken away, nothing in it becomes listable, and what is private in it is closed file by file. |
| The machine's name | `/etc/hostname` | `forgefirm-hostname` names the machine `forgefirm-<xxxx>`, from the last four hex digits of the wlan0 MAC address (eth0 on a machine with no WiFi), at S38 in rcS: before poky's `hostname.sh` reads the file and before the network starts. The rootfs is read-only, so the file shows a bind-mounted copy under `/run/forgefirm`. The DHCP client sends the name as the hostname option, so a network with dynamic DNS publishes it. |
| The console banner | `/etc/issue` | `forgefirm-banner` bind-mounts a copy under `/run/forgefirm` at the first address change after boot and writes the whole banner through it: the image's own lines, kept in a second copy, and one panel URL per global address ([forgectrl](forgectrl.md#http-api)). The boot's run and a lease event can come together, so each run holds a lock and the second waits. |
| The sshd host keys | `/data/forgefirm/ssh/` | Made at the first start of sshd, kept across updates: the fingerprint of the machine does not change with a release. |
| The boot timestamp | `/data/forgefirm/timestamp` | Written at shutdown and restored at boot when it is later than the clock (`forgefirm-persist`), so the clock starts at the later of the board's SNVS RTC and the last saved time. Whether the SNVS RTC keeps time with the board unpowered is not established: after a power loss the clock can be behind by the time since the last clean shutdown, until NTP's first correction. |
| The random seed | `/data/forgefirm/random-seed` | Carried from shutdown to the next boot (`forgefirm-persist`). |
| The logrotate state | `/var/run/forgefirm-logrotate.status` | Fresh at every boot. The rules are size-capped, so nothing depends on it ([Logging](logging.md)). |
| The rendered rsyslog rules, the settings, the records, the TLS key, the panel token, the GRBL settings store | `/data/forgefirm/` | Unchanged ([Install and update](install-and-update.md#the-update-manager)). |
| The root reserve of `/data` | `/data` (p3), the ext4 filesystem the factory formatted ([The eMMC](../machine/boot-and-storage.md#the-emmc)) | Not a value ForgeFIRM sets: the reserve is the one the factory's format of p3 left. Read on the bench reference with `tune2fs -l`: 840704 blocks of 4096 bytes, 42034 of them reserved for root (5 percent, uid 0), 203424 inodes, and no quota feature. A user other than root is refused with `ENOSPC` when `df` shows the filesystem full, while root still writes into the reserve. The extension host's package services run as their own accounts and the daemons as root, so a package that fills `/data` stops at the reserve and the firmware's own writes still land ([The storage quota](extensions.md#the-storage-quota)). |

Everything else the daemons and the controllers write is under `/data`,
`/run`, `/tmp`, or sysfs. The acceptance test `image.health` checks the
mounts ([The rootfs lint](#the-rootfs-lint) has the files fixed at build).

**The boot step `forgefirm-data`** runs in rcS at S04, after `mountall`
has mounted `/data` and `/run` and after `slotmigrate`, which needs `/data`
unmounted, and before anything reads `/data/forgefirm`. It does two things:

- **The SD card's data**, on the dev image alone (its marker
  `/etc/forgefirm-dev`): a release image booted from a card leaves `/data`
  as `mountall` made it, with the outcome `card-none`. On a dev boot from
  the SD card (`root=/dev/mmcblk1p1`) whose card has a ForgeFIRM data
  partition (`/dev/mmcblk1p2` with `forgefirm/` and `log/`, which the dev
  image's card image makes), it mounts that partition under
  `/run/forgefirm-card` (`noatime,errors=remount-ro,nosuid,nodev`, so a
  filesystem error found while the card is in use stops the writes to it,
  and the folders shown over `/data` honor no set-uid bit and no device
  node, as the eMMC's do) and
  bind-mounts its `forgefirm/` over `/data/forgefirm` and its `log/` over
  `/data/log/forgefirm`. A read-only, private bind of the eMMC's `/data`
  stays at `/run/forgefirm-emmc`, and the eMMC's factory archive is bound
  read-only into the card's folder. At the card's first boot (the `import`
  marker at the card's top) the SSH host keys, the TLS key and certificate,
  `wifi_country`, and the last saved time (`timestamp`, so `bootmisc.sh`
  sets the clock from it as on an eMMC boot) are copied from the eMMC's
  folder before the binds hide it. Any other boot leaves `/data` as `mountall` made it: `mount -a`
  goes past a mount point that already holds a mount, so the fstab stays
  the eMMC's on every boot. The outcome is one word in
  `/run/forgefirm-data.state` (`emmc`, `card`, `card-none`,
  `card-failed`), which a dev image's development bar shows.
  **`card-failed` fails closed.** A data partition that is there but cannot
  be used (it did not mount, it mounted read-only from write protection or
  a filesystem error, it is not ForgeFIRM's, or its `forgefirm/` or `log/`
  folder could not be shown; the boot log says which) never leaves the
  boot writing the eMMC's folders: `/data/forgefirm` is bound read-only
  over itself, and `/data/log/forgefirm` is a 32 MB tmpfs, lost at the
  reboot. An eMMC with no ForgeFIRM folder (an empty `/data/forgefirm`)
  has nothing to keep, and a read-only empty folder would leave the boot no
  host keys, certificate, or log rules, so that boot's `/data/forgefirm` is
  a 16 MB tmpfs instead: writable, and gone at the next boot. forgectrl reads the word and holds the controllers
  ([Setup and the gate](forgectrl.md#setup-and-the-gate)). The card itself
  is on [The bench](../../developers/bench.md#the-sd-card).
- **A requested reset.** `POST /system/reset` leaves `reset-requested` in
  `/data/forgefirm` and reboots ([forgectrl](forgectrl.md#http-api)). The
  boot step then removes everything in the folder but `archive/`, `ssh/`,
  `tls/`, the boot timestamp, the random seed, and `legacy-logs/`, and
  removes the marker last, and only when every removal succeeded. The
  setup record goes before the account file, and a record that cannot be
  removed keeps the account file beside it: forgectrl reads a record
  without its account's file as a machine with no account. A wipe
  cut short by a power loss finds the marker at the next boot and runs
  again. A wipe in which a removal failed keeps the marker and logs
  `the reset is not complete: the request stays, and the control panel
  withdraws it when it starts`: forgectrl withdraws the marker at its
  start, so no later boot finishes the wipe. A `card-failed` boot runs no reset: the folder it shows is the
  eMMC's, read-only, and not that boot's to clear, so a marker there waits
  for a boot that uses the eMMC's folder. The logs and `/data/forgetest`
  are not in the folder and stay. What that keeps and removes for the operator is on
  [The control panel](../../usage/control-panel.md#system); when forgectrl
  takes a request, and how it withdraws one that no boot carried out, is on
  [forgectrl](forgectrl.md#http-api).

**The dev image** also mounts the two factory rootfs slots read-only under
`/factory/img1` and `/factory/img2`, a bench convenience for reading a
factory image in place (the `ffboot` inventory reuses the mounts). The
release image has no `/factory` mounts; `ffboot -l` reads a slot through a
temporary read-only mount.

**To change a file on the rootfs**, a hot copy of a binary or a script on
the bench, remount it writable for the copy and put it back:

```sh
/etc/init.d/forgectrl stop
mount -o remount,rw /
cp /tmp/forgectrl /usr/bin/forgectrl && chmod 755 /usr/bin/forgectrl
mount -o remount,ro /
/etc/init.d/forgectrl start
```

The remount back to read-only answers "Device or resource busy" while any
file on the rootfs is open for writing; repeat the remount once nothing
holds one. The daemon is no holder by then: forgectrl's init script
returns from its stop once the daemon has gone
([forgectrl](forgectrl.md#mode-supervision)).
`/data` and `/tmp` need no remount. A file under `/etc` that a bind mount
covers (the account files, `/etc/hostname`, `/etc/issue`) is reached on the
rootfs only after
`umount` of the mount.

**The kernel settings the boot applies** (`/etc/sysctl.conf`, applied by
`bootmisc.sh` at S36 in rcS, before any login) beside poky's own: SYN
cookies on (`net.ipv4.tcp_syncookies`, IPv4 and IPv6), ICMP redirects
refused on every interface, IPv4 and IPv6 ([The network](#the-network) has
wlan0's own), and the link protections on (`fs.protected_hardlinks`,
`protected_symlinks`, `protected_fifos`, `protected_regular`): a root
process that opens a path in `/tmp` does not follow a link, or write into a
FIFO or a file, that another account planted there.

## The machine

Machine `glowforge` is the i.MX6 Solo SOM in the Basic, the Plus, and the
Pro (`MACHINEOVERRIDES =. "mx6:mx6dl:"`, tuned for the Cortex-A9). The
kernel is `linux-fslc` 6.12 (mainline LTS, from meta-freescale) and the
device tree is `nxp/imx/glowforge.dtb`. The image installs it under the
two names the factory bootloader looks for on a board of major revision 20
or 2 (`imx6dl-glowforge-v20.dtb` and `imx6dl-glowforge-v2.dtb`), so those
are the boards it boots on; on any other revision the installer stops with
the boot selection unchanged
([The slot installer](install-and-update.md#the-slot-installer)). The bench
reference reads revision 20.1. U-Boot builds from `glowforge_defconfig` for reference only; the
factory bootloader stays on the eMMC in every install flow
([Boot and storage](../machine/boot-and-storage.md)). The serial getty is
on `ttymxc0`; the kernel has no virtual console (no display), so there is no
getty on `tty1`.

Firmware: the WL18xx blobs (`linux-firmware-wl18xx`) and the VPU blob for
the i.MX6 Solo (`vpu_fw_imx6d.bin`). The e-paper controller firmware, the
SDMA RAM firmware (the i.MX6's and the i.MX7D's), and the VPU blob for the
i.MX6 Quad are removed: no EPDC, no i.MX7D or Quad, and an SDMA that runs
its ROM scripts by design (the built-in driver probes before the rootfs,
and every client on the board uses ROM scripts; the pulse script is loaded
by `glowforge.ko` itself).

The WL18xx configuration file, `wl18xx-conf.bin`, is the board's own: the
`wlconf` recipe builds TI's `wlconf` for the build host and writes the file
from TI's `default.conf` with the board's values (`glowforge-wl18xx.conf`
beside the recipe): HT mode 0, the low-band front-end type 0x05, a 5 GHz
antenna count of 0, one per-channel power limit, and the six dynamic TX
power values at 0xff. The build fails on a file that differs from that in
any byte (forgefirm's `forgetest-ci` runs the recipe's `do_compile` too).
With no 5 GHz antenna counted, the driver registers no 5 GHz
band. With HT mode 0 the driver (`wl18xx/main.c`) runs MIMO when two
2.4 GHz antennas are counted, and SISO40 otherwise; the file counts two,
TI's default, so the 2.4 GHz band runs MIMO, on 20 MHz channels. Only the
file goes on the image, not the tool.

Kernel modules are named explicitly instead of the `kernel-modules`
meta-package, which would drag every module the kernel builds onto the
rootfs: `kernel-module-glowforge` (essential), `wl18xx`, `wlcore-sdio`,
`ov5648`, `ov8856`, `video-mux`, `mux-gpio`, `mux-mmio`, `imx6-media`,
`imx6-media-csi`, `imx6-mipi-csi2`, `coda-vpu`, `lm75`, and
`st-accel-i2c`. Modules these pull in through `modules.dep` (wlcore,
mac80211, cfg80211, libarc4, crc7, mux-core, imx-media-common, v4l2-jpeg,
imx-vdoa, videobuf2, st-accel, st-sensors, ...) come along as package
dependencies. Anything a driver loads by alias instead (the Wi-Fi ciphers)
is built into the kernel by the config fragment.

## The network

The BSP layer's `/etc/network/interfaces` (`init-ifupdown` in
`meta-openglow-core`) brings `wlan0` up with `inet dhcp` and
`udhcpc_opts -x hostname:$(hostname)`, the machine's name in the DHCP
request. It names no DHCPv6 client. IPv6 on `wlan0` is the kernel's own: it
takes the router advertisement (prefix routes, the default route, SLAAC
addresses) with no stanza and no client.

init starts the rest of the boot, the console login included, only after
the networking script returns, so the file starts nothing that waits on a
server without a bound, and `ifup` returns before the rest of the boot.

The `wlan0` stanza runs two commands before the interface comes up, and
neither can fail (a failed one would stop `ifup` and leave the machine off
the network). The WiFi credentials are the factory's
`/data/etc/wpa_supplicant.conf`, which holds the network's passphrase and
which no ForgeFIRM component writes: it is made root's alone (`0600`),
whatever mode it was written with. And `wlan0`, which exists before
`sysctl.conf` is applied, refuses ICMP redirects (IPv4 and IPv6) like every
other interface.

**What answers on the network.** The machine listens on TCP: the Grbl port
(23), forgectrl's panel (80 and 443), sshd (22) when the panel turns it on,
and a port an extension package with `net.listen` declares. forgetest, on
the dev image, listens on every address (8090). SYN cookies are on, so spoofed connection requests
cannot keep a listener refusing every client. Time comes from ntpd as a
client only: it takes several servers from the pool (`pool.ntp.org`), so one
wrong server is outvoted, and it serves no time, peer, or query to another
host (`noserve`, `nopeer`, `noquery`).

**The inbound filter.** Over IPv6 the machine takes global addresses formed
from its MAC address (SLAAC), which a host anywhere can reach when the
site's router lets unsolicited IPv6 traffic in. A new TCP connection over
IPv6 is therefore taken from the link alone: from a link-local address,
from a prefix the router announces as on-link, or from the prefix of one of
the machine's own global addresses. The first segment of any
other (SYN without ACK) is dropped, so a host off the link reaches no
listener. The table is `ip6 inbound` (`/etc/forgefirm/inbound.nft`, recipe
`forgefirm-inbound`), separate from the [extension sandbox's](#the-extension-sandbox):

```
set onlink     ipv6_addr, intervals
chain input    type filter hook input priority filter; policy accept;
               tcp flags & (syn | ack) == syn iifname != "lo"
                   ip6 saddr != fe80::/10 ip6 saddr != @onlink counter drop
```

It is stateless: no connection tracking is built, the replies to the
machine's own connections out (the cloud service, time, the extension
catalog) are never judged, and a connection already open stays open. A
first fragment carries the whole TCP header (the kernel discards one that
does not), so a SYN is judged whole. `forgefirm-inbound` loads the table at
S31 in rcS, before the network starts, and starts its watcher, which reads
the kernel's IPv6 routes and the machine's own addresses every 5 seconds
and replaces the set's elements in one transaction when the on-link
prefixes change. A route's prefix is on-link when the route is up and has
no gateway, and is not a default, link-local, multicast, reject, anycast,
or local route, and not on `lo`. The prefix of each of the machine's own
global addresses is on-link too: a router can hand out addresses in a
prefix it does not announce as on-link, and the hosts beside the machine in
it are on the same network. A client in a prefix that has just come on the
link is dropped for up to one period (5 seconds); the client sends its SYN
again (after about 1, 3, and 7 seconds), and the first one after the
watcher's pass gets in. Every sixth
pass (30 seconds), and on its first, the watcher writes the set whole and
loads the rule file again if the table is gone, so a reload of the file by
hand, which empties the set, or a removal of the table lasts no longer than
that. The panel URLs the console banner prints for global
addresses work from the link, and a computer on another IPv6 network
(another subnet behind the router included) cannot open a connection over
IPv6; it reaches the machine over IPv4, which the filter does not touch:
what reaches the machine over IPv4 is the site router's to decide.
`forgefirm-inbound status` prints the table, the set, and the watcher, and
exits nonzero when either half is missing. `scripts/inbound-rules-test.py`
in the `forgefirm` repository proves the rule file and the watcher on real
traffic in a network namespace, in CI.

The acceptance test `image.health` is the board check: `ifup` has returned
for `wlan0`, the console login is up, `udhcpc` is running with `-b` and
parent pid 1, no DHCPv6 client is running, `disable_ipv6` is 0,
`accept_ra` is on, and a link-local address is up. No DHCPv6 client is on
the image ([The rootfs lint](#the-rootfs-lint)). It also checks the
settings above on the running board: SYN cookies, `wlan0` refusing
redirects, the supplicant file `0600`, and the inbound filter loaded on the
input hook with its watcher running.

## Kernel configuration

The kernel configuration is `imx_v6_v7_defconfig` with the fragment
`glowforge.cfg` merged on top. That defconfig targets every i.MX6 and i.MX7
board NXP shipped; the fragment turns the result into the kernel for one
board: an i.MX6 Solo with UART, eCSPI2 (the PIC), I2C1 and I2C4,
three uSDHC ports (WL1805 SDIO, SD, eMMC), PWM1, PWM2, PWM3, and PWM4, EPIT1 and
EPIT2, SDMA, MIPI CSI-2 into the IPU, the VPU, the GPU, CAAM, OCOTP, the
SNVS RTC, WDOG1, and the glowforge nodes. Every line in the fragment must
survive the merge as written, and the kernel build checks it: a `CONFIG_`
line of a fragment, set or not set, that is missing from the built
`.config` fails the build (the bbappend's `do_kernel_configcheck`;
forgefirm's `forgetest-ci` runs the check's own text too,
[Test](../../developers/testing.md#continuous-integration)). The
fragment also pins what the firmware depends on that only the defconfig
brings, so a defconfig change in a kernel bump fails the build instead of
dropping it.

What the board needs turned on:

| Option | Why |
|---|---|
| `CONFIG_IMX_SDMA=y` | The i.MX6 SDMA underpins the factory step-stream playback ForgeFIRM reuses. The engine runs on its ROM scripts; the driver is built in and probes before the rootfs exists, so no RAM firmware is shipped. |
| `CONFIG_PREEMPT=y` | Full kernel preemption, as the factory kernel ran (the defconfig gives only `PREEMPT_VOLUNTARY`). Bounds the wakeup latency of the `SCHED_FIFO` pulse feeder and the softirq hrtimers (ramp updates, the safety sampler, the HV-watchdog feed). See [Real time](#real-time). |
| `CONFIG_PANIC_ON_OOPS=y`, `CONFIG_PANIC_TIMEOUT=10`, `CONFIG_DETECT_HUNG_TASK=y`, `CONFIG_BOOTPARAM_HUNG_TASK_PANIC=y`, `CONFIG_SOFTLOCKUP_DETECTOR=y`, `CONFIG_BOOTPARAM_SOFTLOCKUP_PANIC=y` | An oops becomes a panic so the laser-safing panic notifier in `glowforge.ko` runs (EPIT stop, FIRE parked, charge pump low, steppers de-energized; its oops handler takes the same steps after the oops header, before the rest is printed, [Kernel module](kernel-module.md#fail-safe-behavior)). Without this a NULL dereference in any driver mid-cut kills only the offending task and leaves the SDMA + EPIT engine clocking FIRE bits out of the ring. A hung task and a soft lockup panic on the same reasoning. The boot arguments carry `watchdog_thresh=2`, a soft-lockup threshold of 4 s (the default is 20 s): a CPU stuck with preemption off is reported 3.5 to 6.2 s after it begins (the detector counts in units of about 1.07 s and samples every 0.8 s), and with the report printed the panic comes about 4 to 7 s after it begins. Such a spin starves every process that gates the laser while softirqs, and the charge-pump feed's timer, go on; the module's liveness token ends the feed sooner ([Kernel module](kernel-module.md#safety-functions)). The panic reboots the machine ten seconds after its console output ends (the boot arguments carry `panic=10` as well). |
| `CONFIG_PSTORE=y`, `CONFIG_PSTORE_RAM=y`, `CONFIG_PSTORE_CONSOLE=y` | The crash record: the oops text and the tail of the console log are kept in the ramoops region the device tree reserves (the 1 MiB at the top of DRAM that the bootloader holds back from the memory node) and come back on the next boot under `/sys/fs/pstore`. The console record holds what the console printed, so under `loglevel=5` ([Device tree](#device-tree)) warnings and worse only; a panic's dump of the kernel log holds every level. |
| `CONFIG_IMX2_WDT=y`, `CONFIG_WATCHDOG_HANDLE_BOOT_ENABLED=y` | U-Boot arms WDOG1 with a 60 s timeout before Linux starts. The driver must be pinned, and so must the core's adoption of a running watchdog (a Kconfig default the defconfig never names); without them nothing adopts the running watchdog and every boot dies in a 60 s reset loop. With the driver in and `/dev/watchdog` left unopened, the kernel core keeps the watchdog fed, and the boot arguments set its timeout from the driver's probe on (`imx2_wdt.timeout=40`). What that timeout bounds, a hang with interrupts off and the race with a panic's own reboot, is on [Boot and storage](../machine/boot-and-storage.md). It is a boot and system watchdog only, never a laser-safety mechanism ([forgectrl](forgectrl.md#watchdog-scope)). |
| `CONFIG_CMA=y`, `CONFIG_DMA_CMA=y` | CMA stays on for the camera and imx-media path (the 64 MiB `linux,cma` node) and as the fallback allocator if the dedicated pulse-ring pool fails to attach. |
| `CONFIG_MXC_EPIT_API=y` | Exposes EPIT1 and EPIT2 to `glowforge.ko` (`arch/arm/mach-imx/epit_api.c`). |
| `CONFIG_PM=y`, `CONFIG_REGULATOR=y`, `CONFIG_REGULATOR_FIXED_VOLTAGE=y`, `CONFIG_REGULATOR_ANATOP=y`, `CONFIG_ARM_IMX6Q_CPUFREQ=y`, `CONFIG_EXT4_FS=y` (with POSIX ACL and security) | Pinned because the defconfig gets them selected by symbols the fragment turns off. PM carries runtime PM and the GPC power domains (the GPU/VPU rail), and the camera sensor drivers depend on it. The regulator core carries the fixed rails (12 V, 40 V, WLAN enable, camera supplies) and ANATOP (VDDARM for cpufreq). ext4 is the rootfs, `/data`, and the factory slots; with ext2 and ext3 off it mounts those formats too. |
| `CONFIG_PWM_IMX27=y`; `LEDS_CLASS=y`, `LEDS_TRIGGERS=y`, `LEDS_GPIO=y`; `KEYBOARD_GPIO=y`, `INPUT_EVDEV=y`; `SPI_IMX=y`, `I2C_IMX=y`, `GPIO_MXC=y`, `MMC_SDHCI_ESDHC_IMX=y`, `SERIAL_IMX=y`, `SERIAL_IMX_CONSOLE=y`; `I2C_CHARDEV=y`; `MFD_SYSCON=y`; `OF_RESERVED_MEM=y`; `NVMEM_IMX_OCOTP=y`; `IMX_THERMAL=y`, `CPU_THERMAL=y`; `CRYPTO_DEV_FSL_CAAM=y`, `CRYPTO_DEV_FSL_CAAM_JR=y`, `CRYPTO_DEV_FSL_CAAM_CRYPTO_API=y`, `CRYPTO_DEV_FSL_CAAM_RNG_API=y`, `HW_RANDOM=y`; `IKCONFIG=y`, `IKCONFIG_PROC=y`, `DEBUG_FS=y`; `RTC_DRV_SNVS=y`; `DRM_ETNAVIV=y`; `IIO=y`, `IIO_ST_ACCEL_3AXIS=m`, `IIO_ST_ACCEL_I2C_3AXIS=m`; `SENSORS_LM75=m` | Pinned because the firmware depends on them and only the defconfig brings them. The laser and fan PWMs `glowforge.ko` drives. The LED class and the trigger core (the module registers the PIC's lid and button lamps and a trigger of its own), and the gpio-leds node, the camera mux's output enable. The switch block (the lid, the button, the interlock; the module's interlock handler attaches to its input device) and `/dev/input/event0`, which forgectrl, the GRBL controller and gfhardware read. The buses, the GPIO banks, the eMMC, SD and WL1805 host, and the console. `/dev/i2c-3`, through which forgectrl's crash watch reads the head accelerometer. The IOMUXC GPR register map (EPIT2's SDMA event select, the CSI source mux). The device tree's reserved memory (the pulse-ring pool, CMA, ramoops). The fuses through nvmem (the serial number that names the machine and identifies it to the Glowforge service). The SoC's thermal zone: cpufreq throttling at its passive trip, the shutdown at its critical trip, and the reading forgectrl reports. The CAAM: `ctr-aes-caam` under kernel TLS's AES-GCM, and its RNG, which feeds the kernel's CRNG. `/proc/config.gz` and debugfs, which the acceptance checks read. The SNVS RTC, the clock the boot starts from ([The read-only root filesystem](#the-read-only-root-filesystem)). etnaviv, under forgectrl's GPU demosaic. The LIS2HH12 accelerometers through IIO, which forgectrl's motion-liveness probe and gfhome read, and the chassis LM75 through hwmon, which forgectrl and gfhardware read. Nothing else fails without the thermal zone, the CAAM's RNG, the RTC or etnaviv; the build check does. |
| `CONFIG_CRYPTO_AES/CCM/GCM/CTR/GHASH/CMAC/SHA256=y` | The ciphers mac80211 asks the crypto API for by name at association time (CCMP, GCMP, BIP/CMAC) and SHA-256 for the signed regulatory database, built in so nothing depends on a module found by alias. |
| `CONFIG_TLS=y`, `KERNEL_MODE_NEON=y`, `CRYPTO_CHACHA20POLY1305=y`, `CRYPTO_CHACHA20_NEON=y`, `CRYPTO_POLY1305_ARM=y`, `CRYPTO_GHASH_ARM_CE=y` | Kernel TLS. forgectrl's HTTPS records are sealed in the kernel: GnuTLS, built with `--enable-ktls` and turned on by `/etc/gnutls/config` (the `gnutls` bbappend in `meta-forgefirm`, which also carries an upstream fix for ChaCha20-Poly1305 over TLS 1.2), hands each connection's keys to the socket after the handshake. ChaCha20-Poly1305, the listener's first choice, is `rfc7539(chacha20-neon,poly1305-neon)`. The CAAM on this SoC (Era 4) has no GCM mode, so `gcm(aes)` pairs the CAAM's AES-CTR (`ctr-aes-caam`) with the NEON GHASH (`vmull.p8`; the Cortex-A9 has no PMULL), and patch 0016 ([below](#kernel-patches)) keeps each record the CAAM writes in cache lines of its own. Kernel-mode NEON runs with softirqs and preemption off, in sections of at most 4 KiB of data per call. Measured costs are on the [forgectrl](forgectrl.md#http-api) page. |
| Media: `CONFIG_MEDIA_SUPPORT=y`, `MEDIA_SUPPORT_FILTER=y`, `MEDIA_SUBDRV_AUTOSELECT=y`, `MEDIA_CAMERA_SUPPORT=y`, `MEDIA_PLATFORM_SUPPORT=y`, `MEDIA_CONTROLLER=y`, `VIDEO_DEV=y`, `VIDEO_V4L2_SUBDEV_API=y`, `V4L_PLATFORM_DRIVERS=y`, `V4L_MEM2MEM_DRIVERS=y`, `VIDEO_CODA=m`, `VIDEO_OV5648=m`, `VIDEO_OV8856=m`, `STAGING_MEDIA=y`, `VIDEO_IMX_MEDIA=m`, `VIDEO_MUX=m`, `MULTIPLEXER=m`, `MUX_GPIO=m`, `MUX_MMIO=m` | Mainline OV5648 (5 MP) and OV8856 (8 MP, "HD" units) subdevs behind the imx6 IPU and MIPI-CSI2 (imx-media) capture path, with a GPIO video-mux modeling the factory CAM_SEL MIPI switch (lid/head). Both sensors share the `camera@36` dual-compatible node; whichever matches the chip id binds. `MEDIA_SUPPORT_FILTER` narrows the media stack to camera and platform drivers. `VIDEO_IMX_MEDIA` covers the whole 6.12 imx6 capture path (IPU CSI plus the imx6-mipi-csi2 receiver). The GPIO mux is CAM_SEL; the MMIO mux is the IPU CSI source select in IOMUXC_GPR. |
| WiFi: `CONFIG_CFG80211=m`, `MAC80211=m`, `WLAN_VENDOR_TI=y`, `WLCORE=m`, `WLCORE_SDIO=m`, `WL18XX=m`; `CFG80211_DEFAULT_PS` not set; `RFKILL_INPUT` not set | cfg80211 and mac80211 as modules, so they load with wlcore after the rootfs is mounted and the regulatory database loads directly. Power save default-off: a mains-powered machine gains only latency and dropouts from it (forgectrl also pins it off at startup). The `doors` switch is EV_SW code 3 in the factory switch numbering, which collides with the Linux `SW_RFKILL_ALL` code: with the rfkill-input handler built in, every lid-open would soft-block all radios and drop the WLAN mid-session. The switch code is fixed UAPI (the factory DTB and gfhardware both use it), so the handler goes instead. |
| `CONFIG_CGROUP_SCHED=y`, `FAIR_GROUP_SCHED=y`, `CFS_BANDWIDTH=y`, `MEMCG=y`, `CGROUP_PIDS=y`; `RT_GROUP_SCHED` not set; `CONFIG_SECURITY=y`, `SECURITY_LANDLOCK=y`; `CONFIG_NF_TABLES=y`, `NF_TABLES_INET=y`, `NFT_REJECT=y`, `NFT_LIMIT=y` | The kernel's share of [the extension sandbox](#the-extension-sandbox): the cgroup v2 cpu, memory, and pids controllers, landlock, and nftables, beside the seccomp filters and the cgroup core the defconfig already gives. The [inbound filter](#the-network) is an nftables table too. |
| `CONFIG_SYN_COOKIES=y` | A listener whose queue of half-open connections is full answers a new SYN with a cookie instead of dropping it, so a LAN host sending spoofed SYNs cannot keep the Grbl port and forgectrl's listeners refusing every client. `sysctl.conf` turns the cookies on ([The read-only root filesystem](#the-read-only-root-filesystem)); one is sent only when the queue overflows. |
| `CONFIG_SLAB_FREELIST_RANDOM=y`, `SLAB_FREELIST_HARDENED=y`, `HARDENED_USERCOPY=y`, `FORTIFY_SOURCE=y`, `LIST_HARDENED=y`, `BUG_ON_DATA_CORRUPTION=y`, `SECURITY_DMESG_RESTRICT=y` | Hardening that costs little on one core: the slab allocator's free lists randomized and their pointers checked, each copy to or from user space checked against the object it names, the fortified string functions checking their bounds, and a corrupted kernel list a BUG. With `PANIC_ON_OOPS` each detection is the safing panic instead of silent damage. Only root reads the kernel log. Modules are not signed: root loads modules, and the operator account reaches root ([The images](#the-images)). |
| `CONFIG_SMP` not set | One core. The i.MX6 Solo has a single Cortex-A9, so the SMP kernel's spinlocks, IPIs, and per-CPU machinery buy nothing. The TWD stays the tick and the GPT the clocksource. |
| `CONFIG_CPU_FREQ_DEFAULT_GOV_PERFORMANCE=y`; the ondemand, conservative, powersave, and userspace governors not set | The CPU runs at its full 996 MHz always. A single core with a `SCHED_FIFO` step producer gains nothing from idling at 396 MHz and waiting for ondemand's sampling to notice a job, and the SoC sits at half its passive trip point at full clock. |
| `CONFIG_ARCH_MULTI_V6` not set | Only the Cortex-A9 (ARMv7) i.MX6 Solo runs this kernel; ARMv7 alone gives the compiler the real target. |

What the defconfig turns on that the board has no hardware or consumer for
is turned off: the other i.MX SoCs (i.MX50/51/53, 6SL/6SLL/6SX/6UL, 7D,
7ULP, 8M, VF610), USB (no controller is enabled; usbotg and usbh1 stay
disabled, as in the factory tree), HID, Ethernet, CAN, Bluetooth (the
WL1805 is Wi-Fi only) and every other WLAN vendor, SATA, SCSI, PCI, MTD, RAM
disks, network filesystems, FUSE, quota, optical formats, the display path
(DRM_IMX, HDMI, LVDS, panels, bridges, the framebuffer layer, the virtual
console, backlights; the GPU and the IPU core stay: DRM plus etnaviv for the
demosaic and the IPU for CSI capture), the sound subsystem (the speaker is
`glowforge.ko`'s own device on PWM3,
[The kernel module](kernel-module.md#sysglowforgesound)), input beyond the gpio-keys switch block
(touchscreens, mice, HID, the evbug handler), non-camera media (analog and
digital TV, radio, SDR, CEC, PXP, other sensors), PMICs and GPIO expanders
for other boards, the individual LED trigger drivers (the trigger core
stays), ATAGs, suspend, swap, initrd formats beyond
gzip, high memory (512 MB fits below the 3G/1G split), the BFQ and Kyber
I/O schedulers, and the connector. So are the kernel facilities no firmware
program uses: kprobes, perf events, io_uring, and the `bpf()` system call
(the extension sandbox's seccomp list denies the last three to packages as
well). So is kexec, and the crash-dump kernel goes with it: a crash kernel
loaded at a panic would run before the panic notifiers, so the module's
would never stop the EPIT or park FIRE, and a plain kexec skips U-Boot's
power-on output setup. pstore is the crash record. SysRq stays, with no
trigger on the serial console: with one, a
BREAK on `ttymxc0` (an adapter left attached without power can send one)
followed by any byte would run a SysRq command. `/proc/sysrq-trigger`
stays root's, and the default mask allows sync only.

The debug fragment `glowforge-debug.cfg` (`CONFIG_DEBUG_MUTEXES`,
`CONFIG_PROVE_LOCKING`, `CONFIG_DEBUG_ATOMIC_SLEEP`,
`CONFIG_DEBUG_SPINLOCK`) is applied only when `FORGEFIRM_KERNEL_DEBUG = "1"`
(the kas debug variant). It carries a large runtime cost and belongs on a
one-time drill image, never on a shipped one
([Build](../../developers/building.md#the-debug-kernel-variant)).

## Kernel patches

The factory board runs an NXP vendor kernel (linux-imx 4.14.98) with a set of
out-of-tree changes. Each one the board needs is re-derived against mainline
6.12 as a patch in `recipes-kernel/linux/linux-fslc/`, never applied as the
old 4.14 patch. The ones mainline already covers (the OV5648 sensor, the
LIS2HH12 accelerometer) bind to in-tree drivers, and the bus-frequency
scaling disable has no mainline counterpart to disable. The patches are
scoped to `MACHINE=glowforge`.

| Patch | What it does |
|---|---|
| `0001-arm-dts-imx-register-glowforge-dtb` | The Makefile hook that registers `glowforge.dtb` |
| `0002-mach-imx-add-glowforge-epit-api` | Exposes the EPIT timers to `glowforge.ko` |
| `0003-imx-sdma-expose-glowforge-api` | Exposes the SDMA engine to `glowforge.ko` |
| `0004-spi-imx-glowforge-pic-periodreg-delay` | The spi-imx PIC inter-word delay (re-derived from the factory "Add delay to SPI") |
| `0005-media-video-mux-forward-get_mbus_config` | The video-mux forwards `get_mbus_config` |
| `0006-media-ov5648-implement-get_mbus_config` | OV5648 implements `get_mbus_config` |
| `0007-media-imx6-mipi-csi2-link-freq-behind-mux` | The CSI-2 receiver finds the link frequency behind the mux |
| `0008-imx-sdma-preallocate-glowforge-datamem-bounce` | The SDMA live-feed hardening |
| `0009-pwm-imx27-glowforge-extra-prescale` | The laser-PWM extra prescaler (the ~40 kHz laser carrier; factory patch 1001) |
| `0010-media-imx-capture-allow-cache-hints` | The capture-queue cache-hint opt-in, so forgectrl can request CPU-cached capture buffers |
| `0011-media-ov8856-implement-get_mbus_config` | OV8856 implements `get_mbus_config` (the same gap 0006 closes for ov5648) |
| `0012-media-ov8856-24mhz-xvclk` | The 24 MHz xvclk the board's sensor oscillator runs at |
| `0013-media-ov8856-2-lane-raw8-modes` | The 2-lane RAW8 modes that put full 8 MP resolution inside this SoC's 1 Gbps/lane CSI-2 receiver |
| `0014-spi-imx-no-dma-described-is-not-an-error` | Quiet fallback to PIO when a controller describes no DMA channels (the PIC's ecspi2 has none on purpose) |
| `0015-wlcore-nvs-is-optional-request-it-without-a-warning` | wlcore asks for its optional NVS file without a loader warning (the rootfs ships none; the MAC is fused) |
| `0016-net-tls-keep-each-tx-record-in-cache-lines-of-its-own` | Kernel TLS starts each record it sends on a DMA cache line of its own. The CAAM writes AES-GCM ciphertext by DMA without snooping the CPU caches, while the CPU fills the next record in the same page. Without the patch, a cache line shared by the two records loses the last bytes of the ciphertext the engine wrote, under a tag that still verifies. Upstream Linux does not carry the change |
| `0017-imx-sdma-hold-channel-0-after-a-timeout` | A channel-0 transfer that times out is not stopped, and the next one shares its descriptor (and, for `glowforge.ko`'s transfers, its buffer), so the next one's success could be the late one's. After a timeout every channel-0 transfer reads the channel first: still started, it is refused with `-EIO`; stopped, it runs. `glowforge.ko`'s timed-out transfer keeps its buffer for up to about 20 ms until the channel stops, and still answers `-ETIMEDOUT`. What the module then does is on [Pulse feeder contract](pulse-feeder-contract.md#run) |
| `0018-media-ov5648-identify-the-sensor-at-probe` | ov5648 reads the chip ID at probe and declines a sensor that is not an OV5648, so the dual-compatible `camera@36` node binds the driver whose sensor is fitted |
| `0019-media-ov8856-red-and-blue-balance-controls` | OV8856 publishes its red and blue channel gains as balance controls, so white balance is set in the sensor as it is on the OV5648 |

The bbappend header lists the patches, and `glowforge.cfg` describes the
configuration, in the `meta-openglow` repository.

0003's engine pointer and its argument refusals (channel 0, an event past
the engine's count), its `GFP_KERNEL` allocation, and the EPIT API's
callback refusal are proven by the build and by reading their callers; no
host test reaches them.

## Device tree

The device tree is `glowforge.dts` with `openglow_common.dtsi`, overlaid
into `arch/arm/boot/dts/nxp/imx/` (6.12 keeps 32-bit device trees there).
The Solo has one core, so the tree deletes the base include's `cpu@1`. The `chosen` node carries `console=ttymxc0,115200` only, as a
fallback: U-Boot always overwrites `bootargs` from its environment
(`mmcargs` carries the real `root=`). There is no `root=` in the tree, so a
boot that fell through to it would panic for want of a root instead of
silently booting a hardcoded slot, and with `CONFIG_PANIC_TIMEOUT=10` it
panics and reboots every 10 s into the same slot; the way out is the
button-hold recovery ([Recovery](../../install/recovery.md#the-factory-recovery-mode)).

The boot arguments U-Boot sets (`uEnv.txt`) carry `loglevel=5` and no
`quiet`. The console prints the kernel's warnings, errors, oopses and
panics, and every line the init scripts and the login write; the kernel's
notice and info lines go to the kernel log only (`dmesg` keeps every
level). On the serial console, a boot that
stops in the init scripts still shows where, and so does a kernel stop
with a warning or a panic. A kernel stop with neither does not: "Waiting
for root device" and "Run /sbin/init as init process" are info lines, so
a boot stuck before init shows nothing after U-Boot's last line. To see
it, boot once from the U-Boot prompt with `loglevel=8` or
`ignore_loglevel` added to the kernel arguments (`mmcargs`, once the
environment from `uEnv.txt` is imported); the next boot is back to
`loglevel=5`. The console writes each line with interrupts off, about
87 µs a character at 115200 baud, so a 60-character line holds off the
softirq timers (the charge-pump feed, the ramp), the heater's soft PWM and
the pulse feeder for about 5 ms; the level keeps off it the info lines of
the module, many of them set off by forgectrl's actions, and of the Wi-Fi
driver. The `chosen` fallback carries no `loglevel`: a boot that falls
through to it panics for want of a root, and prints everything on the way.

The switch inputs are a `gpio-keys` node, `switches`
([forgectrl](forgectrl.md#switches-and-button)); the `glowforge,cnc` node
names it in `interlock-switches`, and the kernel module attaches its
interlock handler to that node's input device alone
([Kernel module](kernel-module.md#safety-functions)).
Each camera has a dual-compatible `camera@36` node on its own I²C bus, and the
two feed a GPIO video-mux ([Video pipeline](video-pipeline.md)). The factory DTB is ground
truth for the board; the hardware pages under
[The machine](../machine/index.md) describe what it maps.

### The output pads

A pad's pull decides a line only while nothing drives it. From a reset the
pads carry the SoC's reset value (the GPIO function with a 100 kΩ pull-up);
U-Boot drives a few lines from its early start, FIRE low among them; the
pin controller applies the hog early in the kernel's boot; and
`glowforge.ko` applies the `glowforge,cnc` and `glowforge,thermal` groups at
its probe, just before it requests every pin and drives the outputs to
their safe levels. So the tree's pull on an output covers the moments
before the request, a probe that fails before it, and a high-impedance park.

- **The loop heater's and the TEC's gates** are in the hog, pulled down, so
  they rest low on the pad's own pull from the hog to the module's probe as
  well as on the board's. From a reset to the hog the pads keep their reset
  pull-up and U-Boot does not drive them: that span is the one remaining
  reliance on the board's pull-downs, which on the bench reference hold
  both gates low against it. A pad sits in one group only, so the thermal
  group names neither (the factory tree puts the heater in its hog too).
- **FIRE** (`LASER_ENABLE`) is pulled down: every high-impedance park of it
  (the latch locked, a stop, the panic and shutdown sets) rests low on the
  pad's own pull as well as on the board's.
- **The pump**, **LASER_ON_HEAD** and **LASER_PGOOD** are pulled down. U-Boot
  drives the pump high from its early start and the module requests it
  high, so the pull does not stop it; an undriven pump line would rest off.
  An undriven LASER_ON_HEAD reads laser off at the head, and a LASER_PGOOD
  line with nothing on it (the supply's cable off) reads not good. A
  healthy supply drives its line high against the pull
  ([Safing chain](../machine/safing-chain.md)).
- **INTERLOCK_RESET** is pulled up, its safe level: an undriven line keeps
  the interlock latch set.

The `glowforge,cnc` group also muxes the four beam-detector inputs as GPIO,
and the tree enables `epit2` beside `epit1`; the factory tree does both.
ForgeFIRM requests none of those four pads, and its step timer is `epit1`
alone.

No device tree reaches the window from a reset to U-Boot's start and the
hog; what holds each line there is the board.

### The reserved motion-memory pool

The board has 511 MiB of usable DRAM, `0x10000000` to `0x2fefffff`. Memory
reserved for DMA is a dedicated pool for the cnc SDMA pulse ring plus the
default CMA for camera, IPU, and VPU capture buffers, **96 MiB in all**.
Only the pool, 32 MiB and no-map, leaves the kernel's memory: the 64 MiB CMA
is reusable (movable allocations use it until a capture needs it) and
counts in `MemTotal`. 511 MiB less the pool is 479 MiB, and `MemTotal`
reads about 464 MiB on the board-only kernel on the bench reference, that
less the kernel's own use. A machine idling in GRBL mode with the daemon
and the controller up uses about 100 MiB of it.

One more region sits above the memory node: the **1 MiB at `0x2ff00000`** that
the factory bootloader already holds back. ForgeFIRM uses it for
pstore/ramoops, so a panic leaves its reason where the next boot can read it:
32 KiB dump records, a 256 KiB console record, 16-byte ECC, mounted at
`/sys/fs/pstore` from `fstab` and staged into the log export
([Logging](logging.md)).

A **size-aligned no-map reserved pool** in the device tree backs the pulse
ring: `cnc_reserved: cnc-pulsebuf`, `compatible = "shared-dma-pool"`,
`no-map`, size 32 MiB (`0x02000000`, the factory ring size), alignment
32 MiB (a size-aligned base, so it lands at `0x2c000000`). The
`glowforge,cnc` node references it via `memory-region`, and `cnc.c` attaches
it with `of_reserved_mem_device_init()`. Pulling the ring from the shared CMA fails
once boot has fragmented it (`cma_alloc -EBUSY`), because the out-of-tree
module probes late; a non-reusable shared-dma-pool (which must be no-map) is
never touched by movable allocations and, size-aligned, satisfies
`dma_alloc_coherent()` deterministically. `no-map` means the whole pool
leaves the kernel's memory map at boot whether the ring uses it or not; on
the 512 MB SOM that is affordable and buys a deterministic allocation.

The module's `ring_mb` parameter sets the ring size and must fit the pool.
The live feed keeps only a few KB in flight, so the pool size matters for
cloud mode, which preloads as much of a job as the ring holds (about 1 MiB
per 100 s at 10 kHz, so 32 MiB is about 56 min) and tops it up as it drains
([Pulse feeder contract](pulse-feeder-contract.md#ring-size-and-the-reserved-pool)).

The reusable CMA (`linux,cma`, `linux,cma-default`) is 64 MiB
(`0x04000000`): a 2592x1944 SBGGR8 frame is about 5 MiB and an 8 MP
machine's 3264x2448 frame is about 8 MiB, so the deepest capture queue is
about 32 MiB, and 64 MiB leaves room for that plus the VPU JPEG contexts.

## Real time

`CONFIG_PREEMPT=y` with a deep ring and a `SCHED_FIFO` feeder is the
real-time design. PREEMPT_RT is not selectable on arm32 6.12 (no
`ARCH_SUPPORTS_RT`), and the buffer arithmetic makes it unnecessary.

**The argument is about queue depth, not ring size.** The ring drains at one
byte per timer tick, which is at most 200 KB/s even at the engine's 200 kHz
ceiling. The live feeder's bounded queue of 50 to 200 ms is therefore only a
few kilobytes in flight, and it rides out worst-case scheduling latency with
orders of magnitude to spare. Measured under a full processor and I/O load:
100 kHz for 120 seconds, a 150 ms queue, a worst write latency of 0.2 ms, and
zero underruns. The worst a loaded system can do is fail to supply bytes in
time, and that case is detected and treated as a fault, never as silent damage
([Pulse feeder contract](pulse-feeder-contract.md#pacing-and-backpressure)).

The ring's own size is a capacity for cloud mode's preload, not a latency
figure: 32 MiB is about 168 seconds of stream at the 200 kHz ceiling and about
56 minutes at the 10 kHz print tick.

Revisit RT only if the underrun bench ever contradicts this arithmetic.

## The extension sandbox

The image holds ready what contains a process that is not part of the
firmware: accounts for it to run as, a cgroup tree to limit and freeze it in,
network rules that refuse what it sends, and the two kernel facilities a
process uses to give up its own reach. They are in place from boot, before
anything that would use them starts. The recipe is `forgefirm-sandbox`.

**The account pool.** Thirty-two system accounts, `ffx0` to `ffx31`, uid and
gid 800 to 831, one group each, created when the image is built. No home
(`/nonexistent`), no shell (`/bin/false`), a locked password. The block sits
below 1000 on purpose: the [account render](#the-read-only-root-filesystem)
replaces only the accounts from 1000 up, so an account reset leaves the pool
alone, and the read-only rootfs never needs an account made at run time. The
image's other system accounts take their ids when the image is built, and
an id in use is never given twice, so none lands in the block.

**The cgroup tree.** `forgefirm-sandbox` runs at S30 in rcS. It mounts cgroup
v2 at `/sys/fs/cgroup`, hands the cpu, memory, and pids controllers down to
`/sys/fs/cgroup/ffx` and from there to the groups made under it, and marks
`ffx` idle-class (`cpu.idle`), so a runnable task in the root group always
runs before anything under `ffx`. forgectrl, the controller, and every other
process of the firmware stay in the root group, which has no limit and no
controller file that could give it one. A group under `ffx` takes `cpu.max`,
`memory.max`, and `pids.max`, and `cgroup.freeze` stops every process in it
(the freezer is part of the v2 core; the v1 freezer controller is not built).
`ffx` itself has a `memory.max` of 192 MiB, what four services may hold
together, so the pages a package's group leaves behind when it is removed are
charged there and go no further. The same script sets
`kernel.shm_rmid_forced` to 1, so a SysV shared-memory segment goes with the
last process that held it (a service's seccomp filter refuses SysV IPC
besides), and makes the root mount and every mount under it shared, so that
an unmount of the machine's (an update's slot) also reaches the mount
namespace of each running service. forgeext starts no service while the
root mount is not shared, and says so as the machine not being ready.

**No realtime group scheduler.** `CONFIG_RT_GROUP_SCHED` stays off, and that
is part of the [real-time design](#real-time), not an omission. With it, a
`SCHED_FIFO` thread runs only inside a group that was given realtime runtime,
and the cpu controller cannot be enabled while a realtime thread sits outside
the root group. The pulse feeder is `SCHED_FIFO` and needs nobody's leave to
run.

**The deny rules.** The same script loads `/etc/forgefirm/ffx.nft` with `nft`
(nftables is built into the kernel, so nothing waits on a module), and rcS
runs before the network starts, so no pool uid ever has an interface to send
on with the rules absent. The table is `inet ffx`, one table for IPv4 and
IPv6:

```
chain output   type filter hook output priority filter; policy accept;
               meta skuid 800-831 jump pool
chain pool     oifname "lo" jump refuse
               meta skuid vmap @allow
               jump refuse
chain refuse   meta l4proto tcp counter reject with tcp reset
               counter drop
map allow      uid : verdict
```

Every packet sent from a socket a pool uid owns is refused: on loopback, to
the machine's own LAN address, anywhere. That keeps such a process off the
Grbl port, off forgectrl's listeners, and off the
[controller's report route](cooling-engine.md#job-state-reports). A refused
TCP connect is answered with a reset, so it fails at once and does not time
out; anything else is dropped, which the sender sees as `EPERM`. The rules
match the sending socket's uid on the output hook, which needs no connection
tracking, so none is built, and a packet of the firmware's own costs one
comparison. The way through is the `allow` map: a uid mapped to a chain that
accepts that process's permitted destinations; what the chain does not accept
returns to `pool` and is refused. **The machine itself is never a
destination, whatever the map says:** everything a host sends to one of its
own addresses, the LAN one included, leaves through `lo`, and `pool` refuses
that before it looks at the map. An allowlist names addresses, and the
machine's own address can change under it with a new DHCP lease; this rule
does not depend on knowing the address.

**A listening port is answered from, never dialed out of.** A package with
`net.listen` gets a rule for its port in that chain, and the rule matches the
*source* port, so on its own it would let the process reach any destination at
all by binding a connection to that port - the declared destinations undone by
a capability that has nothing to do with them. The TCP flags tell the two
apart without connection tracking: a lone `syn` is a connection the process is
opening and is refused, and every other segment - the `syn`+`ack` that answers
a caller, and the rest of that conversation - is its listener speaking and is
let out.

Loading the file again replaces the table, allowlists included: it fails
closed. The kernel's `limit` expression is built and **is not in use**: no
rule the host writes carries a rate, and the number a transmit rate limit
would carry has not been measured on the bench reference. It is kept ready
because it is the expression such a limit would need. nftables on the image
is the `nft` binary and its library with JSON output (`nft -j`), no
interactive shell and no Python binding.

**What a process does to itself.** seccomp filters (from the defconfig) and
landlock (`CONFIG_SECURITY_LANDLOCK`, first in the defconfig's `CONFIG_LSM`
list; ABI 6 on this kernel, which includes the TCP bind and connect rules)
need no privilege and no policy file: a process that has set `no_new_privs`
narrows its own system calls, its own view of the file tree, and its own TCP
connects, and its children inherit the result.

`forgefirm-sandbox status` prints the state of both halves and exits nonzero
when either is missing. The acceptance test `exthost.platform` proves each
piece on a probe process, and `scripts/sandbox-rules-test.py` in the
`forgefirm` repository proves the rule file on real traffic in a network
namespace, in CI.

## Cameras

The camera path is mainline `ov5648` + `video-mux` + `imx6-mipi-csi2` +
`imx-media` (the IPU CSI), not the factory NXP `ov5648_mipi.c`, with the
CODA960 VPU for JPEG and H.264 encoding. forgectrl owns the pipeline
([Video pipeline](video-pipeline.md)). The 8 MP "HD" (OV8856) capture path
runs on the bench reference fitted with an OV8856 lid camera module; no
factory HD machine has been on the bench
([Cameras](../machine/cameras.md#status-of-8-mp-hd-machines)).

## The Python components

`python3-gfhardware` provides the `gfhardware` Python hardware library (with
its `_cam` capture extension) and, from its `forgefirm-app/` directory, the
cloud-mode applications `gfhome.py`, `gfcloud.py`, and `ffmachine.py`.
`python3-gfutilities` is the factory protocol and service layer they use.
Both are described on [Cloud mode](cloud-mode.md).
