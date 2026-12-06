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
2. **Bind every result to an artefact.** The firmware is not bit-reproducible,
   and more thoroughly than this repository used to say: a full rebuild of
   identical sources differs in about 8 bytes *per module* - the 16-byte `RSDS`
   CodeView signature every PE carries - which was 400 bytes across 50 modules
   between the hand build and the official `unixnu firmware` build of the same
   tree. Both volumes had the same 112 FFS files, the same module order and the
   same marker counts, and no hash in common. So "it booted" is meaningless
   without the FD and image SHA-256 that were on the wire. Records live in
   `docs/bringup/`.

A third habit, learned the expensive way and worth adopting before your first
patch: **when a design rests on when the firmware calls something, read the
call site in the tree instead of inferring it from the panel.** Two mechanisms in
this port were dead on arrival because of premises nobody had checked —
`gEfiBdsArchProtocolGuid` is installed by `BdsDxe`'s *driver entry*, not when
`BdsEntry` runs (`MdeModulePkg/Universal/BdsDxe/BdsEntry.c` says so in its own
header; `MdeModulePkg/Core/Dxe/DxeMain/DxeMain.c` calls `gBds->Entry` only after
`CoreDispatcher()`), and an `EVT_TIMER` notification at `TPL_CALLBACK` is not
delivered while a module stalls inside its own entry holding the TPL. Neither
fact fails a build, a test, or an artefact check.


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

Run it **again after committing and before pushing**, or the range is empty and the
check has nothing to look at:

```sh
git commit ...
UNIXNU_HOME=... python3 ../UniXNU/scripts/porting-record.py check --device . --base origin/main
```

Opening the pull request before that second run is how this repository has twice
pushed a change that tripped `update <area> findings or evidence with this change`
on `main`.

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

## Firmware changes: the patch series, and the trap it has

The Mu-Silicium side of the port is `patches/uefi/`, applied in file-name order
onto `Firef1yfly/Mu-Silicium` at its pinned commit. The series is **append-only**:
never rewrite a patch that is already pushed, never renumber, never fill a gap
(0002–0006 were withdrawn on purpose; their content lives in 0007–0009). Ask
yourself first whether the change belongs in a new patch at all — a diagnostic
that only produces one reading is a probe, not a patch (see below).

To add `0017-something.patch`:

```sh
# 1. Apply the whole series to a pristine checkout, so the tree is exactly the
#    series endpoint. This is the only trustworthy "before" state.
git -C <Mu-Silicium> worktree add --detach /tmp/tree <pinned-commit>
for p in <device>/patches/uefi/00*.patch; do git -C /tmp/tree apply "$p"; done

# 2. Edit inside /tmp/tree, rebuild, verify. Then generate the patch from that
#    tree, not from any working copy:
git -C /tmp/tree diff -- Platforms/... > /tmp/body.diff
```

Members of the series carry a leading `#` comment block with `Scope:` and
`Limits:` lines; `tests/test_uefi_patch_series.py` refuses a patch without them,
refuses a patch whose `diff --git` paths belong to the other tree, and refuses a
series whose blob pre-images do not chain. Adding a patch means adding its file
name to `SERIES` and `TARGETS` in that test in the same commit — the test exists
to notice the file, not to guess at it.

**The trap:** a patch generated by diffing against a stale "before" state applies
cleanly and silently *re-adds* what earlier patches already provide. It happened
here: `0015`'s first cut carried a whole `onyx.dsc`/`onyx.fdf` re-wiring of
`0009`, `0011` and `0014`, `git apply` accepted it, and only
`test_patches_chain_through_blob_hashes` said no. If you see a `+` line in your
diff that another patch already added, your pre-image is wrong; regenerate from
step 1 above rather than editing the hunk.

After the series changes, prove it replays: apply 0001…NNNN onto a fresh worktree
of the pinned commit and compare every produced file with the tree you built.

## Diagnostics: a probe is not a patch

Anything whose only product is a *reading* — a stall marker, a gate on one
protocol, a driver that freezes the panel — belongs in an image under `out/`, not
in `patches/uefi/`. `scripts/onyx-dispatch-probe.py` (modes `plan`, `apply`,
`decode`, `gates`, `hold`, `revert`) edits the tree for one experiment and
`revert` restores `Include/DXE.inc` and `onyx.dsc` byte for byte; `git checkout`
is not enough, because the series already modified the second one.
`scripts/check-firmware-inputs.py` refuses a tree with probes in it, which is how
a probe tree is told apart from a reviewed one.

