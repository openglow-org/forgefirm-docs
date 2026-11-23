---
title: Write an extension package
---

# Write an extension package

This page is for the author of a package. What a package is, what the
machine takes, and what a package may reach are in
[Extension packages](../technical/forgefirm/extensions.md); this page is
how to make one, test it, sign it, put it on a machine, and keep it in a
repository that publishes it.

## The kit

Everything is in the `forgeext` repository:

| Path | What it is |
|---|---|
| `tools/ffx` | The author's tool: make, check, pack, sign, install, read the log |
| `sdk/python/ffx.py` | A Python service's client of the extension API |
| `sdk/c/ffx.h` | A native service's client, one header, libc only |
| `sdk/sh/ffx.sh` | A shell service's client, through the machine's `curl` |
| `sdk/js/ffx-bridge.js` | A page's client of the panel's bridge |
| `sdk/python/modules.txt` | The Python modules a service may import |
| `template/` | A package for each runtime |

`ffx` needs Python 3.8 or later, and [fwup](https://github.com/fwup-home/fwup)
for `pack` and `keygen` (set `FWUP` to its path if it is not on `PATH`).
It runs on Linux, macOS, and Windows.

## Start from the template

```sh
tools/ffx keygen me          # me.priv, which you keep to yourself, and me.pub
tools/ffx new mypackage --id org.example.mypackage --runtime python --key me.pub
```

`ffx new` makes the package's repository: the package itself, and the
repository's own files around it ([A repository for your
package](#a-repository-for-your-package)). The directory must not exist,
or hold nothing but a clone's `.git`, so a new repository on GitHub can be
cloned first and the package made in it.

The id is yours for good: it names the package's directories on every
machine it is installed on, and an update must keep it. It is reverse-DNS,
lower case, and `org.openglow`, `org.forgefirm`, and every id under them
belong to the official packages. The template puts the right client of the kit into the
package (`lib/ffx.py`, `lib/ffx.sh`, or `src/ffx.h`, and the bridge client
inside a page).

| Runtime | What runs | Where |
|---|---|---|
| `data` | nothing | files for a person or a program to take |
| `ui` | a page | in the operator's browser, in the panel's sandboxed frame |
| `python` | a service | on the machine, Python 3.12, only the modules in `sdk/python/modules.txt`. Vendor anything else, pure Python only |
| `shell` | a service | on the machine, busybox `sh` |
| `native` | a service | on the machine, one ARMv7 hard-float binary: static, or linked against the C library alone (`libc.so.6`, `libm.so.6`) with no symbol newer than the machine's glibc 2.39 |

A native service is built on the author's computer and packed as a
binary. A static one needs nothing of the machine's; one that looks up a
name (`getaddrinfo`) is better linked against the C library, which then
reads the machine's own resolver configuration. The repository's
`Makefile` builds `bin/run` static from `src/` with the cross compiler
before it stages the package; on Debian and Ubuntu:

```sh
apt install gcc-arm-linux-gnueabihf
```

A package may be a service and a page at once: a service runtime that also
asks for `ui` and ships `ui/index.html`.

### A page in light and dark

The page is a card on the panel's Extensions tab, and it follows the
panel's light or dark theme: in the frame, `prefers-color-scheme` answers
with the panel's theme and changes with it. Write the page for both, as
the template does: declare `color-scheme: light dark`, put your colors
under `@media (prefers-color-scheme: dark)`, and leave the background
transparent so the page sits on the card
([A package's own page](../technical/forgefirm/extensions.md#a-packages-own-page)).

### A page that keeps running

A page runs while the operator has the Extensions tab open, and stops when
they leave it. A page that must go on - a live view, a watch of its own -
asks for `ui.background` as well as `ui`, and has it only if the operator
grants it at install. Then it starts when the panel opens and runs on every
tab until the panel closes or the package is turned off. The browser may
slow it while it is not shown (Chrome runs its timers about once a
second), so keep time from the clock, not by counting ticks. Work that must
go on with no browser open belongs in a service.

## Talk to the machine

A service has one way to the machine, the Unix socket that `FFX_API`
names; the kit's clients speak it. A page has one way too, the panel's
bridge, and `ffx-bridge.js` speaks that. Neither reaches anything else:
not the network unless the manifest names the destination, and never the
machine's own listeners. The calls, what each needs, and what comes back
are in [The extension API](../technical/forgefirm/extensions.md#the-extension-api)
and [The bridge](../technical/forgefirm/extensions.md#the-bridge).

```python
import ffx
ffx.hold(True, "the exhaust fan is off")      # needs the hold grant
for ev in ffx.follow():                       # needs events
    if ev["event"] == "job.ended":
        ffx.hold(False)
```

Some rules to write for:

- **The machine has no clock that keeps the date.** Time every wait and
  every schedule with the monotonic clock (`time.monotonic()`,
  `CLOCK_MONOTONIC`), never with the wall clock.
- **A service is frozen while a job is armed**, unless the operator gave it
  `job_time.run`. Everything it holds stays as it was, its hold included,
  and it goes on where it stopped.
- **A refusal is an answer, in words.** A capability the package does not
  hold is 403, a request out of form is 400, and the machine's own refusal
  (the lid is open, somebody is watching the camera, a job is armed) comes
  back as the machine said it. A client raises it with the status and the
  words; show the words to the operator.
- **Where your service connects is fixed before it starts.** Name a public
  service in the manifest (`net.outbound:ntfy.sh:443`). A device on the
  operator's own network, which only they can name, takes
  `net.outbound.operator`: they name it on the package's card, and
  `/v0/self` (`ffx.me()["destinations"]`) says what they have named, so
  your page can tell them what is still missing.
- **A page can send a little data out of the operator's browser** through
  WebRTC, and nothing in a browser prevents it. Say what your page does
  with what it is shown.

### A page and its own service

A package that is a service and a page at once can have the page ask the
service, and the kit carries both ends. The service answers:

```python
import ffx

def handle(method, path, body):          # "GET" or "POST", "/rules", the page's JSON object
    if path == "/rules":
        return load_rules()              # answered as 200, as JSON
    raise ffx.CallError(404, "there is no " + path)

ffx.serve(handle, background=True)       # a thread of its own; then the service's own work
```

and the page asks:

```js
ffx.service.call('GET', '/rules').then(function (r) { show(r.status, r.body); });
```

A native service polls `ffx_call_fd()` beside its own work and answers with
`ffx_serve_one()`. A shell service cannot answer: busybox `sh` has no way to
accept a connection, so a `shell` package that asks for `mcode:<n>` or
`wizard` is refused. A call waits at most 10 s for the whole answer, which
is at most 64 KiB, and a service frozen for an armed window is not asked at
all: the page is told so. The form a call takes, and what refuses one, are
in [A page and its own service](../technical/forgefirm/extensions.md#a-page-and-its-own-service).

### A live picture

A page shows a camera's video with `ffx.camera.stream`: the panel reads the
stream and hands the page each picture as a JPEG `Blob`, about `fps` times a
second (1 to 15, 5 when not given).

```js
ffx.camera.stream({ camera: 'head', fps: 5, lamp: 60 }, function (jpeg) {
  createImageBitmap(jpeg).then(draw);
}, function (why) { say(why); });           // the machine ended it
// ffx.camera.stop() ends it; leaving the page ends it too
```

It needs `camera.head` or `camera.lid`, as a single frame does. Like a
single frame it does not run while a job is armed: it is refused then, and
a stream that runs when a job arms ends, the error function told. The head
camera works with the lid open; the lid camera does not
([A package's camera](../technical/forgefirm/extensions.md#a-packages-camera)).

### A tool that moves the head

A package that moves the head for a while, as the alignment tool does,
leaves it where a job from the Grbl sender should not start. With
`sender.keep_out`, which the operator grants, its service keeps the sender
out meanwhile:

```python
ffx.sender_out(True)       # only on an idle machine; a refusal is an ffx.ApiError in words
# ... move the head, show the operator, move it back ...
ffx.sender_out(False)
```

Put the head back yourself before `sender_out(False)`. If your service
stops while it keeps the sender out, the machine lets the sender back in
within seconds and moves nothing, so a service that moved the head should
remember where it stands and finish the job when it starts again. The
operator can let the sender back in from the panel at any time:
`ffx.sender_state()["released"]` turns true, and your service should then
put the head back and say `sender_out(False)`. The release asks; it does
not stop your service claiming again later, so a service that respects
it waits for the operator before it does. The machine can also end
the claim itself, when the host stops keeping it fresh: then
`ffx.sender_state()["out"]` reads false while your service still thinks it
keeps the sender out. Treat that the same way as `released`. A page cannot ask for this;
it asks its service
([A package keeps the Grbl sender out](../technical/forgefirm/extensions.md#a-package-keeps-the-grbl-sender-out)).

### A press of the machine's button

Your service gets a press of the machine's button in one way: it asks for
one, with the `button` capability, which the operator grants. No event
tells a package of the button, and the status a package reads carries no
level of it.

```python
import time

try:
    while True:
        state = ffx.button_ask()["state"]   # a few calls a second
        if state == "ready":
            pass                             # now tell the operator to press
        if state == "pressed":
            break                            # said once: the ask is over
        time.sleep(0.2)
except ffx.ApiError as e:                    # 409: who holds the button
    ...
```

Ask the operator for the press only once the answer is `ready`: a press
made earlier counts for nothing. Keep calling a few times a second while
you wait: each call keeps the ask 10 s, and a `pressed` you do not collect
within 5 s of the press is gone. The machine refuses the ask while a job
waits for its press or runs, while the panel asks for the button, and
while another package asks; your own job is a job like any other, so run
it after the press and not under the ask. An ask can end without a press:
when somebody else comes to wait on the button (a job starts, the operator
opens a dialog or a check), your next call is a 409 that names them, and a
press made then is theirs. While your ask stands no laser job starts, so
keep it short: `ffx.button_ask_end()` withdraws it, and it ends by itself
10 s after your last call. Once the operator turns your package off, the
machine refuses every ask until it is turned on again on the control
panel; a package turned on again from the host's command line stays
refused until the operator turns it off and on there.

The words "press now" are your page's, and nothing but your code takes
them down. Hold your prompt to these rules:

- Show it only while your service's last answer is `ready`, and take it
  down on any other answer (a 409, a 502, none at all), and in the page
  whenever your service has not answered for about 2 s.
- Your service is frozen while a job is armed (unless it holds
  `job_time.run`), and your page runs on in the browser. `service.call`
  then fails ("its service is frozen while a job is armed"): that is the
  page's cue to take the prompt down.
- While a job's armed session is reported, your calls keep a standing ask
  but no longer extend it, and they answer `waiting` in place of `ready`:
  take the prompt down at that answer. A press made then is not yours; the
  ask ends within 10 s, and your next call after that is a 409 naming the
  job.
- An answer read after a thaw can be minutes old. Ask again before you
  show anything.

A page cannot ask:
it asks its own service ([A package asks for a press](../technical/forgefirm/cooling-engine.md#a-package-asks-for-a-press)).

### An M-code in a job

A package can answer one of M160 to M179 in the operator's own jobs: ask
for `mcode:<n>` and `job_time.run` (the operator grants the second). The
job waits at the M-code, the head still and the laser dark, and your
service is asked on the same socket a page's calls use, page or no page:

```python
import ffx

def handle(method, path, body):
    if path == "/mcode":                 # {"code": 160, "words": {"P": 1}}
        if not exhaust_on():
            raise ffx.CallError(409, "the exhaust did not start")   # the job is held, with these words
        return {"message": "exhaust on"}                             # the job goes on
    raise ffx.CallError(404, "there is no " + path)

ffx.serve(handle)
```

A 2xx lets the job go on, and its `message` goes to the sender's console.
Anything else holds the job with your words, for the operator to resume or
stop, and so does taking longer than 20 s. Each number is one package's:
the machine refuses a second package that asks for one already taken. What
the controller does meanwhile is in
[A package's M-code](../technical/forgefirm/extensions.md#a-packages-m-code).

### A check on the Setup page

A package that asks for `wizard` adds a check of its own to the Setup
page. The machine's own runner drives it, and your service answers each
step on the same socket:

```python
import ffx

done = False

def handle(method, path, body):
    global done
    if path == "/wizard":                # the Setup page's list
        return {"title": "Exhaust check", "done": done}
    if path == "/wizard/start":
        return {"log": ["looking for the exhaust"], "progress": 50,
                "prompt": {"kind": "confirm", "id": "fan", "text": "Is the exhaust fan running?"}}
    if path == "/wizard/answer":         # {"id": "fan", "answer": "yes"}
        done = body.get("answer") == "yes"
        return {"result": {"ok": done, "summary": "the exhaust runs" if done else "no exhaust"}}
    if path == "/wizard/abort":
        return {}
    raise ffx.CallError(404, "there is no " + path)

ffx.serve(handle)
```

The result is yours to keep: the machine records none of it, and nothing
of the machine's setup waits for it. Use it to decide what your package
does. The steps' form is in
[A package's check on the Setup page](../technical/forgefirm/extensions.md#a-packages-check-on-the-setup-page).

## Test it without a machine

The panel's dev server in the `forgectrl` repository installs a package
from its directory in its mock of the machine:

```sh
python3 tools/devserver.py --package ../mypackage/build/pkg
```

`make stage` lays that directory out first.

Then open <http://127.0.0.1:8081/#ext>: the page is its card on the
Extensions tab. It is read fresh from `ui/index.html` each time the tab
opens, the header's theme button shows it in light and dark, its settings
follow its manifest, every capability that needs a grant is
granted, and the mock's head camera shows a millimeter grid that moves as
the head jogs. A service does not run in the mock: test one on a machine.

With `--call-port 8765`, the page's calls to its service go to
`127.0.0.1:8765` in the host's form. The service's handler can answer them
there under `ffx.serve()`, given a socket listening on that port as its
`FFX_CALL_FD`; the rest of a service, which asks the machine, runs only on
a machine.

## Check it, and pack it

```sh
make -C mypackage lint                  # make stage, then ffx lint build/pkg
make -C mypackage pack KEY=../me.priv   # make stage, then ffx pack build/pkg
```

Both judge the package as it ships, which `make stage` lays out in
`build/pkg`: the manifest, and those of `ui`, `bin`, `lib`, and `share`
that the package has, and nothing of the repository's own files. `FFX`
names forgeext's `tools/ffx` (by default, `../forgeext/tools/ffx`, a
sibling checkout). `ffx lint` of the repository itself says so, since the
repository's files are not the package's.

`lint` judges the package the way the machine will, in the machine's
words, and stops where the machine would: the manifest, the capabilities,
the page, the service's entry point, the limits of a payload, and every
import of a Python service against `sdk/python/modules.txt`. It also reads a
native service's binary, which the machine does not: its architecture, its
float ABI, the libraries it is linked against, and the newest C library
symbol it needs, so that a binary the machine's loader would refuse is
refused here first. `pack` lints
first and packs nothing it refuses; the archive, signed or not, is the same
bytes every time for the same files and the same key, on any day.

## Sign it

```sh
tools/ffx keygen me          # me.priv, which you keep to yourself, and me.pub
```

A package signed with your key installs as **Community** on a machine
whose owner added `me.pub` (the panel's **Keys you trust** card, with the
machine's button pressed for it), and as **Unverified** everywhere else:
the owner then presses the button for its install. An update must be signed with the
key that signed the installed version. Keep the private key: a lost key is
a package that cannot be updated, only removed and installed again.

A package in OpenGlow's catalog installs as **Community** on every machine,
with no key added: the catalog names your key for your package's id.
[List a package in the catalog](extension-listing.md) says what that takes.

## Put it on a machine

```sh
tools/ffx install mypackage/build/org.example.mypackage.ffx --machine 192.0.2.10 --grant hold
tools/ffx logs --machine 192.0.2.10 --id org.example.mypackage --follow
```

`install` logs in as the machine's owner over HTTPS. The machine's
certificate is its own, so the first connection shows its fingerprint to
compare with the one on the panel's System tab, and remembers it. Every
connection after that, the login's included, is checked against the
remembered fingerprint before anything is sent over it. Then it
shows what the machine says the package is, and installs with what its
tier takes: nothing more for Official, the typed phrase for Community, and
for Unverified a press of the machine's button, asked for as the panel's
dialog asks for it (`install` registers the consent for the archive it
uploaded and says when to press; the machine waits up to 120 s for it).
The install names the digest the upload was answered for, so the machine
installs that archive or nothing. A grant is given only when it is named
with `--grant`. `logs` shows the extension host's log, a package's own
lines with `--id`: everything a service prints is there.

## A repository for your package

A package can live in a repository of its own, whose workflow tests and
packs it on every push, and signs and publishes each new version as a
release. OpenGlow's own packages are examples:

| Repository | Shows |
|---|---|
| [`forgefirm-extension-alignment`](https://github.com/openglow-org/forgefirm-extension-alignment) | A page and a Python service built on the SDK's `lib/ffx.py`, with a test for each (the page's in headless Chrome) |
| [`forgefirm-extension-automation`](https://github.com/openglow-org/forgefirm-extension-automation) | A native service built for the machine, and its page, with unit tests and a test under the real extension host |

`ffx new` makes a repository like them. It holds:

| Path | What it is |
|---|---|
| `manifest.json`, and the package's files | The package, from the template of its runtime, with the kit's client |
| `Makefile` | `stage` lays out what the package ships in `build/pkg`, and nothing of the repository's own files, source, or tests; `lint` and `pack` judge and pack `build/pkg`. For a native service it also builds `bin/run` |
| `key.pub` | The public half of the key that signs the package ([Sign it](#sign-it)), from `ffx new --key` |
| `.github/workflows/package.yml` | A call to forgeext's shared workflow |
| `.gitignore`, `README.md` | What git leaves out (`build/`, and `bin/` for a native service), and a README that points here |

Add the package's own tests to its `Makefile` and name them in the
workflow's inputs. The call `ffx new` writes for a native service asks for
the cross compiler; the automation package's call also runs its tests, and
pins forgeext to one commit (`<commit>` below stands for its 40 hex digits;
`ffx new` writes `@main` and no `forgeext-ref`):

```yaml
name: package

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: write    # the release

jobs:
  package:
    uses: openglow-org/forgeext/.github/workflows/package.yml@<commit>
    with:
      forgeext-ref: <commit>
      apt: gcc-arm-linux-gnueabihf
      test: make test
      host-test: make host && python3 -B tests/automation_test.py
    secrets: inherit
```

| Input | Default | What it is |
|---|---|---|
| `stage` | `make stage` | The command that lays out the package as it ships |
| `dir` | `build/pkg` | Where `stage` lays it out |
| `test` | none | The package's own tests |
| `host-test` | none | A test under the real extension host, run as root with `FORGEEXT`, `FWUP`, `FFX`, `MKFFX`, and `FFX_RULES` set |
| `apt` | none | Ubuntu packages the build needs, such as a cross compiler |
| `public-key` | `key.pub` | The public half of the signing key |
| `environment` | `extension-signing` | The environment whose secret signs a release |
| `forgeext-ref` | `main` | The forgeext revision whose kit judges, packs, and signs the package |

Your workflow must grant `contents: write`, the one permission the signing
job asks for. GitHub starts no run of a workflow that calls the shared one
with less: every push and pull request then fails at once, the build and the
tests included.

On every push and pull request, the workflow runs the package's own tests,
runs `stage`, lints the result as the machine judges it
([Check it, and pack it](#check-it-and-pack-it)), packs it, and runs the test
under the real extension host.

On a push to `main`, when the manifest names a version that has no release
yet, the workflow does these steps:

1. A job that holds no secret stages the package again, lints it, and
   hands the staged files to the next job, each with its mode.
2. A second job, in the repository's `extension-signing` environment,
   signs them with `EXTENSION_SIGNING_KEY`, that environment's secret: the
   private half of your key, as `ffx keygen` wrote it. It runs none of the
   package's own commands, and two actions: forgeext's kit (the kit at
   `forgeext-ref`, which it fetches with `git`, fwup 1.16.0 checked by its
   SHA-256, `gh`, and Python) and GitHub's `actions/download-artifact`,
   pinned by its commit, which fetches the staged files. It takes from the
   repository only the public key that `public-key` names, through `gh`. It
   refuses the staged files unless they come as one regular file, a tar
   that holds only regular files and directories. `ffx pack` checks the
   signature against that public key before the step ends, so a secret that
   is not that key publishes nothing.
3. It writes the package's catalog record with `ffx index record`, for the
   address the release gives the archive.
4. It publishes `<id>-<version>.ffx` and the record, `<version>.json`, as
   release `v<version>`.

A separate signing job keeps the key from the package's build. It does not
make the package any safer: what the package's own `stage` lays out is
what gets signed. To have the signing job run only code you chose, pin the
workflow and `forgeext-ref` to one forgeext commit (`package.yml@<commit>`
and `forgeext-ref: <commit>`), as OpenGlow's own packages do, and move the
pin when you take a newer kit.

A version that has a release publishes nothing again: a change ships under
a new version in the manifest. Give the environment one deployment branch,
`main`, so that no pull request and no other branch receives the key. To
list the new version in the catalog, add its record as
`packages/<id>/<version>.json` in a pull request to the catalog
([Asking for a listing](extension-listing.md#asking-for-a-listing)).

A workflow of your own can use forgeext's kit alone: check out forgeext at
`.forgeext`, then `uses: ./.forgeext/.github/actions/kit`. The kit installs
fwup 1.16.0 and sets `FFX`, `MKFFX`, `FWUP`, and `FORGEEXT_SRC`. With
`host: true` it also builds the extension host and fetches the image's deny
rules, and sets `FORGEEXT` and `FFX_RULES`.
