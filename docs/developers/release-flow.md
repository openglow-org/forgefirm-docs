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
  the head of `master`, unpinned. Push a harness change to `forgefirm` before
  the driver change that needs it.
- The CI of `forgectrl` gets the image's `rsyslog.conf` and the ulfius
  recipe, with its revision and its patches, from `forgefirm` at the head of
  `master`, unpinned. Push a change to either one to `forgefirm` before the
  `forgectrl` change that needs it.
- The CI of `forgeext` gets the image's rule file, `ffx.nft`, from
  `forgefirm` at the head of `master`, unpinned. Push a rule-file change to
  `forgefirm` before the `forgeext` change that matches it.
- The CIs of `forgectrl` and `forgeext` build `holds_wire_test` from each
  other ([Continuous integration](testing.md#continuous-integration)): a
  change to the hold-file wire that needs both sides fails the CI of
  whichever is pushed first. Push the two together.
- The CI of `kernel-module-glowforge` cross-builds the module against the
  BSP from `meta-openglow` at the head of `scarthgap`, unpinned. Push
  `meta-openglow` before a module change that needs a BSP change.
- The CI of `python3-gfhardware` runs its tests against
  `Glowforge-Utilities`
  ([Continuous integration](testing.md#continuous-integration)). Push a
  `Glowforge-Utilities` change before the `python3-gfhardware` change that
  needs it.
- The `forgetest-ci` workflow of `forgefirm` reads the BSP recipes and their
  pins from `meta-openglow` at the head of `scarthgap`, unpinned, for the
  tree manifest that the coverage lint reads. Push a BSP pin bump to
  `meta-openglow` before the `forgefirm` coverage change that needs it.
- The `forgetest-ci` workflow of `forgefirm` and the check of
  `forgefirm-extensions-catalog` each compare the extension key and the
  catalog's address with the other repository at the head of its default
  branch ([Continuous integration](testing.md#continuous-integration)). A
  change to either fails the CI of whichever is pushed first. Push the two
  together.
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

1. Set `FORGEFIRM_RELEASE` in
   `meta-forgefirm/recipes-forgefirm/images/forgefirm-release.inc` to the
   version being cut. That file holds the number and nothing else, and the
   manifest leaves it out of the layer content hash, so the bump is not a
   platform change and does not invalidate the campaign
   ([Acceptance](acceptance.md#domain-fingerprints-and-inheritance)). Set it whenever
   you like, before or after the campaign.
2. Check that `kas/forgefirm-glowforge.yml` takes `meta-openglow` from its
   pinned-remote block, as committed, and not from the commented
   local-sibling form, and that the lockfile names the `meta-openglow`
   commit the release builds. The pipeline refuses the local-sibling form,
   and a layer checkout that differs from its commit.
3. Refresh `kas lock`.
4. Tag `forgefirm` with `v<version>`. The release version belongs to ForgeFIRM
   alone: the components (`forgectrl`, `grblHAL-glowforge`,
   `kernel-module-glowforge`, `python3-gfhardware`, `Glowforge-Utilities`) and
   the BSP layers keep their own version lines, and the pins record the
   revision of each that the release uses. The pipeline tags `forgefirm-docs`
   itself (below).
5. Commit the acceptance artifact that the bench exported for this image, as
   `releases/v<version>/acceptance.json` and `acceptance.md`. There is one
   directory for each release. Its campaign runs on the pins-only dev image
   of this build, as built: no PASS earned on a local-source, dirty,
   hot-deployed, or debug-kernel build counts
   ([Acceptance](acceptance.md#campaigns)).
6. Make sure this site is current for the release and pushed (the currency
   rule, on [Contribute](contributing.md)). The pipeline tags it, and it
   refuses a documentation checkout with uncommitted changes.
7. Run the pipeline. Every Yocto build, the release included, runs on the
   build host ([Build](building.md)); nothing builds the images on a hosted
   runner.

### The documentation tag

Firmware on a machine needs the documentation that agrees with it, so
`forgefirm-docs` carries **the same tag as the release**. The pipeline makes
that tag itself, from the checkout `FORGEFIRM_DOCS_DIR` names (by default the
sibling one), and prints the command that pushes it.

The tag is made during the staging step and pushed **with** the release, never
before it: a documentation tag for a release that never shipped is worse than
no tag. `FORGEFIRM_DOCS_SKIP=1` releases without one, loudly, and is never the
default.

## The pipeline: `scripts/release.sh`

`release.sh` runs on the Yocto build host.

```
release.sh <version> [--publish]   the full release: gates, build, pack, sign,
                                   checksums, stage, and the publish command
release.sh --dev                   build and pack a dev-signed .fw for the
                                   upload path of the panel; no staging
```

| Variable | Meaning |
|---|---|
| `FWUP` | The host `fwup` for the pack step. Default: `fwup` on `PATH`. |
| `FWUP_COMPAT` | A factory-era fwup 0.14.2 binary. When set, the script verifies the packed archive with it (raw-format key). This replicates the factory-compatibility guarantee. |
| `FORGEFIRM_SIGNING_KEY` | The private key for release mode. Required, with no default, so that the key choice is always deliberate. |
| `FORGEFIRM_DEV_KEY` | The private key that signs the dev archive: the `forgefirm-dev.fw` of a release, and the archive of `--dev` mode. Required for both. Both modes refuse it when it is the release key (the dev key gate, below). |
| `RELEASE_STAGING_DIR` | The directory for the staged release assets. Default: `<repo>/release-staging`. |
| `FORGEFIRM_ACCEPTANCE_SKIP` | `1` bypasses the acceptance gate. The script prints a loud warning, attaches `NO-ACCEPTANCE.txt` in place of the acceptance artifact, and publishes the release as a prerelease. This is never the default. |
| `FORGEFIRM_SOURCE_SKIP` | `1` builds the release without the source bundle. The licenses of the software in the image make source necessary, so this is never the default. |
| `FORGEFIRM_DOCS_DIR` | The `forgefirm-docs` checkout to tag with this release. Default: the sibling checkout. |
| `FORGEFIRM_DOCS_SKIP` | `1` releases without tagging the documentation. Never the default. |

The script runs its gates, builds both images, packs and signs
`forgefirm.fw` and `forgefirm-dev.fw`, stages the assets with
`sha256sums.txt`, and prints the `gh release create` command. The assets
are made in `<staging>/v<version>.tmp` and renamed to `<staging>/v<version>`
only when every gate has passed. What an earlier run staged for the version
is removed before the build, once the key, repository, and version gates
have passed, so from there on the directory the publish command reads holds
the assets of this run or nothing. The release notes are
`releases/v<version>/notes.md` when the release carries that file (staged
beside the assets, not uploaded as one); otherwise GitHub generates them.
The gates:

- **The repository state.** The build tree must be a clean git checkout: a
  dirty tree stops the script. Where the build reads (`meta-forgefirm/`,
  `kas/`, `forgetest/`, `scripts/`) so does an untracked file that only a
  local exclude (`.git/info/exclude`, a global excludes file) hides, since
  bitbake reads every file its globs match, and so does a tracked file
  marked skip-worktree or assume-unchanged, whose edits `git status` does
  not report. A tool's output elsewhere in the checkout, hidden the same
  way, is read by nothing and stops nothing. With `--publish`, a HEAD commit that is not
  its upstream's (a commit not pushed, an empty one included) and a build
  tree that is not a git
  checkout (an rsynced copy) each stop it too, so a published release is
  built from the pushed commit its tag names. Staging without `--publish`
  only warns about either. With `--publish` the tag `v<version>` must also
  exist in the build tree and name HEAD: the release is attached to that
  tag, and `gh release create` runs with `--verify-tag`, so it makes no tag
  of its own.
- **The build's inputs.** The build configuration is the kas files and
  nothing else: a `build/conf/site.conf` or `build/conf/auto.conf`, which
  bitbake reads and no manifest records, stops the script. Every repository
  that `kas dump` names, this one aside, must come from its `url` at a
  commit the lock file names: a repository with no `url` (the commented
  local-sibling form of `meta-openglow`) stops it.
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
- **The release rootfs as built.** Read from the release ext4 itself,
  whatever the build configuration said: the root policy, the read-only
  root, the sshd host keys on `/data`, nothing of the dev image's (no dev
  marker, no `forgetest`, sshd refusing root and an empty password), and a
  dev image whose Python modules beyond the release image's are only the
  ones `forgetest` declares
  ([Image and BSP](../technical/forgefirm/image-and-bsp.md#the-image-check)).
- **The signing key.** Its public half must be the release key the image
  trusts
  (`meta-forgefirm/recipes-forgefirm/forgefirm-keys/files/forgefirm-release.pub`):
  a machine verifies an update against the key its own image carries. Keys
  are compared as their decoded 32 bytes, not as text, and a file that does
  not hold such a key stops the script.
- **The dev key.** The key that signs `forgefirm-dev.fw` must not be the
  release key. The script refuses a dev key whose public half is the
  in-tree release key every machine trusts
  (`meta-forgefirm/recipes-forgefirm/forgefirm-keys/files/forgefirm-release.pub`),
  in release mode and in `--dev` mode alike, and in release mode also one
  whose public half is the signing key's.
- **The installer key.** The public key in the installer must agree with the
  signing key.
- **The factory-era verification.** The packed archive must verify with
  fwup 0.14.2.
- **The acceptance gate.** `scripts/acceptance-gate.py` computes the
  fingerprint of each catalog test again, from the manifest in the release
  rootfs. The recorded PASS in the committed artifact must agree.
- **The source bundle.** Each recipe of the image whose license makes
  source necessary must have its source in the bundle (see below).
- **The documentation.** A `forgefirm-docs` checkout must exist and be
  clean. The pipeline tags it with the release version. A tag `v<version>`
  that the checkout already carries must name its HEAD; one that names
  another commit stops the script.

A problem in a gate stops the script. Three gates run after the two
archives are signed: the factory-era verification, whose input is the
signed archive, the source bundle, and the documentation. A gate that
stops the script there leaves the signed archives in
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

The release carries three assets more. They are for a person, and no
machine downloads them:

```
forgefirm-source-v<version>.tar.gz
forgefirm-dev.fw
forgefirm-image-dev-glowforge.rootfs.wic.gz
```

The last two are the dev image of the release, the archive for a slot and
the image for an SD card. The SD card image carries a data partition of the
card's own: booted from the card, the machine keeps its settings, extensions,
and logs there, starting from a finished setup, while the archive for a slot
keeps the eMMC's `/data` ([The bench](bench.md#the-sd-card)).
`forgefirm-dev.fw` is signed with the dev key,
which no machine trusts, so the control panel installs it only with the
machine button held. The dev image lets root log in over SSH with no
password and takes changes with the panel token alone, and its pages carry
a red DEVELOPMENT IMAGE bar
([The control panel](../usage/control-panel.md#the-page)).

The pipeline adds nothing about the dev image to the release body, because
every machine's update notice shows that body. Instead the two dev assets
carry a label on the release page, after the file name:
`development only: root SSH open, not release-signed (docs.forgefirm.org/developers/bench)`.

`sha256sums.txt` covers every other asset, the source bundle and the two dev
assets included. With the acceptance gate skipped, `NO-ACCEPTANCE.txt` takes
the place of the two acceptance files and the release is a prerelease.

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
`COPYLEFT_PN_INCLUDE` names the ForgeFIRM components, `forgeext` and the
dev image's `forgetest` among them, which are MIT and travel with the
release too.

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

The maintainer keeps the production release key offline. The installer
embeds its public key. Thus releases are signed with that key only. The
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
