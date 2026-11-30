---
title: Release flow
---

# Release flow

The build is reproducible only when the recipe pins, the layer branches, and
the kas configuration move in the correct order. This page gives that order,
and then the release pipeline.

## Each source repository is pinned

Each recipe gets its component from GitHub at an exact `SRCREV`. There is no
`AUTOREV` anywhere. The `SRCREV` of a component, and the `PV` that moves with
it, are in `<recipe>-pin.inc` next to the recipe. Nothing else goes in that
file.

| Pin file | Layer |
|---|---|
| `recipes-forgefirm/forgectrl/forgectrl-pin.inc` | `meta-forgefirm` |
| `recipes-forgefirm/forgeext/forgeext-pin.inc` | `meta-forgefirm` |
| `recipes-forgefirm/grblhal-glowforge/grblhal-glowforge-pin.inc` | `meta-forgefirm` |
| `recipes-forgefirm/forgefirm-app/forgefirm-app-pin.inc` | `meta-forgefirm` |
| `recipes-kernel/kernel-modules/kernel-module-glowforge-pin.inc` | `meta-glowforge-bsp` |
| `recipes-devtools/python/python3-gfhardware-pin.inc` | `meta-glowforge-bsp` |
| `recipes-devtools/python/python3-gfutilities-pin.inc` | `meta-openglow-core` |

The image manifest keeps `*-pin.inc` out of the layer content hash, and the
build stops on a pin file that assigns anything but `SRCREV` and `PV`. Thus a
pin bump changes the acceptance fingerprint of that component only. It makes
the acceptance tests that cover the component necessary again, not the full
bench. A pin in a recipe body also builds, but it counts as a platform
change and makes a full acceptance campaign necessary
([Acceptance](acceptance.md)).

## The push order

When a source repository changes:

1. Push the source repository.
2. Bump its pin. BSP components are pinned in `meta-openglow`. ForgeFIRM
   components are pinned in `meta-forgefirm`.
3. Run `bitbake -c fetch <recipe>` to make sure that the pin resolves.

These couplings cross the repositories:

- The CI of `grblHAL-glowforge` gets the laser harnesses from `forgefirm` at
  the head of `master` (of `next` in a run on `next`), unpinned. Push a
  harness change to `forgefirm` before the driver change that needs it. A
  rerun of an old driver commit runs the harnesses of the day, not those of
  its own time.
- The CI of `forgectrl` gets the image's `rsyslog.conf` and the ulfius
  recipe, with its revision and its patches, from `forgefirm` at the head of
  `master`, unpinned. Push a change to either one to `forgefirm` before the
  `forgectrl` change that needs it. A rerun of an old `forgectrl` commit
  takes the files of the day, not those of its own time, and a `forgectrl`
  run that goes red after a `forgefirm` push with no `forgectrl` change is
  read as `forgefirm`'s.
- The CI of `forgeext` gets the image's rule file, `ffx.nft`, from
  `forgefirm` at the head of `master`, unpinned. Push a rule-file change to
  `forgefirm` before the `forgeext` change that matches it.
