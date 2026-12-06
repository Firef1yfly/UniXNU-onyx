# UniXNU — Redmi Turbo 4 Pro (onyx)

English | [简体中文](README.zh-CN.md)

**Experimental reconstruction. No boot into the UniXNU menu is claimed yet** —
the firmware runs on the device, dispatches its DXE drivers, starts the UniXNU
application directly from the dispatch path and reaches the menu's ten-second
auto-boot countdown; the panel then shows no menu and the board resets back to
Android. What the panel does show is several screens of `DEBUG` text through the
platform `SerialPortLib`, after which it turns a uniform light blue whose origin
is still being pinned down. No boot option, menu or OS has ever been *reached
visibly*, and nothing has been flashed; every device test used `fastboot boot`
only.

## Current scope

- Target: Redmi Turbo 4 Pro, codename `onyx`, SM8735, running OS `4.0.4.0.XOLCNXM`
  (fingerprint `Redmi/onyx/onyx:17/CP2A.260605.016/OS4.0.4.0.XOLCNXM:user/release-keys`).
- Provisional OS profile: upstream `ipados-17.7.11-21H461`.
- `board.example = false`: this is a real device port, and the upstream example
  guard lets the official firmware step run.
- The selected generic components are not proof of storage, touch, GPU,
  network or power support.
- The minimal DTS retains zero-size DRAM on purpose; no memory range is inferred
  from another SM8735 phone.
- Firmware status in [porting.toml](porting.toml) tracks the bring-up; the menu
  and OS are still unverified on hardware.

## Where the firmware stands

A DEBUG CLANGPDB Mu-Silicium build succeeds, the resulting 3 MiB volume passes
an offline, byte-level acceptance check, and the packed image boots far enough
that the `OnyxPreBootDxe` hand-off (patches `0016`–`0027`) connects the block
devices and console input, finds the firmware volume carrying the application,
loads its PE32 section and calls `StartImage`. The menu then runs with a
ten-second auto-boot countdown ([`menu-payload` config](menu-payload/EFI/UniXNU/unixnu.toml)
`timeout = 10`); when nobody presses a key it boots the default entry, and the
board resets back to Android. The away-from-fastboot time of every attempt is
measured against three control records (35.126 / 35.348 / 36.175 s), so the
timeline — not the panel — is currently the readable channel: the DEBUG log
disappears behind a uniform light blue early in the boot, and the patches
0016–0027 turn each hand-off step into seconds the harness already measures.
Read [the takeover record](docs/TAKEOVER-UEFI.md) before changing anything here.

### How this board ends a boot (measured 2026-12-06)

Three terminal behaviours are now measured, and they bound what any timeline
row can claim:

- an SError/bus fault at scout time resets the board to Android at roughly
  57 s away (the 0030 run) — the only reset mechanism a firmware hang or
  probe can rely on before the application runs;
- `ResetSystem(EfiResetCold)` is a no-op: onyx.dsc links
  `ArmPsciResetSystemLib`, the PSCI SMC returns without resetting, and the
  boot continues (measured by the reset-delimited control,
  `ladder-20261206T055323Z.json`);
- a deliberate `CpuDeadLoop` at scout time does **not** return within the
  ~130 s ladder window (measured by control v2, `ladder-20261206T060841Z.json`).

Consequence: a stall-length code is only decodable when an SError closes the
timeline; `no-return` never proves that the firmware reached the menu, and
panel grey is inconclusive on its own (the stock dtbo declares the panel
`dsi_cmd_mode` — it self-refreshes the last ABL frame).

### The onyx boot loader adds `text_offset` to the jump address

This is the most important board fact discovered so far, and it invalidates every
earlier "accepted by fastboot, black screen" observation:

| Field | stock `boot_a` | stock packer output |
| --- | --- | --- |
| `text_offset` (offset 8) | `0x0` | `0xa7100000` (firmware base) |

The ABL computes `jump = load address + text_offset`. Writing the firmware base in
that field sends the CPU past the end of RAM, so the image reports `Booting OKAY`,
never executes, and the board falls back to fastboot. A self-branching probe shim
hung the device only after that field was zeroed, which confirms the mechanism.

Any packaging step must zero `text_offset` in the packed image after the packer
verifies its own output, and record the original value in `boot.json`.
[scripts/make-menu-image.py](scripts/make-menu-image.py) does this:

```sh
python3 scripts/make-menu-image.py --fd <SILICIUM_UEFI.fd> --dtb <device.dtb> \
  --ramdisk <payload.img> --output out/onyx-menu-boot.img
```

Signing is not the obstacle: a stock image with one byte flipped still boots.

## Verifying a firmware volume

The acceptance check parses the FD bytes — outer compact FV, guided LZMA inner FV,
then FFS module GUIDs read from the UniXNU and Mu_Basecore sources. It also requires
the SEC handoff guard's diagnostic markers to appear in the compact volume, because
`Sec.inf` lives there and not in the decompressed inner volume.

