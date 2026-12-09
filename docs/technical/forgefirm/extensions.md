---
title: Extension packages
---

# Extension packages

An extension package is software that is not part of the firmware image and
is installed on the machine by its owner. `forgeext`, the extension host,
verifies a package, unpacks it, and keeps the record of what is installed.
It is a separate program from [forgectrl](forgectrl.md) on purpose:
manifest parsing, archive handling, and everything else that reads what an
outsider wrote stay out of the process that holds the cooling engine and the
supervisor.

Two other kinds of extension need no package at all: the
[built-in extensions](forgectrl.md#built-in-extensions) are part of the
image, and a program on another computer uses the
[remote API](remote-api.md) with a scoped token.

What a package's service runs inside (the account pool, the cgroup tree,
the network rules) is part of the image:
[the extension sandbox](image-and-bsp.md#the-extension-sandbox).

## The archive

A package is one file, `<name>.ffx`: an [fwup](https://github.com/fwup-home/fwup)
archive, the container the firmware itself ships in. It is a ZIP whose
entries are, in this order, `meta.conf.ed25519` (the Ed25519 signature,
absent when the archive is unsigned), `meta.conf` (the metadata), and
`data/payload.tar.gz`, the one resource. The payload is a gzip-compressed tar
of the package's files with `manifest.json` at its top.

`tools/mkffx.sh` in the `forgeext` repository packs a directory:

```sh
tools/mkffx.sh <package-dir> <out.ffx> [<private-key>]
```

The key pair comes from `fwup -g`. The script builds the payload the same
way every time (sorted names, owner 0, time 0), signs when it is given a key,
and checks the signature against the key's public half before it reports
success.

## What the verifier takes

Firmware and packages share a container and a verifier, so the first thing
the extension host is, is a product gate:

- `meta-product` is `ForgeFIRM extension`, exactly.
- The archive lists **no task**. A task is what fwup would write to a disk.
- The metadata holds `meta-*` lines and one `file-resource` block for
  `payload.tar.gz`, and nothing else. Every line is accounted for or the
  archive is refused.
- An archive whose only valid signature is a key that signs **firmware**
  (the release key, the factory keyring) is refused outright.
- The archive holds its metadata and that one resource, in that order, and
  no other entry.

[forgectrl's firmware paths](install-and-update.md#invariants-every-flash-path)
hold the other door: they take firmware only.

**The bytes that are parsed are the bytes that were verified.** The host
reads the archive the way fwup does (streaming, the local headers, in
order), checks the signature itself over the `meta.conf` it took, and hashes
the payload against the BLAKE2b-256 that same `meta.conf` names. fwup is
asked as well (`-m`, `-l`, `-V`), because it is the program a firmware
archive would be handed to, and its reading of the product, the version, and
the task list must agree.

**The payload is unpacked where nothing in it can reach outside.** Regular
files and directories only: a symbolic link, a hard link, a device, or a
fifo refuses the package. Every path is relative, with no `..`, printable
ASCII, at most 192 characters and 16 directories deep. Modes are reduced to
0644 and 0755; whatever the archive said about setuid bits or owners is
dropped. The limits:

| Limit | Value |
|---|---|
| The archive | 32 MiB |
| The payload unpacked | 64 MiB, one file 32 MiB, 4096 files, 4096 directory entries (a repeat counted each time) |
| The payload's tar stream | 72 MiB: the unpacked bound and 8 MiB of headers |
| Every installed package together | 256 MiB |
| Free space an install must leave | 576 MiB, what a firmware update may need |
| Installed packages | 64, of which 32 may run a service (the account pool) |

A refusal leaves nothing behind: staging lives under the root's `tmp/`,
locked for as long as the install uses it, and is removed on every path
out. Staging left by a process that ended first is removed by the next
command that prepares the root, once nothing holds its lock and it is
10 s old.

## Trust tiers

| Tier | Signed by | What an install takes |
|---|---|---|
| **Official** | The OpenGlow extension key in the image (`/etc/forgefirm/keys/ext/forgefirm-ext.pub`), a different key from the one that signs firmware | Nothing beyond the grants below |
| **Community** | A key the owner added under `/data/forgefirm/ext/keys/`, or the author's key that the [signed index](#the-signed-index) endorses for that package's id | The operator's typed consent |
| **Unverified** | Nobody this machine trusts: unsigned, or signed by a key it does not hold | A press of the machine button made for that install, as for unsigned firmware |

The image's `/etc/forgefirm/keys/ext/forgefirm-ext.pub` is the key the
catalog publishes as `keys/forgefirm-ext.pub`, and forgefirm's
`catalog-ci` and the catalog's own check compare the two files. The
[signed index](#the-signed-index) has a key of its own, the OpenGlow index
key (`/etc/forgefirm/keys/ext/forgefirm-index.pub`, published as
`keys/forgefirm-index.pub`, which forgefirm's `catalog-ci` and the
catalog's own check compare with the
image's): it signs no package, and the extension key signs no index, so
the repositories that sign OpenGlow's packages never hold what signs the
catalog.

- The ids `org.openglow` and `org.forgefirm`, and every id under them,
  belong to the official tier: an archive that claims one and is not signed with the OpenGlow
  extension key is refused.
- **An update is signed by the key that signed the installed version.** A
  package cannot change its signer, or lose its signature, by updating;
  the owner removes it first.
- Nothing updates itself. An update is the operator's act, and what it asks
  for that the installed version did not is shown as new.

## The signed index

The catalog the panel shows is one file, `index-1.ffi`: an archive of the
package container's own form whose `meta-product` is
`ForgeFIRM extension index`, signed with the OpenGlow index key and by
nothing else (an index signed with the extension key is refused), holding
one file, `index.json`, of at most 1 MiB. Its
`meta-version` is the index's own version, `YYYY.MDD.N`: the month times
100 plus the day, unpadded (`2026.928.1`). No owner key and
no endorsed key speaks for an index, and the product gate holds both ways:
an index is never a package, and a package is never an index.

**One index serves every firmware.** `index.json` is
`{"index": 1, "packages": [...], "withdrawn": [...]}`. The `1` is the
schema, and the file's name carries it too: a catalog that changes its form
publishes `index-2.ffi` beside `index-1.ffi`, and each machine goes on
reading the file its firmware knows. A field the host does not know is
passed over at every level, so a catalog that adds one is still kept by an
older machine.

The index lists at most 512 packages, each id once:

| Field | Holds |
|---|---|
| `id` | The package id |
| `name`, `author` | Text, at most 64 and 128 bytes |
| `description`, `license` | Text, optional, at most 256 and 64 bytes |
| `homepage` | Optional, `https://` |
| `key` | The author's Ed25519 public key, as fwup writes it: required for an id outside OpenGlow's namespace, and refused for one inside it |
| `versions` | 1 to 16 listed versions, each version once |
| `withdrawn` | Optional: at most 64 versions that OpenGlow withdrew, each `{"version", "reason"}`, none of them also listed |

Each listed version:

| Field | Holds |
|---|---|
| `version` | The version |
| `url` | Where the archive is fetched: `https://`, no user or password, at most 1024 bytes |
| `sha256`, `size` | The archive's SHA-256 (64 lowercase hex digits) and its size in bytes |
| `capabilities` | What its manifest asks for: at most 64 names, each printable text with no space |
| `api` | Optional: the extension API its manifest names |
| `core` | Optional: the firmware range its manifest names, `{"min", "max"}`, each a version. The catalog can narrow a range after the listing, and never widens it |

The top-level `withdrawn` names the packages that OpenGlow withdrew whole,
at most 512, each `{"id", "key", "reason"}`. The `key` follows the rule of a
listed package, and no id is both listed and withdrawn.

An index whose form breaks any of these rules is refused whole, and the
index kept stays. The form is all that keeping an index judges.

**Judged when read.** Whether a version runs on this firmware is judged
when the index is read (`forgeext index`), never when it is kept. Thus a
newer catalog never stops an older machine from keeping it, and after a
firmware update the machine sees what it now runs with no new fetch. A
version is usable when all of these are true:

- The firmware's version is inside the version's `core` range. A dev
  image's version is a build stamp and not a version, so no range is
  judged there, and the answer's `core_checked` says so.
- Its `api` is the extension API this firmware serves.
- This firmware has every capability it asks for.
- Its size is at most what this firmware takes, 32 MiB.

Each version gets `usable`, and `why` when it is not usable. Each package
gets `offer`, the newest usable version, or null. With no offer, the
package also gets `why`: the newest listed version, and what keeps it off
this firmware. The judgment belongs to the reading, and it is never written
into the index kept.

**The endorsement.** A package signed with the key that the index names for
its id reads as **Community** on a machine whose owner never added that
key, and `inspect` says `endorsed: true`. One author's key can be named for
several ids, and it speaks for each of them. It speaks for those ids alone:
an archive under another id signed with it is judged as signed by nobody.
Pinning holds as for every package: an update is signed by the key that
signed the installed version.

**Never back.** An index older than the one kept is refused, however well
it is signed. An index that OpenGlow signed once stays signed, so a copy of
an old one would list again what was withdrawn after it. The same version
again is kept.

**Withdrawn.** A withdrawal names the listed package: its id, signed with
the key that the index names for it (in whichever key directory the machine
finds that key), or with the OpenGlow extension key in OpenGlow's own
namespace. An archive of the same id under another key is another package.

- A **withdrawn version** does not install, from the catalog or from a
  file, on a machine whose kept index withdraws it: `inspect` and
  `install` refuse it in OpenGlow's words, with its reason. A machine
  judges against the index it keeps, which a catalog fetch refreshes and an
  install from a file does not, and the hosting it fetches from can hold
  back a newer index; a machine never takes an older one.
- A **package withdrawn whole** is out of the catalog, and its key endorses
  nothing. An archive signed with that key reads as unverified, unless the
  owner added the key. Then the owner's key speaks for it, and `inspect`
  shows the withdrawal (`withdrawn`, with the reason) for the owner to
  judge.
- An installed copy of either stays installed. The machine removes nothing
  on its own, and `list` names the withdrawal: `withdrawn` is
  `{"scope": "version" or "package", "reason"}`, or null. An update of a
  package withdrawn whole is judged as signed by nobody, and pinning
  refuses it.

**Kept.** `forgeext index-verify` checks the archive, lays out `index.json`
(with the index's version and each named key's id added) and one
`keys/<id>.pub` for each listed package's key, and swaps them in whole under
the host's lock. A change of owner leaves the index: it is OpenGlow's, not
the owner's.

**Where it comes from.** forgectrl fetches it only when the operator asks
([The catalog](#the-catalog)), from one fixed address:
`https://github.com/openglow-org/forgefirm-extensions-catalog/releases/latest/download/index-1.ffi`.
The hosting is not trusted; the signature and the version are. How a
package is listed, and how the index is built and published, is the
[listing policy](../../developers/extension-listing.md).

forgeext's `install_test.py` proves it on a scratch root, with a stand-in
for the extension key passed as `--official-key`: the host keeps an index
signed with that key and refuses one signed with any other, and the key it
endorses makes that one id community and no other. Read back, a version
that asks for a capability the firmware does not have is kept and not
offered, and the offer is the newest version it runs. An older index is
refused, a withdrawn version is refused in OpenGlow's words, and a package
handed over as an index is refused by the product gate. forgectrl's
`extpkg_test` holds the catalog routes: the one address, the fetch with a
stand-in for curl (https alone, and bounded), the refusals before anything
is fetched, and nothing left staged. That the image holds the key the
catalog publishes is the comparison of `catalog-ci` and the catalog's own
check under [Trust tiers](#trust-tiers). No test requests the index's
address, because GitHub counts every request of it as a download, and that
count is the operators'.

## The manifest

`manifest.json` is the one thing a package says about itself. The parser is
strict on purpose: an unknown key, a duplicate key, a field of the wrong
type, or a capability listed twice is a refusal in words, never a default,
so that a typo cannot silently drop a capability the operator was meant to
see.

```json
{
  "manifest": 1,
  "id": "org.example.notify",
  "name": "Notify",
  "version": "1.2.0",
  "description": "Tells you when a job ends",
  "author": "Someone",
  "license": "MIT",
  "homepage": "https://example.org/notify",
  "api": "0.1",
  "core": { "min": "0.0.7" },
  "runtime": "python",
  "service": { "exec": "bin/run.py", "args": ["--quiet"] },
  "modes": ["grbl", "cloud"],
  "capabilities": ["events", "machine.read", "net.outbound:mqtt.example.org:8883", "storage:8"],
  "conflicts": ["org.example.other-notifier"]
}
```

| Key | Rule |
|---|---|
| `manifest` | The schema number, 1 |
| `id` | Reverse-DNS, lowercase: two or more labels of `a-z`, `0-9`, and `-`, each starting with a letter; 63 characters in all. It names the package's directories |
| `name`, `author`, `license` | Required text. `description` and `homepage` are optional |
| `version` | `MAJOR.MINOR.PATCH` with an optional `-prerelease`. The archive's own `meta-version` must say the same |
| `api` | The extension API the package was built for, `MAJOR.MINOR`. This firmware serves **0.1**. A 0.x API carries no stability promise, so the minor must match exactly |
| `core` | Optional `min` and `max` firmware versions. A package outside the range is refused at inspect and at install, when this firmware has a version to judge by ([The firmware a package needs](#the-firmware-a-package-needs)) |
| `runtime` | `data` (nothing executes), `ui` (runs in the operator's browser), `shell`, `native` (an ARMv7 hard-float binary, static or linked against the C library alone: `libc.so.6` and `libm.so.6`, with no symbol newer than the image's glibc 2.39), or `python` (inside the release image's module list) |
| `service` | `exec`, a path inside the package, and optional `args`. Required for `shell`, `native`, and `python`; refused for `data` and `ui`. The entry point must be a file of the package, and executable for `native` |
| `modes` | `grbl`, `cloud`, or both (the default) |
| `capabilities` | Required, and may be empty. See below |
| `conflicts` | Ids this package cannot be installed beside. The refusal works in both directions |

## Capabilities

The list is closed and compile-time. A manifest that asks for anything else
is refused, and nothing a manifest can spell reaches a privileged role or a
provider kind: `role:homing` and `role:controller` are refused by name,
because both are part of the firmware, and no other role exists.

**Served** means the extension API has a route for it today
([The extension API](#the-extension-api)). Every capability this firmware
offers is served; the column stays because the vocabulary is settled
ahead of the routes, so that a package's manifest and the operator's
consent do not change shape as each one lands.

| Capability | Grants | Served | The operator's own grant |
|---|---|---|---|
| `machine.read` | The machine's status, cooling status, and mode | yes | |
| `events` | The machine's events | yes | |
| `hold` | Holding a running job until the package clears the hold (pause tier only); a hold that stands when a job reaches its first laser-on refuses that job in GRBL mode ([An extension's hold](cooling-engine.md#an-extensions-hold)) | yes | required |
| `settings.own` | The package's own settings, declared in its manifest ([A package's own settings](#a-packages-own-settings)) | yes | |
| `camera.lid`, `camera.head` | That camera's frames, under the privacy gate: one frame, never while a job is armed, or the video on its page ([A package's camera](#a-packages-camera)) | yes | |
| `motion.jog` | Dark jogs inside the jog bounds, and canceling one ([A package's jog](#a-packages-jog)) | yes | |
| `motion.job` | Running a program, in millimeters, as the machine's one sender, under every arm gate ([A package's job](#a-packages-job)) | yes | required |
| `button` | Asking for a press of the machine's button, the one way a package gets one; no laser job starts while the package asks ([A package asks for a press](cooling-engine.md#a-package-asks-for-a-press)) | yes | required |
| `sender.keep_out` | Keeping the Grbl sender out while the package uses the machine, on an idle machine, holding the machine lease ([A package keeps the Grbl sender out](#a-package-keeps-the-grbl-sender-out)) | yes | required |
| `job_time.run` | Not being frozen while a job is armed | yes, as a limit the host applies | required |
| `ui` | A page of its own, a card on the panel's Extensions tab, in a sandboxed frame ([A package's own page](#a-packages-own-page)) | yes | |
| `ui.background` | Its page kept running while the panel shows another tab, from the moment the panel opens. Asked for with `ui` only ([A package's own page](#a-packages-own-page)) | yes | required |
| `net.outbound:<host>:<port>` | One named destination: a lowercase DNS name, an IPv4 address in its canonical dotted form, or an IPv6 address in brackets. Never the machine itself. An IPv4 address carried inside an IPv6 one is judged as that IPv4 address, the machine's own included, in these forms: mapped, compatible, translated (`::ffff:0:0/96`), the NAT64 prefix `64:ff9b::/96`, 6to4 (`2002::/16`), and an ISATAP interface identifier (`..:0:5efe:a.b.c.d`, `..:200:5efe:a.b.c.d`); a 6to4 address with an ISATAP interface identifier carries two, and is judged by each. In the local-use NAT64 prefix `64:ff9b:1::/48`, the machine is looked for at each of the four places a translator may keep an address. A name given here is refused when it answers an address in a private network (10/8, 172.16/12, 192.168/16, 169.254/16, 100.64/10, fc00::/7, fe80::/10, 64:ff9b:1::/48), on a subnet of one of the machine's own addresses, or in an IPv6 prefix the machine's routes hold as on-link: a host there is named by its address. On an IPv6 network that gives each host a /128 address and announces no on-link prefix, the machine holds nothing that says which prefix is its network, so a name that answers a neighbor's global address there is taken; private, unique local and link-local addresses are refused. A name the operator types for a package (`net.outbound.operator`) may lead there, because the operator chose that host. A name also opens port 53 to the machine's resolvers, which carry whatever names a package asks them for ([the extension host](#the-extension-host)) | yes, as a rule the host installs | |
| `net.outbound.operator` | The destinations the operator names for it, and no others ([The operator's destinations](#the-operators-destinations)) | yes, as a rule the host installs | |
| `net.listen:<port>` | One listening port, 1024 to 65535, never one of the firmware's, and one package per port. It answers callers and is no way out ([the deny rules](image-and-bsp.md#the-extension-sandbox)). A browser that holds the panel's session sends that session's cookie to every port of the machine's address, this one included | yes, as a rule the host installs | required |
| `storage:<MiB>` | How much its data directory may hold, 1 to 256 MiB, and at most one file or directory per 4 KiB of it. Every service has a data directory; this says how large it may grow ([The storage quota](#the-storage-quota)) | yes, as a limit the host enforces | |
| `wizard` | A check of its own on the Setup page, run on the setup's own runner, its result the package's ([A package's check on the Setup page](#a-packages-check-on-the-setup-page)). Refused for a `shell` service, which cannot answer the call socket it is asked on | yes | |
| `mcode:<n>` | Answering `M<n>` in a job, one of M160 to M179: the job waits at it until the service answers ([A package's M-code](#a-packages-m-code)). One package per number, and a package that asks for one asks for `job_time.run` too. Refused for a `shell` service, which cannot answer the call socket it is asked on | yes | (`job_time.run`'s) |

`motion.offsets` is named in the list but is **not offered**: a manifest
that asks for it is refused in those words, which is a different refusal
from the one a name the list does not hold gets. Nothing this firmware
serves is reached by it.

At most **15** outbound destinations take effect for one service, the
manifest's and the operator's together: the host's rule chain and the
sandbox's port list each hold 16, one of which a DNS lookup may take. A
manifest naming more is installed, and the ones past the fifteenth are
dropped when the service starts; `GET /v0/self` and a page's `self`
answer list the fifteen that take effect.

Three rules tie capabilities to the runtime. A `data` package holds none.
`hold`, `job_time.run`, `net.outbound`, `net.outbound.operator`,
`net.listen`, `storage`, `mcode`, `wizard`, `sender.keep_out`, and `button`
belong to
a service, so a `ui` package cannot hold them. And the capabilities
marked *required* above are never implied by a tier: the operator grants
each one, per package, at install, and an install that lacks a grant, or
carries a grant for something the package did not ask for, is refused.

## What is installed

The extension root is `/data/forgefirm/ext`:

| Path | Holds |
|---|---|
| `pkg/<id>/<version>/` | The package's files, root-owned, never written again |
| `pkg/<id>/<version>.files` | What was unpacked: BLAKE2b-256, mode, size, and path of every file |
| `pkg/<id>/current` | A symbolic link to the version in use |
| `data/<id>/` | A service's own data: root's, with its account's group, mode 0770, so that the service writes in it and cannot open it to another account. Kept data that comes back under another account is handed to that one, entry by entry, never through a link |
| `keys/` | Public keys the owner added |
| `index/` | The [signed index](#the-signed-index) as last verified: `index.json`, and `keys/<id>.pub` for each key it endorses |
| `tmp/` | Staging, the host's alone |
| `required-holds/` | One file per package whose hold the operator marked required, holding the controller modes it runs in, so a hold fails closed across a reboot before the host has read anything |
| `settings/<id>.json` | A package's own settings, root's alone at 0600 |
| `lock` | The host's lock, taken around every change to the root |
| `state.json` | What no package can say about itself: the tier and the key that signed it, its account of the pool (`ffx0` to `ffx31`, the lowest free one), the operator's grants, enabled, quarantined, a count of the operator's enables, and a stamp every install writes anew |

An update keeps the version it replaces; the one before that is removed.
The command that prepares the root removes, under `pkg/`, the directory
of a package that has no record, and in a recorded package's directory
every version tree or `.files` list that is neither the record's version
nor its predecessor (the two are kept by their whole names).
`current` turns to the new version before the state is written; an
install that fails or ends between the two is turned back, by the
install itself or, after a crash, by the next command that prepares the
root, so that, outside an install's own commit, `current` names the
version `state.json` names. Only a tree named by a version goes with
that turn. A `current` the repair cannot turn, because the package's
directory is gone from under its record or a directory stands where
the link should, is said in the host's log and left: that package
alone is refused, and the host starts and runs the others.
`state.json` is written whole and renamed into
place, and a state file this program did not write (another schema, an
account outside the pool or held twice, a grant for a capability that needs
none) is refused whole rather than guessed at.

**The integrity check** compares an installed tree with its `.files` list:
every listed file present with its hash and mode, and nothing else there. A
changed file, a changed mode, an added file, or an added link fails it.

## The extension host

`forgeext run` is the extension host: the daemon that runs the services of
the installed packages. The image starts it after forgectrl
(`/etc/init.d/forgeext`) and it runs whether extensions are on or off, so
turning them on or off never starts or stops a system service.

**The master switch** is the setting `ext_enabled` (0 or 1, default 0),
which the host reads from the settings file on every turn of its one-second
loop. While it is 0, no service runs. forgectrl takes `ext_enabled=1` only
over the Extensions advisory
([forgectrl](forgectrl.md#the-extensions-advisory)). **Safe mode** is the
file `/run/forgefirm/ext-safe`, made as root at the console: while it
exists no service runs, whatever the setting says, and it is gone at the
next reboot.

**What the host knows about the machine** it reads and never writes: the
armed window from `GET /cool/status`, the controller mode from `GET /mode`,
a running diagnostic from `GET /status`, and a firmware flash from
`GET /update/status`, all over plain HTTP on forgectrl's port 80 from
the loopback, where forgectrl answers every route. What it
cannot read it takes the careful side of: an armed window it cannot see is
open, and a machine it cannot ask is not ready for a new process. A root
that a package's account cannot walk to (a directory on the way to
`/data/forgefirm/ext` without the search bit for others) is also a machine
that is not ready: the host names the directory in `not_ready` and in its
log and starts nothing, because a service started there would end at once
and be quarantined for a fault that is not its own.

**What a service runs inside.** The host forks, and before one instruction
of the package runs, the new process:

- is in the package's own cgroup under `/sys/fs/cgroup/ffx` (25 percent of
  the core, 48 MiB, 32 processes);
- is idle-class in every scheduler (`SCHED_IDLE`, nice 19, I/O class idle,
  with `RLIMIT_NICE` and `RLIMIT_RTPRIO` at 0 so that it stays there) and
  first in line for the OOM killer (`oom_score_adj` 900);
- has a mount namespace of its own, whose `/dev` holds `null`, `zero`,
  `random`, and `urandom`, and the links `fd`, `stdin`, `stdout`, and
  `stderr` to its own descriptors, and nothing else, so that no socket
  there is in its reach, the log daemon's `/dev/log` included, whenever it
  is made: its output reaches the log through its pipe alone. The machine's mounts are
  in it as slaves, so an unmount of the machine's (an update's slot)
  reaches it too;
- starts with no signal blocked and none ignored, as any program started
  anew;
- holds no descriptor but `/dev/null`, its log pipe, and, when its package
  has a page, answers M-codes or holds `wizard`, the listening socket of
  [its calls](#a-page-and-its-own-service) at 4, with limits of no core file, 256 descriptors, 64 processes, and
  1 GiB of address space;
- has the package's pool account (`ffx0` to `ffx31`) and no group but its
  own, and can gain nothing by exec (`no_new_privs`);
- opens of the file tree only the system's read-only parts, its package
  (read and execute), and its data directory (landlock). Landlock governs
  opens and executes: a `stat`, a `readlink`, an `O_PATH` open, an inotify
  watch and a connect to a pathname socket still reach whatever the file
  modes allow, and the data directory's missing execute right does not keep
  an interpreter from running a script stored there;
- connects and binds only on the TCP ports it declared (landlock), and
  sends only where its chain in the image's rule table allows, which is
  never the machine itself
  ([the extension sandbox](image-and-bsp.md#the-extension-sandbox)). The
  host checks that table at every start, before it writes the package's
  chain, and starts nothing unless the table is loaded and refuses all
  that a pool account sends to the machine (127.0.0.0/8, `::1` and the
  machine's own addresses, on every port) ahead of any other rule for
  those accounts, with its refusal chain exactly the image's two rules
  (a TCP reset, then a drop, neither with a condition). A
  package that named a destination by DNS name rather than by address is
  given port 53 as well, to the resolvers of `/etc/resolv.conf` and over
  UDP and TCP, and that file is handed in as one more read-only path: a
  name it cannot look up is a destination it cannot reach. A resolver
  passes a question about any name on, so port 53 is also a narrow channel
  to whatever host answers for a name the package chooses;
- cannot make the system calls a package has no business making, and can
  open only UNIX, IPv4, and IPv6 sockets (seccomp). Among the refused:
  SysV IPC, a namespace by `clone()` (`clone3()` answers `ENOSYS`, and the
  C library falls back to `clone()`), raising its own I/O class, Linux
  AIO (`io_setup` and the calls after it, which set an I/O class of a
  request's own), `memfd_create`, and `execveat`. A library that asks
  for `memfd_create` and falls back to a file (libffi, under Python's
  `ctypes`) keeps an unlinked temporary file open under `TMPDIR`, which
  counts toward the package's storage.

A package can still run code it fetches: the data directory's missing
execute right stops an `execve` of a file there, and the dynamic loader can
map one all the same. A listing's review covers what was signed, and
nothing a package fetches after it.

A step that cannot be taken is a failed start, never a looser sandbox. The
environment is fixed: `PATH`, `LANG`, `HOME` (the data directory),
`TMPDIR`, `FFX_ID`, `FFX_PKG`, `FFX_DATA`, `FFX_API` (its
[API socket](#the-extension-api)), `PYTHONDONTWRITEBYTECODE`, and
`PYTHONUNBUFFERED`, and `FFX_CALL_FD` for a service whose package has a
page, answers M-codes or holds `wizard` ([its calls](#a-page-and-its-own-service)). A service's output goes
to the `forgeext` logger under the package's id, at most 60 lines in 10
seconds, with a count of what was dropped.

**The rules of the supervisor:**

| Rule | Value |
|---|---|
| A service starts only when | extensions are on, the controller is up, motion is verified, no diagnostic runs, and no firmware is being flashed; never inside an armed window |
| Starts | one at a time, 5 s apart, at most 4 services running; of the services that are due, the one that has ended least lately goes first |
| A service that ends | is started again after a backoff that doubles from 1 s to 30 s; a start that fails for the package's own reason (its files, its manifest, its exec, whatever the exec's error: a shortage of the machine's at that moment counts too) counts as an end |
| A start whose names are being looked up | is put off a second and tried again from the answer: each name is looked up on a thread of its own, so the host's turn never waits on a resolver, and nothing is counted, no backoff grows, and the stagger is not spent. An answer, addresses or a refusal, is used for 30 s and then asked again. A name whose lookup is under way is not asked again while it holds its place; one under way for 60 s gives its place to another name when no other is free, and its answer is not used. At most 32 names are answered or being looked up at once, and at most 32 lookups are inside the resolver, the ones given up included. A resolver that holds every lookup can keep all 32 for the life of the host: from then on no name is looked up, and a package with a DNS destination is not ready (counted against nobody) until a lookup returns or the host restarts; running services keep their rules |
| A start the machine is not ready for | (a state that does not read, the deny rules missing or a chain that does not load, the cgroup tree, a root mount that is not shared, a full `/data`, a process the host cannot fork or put in its group, a kernel without the landlock it needs, a step of the machine's in the new process before its program runs (its session, its mount namespace and `/dev`, its scheduler and I/O classes, its limits and descriptors, landlock's ruleset and any rule of it the kernel will not take, its account, `no_new_privs`, landlock's restriction, the seccomp filter; and the package's own directories when one will not open or be entered for want of memory, descriptors or the disk), a manifest's name that answers a private or local address, a name the resolver has not answered 5 s after that name's own lookup began, a name asked past the 32 the host answers or looks up at once) counts against nobody: the service waits the same backoff and is started again, and its status says why |
| Healthy | after 60 s of running, counted only on the install the service was started from: the backoff starts over, and the package's previous version is removed, while the record is still that install's and still names it. The removal comes after the turn's judgment, and only in a turn whose armed window reads closed: a window open or that cannot be read, extensions off, and the host's last turn as it stops put it off to the first turn after. A command that holds the extension root (an install, a removal) puts it off to a later turn too |
| Quarantine | at the fifth end inside 10 minutes without reaching healthy; remembered in `state.json` until the operator lifts it; a quarantine the host could not write (a full `/data`, or a command holding the extension root), whatever set it, stays in force in the host and is written as soon as it can be, unless the operator lifts it first with an enable or a new install; a destination the operator names lifts nothing. A host that stops before the write lands keeps the unwritten quarantine under its run directory (`/run/forgefirm/ext/aside/`) until the write lands or the operator lifts it, and takes it up as it starts again from that one read of the state, or at the first turn `state.json` reads if it could not be read at the start; a record for a service that is already running is dropped, not taken up, so the service stays aside across a restart of the host; a reboot forgets it, and the service then runs until its cause sets it aside again |
| A service that should not run | (disabled, removed, quarantined, the wrong controller mode, extensions off, or a manifest that cannot be read, which is said with the reason and the way out: remove the package and install it again) is stopped: its group is killed and removed, and its chain and map element are taken out of the rule table |
| A service whose install (a new version, or the same one removed and installed again), or whose operator's destinations, changed | is stopped and started again with them, outside an armed window; that is not an end that counts toward quarantine |
| Extensions off, safe mode, the host stopping | `ext.shutdown` is put in the event feed, and the services are stopped one second later ([The events a package reads](#the-events-a-package-reads)) |

**The armed window.** While the window is open, every service is frozen
with its cgroup's `cgroup.freeze`, and it is thawed when the window closes.
A package with the operator's `job_time.run` grant is not frozen: it runs
on at 3 percent of the core. The freeze follows the `armed` field of
`GET /cool/status`, read once a second. On the bench reference, across a
37.5 s window, the service's group read frozen 0.4 s after the field turned
on and thawed 0.6 s after it turned off.

The field is the controller's report of its window, true while a report
under 5 s old says so: the GRBL controller reports the window as its arm
begins, before the button lights, and the cloud client as its armed
session opens, before it waits for the cooling verdict. Beside it,
`window` names the open window: the time its opening was reported, in
milliseconds on the machine's monotonic clock, so each window has its own.
A window that closes and opens again, or whose reports go stale for more
than 5 s and then resume, is a new window. The freeze is as
late as the host's next turn is. The host's main loop does its work in
turn, so forgectrl's answers, a service stopped earlier in the same turn
(its group is waited for up to 5 s, and each `nft` run up to 20 s), and the
work of the turn before (a start's check of the package's files, a
predecessor's removal, which only a turn whose window reads closed takes up,
and a service set aside for its storage, whose group is waited for up to
5 s) all come ahead of it. While a wait of that kind holds the loop, the
host rewrites no hold file: a hold that is required stands, and the job
stays dark. The measurement of the data directories runs on a
thread of its own and holds up no turn; the turn after it ends applies its
verdict, to the start it measured and no later one. Until it is frozen a
service runs as it does outside a window: in the idle class, inside its
group's limits, with what its capabilities give it.

A window's first fire waits for the cooling engine's acknowledgment in
both controller modes, and the engine gives it only on two words, read
once a second while a window is reported
([The cooling engine](cooling-engine.md)):

- **The host's.** Its status file names this window as the one it has
  frozen or held every service for, with no turn since that could start
  or thaw one; or it says `quiet`: no service runs and none is waiting to
  start. A turn starts a service only once the file it has written says
  it is not quiet, so a quiet file never stands while a service starts. A
  turn that read the window closed can still be starting or thawing a
  service when the window is reported; its file names no window, and the
  acknowledgment waits for the next turn, which reads the window and
  freezes what that turn started. No file at all (no host has run since
  the machine started), and a file whose host is gone (the wrapper killed
  its groups with it), say nothing against the window. A file with no
  `quiet` was written by a host older than the cooling engine: it keeps
  the window waiting, whether that host runs or not, and the reason says
  the host is older.
- **The kernel's.** Every package's group under `/sys/fs/cgroup/ffx` reads
  still: frozen, held to the job's 3 percent, or empty. A group, or the
  directory of groups, that does not read keeps the acknowledgment
  waiting.

So the first fire does not depend on that turn being prompt: the job
waits, dark, for as long as the turn takes,
and the cooling verdict's reason names what it waits for: the GRBL
controller passes the reason on to the sender as a message, the panel
shows it, and forgectrl logs it. A host that has not frozen
its services for the window keeps the job dark: a slow or busy one until
its turn comes, a stopped one (whose file names no new window) for as
long as it stays stopped. The GRBL controller refuses the job at the end
of its wait for the acknowledgment (the fan grace plus 5 s from the press,
`ALARM:3`, "the cooling service did not take the job"), and the cloud
client waits with the latch locked and the button unlit up to its hold
limit (`cloud_hold_max_s`, 30 minutes by default) and then cancels the
print. A host that ends has its groups killed by its wrapper at once, and
a job still waiting then goes on (unless another process has taken the
dead host's pid, which waits for the new host's word); the wrapper starts
the host again 5 s later.

The acknowledgment is the window's own in both controllers. The GRBL
controller reads the verdict file every 0.5 s; every change of the window
it reports clears the acknowledgment it read, and it takes one again only
from a read begun after forgectrl answered that window's report, which
forgectrl answers only once the acknowledgment is off the file. So a
window that opens soon after the last one closed (an `M5` then an `M3`,
the disarm grace then a new job or a resume, a sender change then the new
sender's job) waits for its own. The cloud client reads the verdict file
at each ask.

A GRBL controller whose reports go unanswered for 3 s with its window
open holds its job and closes the window, before forgectrl's 5 s bound on
the report's age lets the host read the window closed and thaw its
packages.

A service that does not freeze is not left running. The host waits 300 ms
for the kernel's `frozen` flag and asks again at its next turn; after three
turns the service is quarantined, with "it could not be frozen for the armed
window" as the reason, and the operator's enable is what lets it out. The
freeze is what keeps a package off the step stream, so a group that will not
take it is a defect and not a passing condition. Job-time limits that will
not take fall back to the freeze the `job_time.run` grant lifted, and the
service is quarantined only when neither takes. A thaw that fails costs
nobody but the package itself: it is logged and tried again at the next
turn.

**Holds.** A package with the operator's `hold` grant may withhold fire
and never permit it ([An extension's hold](cooling-engine.md#an-extensions-hold)
has the engine's side: the verdict `EXT`, the pause tier, and the
operator's exits). The host owns the hold, not the package, so a package
that is frozen for the job changes nothing about it. For every enabled
package with the grant that runs in the controller mode in force, the host
keeps `/run/forgefirm/holds/<id>.json`. A thread that does nothing else
rewrites the files twice a second, and only while the main loop has spoken
within 15 s: a turn that takes a few seconds pauses nobody's job, and a
loop that hangs lets every hold go stale, which is what it is.

The operator marks a granted hold **required** or **advisory**
(`forgeext hold <id> required|advisory`; advisory until marked), and the
package is then named under `<root>/required-holds/` for the engine, in a
file that holds the controller modes its manifest names. The markers
follow the state at once, at every command that changes it (an install
among them: a version that drops `hold` loses its marker, and a later
version that asks for a hold again comes back advisory), and at every turn
of the host; a marker that already says what it should is not written
again:

| The package | Advisory | Required |
|---|---|---|
| runs, and has run healthy | What it last said | What it last said |
| has started and not yet run healthy | What it last said | Raised by the host: "the extension has only just started". A package that ends at every start reads as running for a moment each time, and a required hold does not flicker clear with it |
| should run and does not (ended, waiting, quarantined, the machine not ready) | Dropped, and logged once | Raised by the host: "the extension is not running" |
| its modes not known to the host (its manifest has not read since the host started) | No file | Raised by the host, whatever the mode: "the extension is not running" |
| runs only in the other controller mode | No file | No file; its marker holds nothing while the supervisor runs the stored mode's controller, and holds while no controller runs or what runs is not the stored mode's |
| the host itself gone, however it went | Dropped by the engine | Stands in the engine, on the stale file or on the name alone |

A running package raises and clears its own hold over its
[API socket](#the-extension-api) (`POST /v0/hold`); its word starts clear
with every start of its service. A raise is on disk before the package is
told so; a clear waits for the turn. A raise that lands while the host's
turn is between reading the package's word and writing its table is
written over by that turn and stands again at the next one. A
required hold of a service that ends is raised in the host's words as the
end is seen, and every required hold is raised before a clean stop stops
its package. Extensions off and safe mode take every file away, and the
engine does not look at the names then; a package that is disabled or
removed, or whose hold is made advisory, loses its file at once (a file a
stopped host left included) and its name. Those are the operator's exits.
A settings file the host cannot read is not extensions off: the value it
last read stands until the file reads again, as in the engine. A clean
stop of the host removes the advisory files and leaves the required ones
to go stale, raised. `status.json` and `forgeext list` say which hold is
which.

**One host, and nothing it did not start.** The host holds a lock
(`/run/forgefirm/ext/daemon.lock`) for its lifetime, and a second one is
refused. A host that ended without stopping its services would leave them
running with nobody to freeze them, so the init wrapper kills every group
of the pool the moment the host ends abnormally, and a starting host
removes every group and every allowlist chain it finds before it starts
anything.

**The status file** `/run/forgefirm/ext/status.json` is rewritten when it
changes: `pid` (the host that wrote it; the file outlives a host that was
killed, and a pid that is not a running host marks it as a dead one's),
`enabled`, `off_reason`, `armed` (null when it cannot be read), `window`
(the armed window the host has frozen or held every service for, 0 for
none: a turn that read the window open names it, one that read it closed
names none, one that could not read it keeps what was named), `quiet`
(true when no service runs and none is waiting to start, or none runs
with extensions off: the host starts nothing while its file says so),
`not_ready`, `events` (`connected`, and `wanted`: the running services
that hold the `events` capability), `mcodes` (`code` and `id` for each
M-code a running service answers now, which forgectrl reads and tells the
GRBL controller), and `services`, per service `id`, `state`
(`stopped`, `running`, `waiting`, `quarantined`), `account`, `pid`,
`frozen`, `job_limited`, `healthy`, `hold` (`required` or `advisory`, when
it has one), and `reason`.

forgeext's host tests prove the host. `sandbox_test` holds the
confinement seen from inside a service: the pulse device, the settings
file, and the setup record refused among the rest. `run_test.py` holds the
API, safe mode, and the master switch, and runs the host under the init
script's own wrapper: a host killed outright takes its services with it at
once, comes back, and starts them again.
A required hold is proven by host tests: forgeext's `holdkeep_test` takes
the hold decision through every state, and its `run_test.py` keeps the
hold file fresh and never clears it on a crash loop; forgectrl's
`cool_engine_test` has the engine withhold fire on the hold and drop it on
safe mode and extensions off, and `holds_test` has the reader stand on a
stale required hold and drop a stale advisory one. forgectrl's
`holds_wire_test`, built from the host's own `holdkeep.c`, reads the files
the host writes with the engine's reader: the file names, the fields and
their types, the monotonic stamp, the write period inside the reader's
window, and a silent host's files going stale.
`exthost.armed-freeze` opens a real armed window over it with a dark cloud
print and samples the engine's flag, the group's state, the service's
heartbeat, the latch, and the kernel's state five times a second: frozen
from 2 s in to the close with the heartbeat still, the freeze in place
before the run starts (the kernel's first running sample; when the
freeze came against the latch's unlock for the press is recorded as evidence),
thawed within 3 s of the close, one process throughout.
forgectrl's `extpkg_test` holds the operator's door's relay to the host's
command line, the consent each tier takes, a key's form, and the button an
install and a key are passed. Its `tests/host_ext.sh`, against a stand-in
that is a live host, holds the door's refusal without the login, the
host's list passed through with the host's own status, an action run as
the host's command, and the upload sink. forgeext's `sdk_test.py`
and forgectrl's `extpkg_test` carry a page's calls to its own service
through the relay.
forgeext's `evfeed_test` and `run_test.py` and forgectrl's `events_test`
prove the one subscription and the poll a package reads it with. `exthost.platform`
proves the image holds the sandbox ready before any of it runs.
forgectrl's `tests/host_setup.sh` proves the consent.

## The operator's door

forgectrl is the machine's one front door, and the extension host is the
only program that reads what a package brought, so the panel's package
routes are a relay: forgectrl runs the host's command line (below), which
answers in JSON, takes the host's lock around every change, and is what
root at the console runs too. The host's daemon picks a change up on its
next turn. Nothing of a request reaches a shell: the command is an argument
vector, a package id is checked against the form of one before it is an
argument, the actions are a closed list, and the child inherits none of
forgectrl's descriptors (it holds the pulse device).

`GET /ext/status` reads the status file at every request, and the host's
`list` and `keys` (each a run of its command line), and keeps the two
answers 3 s when both answered. Any other command forgectrl runs through
the host (an install, a removal, a switch, a key) drops them, and a read
made while one ran is not kept past its end, so a change made
through forgectrl shows at the next request and one the host makes of its
own within 3 s. It answers `enabled` (the master switch), `safe_mode`,
`host` (the host's own status file with `running: true`, or `running:
false` alone when no host is alive behind it), and `packages` (the host's
`list`: id, version, tier, key, enabled, quarantined, grants, the hold's
kind, the account, the manifest, `withdrawn` (what the kept index says
OpenGlow withdrew of it, or null), and `effective` - the capabilities the
package may use, which is what needs no grant together with what the
operator granted. That last one is the list anything deciding what a
package may do reads, the panel's bridge included: the manifest's own
list is what was *asked for*, which is a different question), and `destinations`, the ones the
operator named for it. `POST /ext/package` takes `id` and
`action`: `enable` (which also lets a package out of quarantine),
`disable` (its service stops and its hold goes: the way out of a hold it
has on a job), `remove`, `remove-keep-data`, `hold-required`,
`hold-advisory`. `POST /ext/dest` takes `id`, `action` (`add` or `remove`),
and `dest`, and names a destination for a package or takes one away
([The operator's destinations](#the-operators-destinations)).

Three more routes are the panel's alone, and all three refuse while
extensions are off: `GET /ext/ui` hands over a package's own page
([A package's own page](#a-packages-own-page)), `GET /ext/settings`
reads a package's own settings and `POST /ext/settings` patches them (a
`GET` that carries a change is refused with 405)
([A package's own settings](#a-packages-own-settings)), and
`POST /ext/call` carries a page's call to its own service
([A page and its own service](#a-page-and-its-own-service)). They are what
the frame's bridge calls reach, never the frame itself.

### Installing through the panel

Two requests. `POST /ext/upload` stages one archive (a second upload
replaces it; `POST /ext/upload/discard` removes it) and asks the host what
it is: the answer is the host's `inspect` (the tier, the manifest, what
needs a grant, what is new against the installed version, whether it is a
downgrade, and `digest`, the BLAKE2b-256 of the payload the verified
metadata names) with `consent` added. An archive the host will not take is
refused in the host's words and not kept. `POST /ext/install` then names
the grants and the digest of the archive the operator was shown, and
carries the consent, and forgectrl asks the host again what the staged
file is, because the tier is never the request's to say:

| Tier | Installing takes |
|---|---|
| Official | The login |
| Community | The login and the typed phrase `I UNDERSTAND` |
| Unverified | The login and a press of the machine's button made for this install's dialog, for this archive's digest, by the same session ([forgectrl](forgectrl.md#http-api)), as for unsigned firmware; the phrase is no substitute |

The staging file is one for every session, so the install is of the
archive that was shown or of nothing: forgectrl's own `inspect` must name
the digest the install carries, and the host is given it (`--digest`) and
refuses an archive whose payload is another, judged on the bytes it reads
for the install. Another archive staged at any moment between the upload's
answer and the host's read, by an upload or a catalog fetch, is refused
with words that say to upload it again, and nothing is installed.

forgectrl passes the host the consent it took (`--consent-community`,
`--consent-unverified`), the digest and the grants, each grant checked
against the form of a capability name before it is an argument; which
grants a package needs, and that no grant is given that it did not ask
for, is the host's to enforce. The grants are the request's own: two
installs never share them. The staged file goes with a successful install
and stays after a refused one, for another try.

### The catalog

`GET /ext/catalog` answers the host's `index`: `index`, the kept document
judged against this firmware ([judged when read](#the-signed-index)), or
`null` when none is kept; `core_version` and `core_checked`, the firmware
version it was judged by; and `url`, the address the index is fetched from.
Nothing reaches the network until the operator asks:

- `POST /ext/catalog/refresh` fetches the index with curl (`https` alone,
  redirects included, at most 2 MiB and 30 s, under curl's own name) into
  a file beside the staging file, has the host verify and keep it, removes
  the file, and answers as `GET /ext/catalog` does. A fetch that fails is
  `502` in curl's words, and the host's refusal is `409` in its words; the
  index kept stays as it was.
- `POST /ext/catalog/get` (`id`) reads the package from the kept index,
  never from the request, and takes the version the host offers: the
  newest one this firmware runs. It fetches that version's archive from its
  `url` into the staging file, bounded by its `size` and 240 s. The bytes
  are held to that size and that SHA-256 before the host reads any of them.
  From there it is an upload: the answer is the host's `inspect` with
  `consent` and `catalog` added, and `POST /ext/install` follows as above.
  Bytes that are not the listed archive, and an archive of another package
  or another version than the one offered, are refused with `409` and not
  kept. A package with no version this firmware runs is `409`, with the
  host's reason, before anything is fetched. An id the index does not list
  is `404`, and with no index kept it is `409`.

The fetch of a package is gated as the upload is (the machine idle, no
lease in the way), and the one staging file is the upload's or the
fetch's, never both at once. All three routes are the logged-in operator's,
and none of them refuses while extensions are off.

### The owner's keys

A package is judged by who signed it: the OpenGlow extension key makes it
official, a key under `<root>/keys/*.pub` makes it community, and anything
else is unverified. Those keys are the owner's, and the trust anchor is
theirs to replace, so `POST /ext/key` takes one only on a press of the
machine's button made for that key's own dialog (its name and its text,
by the same session), the way unsigned firmware is installed, and
refuses it, as `POST /ext/install` does, under a lease, on a machine that
is not idle, and while a job could take that press
([forgectrl](forgectrl.md#http-api)). The log names every key added, its
id and the peer that added it. The key itself is
written to a file and handed to the host as a path, never as an argument,
and the host parses it as an Ed25519 public key (fwup's base64, or 32 raw
bytes) before it lands: what cannot be read as a key never becomes a trust
anchor. A name is letters, digits, dash, underscore, and dot, at most 48
bytes, and the file under `keys/` is that name with `.pub` after it.

`POST /ext/key/remove` takes one away. A package installed under a key
that is then removed stays as it was: the key decides what an **archive**
reads as at the moment it is inspected, not what an installed package is.
`GET /ext/status` lists the keys with each one's id, the same id a
package's `key` names.

### The operator's destinations

A package that talks to things on the operator's own network - a smart
plug, a Home Assistant host, an MQTT broker - cannot name them in its
manifest: only the operator knows where they are. Such a package asks for
`net.outbound.operator`, and the operator names each place it may reach,
per package, on the package's card (`forgeext dest <id> add|remove
<host>:<port>` at the console). A package that asks is given none until
then. Nothing a package does reaches the list: it is not a setting and not
a bridge call.

A destination is `host:port` in `net.outbound`'s form. A numeric address
of the machine, loopback included, is refused when it is named; a name is
judged by what it resolves to when the service starts, and the rule table
refuses the machine whatever the list says. A name the operator types may
answer an address on the machine's own network or a private one, because
the operator chose that host; it may not answer the machine, nor the
machine's address carried inside an IPv6 one in a form the
[`net.outbound` row](#capabilities) lists. At most 8 are named for one
package, and never more than a service's 15 with its manifest's. An update
that still asks keeps them; one whose own destinations and the operator's
would be more than 15 is refused; one that no longer asks keeps none.

A change to the list starts a running service again at the host's next
turn, outside an armed window, and the new chain and the sandbox's ports
are its. GET `/v0/self` names every destination a service may reach, its
manifest's and then the operator's, and so does the bridge's `self`, so a
package's page can show the operator what is still to be named.
forgeext's `run_test` proves it with a service that dials a peer: refused
until the operator names the peer, connected once named (the service is
started again, and the log says so), and refused again when it is taken
away.
`netrules_test` holds the rule `net-allow` writes to the address it judged,
and `scripts/sandbox-rules-test.py` in `forgefirm` proves on real traffic
that such a rule opens one port to one account and nothing else.

### A change of owner

The forgotten-password reset ([Setup](../../usage/setup.md#a-forgotten-password))
is where a machine changes hands, and the account step makes two offers,
each ticked by default. The first is the keys the last owner added (the
`*.pub` files under `keys/`), made whenever `forgeext keys` lists one or
cannot be asked, whether or not a package is installed: a key of theirs
would go on making a package signed with it install as community rather
than as unverified, with the typed phrase instead of the button. The
second, made only when a package is installed, is the whole extension
tree: every package, everything under `data/` and `settings/`, and those
keys with it, so the key offer follows it while it is ticked. A package can
hold that owner's tokens and credentials. The image's keys (the extension
and index keys under `/etc/forgefirm/keys/ext/`) and the keys the verified
index endorses (`index/keys/`) are neither listed nor removed. Either
removal runs after the account is made, so the account is made either way,
and a removal that fails is reported rather than refusing the account: the
keys alone are removed one by one (`forgeext key-remove`, which takes none
of the host's lock), a failure does not stop the keys after it, and a key
that stays is listed on the Keys you trust card. A wipe that fails (it can
stop before it reaches the keys) is followed by the keys alone, and the
step says what each did.

Everything under `data/` goes, not only the directories the state names: a
package removed with its data kept leaves one behind, and it holds exactly
what the wipe is for. Everything under `settings/` goes the same way,
whatever the state names: it holds what the last owner typed for a
package. The root's own directories stay, and the supervisor
stops whatever was running when it next reads the state.

`forgeext wipe` is the command behind it. It is the reset's alone - no
route and no panel action reaches it, because an operator who wants one
package gone removes that package.

## The extension API

A package reaches the machine through the host or not at all: no listener
of the machine answers a pool account
([the extension sandbox](image-and-bsp.md#the-extension-sandbox)). Every
running service has one Unix stream socket, `/run/forgefirm/ext/api/<id>.sock`,
owned by root and the package's account at mode `0660`, and named in its
environment as `FFX_API`. The account is the only one that can connect, the
socket says which package is calling, and the host checks the caller's
credentials against it anyway. The socket exists before the service starts
and goes when it ends.

The API is version `0.1` and carries no stability promise. One request per
connection, HTTP/1.0 or 1.1 in a closed form, JSON both ways:

- the request line is `GET` or `POST`, one space, an origin-form path of
  letters, digits, `/`, `.`, `-`, and `_` (no query, no escape, no `..`), one
  space, the version;
- lines end in CRLF; no continuation lines, no transfer coding, one
  `Content-Length`, nothing after the body;
- the head is at most 4096 bytes and the body at most 4096.

What does not fit is refused with a status and a sentence
(`{"error": "..."}`), never guessed at.

| Request | Needs | Answers |
|---|---|---|
| `GET /v0/self` | | `id`, `version`, `api`, `capabilities` (the ones the package may use: those that need no grant, and its grants), and `destinations` (where it may connect: its manifest's, then the operator's) |
| `GET /v0/machine/status` | `machine.read` | forgectrl's `GET /status`, without the button's level (`switches.button`) |
| `GET /v0/machine/cool` | `machine.read` | forgectrl's `GET /cool/status` |
| `GET /v0/machine/mode` | `machine.read` | forgectrl's `GET /mode` |
| `GET /v0/settings` | `settings.own` | `settings` (every declared key with its value) and `schema` |
| `POST /v0/settings` | `settings.own` | A patch of settings, applied whole or not at all; the same answer |
| `POST /v0/camera` | `camera.lid` or `camera.head`, for the one it asks for | The body `{"camera": "lid"\|"head", "resolution": "full"\|"half", "quality": 1-100, "lamp": 0-1023}` (the camera required, the rest optional, and no other key); **the answer is a JPEG**, not JSON |
| `POST /v0/motion/jog` | `motion.jog` | The body `{"x":, "y":, "z":, "feed":}` in millimeters and mm/min, each a number and no other key, at least one axis moving; the machine's answer. The host names the package to the machine, so while it keeps the Grbl sender out its jog passes the lease it holds. Refused (`409`) while the laser's armed window is open |
| `POST /v0/motion/cancel` | `motion.jog` | Ends a jog this package started (another's is `409`); the machine's answer |
| `POST /v0/motion/job` | `motion.job`, granted | The body `{"program": "<a file of its own data, in millimeters>", "lit_within_s":, "timeout_s":}` (the two bounds go to the machine to the millisecond); the machine's answer. A name that is not a regular file of the package's data (a link, a directory, a FIFO) is `400`, and the host never waits on what the name points at |
| `POST /v0/motion/job/abort` | `motion.job`, granted | Ends the package's own running job; another party's is `409` |
| `GET /v0/sender` | `sender.keep_out`, granted | `{"out": bool, "released": bool}`: whether this package keeps the Grbl sender out, and whether the operator let the sender back in while the package still claims it |
| `POST /v0/sender` | `sender.keep_out`, granted | The body `{"out": true}` or `{"out": false}` and nothing else keeps the Grbl sender out or lets it back in; the same answer, or the machine's refusal in its words |
| `POST /v0/button/ask` | `button`, granted | Asks for a press of the machine's button, or keeps asking: the body empty, `{}`, or `{"end": true}` to withdraw the ask, and nothing else. `{"state": "waiting"}` (reserved, and not yet in force, or a job came to wait for the button under the ask: no press is this package's), `"ready"` (the next press is this package's), `"pressed"` (that press, said once, and gone if it is not collected within 5 s), or `409` with who holds the button. Each call keeps the ask 10 s; call a few times a second while the ask waits for its press ([A package asks for a press](cooling-engine.md#a-package-asks-for-a-press)) |
| `GET /v0/hold` | `hold`, granted | `{"raised": bool, "reason": "..."}` |
| `POST /v0/hold` | `hold`, granted | The body `{"raised": bool, "reason": "..."}` (those two keys and no other; the reason at most 95 bytes of printable ASCII without the quote and the backslash) raises or clears the package's hold; the new state |
| `POST /v0/events` | `events` | The body `{"since": n, "wait": s}` (those two keys and no other, both optional) asks for the machine's events after `n`, waiting up to `s` seconds for one; `{"next": n, "dropped": n, "connected": bool, "events": [{"seq": n, "event": "...", "data": {...}}]}`. See [The events a package reads](#the-events-a-package-reads) |

A capability the package does not hold is `403` in words, a path the API
does not have is `404`, and the machine routes are relayed only as JSON
objects (`502` when forgectrl does not answer, or answers anything else).
The broker runs on a thread of its own, so a slow answer from forgectrl
never delays the supervisor's turn. Every request that asks the machine (a
machine route, a jog, a job, the sender, the button, a package's settings)
waits on a second thread, one at a time in the order they came, so a slow
answer delays other such requests and never a hold, an events poll, or a
capture's start. An answer a package does not read is cut off after half a
second, and the broker's lock is never held while a frame goes out. Each
package has 20 requests a second (`429` beyond that, after the request has
been read) and 4 of the broker's 16 connections; a request that has not
arrived in 5 s is `408`. The word a request leaves (a hold, a claim on the
sender) goes only to the start of the service it came from: one in flight
across a restart says nothing for the new start.

### A package's own page

A package that asks for `ui` ships **one** self-contained HTML file at
`ui/index.html`, at most 512 KiB. Asking for `ui` without the file is
refused at install, and shipping the file without asking for `ui` is
refused too. It is one file because the frame it renders in can fetch
nothing: there would be nothing to load a second file with.

`GET /ext/ui` hands the page to the panel **as a JSON string**. The daemon
composes no markup out of a package's file; the panel is what builds the
frame. The daemon's relay of the host's answer is bounded at 4 MiB, which
carries a page at the 512 KiB limit whole however JSON escapes it (six
bytes for a control character); `tools/ffx` lints a page against the same
512 KiB. The catalog route carries the index the same way while its
indented form stays under 4 MiB; past that, it answers 502.

**The page is a card on the panel's Extensions tab.** The tab is there while
extensions are on, and it holds one card for each package that is turned on
and asks for `ui`, in the order `GET /ext/status` lists them. The cards
follow that list: a package turned off, removed, or no longer asking for
`ui` takes its card with it, and an updated one's page loads afresh. **The
frames live only while the tab is shown**, and leaving the tab removes
them, so a page nobody is looking at asks the machine for nothing and
nothing it does starts from a tab the operator has left.

**The exception is the operator's grant of `ui.background`.** Such a page
loads when the panel does, whatever tab it opens on, and keeps running on
every tab until the panel is closed, the package is turned off, or
extensions are. Whether a package holds it is read from its `effective`
list, the machine's word, never the manifest's. While any page runs, the
panel asks for `GET /ext/status` every 5 s: not while the browser tab is
hidden, unless a `ui.background` page runs, and at once when the tab shows
again; after an answer that failed it skips the next tick, after two the
next three, then seven, then eleven (a minute apart at most), until one
answers. A browser may slow a page it is
not showing: Chrome runs a hidden frame's timers about once a second, and
what the page draws is not seen until the tab is.

**The frame holds nothing.** It is sandboxed **without
`allow-same-origin`** - with it, the page would hold the operator's
session and the panel token, and every other measure here would be
decoration. Without it the page is its own opaque origin: it cannot read
the panel's cookies, reach the panel's window, or navigate the top window.

The sandbox attribute alone does not stop a page reaching the network, so
the policy travels **in the document, as its first element**:

```
default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline';
img-src blob: data:; connect-src 'none'; form-action 'none'; base-uri 'none';
webrtc 'block'
```

A package may add its own policy after that one and only make it stricter.

**The page follows the panel's theme.** The frame element carries the
panel's color scheme (`color-scheme: light` or `dark`, with the theme), and
in both browsers this project tests a framed page's `prefers-color-scheme`
answers with that scheme, live, as the theme changes. After the policy the
panel puts `<meta name="color-scheme" content="light dark">`, so a page
that names no scheme follows the panel; one that names its own keeps it.
The frame is transparent: a page that paints no background sits on the
card. The frame-isolation harness below checks both, with the panel's
theme set against the browser's own preference.

**Where a frame may go is the panel page's to say, not the frame's.** A
frame's own policy governs what it loads; it does not stop the page
navigating its frame to another address, carrying what it was shown in the
URL. Every panel page therefore sends
`Content-Security-Policy: frame-src 'none'`: no frame of the panel may
navigate anywhere. The pages that hold no frame (the certificate page,
the licenses page, the setup record's printable summary) do not send it. A `srcdoc` frame still renders under it, and the panel
frames nothing else.

**The proof is a browser harness**, because what it tests is the browser:
`tools/frame_isolation.py` in the `forgectrl` repository runs the panel as
its dev server's mock serves it, installs a hostile package whose page tries
every way out, and opens that page through the panel's own frame and bridge
([Test](../../developers/testing.md#the-frame-isolation-harness)).
forgectrl's `tests/host_routes.sh` holds the page the daemon serves to
sending the header.

**WebRTC is a documented leak.** It is outside the Content Security Policy
in both browsers this project tests, and connection hints get past it at
low bandwidth. A package with a page can therefore send a little data out
of the operator's browser. That is named here and on the operator's own
page ([Extensions](../../usage/extensions/index.md#a-packages-own-page)), and a
package without a page cannot do it at all.

**The label above the frame is the panel's**, the card's heading, outside
the frame: the name and the trust tier are what the panel knows of the
package, never what the package claims. When the panel knows neither, the
label says the id and nothing more.

#### The bridge

The page reaches the machine only by asking the panel, over `postMessage`.
Three rules govern it:

- **A frame is known by `event.source`, never by `event.origin`.** Every
  sandboxed frame reports the origin `null`, so two open packages are
  indistinguishable by origin; identifying by origin would let either
  speak for the other.
- **The capability checked is the one the machine says the package may
  use**: the `effective` list of `GET /ext/status`, which is the same
  answer the package's own API socket gives a service at `GET /v0/self`.
  The manifest's list is what was asked for and is never the test. What a
  frame claims about itself is never an input either.
- **A package the operator disabled holds nothing.** Disabling is the way
  out of everything a package does: its page stops being served, and its
  card goes at the panel's next refresh (every 5 s while the Extensions tab
  is shown) rather than being left talking to the bridge.
- **No credential ever enters a message.** The panel makes each call under
  its own session. A camera frame is fetched by the panel and handed over
  as bytes, so the camera key stays where it is.

| The page asks for | It needs | It gets |
|---|---|---|
| `self` | | its id, version, tier, the capabilities it may use, and the destinations its service may reach, at most 15 as the service's start caps them (the same lists `GET /v0/self` gives its service, as the host's `list` reports them); and `units`, the panel's display units (`metric` or `imperial`, [Settings](../../usage/settings.md)), so the page shows lengths as the panel does while every value it exchanges stays in millimeters |
| `machine.status`, `machine.cool`, `machine.mode` | `machine.read` | the machine's own answer; the status without the button's level (`switches.button`) |
| `settings.get`, `settings.set` | `settings.own` | its settings and their schema |
| `camera.frame` | `camera.lid` or `camera.head` | the frame as bytes, taken as a background capture, so it yields to a viewer and is refused while a job is armed. It takes `camera`, and optionally `resolution` (`full` or `half`, the default), `quality` (1 to 100), and `lamp` (0 to 1023); a value outside those is refused by name, and nothing else in the message is carried |
| `camera.stream` | `camera.lid` or `camera.head` | the camera's video: the panel reads `/cam/stream` under its own session, marked `background=1`, and posts each picture to the page as a JPEG `Blob` (`{stream: "camera", frame}`), and `{stream: "camera", end: true, error}` when the machine ends it: a stream is refused while a job is armed and ends when one arms. It takes `camera`, and optionally `fps` (1 to 15, 5 when not given) and `lamp` (0 to 1023); `on: false` ends it. One stream a page: a new one replaces the last, and the stream ends with the page |
| `motion.jog` | `motion.jog` | the machine's answer, under every bound the jog already has |
| `motion.cancel` | `motion.jog` | ends a jog |
| `motion.job` | `motion.job`, granted | a program the page wrote (`program`, in millimeters, at most 2 MiB, with the optional `lit_within_s` and `timeout_s`) run as the machine's one sender; **who the job is from is the panel's word, the package's id**, never a name the page chose |
| `motion.job.state`, `motion.job.abort` | `motion.job`, granted | the job's record, and ending the package's own running job (the bridge names the package; another party's is `409`) |
| `frame.height` | | the page's own frame made `px` tall, inside 200 to 1400 pixels; the label and the panel around the frame do not move |
| `service.call` | `ui` | a call to **its own package's service**, whatever package the message names (`method`, `path`, and for a `POST` an optional `body` object); `{status, body}`, the service's own status and the JSON it answered ([below](#a-page-and-its-own-service)) |

Anything else is refused by name, and a capability the package does not
hold is refused in those words.

#### A page and its own service

A package that has a page and a service may have the one ask the other: a
rules editor, say, whose service is what applies the rules. Nothing about
it is a way out for either side. The page still reaches nothing but the
bridge, and the service is still reached by nothing but the host.

**The socket is the host's.** For a service whose package asks for `ui`,
an `mcode`, or `wizard`,
the host binds `/run/forgefirm/ext/call/<id>.sock`, root's socket at mode
`0600` in a directory that is root's alone (`0700`), and hands the service
only the listening end, at descriptor 4, named in its environment as
`FFX_CALL_FD=4`. The service answers; it never names a path, so there is
no socket the host could be pointed at but the one it made. The name goes
when the service stops.

**A call is one request per connection, in a closed form.** The host
writes it: `GET` or `POST`, a path of letters, digits, `/`, `.`, `-`, and
`_` (no query, no `..`, at most 200 bytes), and for a `POST` a JSON object
of at most 4096 bytes, which the host parses and writes out again (`{}`
when the page sent none; a `GET` carries none). The service answers
HTTP/1.1 with a status and JSON, at most 64 KiB in all, within 10 s. What
comes back to the page is the service's own status and its JSON: a
service's refusal is its own, not the relay's.

**What refuses a call, in words:** a package that is not installed, one
that is disabled ("its service is not running"), one with no page or no
service, a service that is not running, one frozen for the armed window
("its service is frozen while a job is armed", said at once rather than
after the wait), an answer that is late, too long, or not JSON. A package
with the `job_time.run` grant is not frozen and answers through the
window.

The panel's bridge makes the call as `POST /ext/call` (`id`, `method`,
`path`, `body`) under its own session, with the package's id from the
frame that asked. forgectrl holds the method, the path's leading `/`, and
the body's being an object before anything runs, and the host's command
`forgeext call` judges the rest; the kit's `ffx.serve()` (Python) and
`ffx_serve_one()` (C) are the service's side
([Write an extension package](../../developers/extensions.md#a-page-and-its-own-service)).
forgeext's `sdk_test.py` proves the socket, both clients of the kit, a
frozen service, and a disabled package's refusal, forgectrl's
`extpkg_test` the relay, and the frame-isolation harness that a page's call
is its own package's whatever the message names.

**A page's calls are bounded.** Each call and each read or change of a
package's settings through `/ext/settings` runs the host's command line,
a fork of forgectrl, so forgectrl bounds them, across every page in every
browser, and refuses past a bound at once, before the host runs: no call
waits in a queue. Four run at once across every package and three for one
package; past either, the answer is 503, as it is while 16 other packages
hold an entry each (a package keeps its entry while a call of its runs and
until its budget is whole again, at most 2 s after its last call). One
package has a budget of 10,
given back at 5 a second; past it, the answer is 429. The page gets the
refusal as the call's error, in words. A frozen service's call still runs
the host, and the host's refusal comes back as above. Nothing else shares
these bounds: the operator's own routes, an install, the M-code relay and
the Setup page's package checks run whatever the pages do. forgectrl's
`extpkg_test` proves each bound, and that an operator's action, the M-code
relay and a Setup page check run while the pages are at theirs.

### A package's jog

A jog is the one call in this API that **moves the machine**, and it is
the only motion a package reaches: there is no arbitrary G-code here, and
a jog is the one motion that ships dark whatever the laser's modal state
is.

It is bounded **twice**. The host refuses a jog past the bounds without
asking the machine, and the machine refuses it again: the machine owns
them and is the only thing that can enforce them, and the host keeping to
the same numbers means a package's mistake never becomes a line the
machine has to turn away.

| | At most |
|---|---|
| X and Y, one jog | 100 mm |
| Z, one jog | 5 mm |
| Feed | 10 to 12000 mm/min |

Everything the machine already enforces still stands and is the machine's
to enforce: GRBL mode only, the machine lease, and the rule that **a
sender at the controller port always wins** - a line from a Grbl sender
cancels a package's jog. The one exception is a package that keeps the
sender out ([below](#a-package-keeps-the-grbl-sender-out)): no sender is
connected then to win.

**The lid being open does not stop a jog**, and a jog is motion the
operator did not ask for. That is said plainly in the Extensions advisory,
because it is the one thing a package does that an operator can be
standing inside.

#### How the host is allowed to ask

A jog is a write, and the machine grants a write to nobody without a
credential. The host has one of its own: forgectrl mints it fresh every
time the daemon starts, it holds **only** what the host may relay, it is
never in the store and never in the operator's list of tokens (it is not
theirs to manage, and revoking it by accident would stop extensions), and
it dies with the daemon. It is written to `/run/forgefirm/ext-host.token`
at mode 0600, which an extension account cannot read - and could not use
if it could, since a pool account cannot reach a loopback listener at all.
forgectrl takes it **from a loopback peer only**. `FORGEEXT_HOST_TOKEN_FILE`,
set and not empty, names the file instead; it exists for the host tests, and
nothing on a machine sets it. As it starts, the host logs one notice,
`environment overrides in force:`, naming that variable and any `FFLOG_*`
one ([Build](../../developers/building.md#forgectrl)) that is set, names
only. When none is set, the host logs no notice.

The panel token is deliberately not used for this: it reaches every route,
so a flaw in the host or its broker would reach every route too.

### A package's job

`motion.job` is the widest capability a package can hold, and it is one
of those the **operator grants by hand**, whatever the package's tier.

**A program is named, not sent.** The request reader takes 4 KiB of body
and a program is not that, so a package writes its program into its own
data directory and names the file. The name is a file name with **no
directory in it**, and the host resolves it and checks the result is
really inside that package's data directory - a link or a `..` out of it
is not a program the host will read. The program is at most 2 MiB, which
is also what the package's storage quota has to hold.

**Who the job is from is the host's word, not the package's.** The job
carries the package's id as its sender. A package that could name the
sender could make a job look as though it came from somewhere else.

Everything the machine already does to a sender it does to this one, and
those are the machine's to enforce: the job runs **under the machine
lease**, it is **refused while a sender is connected** (a Grbl sender holds
TCP 23 outside the lease), and **every arm gate and the button press
stand**. A package that keeps the sender out holds the lease itself, and
its own job runs under that lease. A program that commands no laser never opens an armed window,
so there is nothing for a press to arm; the gates are in force and are
simply never reached.

**A package's program is in millimeters, and sets no offset, stored
position, scaling or tray mode for later jobs.** forgectrl refuses, with a
400 that names the line and the word, a program from the host or from a
package's page (the bridge marks a page's job as the page's) that holds
`G10` (the work offsets), `G20` (inches), `G28.1` or `G30.1` (the stored
positions), `G43` in any form (the tool length offset), `G51` (the
scaling), or `G92` in any form (the G92 offset). `G21`, and `G49` and
`G50`, which cancel the tool length offset and the scaling, pass. `M103`
(the crumb tray's mode) passes only as the mode already in force: `M103
P0` with the tray in, `M103 P1` with it out, read from the controller's
tray marker when the program is posted; any other `M103` (the other mode,
no `P`, a `P` other than 0 or 1, a fraction such as `M103.1`) is refused,
and so is every `M103` while the marker cannot be read. The mode is read
again as each `M103` line is about to go out: if it is no longer the mode
the line gives, the job ends there, the line not sent, and its record says
so naming the line. The job holds the machine lease from its start, so the
panel cannot change the tray's mode while it runs. It reads the words as the controller's parser does:
spaces anywhere are dropped, either case is the same letter, and the
number is read by its value, so `G010`, `G10.0` and `G 1 0` are all `G10`;
a word inside a comment is no word. A package that needs a temporary
origin moves from where the head is (`G91`), as the alignment tool does.
The operator's own program, like a Grbl sender's, is not checked this way.

### A package's M-code

M160 to M179 belong to packages. A package that holds `mcode:<n>` answers
`M<n>` in a job: the exhaust confirmed on, the air assist's pressure, a
door, a count. Each number is one package's (an install that asks for a
number another installed package holds is refused in words), and the
package asks for `job_time.run` as well, which the operator grants: the
M-code is answered in the middle of a job, while the armed window freezes
every other service.

**Nothing answers it: the job stops where the line is parsed.** The GRBL
controller takes one of these numbers only while forgectrl says something
answers it now, and every other one is the core's `error:20`, as for any
unsupported command, before the job's motion reaches it. forgectrl tells
the controller the numbers the host's running services answer, from the
host's status file, whenever they change and every 2 s (so a controller
that restarted learns them again).

**Something answers it: the job waits there.** The M-code is a
synchronized barrier. The core drains the planner before it runs it, which
means every step is the stream's, not that the head has stopped: the kernel
is still playing the last move's tail out of its ring. So the controller
waits for the kernel to go idle (at most 5 s, or the job is held) before it
announces the M-code, and from then on the head is still and the stream
carries no fire: the laser is dark for as long as the job waits, by the
stream's own rule for a starved planner. The controller puts the M-code in
its port's state with its `P`, `Q`, and `R` words ([The controller port](controller-port.md)) and pumps the protocol as
a dwell does, so status reports, a feed hold, the door, and a soft reset all
work, and a reset or an alarm ends the wait at once. forgectrl's relay sees
it, and asks the host (`forgeext mcode`), which asks the service on its call
socket, the one a page's calls use:

```
POST /mcode
{"code": 160, "words": {"P": 1}}
```

A package that answers M-codes has the socket (`FFX_CALL_FD`) whether or
not it has a page. A 2xx answer lets the job go on, and its `message`, if it
has one, goes to the sender as `[MSG:M160: done: <message>]`. Any other
answer, the host's refusal of the call (the package disabled, frozen, or
never granted `job_time.run`), or **no answer in 30 s** holds the job with a
`[MSG:]` that says why: the operator resumes it, and it goes on without what
the M-code was for, or stops it. The host gives the service 20 s, so its
answer, or its silence, comes back inside the controller's 30. The 30 s
stays under `laser_disarm_s`'s default of 60, so a job waiting at an M-code
keeps its armed window. A port jog is refused while a job waits
(`busy:mcode`): the job is Idle there, and it is still the job.

The driver's `mcode_test.py` harness proves the controller's side on the
null-sink build: the table and its refusals, `error:20` for a number
nothing answers, the wait with the head still and a port jog refused, the
answer's words, a refusal and a timeout each holding the job, a reset
ending the wait, and **a wait under an open armed window with `M3 S500`
shipping no FIRE tick**. forgectrl's `mcode_test` and forgeext's `sdk_test`
and `install_test` prove the relay and the host.

### A package's check on the Setup page

A package that holds `wizard` adds a check of its own to the Setup page,
as `pkg:<id>`, after the machine's own checks. It runs on the setup's own
runner, with the same log, progress, prompts, and result a check of the
machine's has, and the runner asks the package's service for each step on
its call socket (`forgeext wizard <id> state|start|answer|abort`):

| Request | The service answers |
|---|---|
| `GET /wizard` | `{"title": "...", "done": true or false}`: the Setup page's list names the check with it |
| `POST /wizard/start` | The first step |
| `POST /wizard/answer` `{"id": "...", "answer": "..."}` | The next step, after the operator answered a prompt; a confirm is answered `yes` or `no` |
| `POST /wizard/abort` | Anything; the operator stopped the check, or it ran out of time or of form |

A step is `{"log": [...], "phase": "...", "progress": 0 to 100,
"prompt": {"kind", "id", "text", "options"}}`, the prompt's kind one of
`continue`, `confirm`, `number`, and `choice`, or, the last step,
`{"result": {"ok": true or false, "summary": "..."}}`. The runner holds a
step to its form (at most 8 log lines, a prompt's id a word, a choice with
two options at least, a text's length) and to 64 steps, and stops the check
with the reason, telling the service, when one is out of form.

**The check is the package's, and nothing of the machine's is.** Its result
is kept by the package, and the Setup page's list reads it back from
`GET /wizard`; the machine's setup record never holds it, and no package's
check is in the setup gate or is ever the next open step. It holds no
machine lease: whatever it does to the machine it does through the
package's own capabilities, under the lease like any other request of the
package's. It can gate only the package's own work.

forgectrl's `tests/host_ext.sh` proves it on a host, against a stand-in
that is a live host: the check listed, run through its prompt with the
lease free, the operator's Yes reaching the host as `yes`, the result the
package's summary and listed as done from its own answer, the machine's
setup record and gate unchanged, an abort reaching the host, and a check of
a package that is not installed refused. forgectrl's `wizpkg_test` holds
each step to its form; forgeext's `sdk_test` runs the command against a
service.

### A package's camera

`camera.lid` and `camera.head` are separate capabilities, and the one a
package asks for is the one it must hold: a package granted the lid's
camera is refused the head's in words.

**The answer is a frame, not JSON.** `POST /v0/camera` comes back as
`image/jpeg` with the bytes, or as a JSON error with a status. It is a
`POST` for the same reason the other calls are: the request reader
refuses a query string on purpose, so the body carries the parameters.

The privacy gate stands as it does for anyone else, and a package is told
so in the machine's own words: **the lid camera captures nothing while the
lid is open**. The head camera looks down at the bed, and the host asks
for a package's frames as a local viewer, so a package holding
`camera.head` has it with the lid open too
([the privacy gate](video-pipeline.md#the-privacy-gate)).

**A page can have the video.** The bridge's `camera.stream` hands a page
the camera's pictures as they come, paced at the `fps` it asks for, so a
page can show the operator a live picture rather than a frame at a time.
The panel reads the stream under its own session, marked as a package's
(`background=1` on `/cam/stream`): a page can keep it running on another
tab, so it is not the operator's own viewing, and like every package
capture it does not run during a cut (below). A package's own frames yield
to it like to any other viewer.

**The lamp is the camera's own light, for one frame.** `lamp` sets the
head camera's LED, or the lid camera's lamp, for the capture it is asked
with, and the machine puts its level back after it. A head-camera picture
of light wood wants little light and a dark material a lot, so the level
is the package's to choose; without it, the lamp stays where the machine
has it.

**A package's capture always yields to somebody watching.** A capture
borrows the camera mux for a frame and stutters a running stream while it
does, which is a fair price when a person asked for the picture and none
worth paying when a program did. Every capture a package makes is marked
as one nobody is waiting for, so while a stream has a client the package
is refused (`409`, again in the machine's words) and the operator's own
viewing is untouched. The package retries when they stop.

**No package takes a picture during a cut.** A capture costs kernel-side
work beside the step stream that a thread priority does not cover, which
is the same reason a service is frozen for the window. So a capture
marked as one nobody is waiting for - which is every capture a package
makes, through its API socket or through the panel's bridge - is refused
with `409` while a job is armed, and served again once the window closes.
A page's stream that runs when a job arms ends at the next frame, and the
page is told (`{stream: "camera", end: true, error}`); the page may start
it again once the window closes. The operator's own snapshot and live
view are unmarked and are not refused: they are standing at the machine. The refusal follows the `armed` field of
`GET /cool/status`, the same flag the freeze follows.

**One capture runs at a time**, on a thread of its own. A capture takes
seconds, and the host's broker also carries holds and event polls that
cannot wait behind it; a second package asking while one is under way is
told so (`503`) rather than queued behind it. A frame its package does not
read keeps the capture under way until it is cut off, half a second after
it started to go out. A capture that never comes back frees its connection
after 25 s.

Captures are request-driven: a package gets a frame because it asked for
one.

### A package keeps the Grbl sender out

A package that moves the head for its own reasons - the alignment tool
jogs it so the head camera shows where the laser will hit - leaves the
machine where no job should start. `sender.keep_out` lets it make sure none
does: while the package uses the machine, **the Grbl sender is
disconnected and kept out**. It is a capability the operator grants by
hand, and it belongs to a service.

**Only an idle machine is taken.** The service asks with
`POST /v0/sender {"out": true}`, and the GRBL controller decides: it
refuses while a program, a jog, a hold, an armed or arming laser, or an
alarm is in progress, and while the sender is using the machine (a line
open, bytes waiting, or a line within the last 2 s). Otherwise it
disconnects the sender, telling it first
(`[MSG:The machine is in use: senders are kept out for now]`), and turns
away every sender that connects from the network with the same message
until it is told otherwise. A client on the machine itself still
connects, which is how the machine's own job runner and a package's job
keep working ([the controller port](controller-port.md#keeping-the-sender-out)).

**The package holds the machine lease** as `ext:<id>`, of the `extension`
kind, for as long as it keeps the sender out, so the panel's motion
controls lock and name it, and only the jogs and the job its service
sends through the host pass. A page's motion is the operator's session's:
the bridge marks a page's jog and job as the page's, but they go under the
panel's session, not the host's credential, so while the page's own
package keeps the sender out they are refused as the operator's are. One
package keeps the sender out at a time; a second is refused in words.

**Nothing keeps the sender out past its keeper.** The host keeps the
claim fresh for forgectrl, `/run/forgefirm/sender-out/<id>.json` in the
holds' own form (`raised` is the claim), written as forgectrl grants the
claim, before the package is told, and rewritten twice a second while
the package's service runs and keeps the sender out. A claim forgectrl
ended reads `"out": false` at `GET /v0/sender`, and a package treats that
as it treats `released`. When the service
stops, crashes, or is turned off, when extensions go off, or when the host
goes, the file goes stale, and within a few seconds forgectrl ends the claim:
the lease is released and senders are let back in. **Nothing moves when
it ends that way**, and the panel says so in a notice that names the
package, until the operator clears it. A package that moved the head puts
it back itself, before it asks `{"out": false}`.

**The operator can always let the sender back in.** The panel shows a
banner while a package keeps the sender out, with a button that ends it
(`POST /motion/sender out=0`). The package reads `released: true` from
`GET /v0/sender` and cannot claim again until it lets the sender in
itself; that is its cue to finish, put the head back, and say
`{"out": false}`. The release asks and does not revoke: the package's
`{"out": false}` ends the claim and the release with it, and on an idle
machine the package may claim again at once. The operator's way to keep a
package from claiming is to turn it off on the panel.

**The claim is forgectrl's record; the controller enforces it.** A GRBL
controller that starts while a claim stands (a respawn, a mode switch back)
keeps nobody out until forgectrl pushes `sender out` to it again, which it
does every 2 s while the state the controller reports disagrees. Whatever
forgectrl trusts the claim for, it trusts only on the running
controller's own word: the claim's `sender out` that controller took, or
its state saying so. Until then the package's check prompt
withholds even the package's own job ([The reserved
button](cooling-engine.md#the-reserved-button)), and the job runner asks
the controller's `sender out` for every run whatever the claim.

forgectrl's `senderout_test` holds the claim, the staleness, the
operator's release, and the notice; the GRBL controller's `serial_test`
the keep-out at the port; forgeext's `run_test.py` the host's side, a
package's claim carried with the host's token and kept fresh until the
package is disabled.

### The firmware a package needs

A manifest's `core` names the firmware versions the package works on, and
a package outside that range is refused - at inspect, so the operator is
told before they consent, and at install, so nothing installs behind the
refusal.

The range is judged only when this firmware **has** a version to judge it
by. The host reads `/etc/forgefirm-version`, the file the image build
writes, and takes its first word: a release image writes the release
(`v0.0.6`, the leading `v` being the file's form and not part of the
version), and a **dev image writes its build stamp**, which is no version
at all, and then there is nothing to compare against and the range is not
judged. The answer says which of the two happened, in `core_checked`, so
that nobody is left guessing whether the range was honored.

### The storage quota

Every service has a data directory, and `storage:<MiB>` says how large it
may grow. A service that declares no `storage` gets 16 MiB.

The host measures each running service's data directory every 10 s, by the
blocks the filesystem gave the files rather than by their apparent sizes:
a package that makes one enormous sparse file has taken nothing, and a
package that makes ten thousand small ones has taken more than their
bytes. A symbolic link is counted as a link and never followed, so a link
out of the directory adds nothing. A file the service unlinked while it
still holds it open or mapped is counted too, by the descriptors and the
mappings of its processes: a name is not what takes the space. The
mappings of such files are bounded as the descriptors are, 8192 across
the service's processes; past that the measurement does not complete
and the service is set aside the same way, in words that say it holds
more than the bound. Every mapping is read, whatever file it names, so the
reading is bounded too: past 65536 mappings, or 16 MiB of their listing,
across the service's processes, the measurement does not complete and the
service is set aside the same way, in words that name the bound. The one
hold the host cannot see is a descriptor in flight in a socket's queue,
sent and never received; the partition's root reserve is the floor under
that.

The host also counts the entries: a service may hold one file or
directory per 4 KiB of its quota (4096 for the default 16 MiB, 65536 for
`storage:256`), because the machine's storage has a fixed number of
inodes and an empty file costs the quota nothing by its blocks. Over that
bound, the measurement does not complete and the service is set aside
the same way, in words that say it holds more than the bound.

A service over its quota is **quarantined**: stopped, remembered as
stopped across restarts once the quarantine is written
([the rules of the supervisor](#the-extension-host)), and shown in the
panel as set aside, with the reason the host gives (for a quota, the
remedy too). The host keeps that reason until it restarts; a quarantine
it remembers across a restart is shown as set aside with no reason. The host
does not delete a package's data - that is the operator's, and there are
two ways out: remove the package, which takes its data with it, or clear
the data and enable the package again. The partition's root reserve
keeps the daemons writing when a package fills `/data`, and is the floor
under what the host cannot see
([The read-only root filesystem](image-and-bsp.md#the-read-only-root-filesystem)).

A data directory the host cannot measure is not one that holds nothing. A
directory it cannot read, a tree deeper than 16 directories, or a manifest
it cannot read quarantines the service the same way, with the reason. A
listing that fails part way is a directory it cannot read. For a manifest
it cannot read, the way out is to remove the package and install it again:
the manifest is not in the data. A package that the operator removes while
the host measures it is not set aside for a manifest or a measurement that
its removal breaks.

### A package's own settings

A package's data directory is its own and it could keep a file there
without asking anybody. These are the settings that are **not only its own
business**: the ones that must outlive the package being updated or
reinstalled, and the ones something other than the package may read and
change. They are never keys of `forgefirm.conf`, and a package can reach
no key but the ones its own manifest declares.

Two things reach them besides the package: `forgeext settings <id>` at the
console, and the panel's `/ext/settings`, which today serves a package's
own page through the bridge. The panel has no editor of its own for them,
so a package that wants the operator to set something ships a page.

The manifest is the schema. A `settings` object names at most 16 of them;
each key is lower-case letters, digits and `_`, starting with a letter, at
most 32 bytes:

```json
"settings": {
  "webhook":   { "type": "string", "default": "", "max": 128, "label": "Where to post" },
  "threshold": { "type": "number", "default": 40, "min": 0, "max": 100 },
  "loud":      { "type": "bool",   "default": false },
  "when":      { "type": "choice", "default": "end", "choices": ["start", "end", "never"] }
}
```

| Type | Takes | Also |
|---|---|---|
| `string` | Printable text with no control characters, at most `max` bytes (128 unless it says otherwise, and never more) | |
| `number` | A number, within `min` and `max` when either is given | |
| `bool` | `true` or `false` | |
| `choice` | One of `choices`: 2 to 6 short tokens | `choices` is required |

`default` is required and is held to the setting's own rule, so a package
cannot declare a default its schema would refuse. `label` is what the
operator is shown, and is the key's name when it says nothing. Anything
else in a setting, a type there is none of, a `min` on a string, or
`choices` on anything but a choice is a manifest refused with words.

The values live in one file per package under the extension root, owned by
root at 0600. **The package never touches that file**: it reads and writes
through its API socket, so it cannot put in what its own schema refuses.
A write is **all or nothing** - a patch naming one key the schema does not
declare, or one value that does not fit, changes none of them, because
half an applied patch is a state the package never asked for. A patch
leaves alone every key it does not name.

The schema is read from the installed manifest each time, so an update
that changes it changes what the settings are from that moment. A value
the new schema no longer takes reads as its default, and a key it no
longer declares is gone. Removing a package removes its settings.

### The events a package reads

forgectrl publishes the machine's edges as a stream and caps the streams,
because each one holds a thread of the daemon for hours
([The event stream](forgectrl.md#the-event-stream)). The host takes **one**
subscription, in the slot forgectrl keeps for it, and every package reads
from the ring it fills: a machine with ten packages still costs forgectrl one
stream. The host holds that subscription only while some running service
holds `events`, because forgectrl's sampler sleeps when nobody listens.

A package reads the ring with `POST /v0/events`, which is a poll and not a
stream. It says the sequence number it has and is answered with what came
after it. It is a `POST` because the request reader above refuses a query
string on purpose and a poll needs its numbers; the body carries them
instead.

| The body | Asks for |
|---|---|
| `{}` or `{"wait": s}` | Where the present is: the answer is `next` at the head, no events. A package that does not want the past starts here |
| `{"since": n}` | What came after `n`, at once |
| `{"since": n, "wait": s}` | The same, but when `n` is the head the answer waits up to `s` seconds (at most 30) for an event, and comes back with an empty list if none comes |

`since: 0` is the beginning of what the host still holds, which is a
different question from asking where the present is: a package that started
before the first event stands at 0, and it has to be able to be told of the
events it was there for. A `since` past the head is a feed that started over
under the reader (the host was restarted): the answer comes at once with
`next` back at the head, and a reader that compares the two sees the rewind.

The host puts events of its own into the same feed, named `ext.`:

| Event | Data | When |
|---|---|---|
| `ext.will_freeze` | | The armed window opens. A service with `job_time.run` reads it at once; a frozen one reads it when it thaws |
| `ext.thawed` | | The armed window closes |
| `ext.shutdown` | `reason` | Every service is about to be stopped: extensions off, safe mode, or the host stopping. The services are stopped one second later, so that each can read it; the holds do not wait for that second |

At most 32 events come back at a time and the rest waits for the next call.
The host holds the last 64; a reader that falls a whole ring behind is told
how many it lost in `dropped` and handed the oldest still held, never a stale
event as if it were new. `connected` says whether the host has the machine's
stream at that moment.

Each event's `data` is forgectrl's own JSON, passed on as it was written,
within what the ring holds: a name is kept to 31 bytes and `data` to 223.
Neither is the binding limit, because forgectrl writes a whole event into
256 bytes before it leaves the daemon, so nothing it publishes reaches
either. Should one ever be cut, what no longer reads as JSON is passed on
as a **string** rather than dropped, so that one odd event never costs a
package the rest of them.

## The command line

`forgeext` answers every command with one JSON object and exits 0 when
`"ok"` is true. A command it does not know, or one missing an argument, is
the exception: that is a usage error, printed as plain text on standard
error with exit 2. `key-add <name> -` reads the key from standard input.
`forgeext --help` prints the whole of it, the global options (`--root`,
`--fwup`, `--holds-dir`, `--official-key`, `--index-key`, `--firmware-key`,
`--nft`, `--budget-mib`, `--core-version`, `--no-reserve`) and `run`'s own
included.

| Command | Does |
|---|---|
| `inspect <file.ffx>` | Everything an install checks short of consent and grants, with nothing left behind: the tier, the manifest, what needs a grant, what is new against the installed version, whether it is a downgrade |
| `install <file.ffx> [--grant <capability>]... [--consent-community] [--consent-unverified] [--digest <hex>]` | Installs, or refuses in words; with `--digest`, only the archive whose digest that is |
| `list` | What is installed, with what the kept index says was withdrawn of each |
| `check [<id>]` | The integrity check |
| `remove <id> [--keep-data]` | Removes the package and, unless told otherwise, its data |
| `wipe` | Every package, everything under `data/` and `settings/`, and the owner's keys: [a change of owner](#a-change-of-owner), and nothing an operator reaches |
| `enable <id>`, `disable <id>` | The operator's switch for one package. Disabled, it keeps its files, its data, its grants, and its account, and its service and its hold are gone; enabling it also lets it out of quarantine |
| `hold <id> required\|advisory` | What the package's hold does when the package cannot speak for itself: stand, or drop |
| `dest <id> add\|remove <host>:<port>` | A destination the operator names for a package that asks for them, or takes away ([The operator's destinations](#the-operators-destinations)) |
| `keys`, `key-add <name> <file.pub>`, `key-remove <name>` | The owner's keys, at most 32. `key-add` parses the file as an Ed25519 public key before it is written, and refuses a 33rd key |
| `ui <id>` | The package's own page, as a JSON string ([A package's own page](#a-packages-own-page)) |
| `settings <id> [<json>]` | The package's own settings and their schema; with a patch, applied whole or not at all ([A package's own settings](#a-packages-own-settings)) |
| `call <id> GET\|POST <path> [<json>] [--call-dir <dir>] [--cg-parent <dir>]` | One call from the package's page to its own service; `status` and `body`, the service's answer ([A page and its own service](#a-page-and-its-own-service)) |
| `wizard <id> state\|start\|answer\|abort [<json>]` | One step of the package's check on the Setup page, to its service: its status and body ([A package's check on the Setup page](#a-packages-check-on-the-setup-page)) |
| `mcode <n> [<json>]` | `M<n>` of a job, with its words (an object of `P`, `Q`, and `R`), to the service that answers it: its status and body ([A package's M-code](#a-packages-m-code)) |
| `index-verify <file.ffi>` | Verifies the [signed index](#the-signed-index) and keeps it in place of the last, never one older than it; `version` and the number of `packages` |
| `index` | The index this host keeps, judged against this firmware (`usable` and `why` for each version, `offer` for each package), or `null`; and `core_version` and `core_checked` |
| `caps` | The capability list and the API version |
| `net-check` | Whether the image's deny table is loaded |
| `net-allow <uid> [--listen <port>] [--dns] [<host>:<port>]...` | A service's chain in the deny table, as the host installs it when a service starts |
| `net-revoke <uid>` | Takes that chain away again |
| `run` | The extension host, above |