- The CIs of `forgectrl` and `forgeext` build `holds_wire_test` from each
  other ([Continuous integration](testing.md#continuous-integration)): a
  change to the hold-file wire that needs both sides fails the CI of
  whichever is pushed first. Push the two together. The `forgetest-ci`
  workflow of `forgefirm` builds it from the two pins: bump them together.
- The CI of `kernel-module-glowforge` cross-builds the module against the
  BSP from `meta-openglow` at the head of `scarthgap` (of `next` in a run on
  `next`), unpinned. Push `meta-openglow` before a module change that needs
  a BSP change. The kernel under it is the revision the image builds: it
  reads the meta-freescale commit from `forgefirm`'s kas lock at the head
  of `master` (of `next` on `next`), and the linux-fslc revision from that
  commit's `linux-fslc_6.12.bb`. A BSP patch that does not apply as written
  to that revision fails it, as it fails the image build.
- The CI of `python3-gfhardware` runs its tests against
  `Glowforge-Utilities`
  ([Continuous integration](testing.md#continuous-integration)), and the CI
  of `Glowforge-Utilities` runs the `python3-gfhardware` suite against
  itself; each takes the other's `next` on `next` and its default branch
  elsewhere. The pinned job of `python3-gfhardware` runs its tests against
  the revision `meta-openglow` pins: the pin on its `next` on `next`, and on
  `scarthgap` elsewhere. The suite stands in for most of the
  library, so these jobs see a mismatched pair only where a case uses the
  real library: among those, the case that binds the client's call to
  `fetch_motion`. A change
  that needs both repositories is made so that one side still works with the
  other's current head: a new interface is added before its caller, and an
  old one is removed only after the caller's pin has moved. Push that side
  and move its pin, then push the other side and move its pin. The
  `python3-gfhardware` pin (`meta-openglow`'s `python3-gfhardware-pin.inc`)
  moves together with `forgefirm`'s `forgefirm-app-pin.inc`, because
  forgetest-ci holds the two equal; `python3-gfutilities-pin.inc` moves on
  its own. The release merge takes the same order. Where a change cannot be
  split that way, every job that pairs the new side with the other's old
  one is red until the other side's push and its pin have landed, and green
  again only when it runs again.
- The `forgetest-ci` workflow of `forgefirm` reads the BSP recipes and their
  pins from `meta-openglow` at the commit the kas lock names, the BSP the
  build takes, for the tree manifest that the coverage lint reads. A BSP pin
  bump reaches the lint with the lock change that takes it. Its unit tests
  run two of the layer's build checks on that commit too, the kernel
  fragment's landing check and the `wlconf` recipe's `do_compile`: a change
  to either reaches them with the lock change that takes it, and a lock
  that names a layer without them fails them.
- The `catalog-ci` workflow of `forgefirm` and the check of
  `forgefirm-extensions-catalog` each compare the extension key, the index
  key and the catalog's address with the other repository at the head of its default
  branch ([Continuous integration](testing.md#continuous-integration)). A
  change to either fails the CI of whichever is pushed first. Push the two
  together. The release's host-test gate does not require `catalog-ci`, so
  a release that changes either side is made before the catalog's `main`
  moves; run `catalog-ci` again after it moves.
- The CI of each OpenGlow extension package runs the shared workflow and
  the kit of `forgeext` at the head of `main`
  ([A repository for your package](extensions.md#a-repository-for-your-package)).
  Push a kit change to `forgeext` before the package change that needs it.
- The page of the acceptance tool shares its theme and its vendored
  Bootstrap with the panel of forgectrl, byte for byte. Land a UI change in
  forgectrl first. Push it and pin it. Only then does the `forgefirm` CI
  check pass.

**This site joins the push order.** A change that adds, removes or renames an
interface, or corrects a measured fact, carries a documentation commit (the
currency rule, on [Contribute](contributing.md)). Push `forgefirm-docs` with
the change it documents, not later: the interface lint checks the site against
the revisions it declares, and the release pipeline tags the site with the
release.

`meta-openglow` is on its `scarthgap` branch (the Yocto layer convention).
The kas configuration builds it from GitHub at the commit the lockfile
names, so that commit is the pin of the BSP layers: a `meta-openglow` change
is pushed to `scarthgap`, and its commit then goes into the lockfile, as a
pin bump goes into its `-pin.inc` (step 2 of the push order). BSP work
builds from the
local sibling checkout through the configuration's commented development
form ([Build](building.md#get-the-sources)), switched back before the
commit. The lockfile locks the upstream layers (poky, meta-openembedded,
meta-freescale, meta-freescale-distro) and `meta-openglow`. It is
committed. Refresh it only when you decide to.

## At release time

1. Merge the firmware repositories' `next` into their release branches,
   build the images from `master`, and run the campaign on the pins-only dev
   image of that build, as built: no PASS earned on a local-source, dirty,
   hot-deployed, or debug-kernel build counts
   ([Acceptance](acceptance.md#campaigns)). The kas lock names the
   `meta-openglow` commit of the merge, set by hand: `kas lock --update`
   moves every locked layer, and a refresh after the merge would change what
   was built. The pipeline's release-branch check refuses the commented
   local-sibling form of `meta-openglow` and a lock commit off `scarthgap`.
2. On `master`, set `FORGEFIRM_RELEASE` in
   `meta-forgefirm/recipes-forgefirm/images/forgefirm-release.inc` to the
   version being cut, and commit it. That file holds the number and nothing
   else, and the manifest leaves it out of the layer content hash, so the
   bump is not a platform change and does not invalidate the campaign
   ([Acceptance](acceptance.md#domain-fingerprints-and-inheritance)).
3. Export the acceptance artifact on the bench and commit it as
   `releases/v<version>/acceptance.json` and `acceptance.md`, with the bench
   key's and the sums key's lines of `releases/allowed_signers` when they
   are new ([Acceptance](acceptance.md#run-a-campaign)). The draft release
   notes go in the same directory, as `releases/v<version>/notes.md`, and
   are approved before the release commit, and so before the tag, any push,
   and `gh release create`: the staging run stages the notes of the commit
   it builds, bound by their hash, and the sign step refuses an edit to
   them. There is one directory for each release. One commit with step 2 is
   fine: none of these files is in a fingerprint.
4. Push `master`, and wait for its `forgetest-ci` run to pass: the
   pipeline's host-test gate requires that run, at the commit it builds.
5. Tag `forgefirm` with `v<version>` on HEAD, locally, on the build host;
   the sign step prints the push. A sign step on another machine needs the
   tag in its own checkout, fetched from the build host's. The release version belongs to ForgeFIRM alone: the components
   (`forgectrl`, `forgeext`, `grblHAL-glowforge`, `kernel-module-glowforge`,
   `python3-gfhardware`, `Glowforge-Utilities`) and the BSP layers keep their
   own version lines, and the pins record the revision of each that the
   release uses.
6. Make this site's `next` current for the release (the currency rule, on
   [Contribute](contributing.md)), and run its three checks: `zensical
   build`, `python scripts/check-style.py` and
   `python scripts/check-interfaces.py` ([This site](docs.md)). It stays
   local, and is pushed after the release is published. The pipeline tags it
   ([below](#the-documentation-tag)).
7. Run the pipeline ([below](#the-pipeline-scriptsreleasesh)):
   `bash scripts/release.sh <version> --publish` on the build host, then
   `scripts/release-sign.sh <version>` with the private keys, then
   publication. Every Yocto build, the release included, runs on the build
   host ([Build](building.md)); nothing builds the images on a hosted runner.

### The documentation tag

Firmware on a machine needs the documentation that agrees with it, so
`forgefirm-docs` carries **the same tag as the release**. The pipeline makes
that tag itself, from the checkout `FORGEFIRM_DOCS_DIR` names (by default the
sibling one), and the sign step prints the command that pushes it.

The documentation of a release is this site's `next`, which stays local
until the release is published and is then merged into `main` by
fast-forward. So the tag names `next`: before the build, the staging run
requires the checkout to be clean and on `next`, `main` on GitHub to be an
ancestor of it (so that `main` can fast-forward to it), and a tag
`v<version>` that an earlier run made to name it. The tag is made once every
gate has passed and pushed **with** the release, never before it: a
documentation tag for a release that never shipped is worse than no tag.
`FORGEFIRM_DOCS_SKIP=1` releases without one, loudly, and is never the
default.

## The pipeline: `scripts/release.sh`

A release is made in three steps. No step but the second reads a private
key.

```
release.sh <version> [--publish]   the staging run, on the Yocto build host:
                                   gates, build, the rootfs gates, and the
                                   unsigned release staged for signing
release-sign.sh <version>          the sign step, with the private keys at
                                   hand: checks what it signs, signs, and
                                   prints the publish commands
release.sh --dev                   build and pack a dev-signed .fw for the
                                   upload path of the panel; no staging
```

The third step is publication: the owner pushes the release tag and the
documentation tag and runs the `gh release create` command that the sign
step printed. The release notes it publishes were approved before the
release commit ([At release time](#at-release-time), step 3).

**The keys live off the build host, except while the sign step runs.** The
release key, the dev key, and the sums key are kept on removable media (or
on another machine) and are read by the sign step alone, never by the
staging run, which runs the build and the third-party code it fetches. The
staging run checks the public halves it needs from the tree: the release key
the image trusts and the key the installer embeds. The sign step runs where
the keys are: on the build host with the media attached, or on another
machine that holds the staging directory and a clean `forgefirm` checkout of
the commit the staging run built, with `fwup`, `ssh-keygen` and `debugfs`.
Both tags are made on the build host: the release tag before the staging
run, and the documentation tag by it. On another machine, the `forgefirm`
checkout carries the release tag, and for a run with `--publish` a
`forgefirm-docs` checkout beside it (or at `FORGEFIRM_DOCS_DIR`) carries the
documentation tag, each fetched from the build host's checkout. The sign
step prints the tag pushes for the checkouts it ran with.

| Variable | Step | Meaning |
|---|---|---|
| `RELEASE_STAGING_DIR` | both | The directory for the staged release assets. Default: `<repo>/release-staging`. |
| `FORGEFIRM_ACCEPTANCE_SKIP` | staging | `1` bypasses the acceptance gate. The script prints a loud warning, attaches `NO-ACCEPTANCE.txt` in place of the acceptance artifact, and marks the release a prerelease, and the sign step signs `forgefirm.fw` with the dev key, which no machine trusts, so it installs only on a press of the machine's button made for it. `--publish` refuses it. Never the default. |
| `FORGEFIRM_SOURCE_SKIP` | staging | `1` builds the release without the source bundle. The licenses of the software in the image make source necessary, so this is never the default, and `--publish` refuses it. |
| `FORGEFIRM_DOCS_DIR` | both | The `forgefirm-docs` checkout: the staging run tags it with this release, and the sign step checks that tag. Default: the sibling checkout. |
| `FORGEFIRM_DOCS_SKIP` | staging | `1` releases without tagging the documentation. Never the default. |
| `FORGEFIRM_SIGNING_KEY` | sign | The release private key (fwup's format, its public half beside it as `.pub`). Required for a release whose acceptance gate ran, with no default, so that the key choice is always deliberate. |
| `FORGEFIRM_DEV_KEY` | sign, and `--dev` | The private key that signs the dev archive: the `forgefirm-dev.fw` of a release, and the archive of `--dev` mode. Required for both. Both refuse it when it is the release key. |
| `FORGEFIRM_SUMS_KEY` | sign | The sums private key, an OpenSSH Ed25519 key. It signs `sha256sums.txt`. Its public half must be the `forgefirm-sums` line of `releases/allowed_signers`. |
| `FWUP` | sign, and `--dev` | The host `fwup` for the pack step. Default: `fwup` on `PATH`. |
| `FWUP_COMPAT` | sign | A factory-era fwup 0.14.2 binary. Required: the sign step verifies `forgefirm.fw` with it (raw-format key), which replicates the factory-compatibility guarantee. |
| `FWUP_COMPAT_SKIP` | sign | `1` signs without the factory-era verification. The release then carries `NO-FACTORY-CHECK.txt` and is marked a prerelease. Never the default. |

A skip variable takes the value `1` and no other: any other value, `0`
included, stops the script.

**The staging run** runs its gates, builds both images, copies each root
filesystem into the stage and records its SHA-256, runs the rootfs gates on
those copies, stages the assets, tags the documentation, and writes the
sign request (`SIGN-REQUEST`: the commit it built, the documentation commit
it tagged, the hash of the artifact the gate accepted, the hash of each
rootfs copy and of every staged file, what to sign and to publish), under a
temporary name renamed into place. The assets are made in
`<staging>/v<version>.tmp`. What an earlier run staged for the version is
removed before the build, and a run that a gate stops leaves nothing staged.
The release notes are the `releases/v<version>/notes.md` of the commit
built, approved before the release commit, when the release carries that
file (staged beside the assets and bound by its hash, not uploaded as one);
otherwise GitHub generates them.

**The sign step** reads no key before it has checked the request against
its own checkouts. Its checkout must be clean as the staging run's must be
(no untracked file that only a local exclude hides and no edit the index
ignores where the release reads) and at the request's commit, and the tag
`v<version>` must name that commit (for a run with `--publish`, and
whenever the tag exists). For a run with `--publish` that tagged the
documentation, the documentation tag `v<version>` must name the commit the
staging run checked and tagged. Every rootfs copy and every staged file the
request lists (the SD card images, the acceptance files, the source bundle,
the notes) must have the hash the request records, and every asset to
publish must be one of them. For a release whose gate ran, the committed
artifact must be the one the staging run's gate accepted, and
`scripts/acceptance-gate.py`, run again in the sign step with its checkout's
catalog and allowed signers on the staged rootfs's manifest, must authorize
the build: a request that says the gate ran, and that the gate does not
confirm, is refused, and a request the staging run never writes (the gate
skipped, with `--publish`) is refused. The hashes catch a stage that changed
or went stale between the two steps; what binds the release key is the
gate's verdict, made in the step that holds the key. A build host that runs
code of its own can still hand the sign step a build of its own making:
keeping the key off that host protects the key, not the build.

Then the sign step packs and signs `forgefirm.fw` and `forgefirm-dev.fw`
(`scripts/mkfw.sh`, which checks each signature with the public half before
the archive reaches its place), verifies `forgefirm.fw` with fwup 0.14.2,
stages the dev key's public half as `forgefirm-dev.pub`, writes
`sha256sums.txt` over every asset and signs it (`sha256sums.txt.sig`, with
`ssh-keygen -Y sign` in the namespace `forgefirm-sums`), and renames the
stage to `<staging>/v<version>` without the copies and the request. It
prints the publish commands only for a staging run that ran with
`--publish`, and so passed the publish gates.

The staging run's gates:

- **The version.** `<version>` must be a version (`a.b.c`), since it names
  directories the run empties and a tag. While the `forgefirm` README says
  ForgeFIRM is in beta, it must also be a beta number (0.0.x).
- **The installer key.** The public key in the installer must be the release
  key the image trusts
  (`meta-forgefirm/recipes-forgefirm/forgefirm-keys/files/forgefirm-release.pub`).
  Keys are compared as their decoded 32 bytes, not as text, and a file that
  does not hold such a key stops the script.
- **The repository state.** The build tree must be a clean git checkout: a
  dirty tree, and a tree that is not a git checkout, stop the script. Where
  the release reads (`meta-forgefirm/`, `kas/`, `forgetest/`, `scripts/`,
  and `releases/`, whose artifact and allowed signers the gate reads) so
  does an untracked file that only a local exclude (`.git/info/exclude`, a
  global excludes file) hides, since bitbake reads every file its globs
  match, and so does a tracked file marked skip-worktree or
  assume-unchanged, whose edits `git status` does not report. A tool's
  output elsewhere in the checkout, hidden the same way, is read by nothing
  and stops nothing. A HEAD commit that is not its upstream's (a commit not
  pushed, an empty one included) stops it too, with or without `--publish`:
  the release-branch check and the host-test gate refuse one anyway, so a
  release is built from a pushed commit. With `--publish` the tag
  `v<version>` must also exist in the build tree and name HEAD: the release
  is attached to that tag, and `gh release create` runs with
  `--verify-tag`, so it makes no tag of its own. All of it is checked again
  after the build, and once more before the sign request is written: a
  commit, a moved tag or an edit made while the build or the gates ran
  stops the script, and the request names the commit built.
- **The release branches.** `scripts/release-branch-check.py`, with every
  check, at HEAD: HEAD is on `forgefirm`'s `master` on GitHub, each component
  pin and the core commit the driver's gitlink names is on its repository's
  release branch, the kas lock's `meta-openglow` commit is on `scarthgap`,
  and the recipes and the kas configuration name those branches. It runs
  before the tag is pushed, so a release that would build from anything else
  never has a tag on GitHub.
- **The documentation.** Clean, on `next`, which `main` on GitHub can
  fast-forward to ([The documentation tag](#the-documentation-tag)).
- **The build's inputs.** The build configuration is the kas files and
  nothing else: a `build/conf/site.conf` or `build/conf/auto.conf`, which
  bitbake reads and no manifest records, stops the script. Every repository
  that `kas dump` names, this one aside, must come from its `url` at a
  commit the lock file names: a repository with no `url` (the commented
  local-sibling form of `meta-openglow`) stops it. `debug-tweaks` anywhere
  in the resolved configuration stops it: it belongs to the dev image's
  recipe alone. The dump is read whole, after its exit status is checked.
- **Built from its pins.** After the build, the manifest of each rootfs
  must record no component built from a local checkout or from a working
  tree that differs from its commit, no layer checkout and no kas
  configuration that differs from its commit, and no debug kernel
  ([Acceptance](acceptance.md#campaigns)). The manifest records those
  states when an image is made, and committing a change unchanged moves no
  task signature, so the release build removes the two images' and the
  acceptance tool's shared state first (`bitbake -c cleansstate
  forgefirm-image forgefirm-image-dev forgetest`) and makes them again
  from the checkout as it stands.
- **The version contract.** `<version>` must equal `FORGEFIRM_RELEASE` in
  `forgefirm-release.inc`, `/etc/forgefirm-version` in the built rootfs
  (`v<version>`), the `.fw` meta-version, and the release tag `v<version>`.
- **The rootfs size**, against the 200 MiB slot, for the release rootfs and
  the dev rootfs: a warning at 170 MiB, a failure at 195 MiB.
- **One build.** The dev rootfs is found through the dev image's own deploy
  link, never by a name derived from the release rootfs, and it must be the
  build of the release rootfs: the two manifests
  (`/etc/forgefirm-manifest.json`) must have the same identity, which is
  every component at its revision with its files, the dev image's own
  components left out, plus the platform. A dev rootfs that an earlier
  build of other sources left, or a rootfs with no manifest, stops the
  script.
- **The release rootfs as built.** Read from the staged copy of the release
  ext4 itself, whatever the build configuration said: the root policy, the
  read-only root, the sshd host keys on `/data`, nothing of the dev image's
  (no dev marker, no `forgetest`, sshd refusing root and an empty password),
  and a dev image whose Python modules beyond the release image's are only
  the ones `forgetest` declares
  ([Image and BSP](../technical/forgefirm/image-and-bsp.md#the-image-check)).
- **The acceptance gate.** `scripts/acceptance-gate.py` checks the bench
  key's signature and computes the fingerprint of each catalog test again,
  from the manifest in the release rootfs. The recorded PASS in the
  committed artifact must agree ([Acceptance](acceptance.md#the-gate)).
- **The host tests.** `scripts/host-test-gate.py` runs the coverage lint on
  the release rootfs's manifest, with the workflows read at the commits the
  release pins, and requires the newest run of each workflow that a
  `HOST_TESTED` row names, at the commit the release pins for its
  repository, to have concluded success, as `gh api` reports it, and so
  forgefirm's `forgetest-ci` at HEAD. GitHub runs a workflow for a pushed
  commit only, so a pin on a commit that was never a branch's head has no
  run and is refused. The staging run needs the network and an
  authenticated `gh`.
- **The source bundle.** Each recipe of the image whose license makes
  source necessary must have its source in the bundle (see below). The
  deploy directory's `sources/` is emptied before the build, with the
  stamps and shared-state manifests that record its archives as deployed,
  so the build deploys every archive again, and only an archive of the
  recipe's own version answers for it.

A problem in a gate stops the script, and leaves nothing staged. The sign
step's own checks, the first four before it reads any key:

- **The commit.** Its clean checkout is at the request's commit, and the tag
  names it. With `--publish`, the documentation tag names the documentation
  the staging run tagged.
- **The staged files.** Each rootfs copy and each staged file has the
  SHA-256 the staging run recorded, and every asset to publish is one of
  them.
- **The request.** It is one the staging run writes: the gate skipped never
  with `--publish`.
- **The acceptance gate, again.** For a gated release, the committed
  artifact is the one the staging run's gate accepted, and the gate,
  run here, authorizes the staged rootfs.
- **The signing key.** Its public half must be the release key the image
  trusts: a machine verifies an update against the key its own image
  carries.
- **The dev key.** It must not be the release key. `--dev` mode refuses it
  the same way.
- **The sums key.** Its public half must be the `forgefirm-sums` line of
  `releases/allowed_signers`.
- **The factory-era verification.** `forgefirm.fw` must verify with fwup
  0.14.2, against the key it was signed with.

A check that stops the sign step before it signs leaves the stage as it
was; one that stops it after leaves the signed archives in
`<staging>/v<version>.tmp` and nothing in `<staging>/v<version>`.

The installer and the update manager of the panel download the assets by
these exact names:

```
forgefirm.fw
sha256sums.txt
forgefirm-image-glowforge.rootfs.wic.gz
acceptance.json
acceptance.md
```

The release carries five assets more. They are for a person, and no
machine downloads them:

```
sha256sums.txt.sig
forgefirm-source-v<version>.tar.gz
forgefirm-dev.fw
forgefirm-image-dev-glowforge.rootfs.wic.gz
forgefirm-dev.pub
```

`sha256sums.txt.sig` is the sums key's signature of `sha256sums.txt`, which
a person checks before writing an SD card image
([Recovery](../install/recovery.md#check-a-downloaded-image)). The last
three are the dev image of the release, the archive for a slot and the image
for an SD card, and the dev key's public half, which checks the dev
archive's signature. The SD card image carries a data partition of the
card's own: booted from the card, the machine keeps its settings, extensions,
and logs there, starting from a finished setup, while the archive for a slot
keeps the eMMC's `/data` ([The bench](bench.md#the-sd-card)).
`forgefirm-dev.fw` is signed with the dev key,
which no machine trusts, so the control panel installs it only with the
machine button pressed for it. The dev image lets root log in over SSH with no
password and takes changes with the panel token alone, and its pages carry
a red DEVELOPMENT IMAGE bar
([The control panel](../usage/control-panel.md#the-page)).

The pipeline adds nothing about the dev image to the release body, because
every machine's update notice shows that body. Instead the three dev assets
carry a label on the release page, after the file name:
`development only: root SSH open, not release-signed (docs.forgefirm.org/developers/bench)`.

`sha256sums.txt` covers every other asset, the source bundle and the three
dev assets included. With the acceptance gate skipped, `NO-ACCEPTANCE.txt`
takes the place of the two acceptance files, `forgefirm.fw` carries the dev
signature, and the release is a prerelease; with the factory-era
verification skipped, `NO-FACTORY-CHECK.txt` is added and the release is a
prerelease.

## The source bundle

A release publishes the source of the software in the images that it
publishes, the release image and the dev image. The
release build merges the overlay `kas/source-bundle.yml`, which turns on
the Yocto archiver. The build then writes the source of each recipe beside
the image, at `build/tmp/deploy/sources/`. The overlay adds tasks only. It
adds no file to the root filesystem and changes no component, so the image
manifest and thus the acceptance result are the same with the overlay and
without it ([Acceptance](acceptance.md)).

The overlay archives the upstream source as upstream publishes it
(`ARCHIVER_MODE[src] = "original"`), the patches that the recipe applies
with the `series` file that gives their order, and the recipe with its
includes. A recipe that gets its source from git is archived as a tar of
the checkout at the pinned revision. `COPYLEFT_LICENSE_INCLUDE` in the
overlay holds the license families that make source necessary, and
`COPYLEFT_PN_INCLUDE` names the ForgeFIRM components that are MIT and
travel with the release too, `forgeext` and the dev image's `forgetest`
among them. The layer's boot-time recipes it leaves out
(`forgefirm-sandbox`, `forgefirm-inbound`, `forgefirm-data`,
`forgefirm-persist`, `forgefirm-hostname`) reach the bundle in the layer
copy under `metadata/`.

`scripts/source-bundle.py` packs the bundle:

```
forgefirm-source-v<version>.tar.gz
  README.md                       what the archive holds, and how to build again
  SOURCES.txt, MANIFEST.json      each recipe of the images with its archive
  sources/                        the source of each recipe
  licenses/                       the license manifests of both images, and
                                  the license texts
  metadata/                       the kas configuration, the layer revisions,
                                  the ForgeFIRM layers, the image manifests
  sha256sums.txt                  the checksum of every file above
```

The ForgeFIRM layers in `metadata/` are `meta-forgefirm` and the two BSP
layers, taken from the `meta-openglow` checkout that the kas configuration
names: the pinned clone `layers/meta-openglow` for a release, the sibling
checkout in the development form. The layer revisions record that
checkout's revision, so the bundle describes the BSP that built the
binaries.

What the bundle must hold comes from the images, not from a list in the
script: the two license manifests that the build writes for each image,
`license.manifest` (each package of the root filesystem) and
`image_license.manifest` (the kernel, the device tree and the boot
loader). Each recipe in them whose license is in the include list must have
an archive. A recipe with no archive stops the release, so a package cannot
reach a machine with its source left behind. The script names the recipe
and its license when it stops.

The bundle stays under the 2 GiB limit of a release asset of GitHub. The
script warns at 1.5 GiB and stops at 2 GiB.

To pack a bundle outside the release pipeline, run the pass and the packer
by hand:

```
cd forgefirm
python3 scripts/source-bundle.py <version> --build
```

The maintainer keeps the production release key on removable media, off the
build host except while the sign step runs, and only the sign step reads it. The installer embeds its
public key. Thus releases are signed with that key only. The
archive format is compatible in both directions. An archive from a modern
fwup applies with the factory-era 0.14.2. A modern fwup verifies and applies
the `.fw` of the factory. `scripts/mkfw.sh` is the packer that
`release.sh` calls. The format and the invariants of the update system are
in
[Install and update](../technical/forgefirm/install-and-update.md).

## The documentation

This site has no versions until the first production release. After that
release, `main` publishes as `dev`. A release tag publishes `vX.Y` and moves
the `latest` alias. The URL layout (`/latest/`, `/dev/`, `/vX.Y/`) is fixed
now, so that the links you write today stay valid ([This site](docs.md)).