```sh
python3 scripts/accept-firmware.py \
  --fd ../Mu-Silicium/Build/onyxPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd \
  --unixnu ../UniXNU --uefi ../Mu-Silicium --json docs/firmware-acceptance.json
```

Required modules: UniXNU, UniXNUDxe, DarwinBoot, UniXNURamDiskDxe, DiskIoDxe,
PartitionDxe, FAT, English Unicode collation, AdvancedLogDxe. The check is
structural only; it does not prove dispatch, memory safety or boot.

## Checks

```sh
python3 -m unittest discover -s tests -p 'test_*.py'      # 342 tests; upstream-tree ones skip
UNIXNU_UEFI=../Mu-Silicium python3 scripts/check-firmware-inputs.py
python3 scripts/check-payload-config.py ../menu-payload/EFI/UniXNU/unixnu.toml --unixnu ../UniXNU --require-tools
python3 scripts/check-inputs.py --unixnu ../UniXNU       # expected to fail closed
python3 ../UniXNU/scripts/porting-record.py check --device . --base origin/main
```

`scripts/check-firmware-inputs.py` is the board's `[firmware] preflight`, so the
official firmware step runs it too. It compares every file the series touches with
the blob that series records for it — which catches a tree that is one patch old, a
hand edit and a missing file — and refuses a Mu-Silicium `onyx.toml` whose
`uefi_fd` base/size, compression or header version drifted, a `board.toml`
compression setting that disagrees with the firmware's, and an `onyx.dsc`/`onyx.fdf`
that lost the PE alignment, the `FdtLib` mapping, the `-DONYX_FDT_HANDOFF=1` switch
or one of the eight required modules. Without `UNIXNU_UEFI` it skips and says so,
because `unixnu package --dry-run` runs it on machines with no firmware checkout.

The record check is run by CI on every push, and it compares the push range against
`origin/main`: a change that touches an owned path without updating that area's
findings fails. `tests/test_porting_record.py` runs the same command, so that
failure happens locally first.

`check-inputs.py` reports one PENDING item (`dts.memory` wants the compiled DTB);
fail-closed on anything beyond that — do not weaken it to get a green result.

`check-payload-config.py` exists because a payload that looks right can be
silently ignored: `[ui] tools = true` is not read by `Config.c` (Tools is an entry
action), and unknown keys produce no error — the menu then has no way to reach the
QR log exporter.

## Firmware patches

The Mu-Silicium side is carried as a series in [patches/uefi](patches/uefi):

