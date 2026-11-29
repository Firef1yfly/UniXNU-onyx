# Contributing to the onyx port

This repository is the device repository for the Redmi Turbo 4 Pro (`onyx`,
SM8735) port of UniXNU. It follows the official device-repository rules: the
porting record in `porting.toml` is part of the deliverable, CI gates it, and
every claim is bound to an artefact hash rather than to a memory of a run.

**`main` is protected.** Changes arrive as pull requests; the maintainer merges
them. The repository owner keeps an administrative bypass so that a bring-up
round in progress is not stopped mid-flight — do not rely on that path.

## The two rules that are not negotiable

1. **Never write to the device.** `fastboot boot` only. There is no `flash`,
   `erase`, `write`, `wipe`, `format`, `partition`, `set_active`, `sideload` or
   `update` in any script here, and a pull request that adds one is refused on
   sight. The evidence harness enforces this in `scripts/device-ladder.py`; keep
   it that way.
2. **Bind every result to an artefact.** The firmware is not bit-reproducible
   (two builds of identical sources differ in eight bytes of `PcdDxe`'s CodeView
   record), so "it booted" is meaningless without the FD and image SHA-256 that
   were on the wire. Records live in `docs/bringup/`.

## Workflow

```sh
git clone https://github.com/<you>/UniXNU-onyx.git
cd UniXNU-onyx
git remote add upstream https://github.com/Firef1yfly/UniXNU-onyx.git
git switch -c fix/<short-topic>
# ... change, test, commit ...
git push origin fix/<short-topic>
# then open a pull request against Firef1yfly/UniXNU-onyx:main
```

Fill in `.github/pull_request_template.md`. A pull request is ready to merge when
both of these are true:

- the `porting-record / Porting record` check is green, and
- the area findings it touched were updated in the same commits (see below).

Run both checks locally before you push:

```sh
cd tests && python3 -m unittest discover          # the host suite
python3 ../UniXNU/scripts/porting-record.py check --device . --base origin/main
```

CI runs the second one and only the second one: the `porting-record` workflow
checks out UniXNU and this repository and validates the record. The host suite is
not run by CI — it needs checkouts CI does not have, and the device-facing parts
of it are mocked anyway — so a red suite is something a reviewer finds, not
something the badge finds. Run it.

The record check needs a UniXNU checkout (set `UNIXNU_HOME`). Running it with
`--base origin/main` is not optional: without a base it only checks structure and
reports success on a change that CI will reject.

## The protection itself, reproducibly

`main` is protected through the GitHub API, not by a file in the checkout. This
is the setting in force, and re-running the command is how it is restored:

```sh
cat > /tmp/protection.json <<'JSON'
{
  "required_status_checks": {"strict": true, "contexts": ["porting-record / Porting record"]},
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": false,
    "required_approving_review_count": 1,
    "require_last_push_approval": false
  },
  "restrictions": null,
  "required_linear_history": false,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
JSON
gh api -X PUT repos/Firef1yfly/UniXNU-onyx/branches/main/protection --input /tmp/protection.json
gh api repos/Firef1yfly/UniXNU-onyx/branches/main/protection   # read it back
```

`strict: true` means a pull request has to be rebased or re-merged onto current
`main` before it can merge, so the check that passed is the check that applies.
`enforce_admins: false` is deliberate: the owner keeps the bypass for an
in-progress bring-up round, which is also how the maintainer's own commits land.
Everyone else needs the pull request.

To give someone write access, add them as a collaborator first — with protection
in place, `write` no longer means "can push to main", it means "can open a pull
request":

```sh
gh api -X PUT repos/Firef1yfly/UniXNU-onyx/collaborators/<their-github-user> -f permission=push
```

## Forks are the intended path

Forking is enabled and encouraged. A fork is your own copy: build there, break
things there, keep your own `UNIXNU_UNIQUE_CHIP_ID` secret there. Nothing about
the upstream repository needs to change for you to work.

What a fork cannot do is write to the upstream body:

| Guard | What it stops |
| --- | --- |
| `main` branch protection | pushing to `main` at all without a pull request, force pushes, branch deletion, merging with a red or stale `porting-record / Porting record` check |
| fork pull-request approval (`all_external_contributors`) | a fork's workflow run starting in the upstream repository before the maintainer approves it, so a drive-by pull request cannot spend upstream CI minutes or run its code there |
| owner-only `package.yml` (`if: github.actor == github.repository_owner`) | anyone but the owner using the upstream device seed. That workflow is the only one that reads `UNIXNU_UNIQUE_CHIP_ID`, and the seed is device-unique: ask for nothing, build in your fork |

Pull requests from forks are welcome and get reviewed like any other; they are
read-only until a human clicks. If you need CI to run on your branch repeatedly,
run it in your fork: `push` triggers there cost nothing but your own minutes.

## The owned-path rule

`porting.toml` assigns every meaningful path to one or more areas. A change under
an owned path must update that area's `findings` (and `evidence`, when there is
an artefact) in the same commit. Some paths have several owners — `tests/**` is
owned by `configuration`, `firmware` **and** `diagnostics` — so touching a test
file means updating all three.

Two habits that save a rejected push:

- write the finding as a sentence about what is now true and what it does **not**
  prove, not as a changelog line;
- re-read `porting.toml` after editing it: a long findings string with an
  unescaped `"` in it is invalid TOML and the checker will say so.

## Before you open the pull request

```sh
python3 scripts/check-fork-handoff.py --base origin/main --run-tests --json handoff.json
```

That one script fails on everything the maintainer would otherwise have to catch
by hand: a branch that does not extend `origin/main`, uncommitted work, a
rewritten patch in `patches/uefi/`, a new patch that fills a gap in the
numbering, a bring-up record with no SHA-256 in it, a red host suite. It prints a
`## Handoff` block to paste into the pull request, and it is the same check the
maintainer runs before merging.

If you are an agent working in a fork, [AGENTS.md](AGENTS.md) ("Working in a
fork") states the same rules as a protocol - rebase first, one idea per commit,
append-only patch series, findings in the same commit, hash-bound records, and no
platform seed in the commits.

## Licensing of what you send

This repository is BSD-2-Clause-Patent (`LICENSE`), and a contribution is offered
under the same terms: by opening a pull request you agree that the work you send
may be distributed under that license. Do not paste code whose license forbids it,
and do not add files carrying somebody else's copyright header — `NOTICE` says
which parts of this port are not covered by the repository license at all.

## Commits

- Imperative subject line, one idea per commit, body explains why the change is
  true rather than what the diff does.
- No `Co-authored-by:` footers unless the person asked for one.
- Do not commit built artefacts (FD, boot images) or anything carrying the
  device's platform seed; those belong to a run, not to the repository.

## What needs the maintainer specifically

- `patches/uefi/**`, `board.toml`, `porting.toml`, `.github/**` — these define
  what the firmware is and how it is gated.
- Anything that changes a claim already recorded in `docs/TAKEOVER-UEFI.md`: a
  correction is welcome, but it has to replace the old claim, not sit beside it.

## 中文要点

- **main 受保护**：所有改动走 Pull Request，由维护者合并；仓库所有者保留管理员
  直推权限，仅用于正在进行的上机/调试轮次，请不要依赖它。
- **两条铁律**：① 只 `fastboot boot`，绝不写任何分区；② 每个结论都要绑定具体
  产物的 SHA-256（固件不可位复现）。
- **改动前先跑**：`cd tests && python3 -m unittest discover`，以及
  `porting-record.py check --device . --base origin/main`（必须带 `--base`）。
- **受管路径规则**：`porting.toml` 里每个受管路径（注意 `tests/**` 同时属于
  configuration、firmware、diagnostics 三个领域）改动时，必须在**同一个提交**里
  更新对应领域的 findings，否则 CI 会拒绝。
- 提交信息用祈使句，一条提交一件事；不要擅自加 `Co-authored-by`；不要提交构建
  产物与带设备种子（`UNIXNU_UNIQUE_CHIP_ID`）的文件。
