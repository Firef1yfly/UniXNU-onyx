# Device agent guide

This repository owns the board DTS, peripheral wiring, component selections,
firmware inputs, partition layout, and packaging.

## Read first

Read this README and the following UniXNU documentation before changing the port:

| Task | Required reading |
| --- | --- |
| Every port | [Porting](https://unixnu.com/porting/), [device repository](https://unixnu.com/porting/device-repository), [component catalog](https://unixnu.com/reference/components), UniXNU `components.toml` |
| Hardware | [Device tree](https://unixnu.com/porting/device-tree), [matching](https://unixnu.com/drivers/device-tree-matching), selected SoC README, AGENTS, soc.toml and DTSI |
| Component | Its site page, README, catalog build command, dependencies and source |
| Kernel | [Source and patches](https://unixnu.com/xnu/source-and-patches), [patch reference](https://unixnu.com/xnu/patch-reference), selected OS profile |
| Images | [Prelink](https://unixnu.com/concepts/prelink), [payload](https://unixnu.com/concepts/payload), [UEFI](https://unixnu.com/porting/uefi-firmware) |
| Verification | [Building](https://unixnu.com/building), [bring-up](https://unixnu.com/porting/bring-up) |
| Migration | [Migration](https://unixnu.com/porting/migration) |

## Work

Search the catalog and inspect existing component interfaces before adding code.
Match hardware scope, OS ABI, and board dependencies. Shared SoC resources and
operations belong in the selected SoC repository. Reusable drivers and libraries
belong in their component repositories. Use canonical component IDs and preserve
runtime identifiers recorded in the catalog.

Replace every `REQUIRED_` value, set the board name and firmware paths, and select
the complete dependency set. Verify memory ranges, CPU affinities, interrupts,
firmware hashes, and partition geometry from board evidence. Set `example = false`
after completing the inputs. Pin the SoC commit and inspect resolved profiles.

Build with the packaging script from the device repository; every value it needs
comes from board.toml ([package], [os_overrides], the sections the steps read):

```sh
scripts/package.sh --check --os <profile>              # deps, preflight, patches; stops before building
scripts/package.sh --os <profile> --uefi ../uefi-example
```

The platform seed (`UNIXNU_UNIQUE_CHIP_ID`) and the firmware checkout are not in
any repository. `.github/workflows/package.yml` runs the same script on a macOS
runner: run it in a fork, set the seed as the fork's secret, download the images,
then delete the run.

For a Mu-Silicium initrd payload, include `UniXNURamDiskDxe`, DiskIoDxe and
FAT support in the firmware DSC and FDF. Follow
[required firmware integration](https://unixnu.com/porting/uefi-firmware#required-integration)
before building the firmware and boot image.

Record commands, revisions, output paths, results, and unresolved inputs.
Report hardware boot, storage, display, input, and GPU results separately.
Finish both new ports and migrations with the same
[repository checklist](https://unixnu.com/porting/device-repository#completion).
Follow [publication](https://unixnu.com/porting/device-repository#publish), add
the `unixnu` GitHub topic, and update the device revision in UniXNU's
`devices.toml`. Keep this README concise.

## Working in a fork (agent protocol)

Forking is allowed and expected; the upstream body is not writable. If you are an
agent advancing this port in a fork, the work has to be shaped so that it can be
merged here without a second round of repair. That means five things, and none of
them is optional:

1. **Stay on top of upstream.** `git fetch upstream && git rebase upstream/main`
   before the first commit and again before you offer the branch. A branch cut
   from last week's `main` reviews as a different tree than the one that merges.
2. **One idea per commit**, imperative subject, body says why the change is true.
   Never amend or rebase commits that are already on somebody else's branch.
3. **Keep the UEFI patch series append-only.** A change to firmware behaviour goes
   into a new `patches/uefi/NNNN-*.patch` with the next free number. Rewriting an
   existing patch moves work that other people built on; the checker refuses it.
4. **Update the porting record in the same commit** as the change: the areas that
   own the paths you touched. `tests/**` is owned by three areas at once.
5. **Bind every device claim to an artefact.** A bring-up record under
   `docs/bringup/` carries `schema_version: 1` and the SHA-256 of the FD and image
   that were on the wire. If you could not run the device, say so and leave
   `measured` empty; an unmeasured record is useful, an invented one is not.

Then run the handoff check, which is the same script the maintainer runs:

```sh
python3 scripts/check-fork-handoff.py --base origin/main --run-tests --json handoff.json
```

It fails on the five things above and on a dirty worktree, and it prints a
`## Handoff` block - base, areas touched, new patches, records with their hashes,
and what was *not* checked. Paste that block into the pull request body. It is
written to be read by the person merging, and it is the difference between "a
branch that looks done" and "a branch I can verify".

The record check needs a UniXNU checkout (`UNIXNU_HOME`); without one the script
reports a skip. Skips are not passes, and the pull request may not be merged on a
skipped check.

Do not put the platform seed (`UNIXNU_UNIQUE_CHIP_ID`) anywhere in the fork's
commits. Build images in your own fork with your own secret; the upstream
`package.yml` is owner-only for that reason.

## Porting record

Read the device's `porting.toml` and the
[record guide](https://unixnu.com/porting/records) before implementation.
For storage, also read the [UFS guide](https://unixnu.com/porting/ufs).
Update each affected area's findings or evidence with its code change.
The documentation site renders this same record. Follow its schema and
completion levels for both maintainer and agent work.

## Local builds and boot diagnosis

Copy `unixnu.example.toml` to `unixnu.local.toml` in the main checkout and fill
in device inputs using the [configuration reference](https://unixnu.com/reference/configuration#local-build-inputs).
Read [boot arguments](https://unixnu.com/xnu/boot-arguments#apply-arguments)
before changing the command line. Rebuild the payload and boot image after
argument changes. Use the [green-bar diagnosis](https://unixnu.com/guide/debugging#green-bar)
for stalls at loader handoff. Record the last confirmed stage and relevant logs.

## Hardware adaptation

Follow [Port a device](https://unixnu.com/porting/) in order. Read the
[driver adaptation checklist](https://unixnu.com/porting/drivers) before selecting
components. Follow each subsystem guide for board inputs, implementation paths,
archive integration and expected results. Include board-package services such as
brightness, buttons, Wi-Fi, DSP, battery and CPU frequency in the porting record.