| Patch | Contents |
| --- | --- |
| `0001` | BootShim: keep the runtime FDT and describe shim plus volume |
| `0007` | BootShim: header describes shim plus FD, runtime `x0` preserved, relocation published with `dc cvac`/`dsb`/`ic iallu`/`isb`, overlap resolved by a backwards copy |
| `0008` | SEC: fail-closed FDT/initrd handoff guard, ownership decided before any dereference |
| `0009` | DSC/FDF: UniXNU stack, Advanced Logger, `FdtLib`, PE alignment `0x1000`, `/Brepro` |
| `0010` | host tests for BootShim and the handoff guard |
| `0011` | bring-up report driver: prints the DXE checkpoints through `DEBUG` and stops the board |
| `0012` | UniXNUDxe: direct-start fallback when BDS has no option to start (kept for its registration and markers; `0014` is what actually fires) |
| `0013` | host tests for that boot path |
| `0014` | `DeviceBootManagerLib`: the hand-off happens in `DeviceBootManagerAfterConsole()`, before BDS reads a load option, so `PlatformBootManagerUnableToBoot()` is unreachable while the application is present |
| `0015` | `OnyxBdsFallbackDxe`: dispatched before `Include/DXE.inc` with a PCD-only depex, it stands down when `BdsDxe` installs `BdsArch` and otherwise takes the boot after 30 s - because a deferred module cannot be measured from the panel |
| `0016` | `OnyxPreBootDxe`: sits in `Include/DXE.inc` directly before `GraphicsConsoleDxe` and starts the application on entry, because `BdsArch` is installed by `BdsDxe`'s driver entry (not when `BdsEntry` runs) and a timer callback cannot fire while a module stalls holding the TPL |
| `0017` | moves it directly after the display driver (the only GOP producer, `SimpleFbDxe`) and makes it report whether GOP is installed there - the menu draws with GOP, so the earlier position could only be headless |
| `0018` | moves `UniXNURamDiskDxe` out of `onyx.fdf` (where dispatch never reached it) into `Include/DXE.inc` directly before `OnyxPreBootDxe` - the menu reads its configuration from a filesystem, and the payload ramdisk is the only one a fresh boot has |
| `0019` | moves the start below `ButtonsDxe`, the only module here that publishes a keypad: above it the menu draws and ignores every key |
| `0020` | retries the application load without the boot policy, so a refusal of that step cannot be mistaken for a refusal of the image |
| `0021` | the hand-off reports its result as a full-screen colour through GOP (green/magenta/yellow/red), because the DEBUG log cannot survive the console claiming the framebuffer |
| `0022` | paints cyan immediately before `StartImage`, separating a hang inside the application from a failure before it |
| `0023` | one colour per completed step: blue after the volume scan, grey after the PE32 section read |
| `0024` | one colour before each `LoadImage` attempt: orange for the policy path, purple for the direct retry |
| `0025` | paints white at the module entry (before anything) and navy after the connects, and makes the volume scan countable with a 3 s stall per probed firmware volume |
| `0026` | each dead paint link costs its own timeline seconds (4 s no GOP, 5 s unusable mode, 7 s refused Blt) and the outcome colour is held 20 s |
| `0027` | the outcome stall is length-coded (20/26/32/38 s) and `DeviceBootManagerUnableToBoot` stalls 30 s so the log's last page is photographable before the dead loop |
| `0028` | blink probe: writes two alternating greys straight into the declared display regions — a panel that blinks proves the display still scans what the firmware writes (it never blinked: neither region is scanned) |
| `0029` | blinks `Display_Reserved` and `Display_Demura` on alternating seconds, so the seconds that flash name the scanned region (none flashed: the panel keeps showing ABL's last frame) |
| `0030` | `OnyxDisplayScoutDxe`: a read-only scout at the last visibly-logged dispatch position prints the MDSS revision and every SSPP source window; its first read faulted and reset the board ~22 s in — the base was right (stock DT `mdss_mdp@ae00000`), the display GDSC domain was collapsed |
| `0031` | gates every MDSS access on the DISP_CC GDSCR `POWER_ON` bit and dumps the seven SSPP pipes the stock DT declares; the GDSCR status reads are safe with the domain collapsed |
| `0032` | clears GDSCR `SW_COLLAPSE` and polls `POWER_ON` for 2 ms (the Linux `gdsc.c` enable shape) before touching MDSS; a rail-held domain stops with MDSS untouched |

`0002` and `0003` were withdrawn: their content now lives in `0007`, `0008` and
`0009`. The remaining series applies cleanly, in order, to a fresh
`Firef1yfly/Mu-Silicium` checkout and reconstructs the exact tree that built the
accepted volume — `scripts/check-firmware-inputs.py` checks that by blob, and
`tests/test_uefi_patch_series.py` pins which checkout each patch belongs to (`0012`
targets the UniXNU tree, which `git apply` reaches only with `--directory=package`).

## Bring-up order

1. Keep the device on `fastboot boot` only; never `fastboot flash`.
2. Run one attempt through [scripts/device-ladder.py](scripts/device-ladder.py):
   `boot --image … --confirm-sha256 … --cold-restart` refuses an image that is not
   the hash you named or whose `text_offset` is not zero, writes a record, and
   derives its verdict from the polled device-presence sequence. A single
   `Booting OKAY` is never a pass.
3. Bind the panel to that record with `device-ladder.py attach --photo … --note …`,
   so the frames that show the menu are attached to the image hash that produced
   them instead of to a memory of the run.
4. Reach an interactive UniXNU menu and export one Advanced Logger QR log.
5. Only then qualify the firmware device tree, the payload volume size and the
   kernel path.

If the image stops short of the menu and the panel goes grey, the stop is located
by timing, not by reading pixels: [scripts/onyx-dispatch-probe.py](scripts/onyx-dispatch-probe.py)
places a marker in front of every module of a dispatch window in one build and
turns a single USB-away measurement into the module the dispatch stopped in, with
the predicted times written down before the boot
([docs/bringup/dispatch-window-20261129.json](docs/bringup/dispatch-window-20261129.json),
procedure in [docs/bringup/ladder.md](docs/bringup/ladder.md)).

Before that, `BdsDxe` is the question that has to be answered first: it is a
*deferred* module, so no marker placed by position can say whether it ran.
`scripts/onyx-dispatch-probe.py gates` places markers whose dependency is the
protocol itself - including `gEfiBdsArchProtocolGuid`, which only BdsDxe installs -
and one stopwatch reading names the set that ran
([docs/bringup/dispatch-gates-20261129.json](docs/bringup/dispatch-gates-20261129.json)).

The first milestone is complete when the same image hash cold-boots to an
interactive menu three consecutive times with a log saved for each run.

Common references: [porting](https://unixnu.com/porting/), [UEFI firmware](https://unixnu.com/porting/uefi-firmware),
[device repository](https://unixnu.com/porting/device-repository), [bring-up](https://unixnu.com/porting/bring-up).

## Contributing and license

`main` is protected: changes arrive as pull requests with the
`porting-record / Porting record` check green. Read [CONTRIBUTING.md](CONTRIBUTING.md)
first — the owned-path rule in `porting.toml` is the part that fails a push.

This repository is BSD-2-Clause-Patent (`SPDX-License-Identifier: BSD-2-Clause-Patent`),
matching the UniXNU and Mu-Silicium trees it works with ([LICENSE](LICENSE)). [NOTICE](NOTICE) states what that does *not* cover:
the device's vendor firmware, Apple's sources and the per-device platform seed are
not relicensed by it, and a packed boot image carries every obligation of what it
contains.