Every probe gets a pre-registered record in `docs/bringup/` **before** the boot:
the placement, the artefact hashes, and the table of possible readings with what
each would mean. A reading that lands between two entries in that table
falsifies the method, and the record says so instead of rounding to the nearest
guess.

A duration code needs an observed terminal event. If a probe continues into an
application that can disable the watchdog, a no-return observation cannot reveal
the earlier stall length or prove that the probe completed. Calibrate the terminal
action independently before decoding a reset-delimited experiment. Keep raw
captures unchanged, attach later corrections explicitly, and classify an unchanged
panel as inconclusive unless an independent signal identifies the branch. See
[the 0031 observation review](docs/bringup/gdsc-observation-review-20261206.json).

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

## Bring-up records

A record in `docs/bringup/` is `schema_version: 1` JSON with four things a
reviewer can act on: `why` (the reasoning, including what would falsify it),
`artefacts` (FD and image hashes, the facts decoded *from the volume* rather than
read off the INF — placement, `DXE_DEPEX` bytes, marker counts), `predictions`
written before the boot, and `does_not_prove`. `measured` stays empty until a
reading exists; `scripts/check-fork-handoff.py` refuses a new record with no
SHA-256 in it.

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

If your change touches the firmware, also run the source gate, which compares the
checkout against the series endpoint file by file:

```sh
UNIXNU_UEFI=<Mu-Silicium checkout> python3 scripts/check-firmware-inputs.py
```

It is `board.toml`'s `[firmware]` preflight, so the official build path runs it
too. It says the tree matches the reviewed series — never that the volume boots. A
volume that is worth talking about is accepted by `scripts/accept-firmware.py`,
which parses the FD from its bytes and resolves the required modules by GUID out
of the decompressed inner volume.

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
- **第三条习惯**：凡是"固件什么时候会调用某段代码"这类前提，去树里读调用点，别从
  面板现象倒推。本仓库有两个机制因此白做：`BdsArch` 是 `BdsDxe` 驱动入口装的（不是
  `BdsEntry` 跑起来时），以及模块卡在自己入口握着 TPL 时 `TPL_CALLBACK` 定时器通知
  不会送达——两者都过得了编译、测试与产物验收。
- **补丁序列只追加**：`patches/uefi/` 不改写、不重编号、不填历史空缺（0002–0006 是
  故意撤掉的）。新增补丁必须**从真实序列端点**生成（先把整个序列打到 pinned 版本
  的干净 worktree，再在那儿 diff）：用过期前像生成补丁会静默重复早先补丁的改动，而
  `git apply` 照样接受。加补丁要同时把它写进 `tests/test_uefi_patch_series.py` 的
  `SERIES` 与 `TARGETS`，补丁头要有 `Scope:` / `Limits:`。
- **探针不进补丁序列**：只用来产生一次读数的诊断（停顿标记、协议门控、冻屏驱动）
  属于 `out/` 下的镜像，用 `scripts/onyx-dispatch-probe.py` 的 apply/revert 改动源码，
  revert 必须逐字节还原。带探针的树会被 `check-firmware-inputs.py` 拒绝，这就是它和
  受审树的区别。
- **上机前先预注册**：读数表要在开机前写进 `docs/bringup/*.json`（`why` / `artefacts`
  带哈希 / `predictions` / `does_not_prove`），读数落在两格之间就是方法错，不许四舍
  五入到最近的一格。
- **改动前先跑**：`cd tests && python3 -m unittest discover`，以及
  `porting-record.py check --device . --base origin/main`（必须带 `--base`）。
- **受管路径规则**：`porting.toml` 里每个受管路径（注意 `tests/**` 同时属于
  configuration、firmware、diagnostics 三个领域）改动时，必须在**同一个提交**里
  更新对应领域的 findings，否则 CI 会拒绝。
- 提交信息用祈使句，一条提交一件事；不要擅自加 `Co-authored-by`；不要提交构建
  产物与带设备种子（`UNIXNU_UNIQUE_CHIP_ID`）的文件。
