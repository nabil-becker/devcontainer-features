# Contributing

Thanks for helping! This repository is a collection of [Dev Container
Features](https://containers.dev/implementors/features/) listed in the public
[containers.dev index](https://containers.dev/collections), so changes here
reach anyone who references them. The rules below keep that safe.

- **Questions / ideas:** open an [issue](https://github.com/nabil-becker/devcontainer-features/issues).
- **Bugs:** use the bug report template.
- **Security issues:** never in the issue tracker - see [SECURITY.md](SECURITY.md).

## Workflow

1. Fork, branch from `main`, and run `task repo:setup` once in the clone
   (see "Sign your work" below). Opening the repo in its devcontainer
   (`.devcontainer/`) gives you every tool the checks need.
   Its `.devcontainer/devcontainer-lock.json` is committed; refresh it with
   `devcontainer upgrade` when a registry Feature there is bumped.

   **CI lints in that same toolchain.** The Lint workflow builds
   `.devcontainer/ci/devcontainer.json` (the main config without the
   workstation-only parts: mounts, `initializeCommand`, docker-in-docker, the
   claude-code, git, gh and devhost Features) with `devcontainers/ci` and runs
   `task lint` and `task docs:check` in it, so a local `task lint` and CI give
   the same answer. The tool versions (shellcheck, yamllint, PowerShell, Pester,
   PSScriptAnalyzer) are pinned in the Feature options of
   `.devcontainer/devcontainer.json`; Python is Debian 13's, from the pinned
   base image. **To bump a tool, change its version in both
   `.devcontainer/devcontainer.json` and `.devcontainer/ci/devcontainer.json`**;
   `task lint:toolchain` (part of `task lint`) fails when the two differ in the
   image or any shared Feature entry, or when a tool has no pinned version. Then
   rebuild the devcontainer and run `task lint`: a newer tool may flag new things.
   shellcheck is the exception to "change the version": `local-features/shellcheck` installs
   it from the release asset against a SHA-256 pinned in its `install.sh` (the
   devcontainers-extra Feature failed CI on the GitHub API's rate limit), so a bump also
   adds the new version's two checksums there; `task lint:toolchain` checks they exist.
2. Make the change; run `task docs` (if the JSON or notes changed),
   `task lint` and, on Linux/macOS or inside the devcontainer,
   `task test FEATURE=<id>`.
3. Open a pull request using the template. CI (`validate`, `lint`, `tests`,
   `DCO`) must pass; no approval is required (one maintainer, #251), and
   `main` only accepts squash merges through pull requests.
4. A maintainer runs the release workflow, which publishes to
   `ghcr.io/nabil-becker/devcontainer-features/<id>`.

### Releasing the facilitator

The facilitator is released by one workflow, `.github/workflows/release-facilitator.yaml`
(Actions, on `main`, started by the Operator; an agent never starts it). It builds and
publishes the node bundle `facilitator-bundle-v<v>`, opens the pull request that pins its
digests in `src/facilitator/digests.txt`, waits for it to merge, then publishes the Feature
and the node image (`ghcr.io/nabil-becker/facilitator-node:<v>`) from the merge commit and
verifies the image's provenance; its job summary lists every artifact and digest. Run it with
`dry_run` first to see the plan, the build and the pin's edits without publishing anything.
Your part: start it. The pin pull request merges itself once its checks pass (auto-merge, no
approval required, the `RELEASE_PR_TOKEN` secret; ADR 0086). If the
wait times out, rerun the workflow: it resumes where it stopped (a published bundle is
reused after it is checked again; a bump of the application version is needed when its
sources changed). Optional secret `RELEASE_PR_TOKEN` (a fine-grained token with contents and
pull-requests write) makes the pin pull request start its checks by itself; without it the
workflow dispatches `validate`, `lint` and `tests` on the pin branch.

**The manual fallback** is the four steps the workflow replaced, each still callable from
Actions or the terminal: `release-bundle`; `task bundle:pin -- <v>` (the same script the
workflow runs) and a pull request the Operator merges; `release.yaml`; `release-node-image`.

## Proposing a new Feature

Open a "New Feature proposal" issue first. We accept two kinds of Feature:

- **Installers**: one well-defined tool from a trustworthy, checksummed
  source that does not already exist in
  [devcontainers/features](https://github.com/devcontainers/features) (a
  checksum-verified alternative to an unverified community Feature is fine).
- **Augmentations**: the ecosystem pieces around a tool that an official
  Feature (or the base image) already installs - its persistent state, a
  start command, a setup script, a wrapper, a Taskfile - such as
  `claude-code`, `git`, `gh` and `az`. These carry the same id as the tool,
  order themselves after the official Feature with `installsAfter` (never
  `dependsOn`, which would force that Feature's install method on everyone),
  and install the tool themselves only when it is absent, verified and
  pinnable. The exception is a Feature the Operator rules to take the official
  one in through `dependsOn` and install no binary of its own (`az` for the
  Azure CLI, `copilot` for the official `copilot-cli`, ruled 2026-11-20): its
  NOTES say so and why, and it has no `version` option, since an option cannot
  be forwarded into `dependsOn`, so it pins the version in the entry itself (`copilot` pins
  Copilot CLI 1.0.114 and sets `COPILOT_AUTO_UPDATE=false`); each release of that Feature bumps
  the pin after a test: bump it, run the scenarios, release. Wrappers are opt-in by option, generic (no repository paths or
  names), and fast (every call goes through them).

A Feature whose tool keeps state (a login, a config dir, transcripts) owns
that state: `containerEnv` sets the tool's directory variable to
`/var/lib/devcontainer-features/<id>`, `mounts` declares a named volume
`<id>-config-${devcontainerId}` on that target (the pattern of the official
docker-in-docker Feature), and the `<id>-setup` setup script calls
`dcf-persist --label <id> "$VAR"` so the directory belongs to the remote
user and the post-create log says what backs it. A repo overrides the volume
with a host bind mount on the same target (its mount wins). Feature metadata
is static, so an option can never change a mount or a variable; `install.sh`
must not write into the target, which is not mounted at build time.

Something a consuming repo scripted in its own `.devcontainer/` is the usual
source of an augmentation; it qualifies once a second repo wants it, or once
it is clearly general.

## Adding a Feature

A Feature this repository uses but does not publish (today only `devhost`) lives in
`local-features/<id>/` instead of `src/<id>/`: `task features:stage`, `task lint` and
`task common:sync` cover it, while releases, `task test` and `task docs`
do not (CI lists `src/*/` only). Everything below is for a published Feature in `src/`.

Once the proposal is accepted, follow these steps top to bottom. Each names
the file and a check, and the rules behind it are in "Feature development
conventions" below. Use an existing Feature as the template: `src/kube-state`
for one that owns state and installs no binary, `src/kubeconform` for an
installer.

1. **Create the folder.** `src/<id>/` and `test/<id>/` with the files listed
   under "Files" below; `id` equals the folder name. Check:
   `grep '"id"' src/<id>/devcontainer-feature.json`.
2. **Set the metadata.** In `src/<id>/devcontainer-feature.json`: `version`
   `1.0.0`, `documentationURL`, `licenseURL`, the `installTaskfile` option
   (and `version` for an installer). Check: `task lint` (the `validate` CI job
   runs the same schema check, `.github/workflows/validate.yml`).
3. **Order it with `installsAfter`, published Features only.** The CLI
   resolves every entry against the registry, so an unpublished Feature
   (including a new one of this collection) cannot be named until a release
   has published it; make a setup script that needs another Feature's work
   self-sufficient instead. Check: `grep -A6 installsAfter
   src/<id>/devcontainer-feature.json`, and each
   `ghcr.io/nabil-becker/devcontainer-features/<x>` entry names a Feature
   already released (`.github/workflows/release.yaml` publishes them).

4. **State-owning Features: follow the gh/az volume pattern.** `containerEnv`
   with the tool's directory variable under
   `/var/lib/devcontainer-features/<id>`, a `mounts` volume
   `<id>-config-${devcontainerId}`, and `<id>-setup` calling `dcf-persist`
   (rules in "Proposing a new Feature" above). Copy it from
   `src/gh/devcontainer-feature.json` or `src/az/devcontainer-feature.json`.
   Check: `grep -n 'containerEnv\|mounts\|postCreateCommand'
   src/<id>/devcontainer-feature.json`.
5. **Vendor the shared scripts.** A Feature with a `<id>-setup` setup script carries a
   verbatim `src/<id>/dcf-persist.sh`, installed by `install.sh` to
   `/usr/local/bin/dcf-persist`. A Feature that downloads carries a verbatim
   `src/<id>/dcf-curl.sh`, sourced at the top of `install.sh`, and every
   download is `dcf_curl` (curl with the retry flags; see
   `src/common/NOTES.md`). Copy a shared script in once with `cp src/common/<script>
   src/<id>/`; after that `task common:sync` refreshes it. Check
   `task common:check` and `task common:curl-check` (both part of `task lint`).
6. **Register the Taskfile.** `src/<id>/taskfile.yml` (rules under
   "`taskfile.yml`" below), installed by the verbatim "Feature Taskfile"
   block at the end of `install.sh` and switched by `installTaskfile`.
   Check: `grep -n 'includes.d' src/<id>/install.sh`.
7. **Write the tests.** `test/<id>/test.sh` plus `scenarios.json` per "Tests"
   below. Rules specific to this tree:
   - A scenario that calls `task` must list `"go-task": {}` in its
     `features` (`test/kube-state/scenarios.json` does for `with_kubectl`);
     without it `task` is not installed.
   - A `pinned_version` scenario is for installer Features only (the ones
     with a `version` option, e.g. `test/kubeconform/scenarios.json`); a
     Feature that installs no binary (`kube-state`) has none.
   - One scenario per other option, `installTaskfile: false` included.
   Check: `grep -L go-task test/<id>/scenarios.json` must not list the file
   when a scenario script runs `task`.
8. **The CI matrices need no edit.** `.github/workflows/test.yaml` takes its Feature list
   from `src/*/` (`.github/scripts/changed_features.py`), tests only the Features a change
   touches (itself, the ones vendoring a changed `components/<c>/`, and those whose `dependsOn`
   names it), and runs all of them weekly and on `workflow_dispatch`. A Feature needs
   `test/<id>/test.sh` (the Lint workflow checks).
   Check: `python3 .github/scripts/changed_features.py --all` lists `<id>`.
9. **Add it to the global scenario, three places.** The `tests` job needs no
   change, but `test/_global` has hard-coded lists that nothing derives from
   `src/` (known manual step, a gap: forgetting one fails only in CI, and
   only on the Linux/Docker run):
   - `test/_global/scenarios.json`: `"<id>": {}` in `features`.
   - `test/_global/all_features.sh`: a `check` for the binary or setup
     command; for a state-owning Feature its variable in the `for v in ...`
     list and a "state dir writable" check; the id in the `for f in ...` list
     of "registry lists every Feature"; one of its task names in the
     `grep -c -E '...'` pattern of "feature tasks resolve through the
     registry", **and the hard-coded count that follows (`grep -qx 16`) raised
     by one**.
   Check: `grep -n '<id>' test/_global/scenarios.json test/_global/all_features.sh`
   shows all of them, and the count equals the number of `|`-separated names
   in the pattern.
10. **Write `NOTES.md`, then generate the README.** `src/<id>/NOTES.md`
    (short sections, see "`NOTES.md`" below), then `task docs`; commit the
    regenerated `src/<id>/README.md`. Check: `task docs:check`.
11. **Add the row to the root `README.md`.** One line in the "Features" table,
    in the same shape as its neighbours, linking `src/<id>`. Check:
    `grep -n '(src/<id>)' README.md`.
12. **Lint and test.** `task lint` anywhere; `task test FEATURE=<id>` and
    `task test:global` where a Docker daemon runs (CI otherwise). Check: both
    green, then walk the PR template checklist
    (`.github/PULL_REQUEST_TEMPLATE.md`).
13. **After merge.** A maintainer runs the release workflow
    (`.github/workflows/release.yaml`); only then can another Feature name
    this one in `installsAfter` or a consumer pull it from the registry.

## Feature development conventions

Every Feature follows the same shape, so a reader who knows one knows all of
them. Copy an existing Feature folder and keep to these rules.

### Files

```
src/<id>/
  devcontainer-feature.json   id, version, name, description, options, installsAfter, devcontainer hooks
  install.sh                  the installer (bash, runs as root at image build)
  <name>.sh                   scripts the installer puts on PATH (as <name>, no extension)
  dcf-persist.sh              verbatim copy of src/common/dcf-persist.sh (task common:sync; lint checks it)
  <component>/                verbatim copy of components/<component>/, e.g. participant/ (task components:sync; lint checks it)
  taskfile.yml                tasks for the tool, namespaced <id>:
  NOTES.md                    hand-written docs folded into README.md
  README.md                   generated by `task docs` - never edit
test/<id>/
  test.sh                     checks for the default options
  scenarios.json              one scenario per option worth exercising
  <scenario>.sh               checks for each scenario
```

### `devcontainer-feature.json`

- `id` equals the folder name and the binary's commonly known name.
- Every installer Feature has the `version` option (`latest` or a pinned
  release, with or without a leading `v`); every Feature has the
  `installTaskfile` boolean (default `true`).
- `installsAfter` lists `ghcr.io/nabil-becker/devcontainer-features/go-task`
  and `ghcr.io/devcontainers/features/common-utils`, plus anything the tool
  genuinely needs ordered before it, and for an augmentation the official
  Feature it augments. Use `dependsOn` only for hard requirements. Both may
  only name Features that are already published: the CLI resolves every
  entry against the registry, and an unpublished one fails the build (so a
  setup script that needs another Feature's work done first, such as gh writing into
  git's global config, makes itself sufficient instead of relying on order).
- A Feature that must do something per container (make a mounted folder
  usable, mark a repo safe) declares `"postCreateCommand": "<id>-setup"`
  and installs that script on PATH; the setup script runs as the remote user from
  the workspace folder, before the repo's own `postCreateCommand`. The same
  script is `task <id>:setup`. It is idempotent and never fatal: a problem
  is reported and the rest of post-create goes on. Features cannot set
  `remoteEnv`, only `containerEnv`; a repo's own `containerEnv` wins over
  the Feature's, which is how a repo points a tool elsewhere.
- Shared scripts live in `src/common/` and are vendored
  verbatim into each Feature that uses them (`task common:sync`): a
  published Feature folder must be self-contained, and `dependsOn` on a
  Feature of this collection cannot be resolved by `devcontainer features
  test` before it is released.
- Shared **components**, multi-file packages with their own version and tests, live in
  `components/<name>/` (ADR-0061): no `devcontainer-feature.json`, so never published or tested
  as a Feature on their own (the release and test workflows enumerate `src/` only). Each carries a
  `COMPONENT_VERSION` and a `CHANGELOG.md`. A Feature that uses one carries a copy of the whole
  folder in `src/<id>/<name>/` (create the empty folder, then `task components:sync`; lint's
  `task components:check` fails when a copy differs at any depth) and installs it through the
  component's own installer, which installs one copy for every Feature that carries it (the newer
  wins). Today: `participant` (the agent list and the `agents` command), carried by `claude-code` and
  `copilot` (`participants: true`) and the deprecated `agents`. A change to a component bumps its
  `COMPONENT_VERSION` and every Feature that carries it.
- `documentationURL` and `licenseURL` point at this repository.
- Bump `version` per [semver](https://semver.org/) in the same PR as any
  change to the folder, and add its `## [x.y.z] - YYYY-MM-DD` entry to
  `src/<id>/CHANGELOG.md` in the same change. The entry is for a user of the
  Feature (Added, Changed, Deprecated, Fixed, Removed): what changed for them and whether
  they must act (an option renamed, a task removed, a rebuild needed), not a
  commit summary. `task changelog:draft FEATURE=<id>` prints a draft from the
  commits; `task docs` puts the latest three entries into the README under
  "Changes"; `task lint` fails when the entry is missing or the README stale.
  A new Feature starts with `1.0.0` and a CHANGELOG with that entry.

### Deprecating a Feature or an option

A Feature, an option, a task or a command is **deprecated in a minor release and removed only in the
next major** (decision D21, ADR-0061), so nothing a consumer uses breaks without a major version:

- **The minor release** keeps the behaviour unchanged and says so in three places: one line from
  the Feature's `version` and `check` (on stderr, `deprecated: use <the replacement>`; a deprecated
  command or task prints its own one line instead), the `NOTES.md` (a "Deprecated in x.y.0" section
  near the top: what replaces it, how to move, and when and on what condition it goes), and a
  `### Deprecated` heading in the `CHANGELOG.md` entry. The description in
  `devcontainer-feature.json` starts with "Deprecated" and the root `README.md` row says so.
- **Until the major**, the deprecated thing takes bug fixes only; new work lands in its
  replacement.
- **The next major** removes it (a retired Feature installs nothing and prints where to go; the
  previous major stays in the registry). It is released only when its conditions in the NOTES are
  met; the Operator starts it, as every release.

Precedents: `claude-host`, `claude-fleet` and `claude-host-pin` (claude-code 1.7.0, removed in 2.0),
`devcontainer:claude` and `devcontainer:ssh-key-import` (one printed line each), ADR-0048 keeping
`DCF_HOST_SSH_AGENT=key` for one major, and the `agents` Feature (2.2.0, in favour of claude-code
`participants: true`; retired in 3.0.0).

### `install.sh`

In this order, as the existing Features do:

1. `set -euo pipefail`; source the vendored `dcf-curl.sh` when the script
   downloads (every download, the `releases/latest` lookup included, is
   `dcf_curl`); read options from their upper-cased environment
   variables with defaults (`VERSION="${VERSION:-latest}"`).
2. Refuse to run as non-root with a clear message.
3. Install `curl`/`tar`/`jq` with apt only if missing, and clean apt lists.
4. Map `uname -m` to the publisher's architecture names; fail on others.
5. Resolve `latest` through the `releases/latest` redirect (no API call, no
   token), then validate the version string.
6. **Verify what you download.** Fetch the publisher's checksum file (or the
   GitHub asset digest when there is none) and check with `sha256sum -c`
   before anything is installed. Never pipe a remote script into a shell.
7. Install a single binary with `install -m 0755` into `/usr/local/bin`, or a
   tool that needs its folder into `/opt/<id>` with a wrapper or symlink.
   Private toolchains (a Node.js only the tool uses) never go on PATH.
8. Print the installed version.
9. End with the Feature Taskfile block below, verbatim apart from `<id>`.
10. Be idempotent: running the script twice must succeed and leave the
    same result.

```bash
# ---------------------------------------------------- Feature Taskfile ----
if [ "${INSTALLTASKFILE:-true}" = "true" ]; then
  includes_d=/usr/local/share/go-task/includes.d
  mkdir -p "$includes_d"
  install -m 0644 "$(cd "$(dirname "$0")" && pwd)/taskfile.yml" "$includes_d/<id>.yml"
  if command -v task-features-registry >/dev/null 2>&1; then task-features-registry; fi
fi
```

### `taskfile.yml`

The tasks a user gets as `<id>:<task>` once their root Taskfile includes the
go-task registry (see the go-task Feature's notes).

- `version: '3'`, a leading comment naming the Feature and namespace, and a
  `desc:` on every task so `task --list` is self-explanatory.
- First task is `version`; then the two to five operations people run every
  day for that tool, no more. Name them after the tool's own verbs.
- Inputs are UPPERCASE vars with `requires:` when mandatory and
  `{{.X | default "..."}}` when optional; pass extra flags through with
  `{{.CLI_ARGS}}`; mark tasks that prompt or open a session
  `interactive: true`. Never name a var after an environment variable
  (`PATH`, `HOME`, `USER`): Task reads the environment as template vars,
  so the default would silently be the shell's value.
- A literal `{{` for the tool (kubeconform's `{{.Group}}`) is written
  `{{"{{"}}` in a Taskfile; backtick raw strings do not survive `default`.
- Every task sets `dir: '{{.USER_WORKING_DIR}}'` (`task taskfiles:check`,
  part of `task lint`, fails without it). Task runs an included Taskfile's
  commands in that file's own folder, here `/usr/local/share/go-task/includes.d`,
  and Task 3.54 does not template a `dir` on the include itself, so each
  task says it. That keeps the tasks in the user's current directory, with
  paths relative to their project. No environment-, server- or
  project-specific values; those come from the user's `containerEnv` or
  `.env`.
- Plain `sh`-compatible commands; the Taskfile must not assume PowerShell or
  other Features are present unless its description says so.

### Tests

- `test.sh` checks, with the default options: the binary is on PATH, reports
  a version, is root-owned, and `/usr/local/share/go-task/includes.d/<id>.yml`
  exists.
- `scenarios.json` has at least `pinned_version` (a fixed `version`,
  `remoteUser: vscode`) with its script checking the exact version and that
  the tool runs as non-root. Add a scenario for every other option, e.g.
  `installTaskfile: false` verifying the file is absent.
- `test/_global/` installs every Feature into one image and checks the
  registry; step 9 of "Adding a Feature" lists the places to touch.
- Sourced test helpers need `# shellcheck disable=SC1091`; single-quoted
  `bash -c` bodies need `# shellcheck disable=SC2016`.

### The Docker cache in this devhost

The devhost keeps no Docker cache. Its docker-in-docker daemon (the
`/var/lib/docker` volume) is used only for `task test`, and a cache there once
filled the host drive. So:

- Every start of the devhost empties the daemon (`.devcontainer/dind-clean.sh`,
  run by `postStartCommand`): images, containers, volumes and the build cache.
  It skips with one line when no daemon answers (wslc).
- `task test`, `task test:global` and `task test:devhost:docker` do the same after each run, pass or fail.
- All three refuse to start with less than 20 GB free where `/var/lib/docker`
  lives (`.devcontainer/dind-guard.sh`). `FORCE=1 task test` overrides.
- The build cache is not capped with a BuildKit setting: the Feature starts
  dockerd before any script of this repo runs, so a `daemon.json` written
  later would need a daemon restart. Pruning after each run does the job.

### `NOTES.md`

Requirement NFR-8 (`docs/principles/non-functional-requirements.md`) says
`NOTES.md` MUST cover its ten items, or say in one line that an item does not
apply, so that a missing topic always means "forgotten" and
never "not applicable". Short sections, one per topic:

`NOTES.md` opens with a `## How it fits` section, so it lands near the top of
the README: a small diagram of what the Feature connects to, a table of its
data and the storage tier of each (ADR 0045; "none" when it keeps nothing),
and a `Used in:` line linking the reference architectures that use it (or
`Used in: none yet`). `task how-it-fits:check` (part of `task lint`) fails
when the section or the line is missing.

- what the Feature installs and where it lands, and how the download is
  verified (the checksum or signature, or the plain statement that it is
  not);
- each option: what it does and when to change it;
- state: which environment variable persists the tool's login or config
  across rebuilds, and the volume behind it (NFR-1), or that there is none;
- a copy-pasteable `features` block for `devcontainer.json`;
- how to check that it works (the command and what it prints);
- what it pairs with, and what it needs from other Features;
- every task in its `taskfile.yml`, by name (NFR-2);
- its limits and known gaps, stated plainly;
- why it exists, in one paragraph, if a similar Feature is published
  elsewhere: which one and what differs (NFR-9);
- version and upgrade: how a version is pinned or changed, and what an
  upgrade changes.

NFR-8 is the authority: if it and this list disagree, fix this list.

### Fixing a Feature that wraps a CLI

Reproduce a consumer's report on the CLI version that showed it, before calling a fix verified,
and record that version in the CHANGELOG entry and the NOTES. On 2026-10-30 this container ran
Claude Code 2.1.308 and the consumer 2.1.314, so claude-code's fork detection shipped modelled,
and seven patch releases followed within six days.

### Code style

- Shell: bash, `shellcheck`-clean, 2-space indent, `set -euo pipefail`.
- YAML: `yamllint`-clean under `.yamllint`, and block style rather than
  `{ }` / `[ ]` flow mappings with inner spaces - files vendored into other
  repos (`bootstrap/devcontainer.yml`) get linted by their default rules.
- PowerShell: PowerShell 7, `PSScriptAnalyzer`-clean, comment-based help.
- Host-side tooling ships in two flavours that must stay in step:
  `bootstrap/host/*.ps*1` + `bootstrap/bootstrap.ps1` (Windows, primary)
  and `src/devcontainer-cli/devcontainer-cli.sh`,
  `bootstrap/host/devcontainer-homes.sh` + `bootstrap/bootstrap.sh`
  (Linux/macOS). The devcontainer-cli bash script is also that Feature's
  installer (`install` mode), so it is the single source of the bash logic;
  the bootstrap vendors it into consuming repos as
  `bootstrap/host/devcontainer-cli.sh`. A behaviour or setting added to one
  flavour goes into the other in the same PR, with the same `DEVCONTAINER_*`
  variable name, and into the vendored lists of both bootstrap scripts.
- `bootstrap/devcontainer.yml` never declares a global `env:` and never
  uses a per-command `if:`: Task 3.45 lets the first swallow `.env` values
  for the whole project and ignores the second. Branch in the template
  (`{{if ._IN_CONTAINER}}...{{else}}...{{end}}`) instead.
- Keep comments to the *why*; the code says the *what*.

## Sign your work (DCO)

Every commit must carry a `Signed-off-by: Your Name <you@example.com>`
trailer. By adding it you certify the
[Developer Certificate of Origin 1.1](https://developercertificate.org/):
that you wrote the change or otherwise have the right to submit it under
this project's MIT license. The `DCO` check on each pull request enforces
it; no CLA, no separate signing.

You should not have to think about it:

- `task repo:setup` sets `core.hooksPath` to `.githooks` and the `git cs`
  alias in your clone's git config (the values the tracked
  [`.gitconfig`](.gitconfig) documents). That turns on the git hook
  `.githooks/prepare-commit-msg`, which adds the trailer to every commit
  automatically, and defines `git cs` as `commit -s`. It also removes the
  `include.path ../.gitconfig` that earlier versions wrote. Only this
  clone's git config is touched, never your global git config.
- VS Code's Source Control view signs off too
  ([`.vscode/settings.json`](.vscode/settings.json) sets `git.alwaysSignOff`).
- Edits made in the GitHub web editor are signed off by the repository
  setting.

Forgot one? `git commit --amend -s` (or `git rebase --signoff main` for a
whole branch) and force-push your branch.

## AI-assisted contributions

This project is maintained with AI assistance (Claude Code co-authors
commits), and AI-assisted contributions are welcome under the same terms as
any other:

- **You are the author.** You must understand, test and be able to explain
  every line you submit, and your sign-off certifies you have the right to
  contribute it. "The model wrote it" is not an answer in review.
- **Say so.** Add a `Co-Authored-By:` trailer or a sentence in the PR when a
  model produced a substantial part of the change.
- **Quality bar is unchanged.** Unsolicited bulk or low-effort generated
  pull requests, issues or reviews will be closed without discussion.
- **Security reports need a reproduction.** A model's guess that something
  might be vulnerable is not a report; see [SECURITY.md](SECURITY.md).

By contributing you agree that your contributions are licensed under the
[MIT License](LICENSE).
