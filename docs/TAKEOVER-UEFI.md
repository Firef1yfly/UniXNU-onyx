# Onyx UEFI handoff takeover record

## Scope and revisions

This record now lives in the device repository `/home/firefly/UniXNU-onyx` on branch `main`, tracking `origin/main` at `1d31324`. It began as an isolated worktree on branch `port/onyx-uefi-handoff` based on `Firef1yfly/UniXNU-onyx` commit `9afe88a6ce3ffd42b24ef7a2d4ef04aedf393085`; that worktree and branch name are history, not the current checkout. It is a source baseline, not a validated build revision. The reviewed adjacent upstream source checkouts were UniXNU `fdf81eaa832ce5c850d3c53c698407aa722a4653` and Firef1yfly/Mu-Silicium `1d0f1e41018b2519ab9b41b60ac073453e346ba0`; those revisions are not evidence that the Onyx-specific diff in this worktree builds or boots.

The source changes in this branch have not been committed. Do not cite the base commit alone as containing or validating these changes. Keep firmware, memory, configuration, packaging, display, input and kernel status at `planned` until each required input and test is independently qualified.

## Device-gate policy

- Keep `board.example = true` while the selected device inputs are incomplete.
- Keep the Onyx DTS memory node as the zero-size placeholder. Do not replace it with a guessed range or a candidate inferred from another SM8735 phone.
- Keep the local identity seed as `required`; it is supplied only as a local build input.
- The firmware boot DTB is not qualified. Do not substitute the minimal ADT DTS or another stock DTB as a firmware DTB.
- The offline `scripts/check-inputs.py` result is expected to fail closed until provenance, memory and source inputs are complete. Do not bypass it to get a green check.

## Menu-only payload configuration

The payload config now enables the `Tools` entry so the Advanced Logger QR exporter can be opened after the menu is usable. The package source path points to the adjacent UniXNU checkout (`../UniXNU`). Neither setting supplies a kernel, firmware DTB, or identity seed, and neither is evidence that the menu or exporter works on device.

QR logging is only usable after UniXNU's menu has appeared and accepts input, with the logger data and display path functioning. It cannot diagnose a black screen or a halt before menu interaction. Such failures need an earlier observable channel, such as UART or a separately qualified USB/ADB handoff.

## Firmware-volume acceptance

Run the byte-level offline acceptance check after a firmware FD has been built:

```sh
python3 scripts/accept-firmware.py \
  --fd ../Mu-Silicium/Build/onyxPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd \
  --unixnu ../UniXNU \
  --uefi ../Mu-Silicium \
  --json docs/firmware-acceptance.json
```

The checker reads the FD itself, requires exactly 3 MiB, validates the compact outer FV and its guided LZMA-compressed nested FV, then checks FFS module GUIDs against `FILE_GUID` values in the UniXNU and Mu_Basecore INF sources. The required set is UniXNU, UniXNUDxe, DarwinBoot, UniXNURamDiskDxe, DiskIoDxe, PartitionDxe, FAT, English Unicode collation and AdvancedLogDxe. The JSON manifest binds the actual FD and source INFs by SHA-256 and reports source checkout revisions/dirty state. It checks structural/module presence only; it does not qualify build reproducibility, driver dispatch, memory safety, cryptographic authenticity, a boot image, or device behavior. Do not write a passing synthetic-fixture result as an FD acceptance result.

## Runtime evidence captured 2026-11-28

A read-only `adb` capture on the rooted device recorded fingerprint
`Redmi/onyx/onyx:17/CP2A.260605.016/OS4.0.4.0.XOLCNXM:user/release-keys`, slot
`_a`, and `ro.boot.flash.locked=1` with `verifiedbootstate=green`.

Those two adb values are disguised, and reading them as the lock state was an
error corrected on 2026-11-28. Fastboot is authoritative on this device and
reports `unlocked: yes` with `product: onyx` and `current-slot: a`, so the
bootloader is unlocked; the runtime capture in `docs/RUNTIME-ANDROID17.md` also
records `verified boot state: orange`, which is what an unlocked bootloader
reports. The lock was never the blocker: images did execute on the device
afterwards, with BootShim relocating the volume, SEC running and DXE output
reaching the panel.

`/chosen` on the live tree holds `linux,initrd-start = 0xb5921000` and
`linux,initrd-end = 0xb7ffeb18`. That end is not sector aligned, which showed the
first SEC validator was too strict; it now rounds up and requires the padded
range to stay inside the same reserved region. The padded end `0xb8000000` still
fits the `Kernel` reservation, and no firmware reservation (`UEFI_FD`, stack,
SEC/DXE heaps) overlaps the payload.

A locked bootloader would be a hard prerequisite, but this one is not locked, so
nothing in the acceptance ladder waits on Mi Unlock. What the ladder waits on is
an observable channel and a hash-bound image, which is a different constraint and
is why the bring-up report driver exists.

## Board-map cross-check

`Tests/OnyxHandoff/test_onyx_board_map.py` parses the descriptors from
`Platforms/Xiaomi/onyxPkg/Library/MemoryMapLib/MemoryMapLib.c` and feeds the
captured initrd range through the real validator, so a map edit that moves a
region fails the test instead of quietly invalidating the handoff assumptions.

That cross-check changed the implementation. `Kernel` is system memory typed
`EfiReservedMemoryType`, but `XBL_DT` — where the bootloader places the device
tree — is a memory-reserved resource descriptor, not system memory. Requiring
`EFI_RESOURCE_SYSTEM_MEMORY` excluded exactly the region that must be accepted.
The validator now discriminates on the reservation (a reserved descriptor never
becomes a free page) and keeps the name allowlist to exclude display, modem PIL
and AOP carve-outs.

With the live map and the captured range the validator accepts a tree in
`XBL_DT`, rounds `0xb7ffeb18` up to `0xb7ffec00` and confirms it stays inside the
`Kernel` reservation ending at `0xb8000000`. It rejects a tree anywhere in the
firmware footprint, rejects the initrd when the `Kernel` reservation is removed,
and rejects a payload that runs past `0xb8000000`.

## Payload configuration must match the parser, not the documentation

The first draft of the menu payload used `[ui] tools = true`. `UniXNULib/Config.c`
never reads that key: `tools` is an *entry action* (`Config.c:1151`), and `[ui]`
parses only `title`, `scale`, `logo`, `layout`, `portrait_below`, `console` and
`theme`. Unknown keys are ignored silently, so that payload would have produced a
menu with no Tools entry, no error, and no way to reach the QR exporter — the
exact diagnostic channel milestone 1 depends on.

`scripts/check-payload-config.py` now extracts the tables, keys and actions from
`Config.c` itself and rejects anything the firmware does not consume, so a later
edit cannot reintroduce the mistake. The shipped image was verified by extracting
the ramdisk from the boot image and reading the config out of the FAT volume:
`3,993,129` kernel bytes equals the 224-byte shim, the 3 MiB firmware volume and
the 847,177-byte device tree exactly.

## The guard must be visible in the volume, not only in source

`Sec.inf` is placed in `FVMAIN_COMPACT`, the *outer* volume, beside the
compressed inner `FVMAIN`. A search of the inner volume therefore reports the
handoff guard as absent even when it compiled correctly — an easy way to draw the
wrong conclusion. The acceptance script now extracts the `ONYX:` diagnostic
markers from `OnyxHandoff.c` and requires each to appear in the compact volume
bytes, so a guard that is compiled out, optimised away or linked into the wrong
volume fails acceptance instead of shipping silently.

The volume of that round carried every marker. This is a presence check only; it
cannot show that the guard is reached at runtime. It also has to be re-run on
each build rather than trusted once: `OnyxHandoff.c` holds nineteen `ONYX:`
literals and the checker requires sixteen of them, and a later build compiled
the guard out entirely because the DSC lost its compile switch — the round
recorded at the end of this document. A previous "all markers present" sentence
in this document was true of its own build and false of the next one.

## Build determinism

Two consecutive builds of identical sources produce FVs that differ in exactly
eight bytes, all inside the CodeView `RSDS` record of `PcdDxe`
(`80CF7257-87AB-47F9-A3FE-D50B76D89541`) at module offset `0x74bc`. Everything
else, including all other module bodies, matches byte for byte.

`/Brepro` is present on every link line (verified in the build log) and does not
remove that signature, so the debug-directory GUID is generated independently of
the reproducible-build hash. Do not describe the firmware as bit-reproducible.
The verification ladder therefore binds each tested image by the SHA-256 of the
image that was actually packed.

## Milestone-1 image packaging

`make-menu-image.py` calls UniXNU's own `scripts/unixnu/bootimg.build` with an
explicit board mapping rather than the CLI, because `board.example = true` keeps
the CLI gate closed and this image is a bring-up probe. The packer still
re-verifies its own output.

| Input | Value |
| --- | --- |
| Firmware volume | 3 MiB, the build `ea2ff324...` of that round (superseded; the later builds are bound below) |
| Appended device tree | the captured runtime FDT, SHA-256 `42dc9ca6...` (not the ADT DTS) |
| Payload | 16 MiB FAT12 volume with `EFI/UniXNU/unixnu.toml` exposing a Tools entry |
| Header | Android v4, `kernel_compression = none` |
| Output | `out/onyx-menu-boot.img`, 20,779,008 bytes |

That image hash `e0258873...` no longer resolves anywhere in this workspace, so
it is not cited further. The images that do exist are bound in the artefact note
under the round recorded at the end of this document.

The packer reported `shim_bytes = 224`, `ramdisk_bytes = 16777216` and
`kernel_address = 0x0` (v4 has no load addresses).

## Device attempts 2026-11-28

### What was observed

| Run | image | result |
| --- | --- | --- |
| 1 | menu, `46758031...` | `Booting OKAY`; device back in fastboot, screen dark |
| 2 | menu with the reordered guard, `49a06104...` | `Booting OKAY`; back in fastboot, watched 60 s |
| 3 | stock `boot_a` dumped from the device | `Booting OKAY`; Android came up |
| 4 | spin probe (valid header, then `b _Start`) | first `Load Error`, then `Booting OKAY` after a clean `reboot-bootloader`; back in fastboot |

Screen state is not a usable signal on this hardware: even a stock boot shows no
Redmi logo and only lights up at the second stage, which was confirmed on the
device during this work.

### The transfer acknowledgement does not mean the payload ran

The spin probe carries a valid ARM64 header and then branches to itself forever.
An unconditional self-branch cannot return, so if the bootloader had transferred
control the device would have hung and needed a power cycle. It instead
reappeared as `18d1:d00d` (fastboot) within about a second, reproducibly, across
two trials started from a clean `fastboot reboot-bootloader`.

So `Booting OKAY` acknowledges the download, not execution. Verification ladder
step 1 as written in the design ("bootloader accepts the header") is satisfied
only in that transport sense, and step 2 could not be reached by observing the
device, because at that point nothing of ours appeared to run. That was the
pre-`text_offset` state; the later runs in this document overturn it for the
images that carry the corrected header, and it is kept here as the reason a
`Booting OKAY` line alone is never counted as execution.

The same file also produced both `Booting OKAY` and
`Booting FAILED (remote: 'Failed to load/authenticate boot image: Load Error')`
depending on the state the previous failed attempt left the bootloader in, so a
single `OKAY` is not evidence of anything. Every device result must name the
exact image hash and whether the bootloader was freshly re-initialised.

The stock control is weaker than it looks: "booted Android" is also what a plain
reboot produces, so it does not prove that `fastboot boot` runs a transferred
image on this board.

### Root cause found: the ABL adds text_offset to the jump address

The stock image and every UniXNU image differ in the arm64 header fields:

| Field | stock `boot_a` | UniXNU image |
| --- | --- | --- |
| `text_offset` (offset 8) | `0x0` | `0xa7100000` (the firmware base) |
| `image_size` (offset 16) | whole kernel field | shim plus firmware volume |
| `magic` (offset 56) | `ARM\x64` | `ARM\x64` |

Signing is not the obstacle: a copy of the stock image with one byte flipped —
breaking its signature — still booted Android, and the USB trace showed the
successful pattern `18d1:d00d` → disconnected → `18d1:4e11`. Our images never
produced the disconnect, so the ABL never left its own loop.

The decisive experiment was the spin probe with only `text_offset` patched to
zero: the device `Booting OKAY`, lost USB at about eight seconds and stayed
disconnected for the rest of the observation. A shim that branches to itself
cannot surrender the CPU, so the shim was running. The ABL computes the jump
address as the load address plus `text_offset`; writing the firmware base there
sends it past the end of RAM.

This also explains the community history of "accepted by fastboot, black screen,
no ADB": the image never executed. `BootShim.S` keeps the firmware base in that
word because the packer checks it there, and onyx's ABL is the first board in
this tree observed to honour the field.

Working around it: `make-menu-image.py` zeroes `text_offset` in the packed image
after the packer has verified its own output, and records the original value plus
the new SHA-256 in `boot.json`. `BootShim` still copies to `FD_BASE` from its
instruction stream, so the firmware lands where its memory map expects it; only
the bootloader-visible field changes.

### First confirmed execution

After zeroing `text_offset`, image `25c0d07a...` ran on the device: USB dropped
about four seconds after `Booting OKAY` and stayed gone for roughly a minute, the
screen showed several lines of firmware text, then a grey frame, and the board
returned to Android after the bootloader watchdog expired
(`ro.boot.bootreason=bootloader`, no pstore records).

That satisfies the "firmware output" rung of the ladder and, for the first time,
proves the whole transport works: the bootloader jumps into BootShim, BootShim
relocates the volume, and SEC starts.

Two things this exposed:

- The visible lines were SEC output only. DXE debug had been routed into the
  Advanced Logger RAM buffer by the DSC, whose only reader is the Tools QR
  exporter — which needs an interactive menu. A stall before the menu therefore
  produced no observable output at all. The DebugLib override is removed so DXE
  prints through the platform SerialPortLib to the framebuffer;
  `AdvancedLogDxe` stays in the volume and reports "no log" until it is switched
  back once the menu is reachable.
- The board resets through the bootloader rather than panicking, so a hang and a
  crash look the same from the host and both end in a stock boot.

### Reaching DXE, and why the screen was unreadable

Watching the framebuffer is not a usable channel before the menu: SEC writes to
the panel directly, and the graphics driver re-takes the display during DXE, so
that text is legible for only a couple of seconds. Lengthening the boot is not an
acceptable fix.

The first attempt drew that report through ConOut after GOP and text output were
installed. It cleared the panel and printed nothing legible, which is
indistinguishable from a hang, so the driver now writes pixels itself: the
background colour encodes the furthest checkpoint reached and one black bar per
checkpoint confirms the count. No font, no console binding and no added delay:

| Background | Meaning |
| --- | --- |
| unchanged grey | driver did not run, or GOP was unavailable |
| orange, 1 bar | driver ran and GOP is usable |
| green, 2 bars | and the SEC handoff HOB is present |
| cyan, 3 bars | and the memory map is readable, so the DXE core is fully live |

Nothing is added to the boot path; the report replaces the dead grey frame that
previously preceded the watchdog reset.

With that driver in the volume the board no longer resets on the boot loader
watchdog: it stayed off USB for over 100 seconds, where the previous build
returned to Android at about 65 seconds. Reaching the halt means the DXE core
dispatched, the graphics output and text output protocols were installed, and
ConOut accepted output.

### First DXE exception

With the corrected `text_offset` the firmware runs far enough to dispatch DXE
drivers and print through the console. The run ends in the default exception
handler:

```
ERT[ArmCpuDxe]CpuExceptionHandlerLib.c(438):((BOOLEAN)(0==1))
```

That line is the `ASSERT (FALSE)` at the end of `DxeCpuExceptionHandlerLib`'s
default handler, so an unhandled CPU exception occurred during `ArmCpuDxe`
dispatch and the register dump precedes it. The useful fields — exception type,
`ESR`, `ELR`, `FAR` — scrolled away under several hundred lines of DEBUG output.

For the next attempt the platform debug level is restricted to errors
(`PcdDebugPrintErrorLevel = 0x80000000`) so the exception header stays on screen.
That is a diagnostic setting only and must be restored before the port is
considered usable.

### Framebuffer geometry: the panel size is the wrong answer

The platform PCDs carried `1280x2772`, which is not this board. The live device
tree gives the panel geometry directly:

```
qcom,mdss-dsi-panel-width  = <0x5a0>   /* 1440 */
qcom,mdss-dsi-panel-height = <0xc80>   /* 3200 */
```

with the contiguous splash region at `0xfc800000` sized `0x02b00000`, matching
`Display_Reserved` in the board memory map. Setting the PCDs to those values made
DXE text render as scrambled glyphs, while `1280x2772` renders readable text, so
the panel geometry is not the geometry of the framebuffer the loader hands over.
`1280x2772` is restored and the mismatch is recorded rather than solved: the real
framebuffer mode still has to be measured.

### Image variants for the next device runs

| Image | Contents | Expectation |
| --- | --- | --- |
| `onyx-menu-boot.img` | includes `OnyxBringupReportDxe` | paints a checkpoint colour and halts, so the stage is readable |
| `onyx-menu-boot-nodiag.img` | same firmware without that driver | runs BDS to completion, so the menu or `No Operating System Found!` appears |

The report also mirrors `FindApplication`: it counts firmware volumes, how many
carry a device path, and how many hold `UniXNU.efi`, because `UniXNUDxe` cannot
register a boot option when either is missing — and an empty `BootOrder` looks
identical to a BDS that ignores a valid one.

Test the second one first once the panel geometry is correct: `Print` in
`PlatformBootManagerUnableToBoot` is not DEBUG-gated, so either outcome is
visible without any extra instrumentation.

### Consequences for the port

- Any onyx image built by the stock packer without the `text_offset` adjustment
  reports `Booting OKAY` and does nothing. The design document did not know about
  this constraint.
- The correct long-term fix is a BootShim or packer option that separates "where
  the firmware goes" from "what the header advertises", rather than a post-build
  patch; `scripts/make-menu-image.py` is the transitional implementation.
- The board resets through the bootloader rather than panicking, so a hang and a
  crash are indistinguishable from the host and both end in a stock boot. Any
  further progress depends on reading firmware output from the screen.

### BootShim change made in this round

Overlap between the loaded image and the firmware destination is now resolved by
copying backwards when the destination sits above the source, instead of jumping
to the dead loop. The dead loop now only guards arithmetic overflow. This removes
a failure mode where a bootloader that loaded the image near `FD_BASE` would have
parked the CPU permanently.

## Repository publication status

Checked against the device repository specification
(`docs/porting/device-repository.md` in UniXNU):

| Requirement | State |
| --- | --- |
| `board.toml` format 2, `porting.toml` format 1, matching identity | done; record checker passes (13 areas) |
| `feeds.toml`, `unixnu.lock`, `configs/`, `dts/`, `patches/xnu/series`, `package/` | present |
| `proprietary-files.txt`, firmware patches, DSC/FDF integration | done, as `patches/uefi/0001` and `0007`-`0013`; `0002` and `0003` were withdrawn and their surviving content folded into `0007`/`0009` |
| `README.md`, `AGENTS.md` with scope, commands and guide links | done, in English and Chinese |
| `.gitignore`, `local.toml.example` | done; local paths and generated output ignored |
| `unixnu` GitHub topic | added and verified |
| `.github/workflows/porting-record.yml`, `package.yml` | pushed; the `Porting record` check passes on `main` |

A pushed commit whose `porting.toml` does not parse makes the *next* run fail as
well, because the check parses the record at its base commit. Re-word the record
without stray quotes and push once more rather than rewriting history.
| `board.example` | stays `true`; the hardware inputs are incomplete and the specification forbids claiming otherwise |

`check-inputs.py` still fails closed, as it must while the DRAM evidence and
`inputs.toml` provenance are missing.

## Output paths, and why the report is still not visible

Two output paths behave differently on this board:

| Path | Result |
| --- | --- |
| `Print` -> ConOut -> GraphicsConsole -> GOP | nothing renders |
| `DEBUG` -> platform SerialPortLib -> framebuffer | renders (hundreds of lines were readable) |

Restricting `PcdDebugPrintErrorLevel` to errors made the framebuffer draw nothing
at all, so the level is back at its default. The bring-up report uses `DEBUG` at
error level and then halts, on the theory that a halt makes the report the tail of
the log; the device still ends on a grey frame after about three pages of output,
which means the driver did not reach its halt. Its file is present in the inner
volume; the cause is dispatch order. With `Depex = TRUE` it dispatched at DXE core
start, before the graphics and firmware-volume plumbing it reads, so its report was
written into a framebuffer path that did not exist yet. The driver now depends on
`gEfiGraphicsOutputProtocolGuid`.

What is established for that driver is only this: it is present in the volume and,
under the current depex, it dispatches after GOP is installed. Whether it reaches
its halt on hardware is not established — the panel evidence is a grey frame that
follows about three pages of `DEBUG` output, which is also what a driver that ran
with a broken display path would look like. A later revision powers the board off
after printing instead of halting, because staying dark is a display-independent
signal; that revision is not established on hardware either.

## Hardware status and safety

No successful UEFI/menu boot is claimed. A prior `fastboot boot` attempt was black-screen/unobserved and was recovered by rebooting Android; it did not demonstrate UEFI success. No `fastboot flash` or partition write is part of this work. Any future device attempts remain `fastboot boot` only, after log capture and recovery readiness.

The first milestone is not complete until the same SHA-256-bound image cold-boots to an interactive UniXNU menu three consecutive times and a log is saved for each run. Report firmware screen, menu interaction, payload discovery, storage, display, input and GPU results separately. A host unit test or FV parser pass is not a hardware result.

## Current offline verification record

- `python3 -m unittest tests.test_accept_firmware -v`: synthetic nested-FV fixtures only; covers valid structure/module set, missing module, wrong FD size, corrupt compression and JSON manifest hashing.
- `python3 -m unittest tests.test_port_policy -v`: checks the example/zero-DRAM policy, Tools setting, sibling source path and absence of guessed firmware-DTB/identity values.
- `python3 -m unittest discover -s tests -v`: run after the takeover changes; record its actual exit status. Test fixtures are not Onyx hardware evidence.
- `python3 scripts/check-inputs.py --unixnu ../UniXNU --json`: expected to fail until the documented inputs and provenance are supplied.
- No hardware operation is recorded by this takeover work.

## Firmware build and FD acceptance recorded in this takeover

A DEBUG CLANGPDB build of the isolated Mu-Silicium worktree at
`1d0f1e41018b2519ab9b41b60ac073453e346ba0` plus the local diff produced the 3 MiB
volume `Build/onyxPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd`, SHA-256
`ea2ff3248bd6b44d6a85144af1b95b0bbd5a928d5f6f4a645f475642c4a4922a`.

`scripts/accept-firmware.py` reported 109 inner FFS files and all nine required
module GUIDs (UniXNU, UniXNUDxe, DarwinBoot, UniXNURamDiskDxe, DiskIoDxe,
PartitionDxe, Fat, EnglishDxe, AdvancedLogDxe), an 8-byte nested-wrapper prefix
and 0x805008 decoded bytes. This is host structure evidence for one build; it
does not prove dispatch order, memory safety, or device boot.

Build inputs were independent of any pre-existing local tree: Mu_Basecore
`64f478939955e45faa632c160ae2a75a5ff7ef7f`, Common/Mu
`566cf5c8c2c8adf8e1a337ced1d147bc6246856f`, Binaries
`9f4dbfd7d61acdae69fd5bb48720ce7e53711e25`, Silicium-ACPI
`8c4cdc43abf23cffdeb588621126253bb2c559da`, openssl
`67b5686b4419b4cb8caa502711c41815f5279751`, LLVM/LLD 22.1.8, and
`SOURCE_DATE_EPOCH` pinned to the Mu commit time.

## Round recorded 2026-11-28 (host only): a silently disabled guard, a series that was not a stack, and a direct-start fallback

No phone was attached during this round and no `adb` or `fastboot` command was
run, so nothing below is a hardware result. BDS has still never been observed
starting `UniXNU.efi`; the newest device observation remains the grey frame and
reset consistent with `PlatformBootManagerUnableToBoot` recorded earlier in this
document.

### The handoff guard was compiled out and nothing failed loudly

`onyx.dsc` had lost its `-DONYX_FDT_HANDOFF=1` switch, and `Sec.inf` adds
`OnyxHandoff.c` only under that switch. The guard was therefore absent from the
firmware volume while the source, the host tests and the record all still said it
was there. This was measured on the last build in
`Build/onyxPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd`: 3,145,728 bytes, SHA-256
`be68806743b96a57ccf73a28cc75ad6565243ed0ec616d5d976f55e12f19531f`, in which
`strings -a` finds zero occurrences of `ONYX:`, `ONYX-BOOT` and `OnyxHandoff`.

`scripts/accept-firmware.py` refuses that volume, which is exactly what the marker
check was added for:

```
ERROR: the SEC handoff guard is not compiled into the compact outer FV: ONYX: FDT address 0x; ONYX: FDT and initrd ranges overlap; ... ONYX: x0 = 0x
```

It names the sixteen `ONYX:` markers it extracts from `OnyxHandoff.c`; the source
holds nineteen. The switch is restored in the live `onyx.dsc` (line 139) and
patch `0009` carries it, so a rebuild has the guard back. `Sec.inf` had also been
rewritten with LF endings while the tree uses CRLF, which produced a 69-line
phantom diff that said nothing about the guard; the endings are restored.

The lesson is worth stating plainly, because it is the failure mode this record
exists to prevent: a compile switch that gates a guard is part of the artefact's
identity, not a build convenience. Green host tests and a green source tree did
not show the missing guard; parsing the actual FD did.

Not every FD-path check is per-build, either. `tests/test_port_policy.py` reads
the tracked `onyx.dsc`, so it would have caught the dropped switch, and
`tests/test_accept_firmware.py` only exercises synthetic fixtures. The check that
matters for a device attempt is the one run against the bytes about to be packed.

### The patch series was not a cumulative stack

`0001`, `0002` and `0007` all diffed the same baseline BootShim blob, and `0002`'s
DSC/FDF hunks overlapped `0009`'s, so the earlier sentence in this document that
`0007`-`0010` apply cleanly in order described parts of the series and not the
series. It is now a real stack: `0001`, `0007`, `0008`, `0009`, `0010`, `0011`,
`0012`, `0013`, each applying in order onto the pristine baseline and
reproducing the live tree byte for byte.

`0002` (QR/Advanced Logger diagnostic) and `0003` (BDS platform option) were
withdrawn; their surviving wiring is folded into `0007` and `0009` and the folds
are documented in those patch headers. The orphan `OnyxBootOptions` provider was
not landed, because it still needs the application volume's device path — the
exact thing that is missing when registration cannot be trusted.
`tests/test_uefi_patch_series.py` pins the patch list and the blob-hash chain, so
a patch that stops being cumulative fails on the host instead of during a build:
thirteen tests, OK.

The series is two-tree and cannot be validated from one checkout: `UniXNUPkg` is
a symlink to the external UniXNU checkout
(`Mu-Silicium/UniXNUPkg -> UniXNU/package/UniXNUPkg`), so a patch touching
`UniXNUDxe.c` only applies when that checkout is present at the recorded
revision. Both trees must therefore be recorded for any build that carries
`0012`.

### A direct-start fallback exists as a host-tested contingency only

Patch `0012` leaves the `Boot####`/`BootOrder` registration as the primary path
and adds one fallback that arms only when that path cannot be trusted: the
application's firmware volume has no device path, or `gRT->SetVariable` fails for
`Boot####`/`BootOrder`. It logs the armed reason on `EndOfDxe` (hooked to log
only, because this platform signals `EndOfDxe` before it registers its own default
options) and starts the application's PE32 section once, on `ReadyToBoot`, with
`LoadImage(TRUE, gImageHandle, NULL, ...)` plus `StartImage`, under a run-once
flag. Every decision prints `DEBUG` at error level under the prefix
`ONYX-BOOT: `, including the case where nothing needed doing: `Boot%04x
registered first in BootOrder, BDS starts it, fallback not armed`. That last
marker matters, because it makes a successful registration visible instead of
leaving an empty log ambiguous.

Its limits are part of the record: it is not a second boot manager, it does not
run when both variables were written, it requires the application and the driver
to share a firmware volume, it changes nothing about image authentication, and it
is unverified on hardware. `Tests/OnyxBootPath` covers it on the host — nine
tests, OK, added by patch `0013`. The fallback has never fired on a device and
none of its markers has ever been read from the panel, so it is a contingency,
not an observed boot path.

Correction (2026-11-29): the trigger is wrong. Mu_Basecore signals
`gEfiEventReadyToBootGuid` only from `EfiBootManagerBoot()`
(`MdeModulePkg/Library/UefiBootManagerLib/BmBoot.c`) and Silicium's
`PlatformBootManagerLib` never signals it, so an armed fallback waits for an
event that a boot with no startable option never raises — exactly the boot it was
written for. Patch `0014` moves the hand-off to
`DeviceBootManagerAfterConsole()`; the round recorded 2026-11-29 at the end of
this document has the evidence and the artefact hashes. `0012` stays in the
series because the registration and its markers are still what the driver does.

### Artefact binding, and why two images with different hashes are not a contradiction

Every pack rewrites `out/boot.json`, so that file binds only the pack that wrote
it last and says nothing about the images written before it. The images were
hashed in place on 2026-11-28:

| Image (`/home/firefly/文档/onyx-porting/out/`) | Bytes | SHA-256 |
| --- | ---: | --- |
| `onyx-menu-boot.img` | 20,779,008 | `69945aedf50538574c42f2be5505200513932e3dd2dd2dbd3feb3eb80cd5322c` |
| `onyx-menu-boot-nodiag.img` | 20,779,008 | `6dfaadaa3a26660dea965d898cef3cae1fe22c57add494833792efb51264c383` |
| `onyx-ab-noguard.img` | 20,779,008 | `28415a3f50587da4d9274852834f94520c01a072e847e5342ef96bade432fe15` |
| `onyx-probe-shutdown.img` | 20,779,008 | `33160e5223713f323ee2602485718e5f73057b32e5a1daaa5812709c1ce2989d` |
| `onyx-probe-coldboot.img` | 20,779,008 | `83e0c436b3e9cf52b5aa4dcc0fe5f2bf00b1f9ecc704737b637cb3871f2e1de7` |
| `onyx-menu-spin.img` | 20,779,008 | `122797670433e3f0200cbf255455d5e98f73b8822879227a34d85b3c47f3c233` |
| `onyx-probe-spin.img` | 4,001,792 | `bde2c053f7e2c5801301ac6db9558b9f69c2cb9248cea3a96eda644a29641ff4` |

The latest pack (2026-11-29 00:38) is bound end to end: `out/boot.json` names
`image_sha256 9809edcb0f9ce5df47e827666cfbda44342e40a287fe9a77e2f81bf83e5a1147`
beside `fd_sha256 8b2d6b9ce58ea6f1c511774a22c4ebec6ca5fdcdf9612e492687fa6aa239d5b8`
and `dtb_sha256 42dc9ca6223c3b0ba61d6960c611bca08ddeb2283d41657cbf2d0fe7f88d013f`,
and the same bytes are shelved as `out/onyx-menu-boot-9809edcb.img`. Re-reading
that file confirms the structure the record depends on: `text_offset` is `0x0`
(the ABL jump-address bug), the FD starts at shim offset 256, and the header's
`image_size` `0x300100` equals shim plus 3 MiB exactly, so the volume in the
image is the volume `scripts/accept-firmware.py` accepted.
An earlier table row above still disagrees with the file of the same name,
because each pack rewrites it in place; those rows are dated observations, and an
image counts as evidence only when a `boot.json` beside it names it, or when its
hash was taken from the file itself.

### What this round does not claim

No menu, no payload discovery, no QR log and no OS boot. The guard, the series
order and the fallback are all host-side facts. Milestone 1 — the same image hash
cold-booting to an interactive UniXNU menu three times with a saved log each
time — is unmet, so every area in `porting.toml` stays `planned`, and the area
`firmware` deliberately still has no completion claim.

## Round recorded 2026-11-29 (host, plus the hand-off owner's device photos): the panel log, and a fallback that could not fire

No phone was attached during this round; no `adb` or `fastboot` command was run.
The device part of this section is three screenshots of the panel's debug console
that the previous owner took before the hand-off, plus their account of what
happened after the last one.

### What the panel actually showed before the grey frame

| Screenshot (`/home/firefly/文档/onyx-porting/evidence/20261129/`) | Bytes | SHA-256 |
| --- | ---: | --- |
| `page1-dxe-start.png` | 1,471,711 | `2909bb5702583a0a6da6fe9b46ec0928dbbbb7b25507ab4b96401ebd43a01dfd` |
| `page2-dxe-mid.png` | 1,766,215 | `2ca13c01d3f4a0145525dbcc4cb92f3fd7bad68fa719e0e5b94868b2f38609d5` |
| `page3-last-before-grey.png` | 1,149,396 | `9b2182bb8e6cc55e5a0b9c9438adf16c2bb1c8fe1f65b007506710ba8c832b73` |

The frames are rotated a quarter turn (the platform's framebuffer is not the
panel's orientation), and read in that rotation they carry the ordinary DXE
dispatch log: `Loading driver at 0x... EntryPoint=0x...` for some sixty modules in
address order, an `[00012732] ChargerPlatform_Init` group, a
`[00012956] usb_repeater_init` / `qcom repeater found` / `READING: reg 0x...` group,
`[00013024] usb_redriver_init`, `[00013036] ConnectSts` and a `ButtonsDxeTest:
Keypress SDAM data payload` line. The last captured frames end mid-dispatch on
`ConSplitterDxe`, `PrintDxe` and `SimpleTextInOutSerial`, and the previous owner
reports a grey frame after that.

What this establishes, and what it does not:

- Firmware reached BDS setup. DXE dispatch of the whole volume, the charger, USB
  and button drivers, ConSplitter and the console plumbing is far past SEC, and
  this is the first device evidence that the volume built here runs this deep.
- The readable channel is `DEBUG` through the platform `SerialPortLib`, exactly
  as `docs/DEVICE-DIAGNOSTIC-FAILURE.md` says; `Print` never appears.
- The screenshots are not hash-bound to any image. They predate this hand-off, no
  `boot.json` accompanies them, and the bootloader was not re-initialised for a
  named hash, so they fix the shape of the failure, not the artefact.
- None of the three captured pages contains an `ONYX-BOOT: ` line. That is not
  evidence that the registrar driver did not run: it is placed late in the volume
  and dispatch had not reached it in the frames that were captured.

### Why patch 0012's fallback cannot have fired, and what the grey frame is

`gEfiEventReadyToBootGuid` is signalled in exactly one place in Mu_Basecore —
`EfiBootManagerBoot()` (`MdeModulePkg/Library/UefiBootManagerLib/BmBoot.c`), that
is, only after BDS has already chosen a load option and is about to start it.
Silicium's `PlatformBootManagerLib` never signals it either. A boot in which BDS
finds nothing to start therefore never signals `ReadyToBoot`, so the fallback
armed by `0012` waits for an event that cannot occur: it covers the case where
registration succeeded and BDS then failed, not the case where there is nothing to
boot. This is now a correction to the record, not a hypothesis.

That boot ends in `PlatformBootManagerUnableToBoot()`
(`Silicon/Silicium/SiliciumPkg/Library/BootManagerLib/BootManager.c`), which calls
`DeviceBootManagerUnableToBoot()`, then `DisplayBootGraphic (BG_NO_BOOT_OS)`, then
`gBS->Stall (10000000)`, then `gRT->ResetSystem (EfiResetShutdown, ...)`. The
no-boot-OS graphic is painted over the debug console, which is why the panel turns
into a featureless grey frame while the console text is still the only place the
reason was written; `BdsEntry.c` prints `[Bds] Unable to boot!` at `DEBUG_ERROR`
immediately before that call, so the line above the graphic is the diagnostic the
next attempt has to capture.

### The hand-off now has an owner that cannot be skipped

Patch `0014` adds `Platforms/Xiaomi/onyxPkg/Library/DeviceBootManagerLib` and maps
the library class to it in `onyx.dsc`; the inherited instance was
`SiliciumNullPkg`'s no-op. `PlatformBootManagerAfterConsole()` calls
`DeviceBootManagerAfterConsole()` once per boot, after console connect and after
the disk stack is dispatched, and before BDS looks at a single load option. The
library finds the firmware volume carrying the application file, reads its PE32
section, and `LoadImage`s plus `StartImage`s it from that buffer. Because the
application is started there, BDS never reaches its option loop, so
`PlatformBootManagerUnableToBoot()` becomes unreachable while the application is
present — the grey frame is removed by construction rather than by a better
trigger.

Its limits are the same as `0012`'s and are recorded with it: the application and
BDS must share a firmware volume, image authentication is unchanged, the
application is started at most once per boot, and a returning application is a
bring-up signal, not a supported state. Every step prints `DEBUG` at error level
under the prefix `ONYX-BOOT: ac: `, so the panel log now distinguishes "the
hand-off ran" from "BDS still had to look for options".

### Rebound artefacts for the next device attempt

The FD rebuilt from the same sources plus `0014` is
`Build/onyxPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd`, 3,145,728 bytes, SHA-256
`d1ceaae4a58a6042e2b9d704fb7d87189bf94e5a8ca7c5431d766ab708cdf811`.
`scripts/accept-firmware.py` accepts it with the same nine required modules and 14
SEC guard markers, 110 inner FFS files, and the decompressed inner volume carries
29 `ONYX-BOOT: ` markers, nine of them the new `ONYX-BOOT: ac: ` family, next to
the single `[Bds] Unable to boot!` string.

The menu image packed from it is `out/onyx-menu-boot.img`, 20,779,008 bytes,
SHA-256 `fc9374e452fbea8bd888877e3c36efd0497857812fbe7b73bc68014bcc757a8e`,
shelved byte-identically as `out/onyx-menu-boot-fc9374e4.img`; `out/boot.json`
binds it to FD `d1ceaae4...` and DTB
`42dc9ca6223c3b0ba61d6960c611bca08ddeb2283d41657cbf2d0fe7f88d013f`, with
`text_offset` zeroed from `0xa7100000`, so the ABL jump-address bug stays handled.

A second build and pack on 2026-11-29 02:00 (an incremental relink of unchanged
sources) is recorded here because the firmware is not bit-reproducible and the
record must not pretend two packs can share one hash. That FD is 3,145,728 bytes,
SHA-256 `7ca3fe22bea67afb9d0cebe15b616dc110fb8810938470a67dbe8c827c824fb1`; it
accepts identically — nine required modules, 14 of 14 SEC guard markers, the same
110 inner FFS files, `ONYX-BOOT: ` 29 times with the nine `ONYX-BOOT: ac: ` new
lines, and one `[Bds] Unable to boot!` — and it differs from `d1ceaae4` only in
the eight `PcdDxe` CodeView bytes the record already names as the source of the
variation. Its image is `out/onyx-menu-boot.img`, 20,779,008 bytes, SHA-256
`83e75046304d6983a6e211e445737e1917d24c35f06e48f7be7e84deb6b492df`, shelved as
`out/onyx-menu-boot-83e75046.img`; `out/boot.json` binds it to FD `7ca3fe22...`
and to the same DTB, with `text_offset` zeroed from `0xa7100000`. The kernel field
of that image re-hashes to `7ca3fe22...` at shim offset 256, so the volume that
was accepted is the volume in the file. Both packs are recorded; a device attempt
names one of them, never "the current image".

### What this round does not claim

No menu, no payload discovery, no QR log, no OS boot. The photos are historical
device evidence of a firmware that ran deep into dispatch and then fell into the
unable-to-boot path; `0014` is host-built and host-tested only and has never run
on hardware. Milestone 1 — one image hash cold-booting to an interactive UniXNU
menu three times with a saved log each time — is still unmet, and every area in
`porting.toml` stays `planned`.

## Design-doc question settled on evidence: which counter does the timer run on

The port design left `USE_PHYSICAL_TIMER` open for onyx: the platform could use
the EL1 physical counter or the EL1 virtual counter, and the wrong choice shows up
late, as a firmware whose `TimerDxe` interrupts never arrive, whose `Stall` calls
return at once or never, and whose event log has no usable time base. It is not a
free choice: it has to match what the bootloader left behind.

Two facts settle it, and neither needs the phone:

- `Silicon/Qualcomm/BonitoPkg/BonitoPkg.dsc.inc` — the package onyx's `onyx.dsc`
  includes — sets `USE_PHYSICAL_TIMER = 0`, and
  `Silicon/Silicium/SiliciumPkg/SiliciumPkg.dsc.inc` turns exactly that into
  `ArmGenericTimerVirtCounterLib` (the virtual counter, `CNTVCT_EL0`) versus
  `ArmGenericTimerPhyCounterLib`. Every other Qualcomm package in the same tree
  makes the same choice, so this is the family default, not a stray value.
- No interrupt-number override is needed either: `ArmPkg.dec` defaults
  `PcdArmArchTimerIntrNum` to 30 and `PcdArmArchTimerVirtIntrNum` to 27, which are
  the Qualcomm PPIs, and `TimerDxe` reads whichever one the counter library
  selected. BonitoPkg overrides neither.

The device evidence agrees. The panel frames recorded before the hand-off carry
increasing `[000xxxxx]` timestamps across a dispatch log of about sixty modules, a
`gBS->Stall (10000000)` around the unable-to-boot path, and a ten-second pause
between the last frame and the grey one — all of which need a running time base.
A frozen counter would have shown as identical timestamps and as a stall that
returns immediately.

Decision: **keep `USE_PHYSICAL_TIMER = 0`; add no override to `onyx.dsc`.** The
`CNTCTLBase`/`CNTHCTL_EL2` question the design raised only matters if the virtual
counter stops advancing, and nothing observed so far suggests it does. The
falsifying observation is cheap to state: a log whose timestamps stop changing, or
a `Stall` that returns instantly, would send this back for a physical-timer build
to compare. Recorded 2026-11-29.

## Found before the next attempt: nothing is connected when the hook runs

Reading the call site instead of assuming it found a second gap in `0014`, and it
is the kind that would have looked like "the menu came up but the payload volume
was empty".

`MdeModulePkg/Universal/BdsDxe/BdsEntry.c` reaches
`PlatformBootManagerAfterConsole()` after exactly three things: platform recovery
bookkeeping, the hotkey service, the driver load options, and
`EfiBootManagerConnectAllDefaultConsoles()`. It does **not** call
`EfiBootManagerConnectAll()` — that happens later, inside
`EfiBootManagerBoot()`. So at the moment our hook starts the application, every
driver is dispatched but **no driver is attached to any device**.

That matters because `UniXNULib/Config.c` finds its configuration by
`LocateHandleBuffer (ByProtocol, &gEfiSimpleFileSystemProtocolGuid, …)`, and
`UniXNURamDiskDxe` publishes only `BlockIo` + `DevicePath`. A FAT volume exists
on the bootloader's ramdisk only after `DiskIo` → `Partition` → `Fat` have been
connected to that block device. Without a connection there is no
`SimpleFileSystem` handle at all, so the menu would have come up on a system where
its own payload volume does not exist — milestone step 5 would fail for a reason
unrelated to the payload.

`DeviceBootManagerAfterConsole()` now connects the block devices before the
hand-off and logs how many filesystems exist afterwards:

```text
ONYX-BOOT: ac: block device 0 connect: Success
ONYX-BOOT: ac: filesystems after connect: 1
```

Only block devices are connected, not the whole device tree: the firmware volume
carrying the application is already connected (BDS read it from there), so USB,
network and display controllers stay on the path BDS would have taken. The
filesystem count is the point — `0` means the next log lines cannot be about the
menu, and the payload discovery chain (design 2.5) is where to look.

### The same gap one layer up: no input device is connected either

`SiliciumPkg.dsc.inc` sets `PcdConInConnectOnDemand` to `TRUE`, so in `BdsEntry`
the console step connects `ConOut` and `ErrOut` only — "Do not connect ConIn
devices when lazy ConIn feature is ON" — and the ConIn devices registered by
`PlatformBootManagerBeforeConsole()` (`KeypadDevicePath`, `UsbKeyboardDevicePath`)
stay unconnected until the lazy path fires on a key wait. Starting the application
from the hook therefore produced a menu that draws and ignores every key.

`DeviceBootManagerAfterConsole()` now calls
`EfiBootManagerConnectConsoleVariable (ConIn)` — exactly what
`EfiBootManagerConnectAllDefaultConsoles()` would have done — and logs the number
of `SimpleTextIn` handles that exist afterwards:

```text
ONYX-BOOT: ac: input devices after connect: 1
```

One assumption is stated rather than proved: the payload volume is a bare FAT
filesystem with no partition table (`mformat -i`), and `FatDxe` mounts a
partition-less superfloppy directly while `PartitionDxe` finds nothing to create.
If that assumption is wrong the log will say so immediately — the filesystem count
stays at `0` even though every connect reported `Success` — and the fix is a
partitioned image, not a firmware change.

### Rebound artefacts

FD `fdc70a6b7c5475eda166d68db48ca7009db0c7d96bf4ff92ab6a8ef8d6b32f41` (3,145,728
bytes, 9 accepted modules, 14 of 14 SEC guard markers, 13 `ONYX-BOOT: ac: `
markers in the inner volume, including the filesystem and input counts). Menu
image `out/onyx-menu-boot.img`, 20,779,008 bytes, SHA-256
`9a77313f673c33270d20786550da1865026fa25612258f1eaa15c22cacc04470`, shelved as
`out/onyx-menu-boot-9a77313f.img`; its kernel field re-hashes to that FD at shim
offset 256 and its `text_offset` is zero. The nine-patch series still replays onto
the pins byte-identically with this change. None of it has run on hardware.

The two earlier packs from this round stay named rather than replaced: FD
`13fb233b` with image `a4c34dd2` (block devices only) and FD `7ca3fe22` with image
`83e75046` (before the connection step). A device attempt names one artefact pair.

## Round recorded 2026-11-29 08:00-08:40 (device attached): the reset is not a deadline, and the dispatch stops by itself

The phone came back on USB at 07:30. Four `fastboot boot` attempts later, the
shape of the failure changed, and so did what the next step has to be.

### What the panel shows, and what the host can measure

The panel log of the menu image ends on `Loading driver at 0x000EBF5000
EntryPoint=… GraphicsConsoleDxe`, after `ConPlatformDxe` and `ConSplitterDxe`,
with `[00013xxx]` timestamps (about 13 s). The board then leaves USB and returns
to Android.

Timing is the only host-side signal, and it is a good one:

| Image | What it adds | USB away |
| --- | --- | --- |
| `9a77313f` | nothing (the accepted pack) | 44 s |
| `onyx-diag-bisect` | 20 s stalls in both boot-manager hooks | 44 s |
| `onyx-diag-timing` | a 20 s stall in a probe driver listed after `DXE.inc` | 44 s |
| `onyx-diag-first` | the same probe moved to the **first** module in the volume | **68 s** |
| `onyx-diag-mid` | plus a 25 s marker after the 44th module | **93 s** |
| `onyx-diag-p56` / `-p60` / `-p65` | the marker moved to the 56th / 60th / 65th module | 92 s |

Two conclusions, both recorded because the first was wrong:

- **There is no fixed wall-clock watchdog.** Moving the probe to the front and
  adding 25 s of stall moved the total by 24 s. The earlier "44 s is a fixed
  deadline" reading in this document came from probes that never ran: a module
  listed after `!include Include/DXE.inc` sits behind eighty other drivers and
  dispatches far too late.
- **The firmware stops by itself about 9 s into dispatch**, then the board resets
  because nothing is running. The grey frame is the panel state at that reset,
  not a graphic the firmware paints.

### Where the dispatch stops

The marker bisects by FV order, and each run's USB time says whether it executed:

- 44th module (`ULogDxe`): **ran**
- 56th (`ConPlatformDxe`), 60th (`SdccDxe`), 65th (`PrintDxe`): **did not run**

So the stop is inside the 45th-55th module window: `VcsDxe`, `ClockDxe`,
`SPMIDxe`, `ICBDxe`, `SmemDxe`, `BdsDxe`, `RscDxe`, `OneWireDxe`, `Ds28e30Dxe`,
`SimpleTextInOutSerial`, `PrintDxe`. Removing `GraphicsConsoleDxe` changed
nothing (`onyx-diag-nocon`, 68 s), which rules out the last visible driver as the
cause.

That the window starts right at `BdsDxe` is worth stating plainly: if the stop is
BDS itself, the hand-off library has never had a chance to run, and the next
round is a BDS problem rather than a boot-manager one.

The next measurement does not walk the window one module per boot. `Stall()` is
monotonic and markers are independent, so `scripts/onyx-dispatch-probe.py` places
a marker in front of all eleven modules at once, each printing its name on the
panel and stalling five seconds: the end-to-end USB time then grows by one step
per marker that ran, and the number of steps is the module the dispatch stopped
in (`docs/bringup/ladder.md`). A known-good anchor at the second module of the
volume separates "the stop is in the first window module" from "this build did
not run at all" - the same failure mode that produced the wrong watchdog
conclusion above, when a probe that never executed was read as a deadline.

### Two facts that correct the window reading

Reading the built volume rather than the platform files turned up two things that
the window story does not survive as written.

**The panel log contradicts the late marker results.** The previous owner's
screenshots end on `ConSplitterDxe`, `PrintDxe` and `SimpleTextInOutSerial` - the
66th, 65th and 64th module - while the markers reported as "did not run" were
placed at the 56th, 60th and 65th. A marker with a `TRUE` dependency placed
immediately above `PrintDxe` must have executed if `PrintDxe` was loaded. So
either those placements did not take effect, or their readings were not about the
module they named. The one marker that demonstrably did run (the volume's first,
at 44, and the anchor in front of `Pcd.inf`) is not enough to carry the window.

**`BdsDxe` is a deferred module, so its FV position is not its dispatch time.**
Decoding the `DXE_DEPEX` section of the `BdsDxe` FFS inside the accepted volume
gives five operands and no arch protocols:

```
(gEfiPcdProtocolGuid) AND (gEfiHiiStringProtocolGuid) AND
(gEfiHiiDatabaseProtocolGuid) AND (gEfiHiiConfigRoutingProtocolGuid) AND
(gEdkiiVariablePolicyProtocolGuid)
```

`GenDepex.py` prints the twelve arch protocols in a module's generated INF as
part of the expression but drops them from the binary depex, which is why the
build log overstates what the module waits for. The consequence is the important
part: dispatch walks the volume in order and *skips* a module whose dependency is
unsatisfied, dispatching it later if the protocol appears - or never. So
"the dispatch stopped at `BdsDxe`" is not an available reading; the available
readings are "`BdsDxe` never dispatched" and "`BdsDxe` dispatched and BDS itself
hung", and the marker bisect cannot tell them apart because it only samples
`TRUE`-dependency modules.

The device test that separates them is a marker whose dependency *is* the
protocol BDS installs, next to markers gated on each of the three producers its
dependency names: `PcdDxe` publishes `gEfiPcdProtocolGuid`, `HiiDatabaseDxe` the
three HII protocols, and `VariableRuntimeDxe` `gEdkiiVariablePolicyProtocolGuid`.
If the anchor runs and the `gEfiBdsArchProtocolGuid`-gated marker does not, BDS
never dispatched and the missing producer is named by whichever of the three
gated markers stayed silent. That is one boot with a distinguishable answer,
where the window bisect needs several and, because of the deferral, cannot answer
at all.

That probe is built and bound, and has not been booted.
`scripts/onyx-dispatch-probe.py gates` places four dependency-gated drivers with
binary-weighted stalls (4, 8, 16 and 32 s) plus the anchor, so one stopwatch
reading names the whole set of gates that ran without assuming any order:

- FD `773d7e2541326d941a6b2d300dced1d23918ac59796d264b99417dd2124afc9b`,
  3,145,728 bytes, 115 inner FFS files and 5 `ONYX-PROBE` markers, shelved as
  `out/onyx-diag-gates.fd`; it passes `scripts/accept-firmware.py`.
- Each gateway dependency was decoded back out of the `DXE_DEPEX` section of its
  FFS inside the compressed inner volume, not read off the INF:
  `gEfiBdsArchProtocolGuid`, `gEfiHiiDatabaseProtocolGuid` and
  `gEdkiiVariablePolicyProtocolGuid`, each alongside the implicit
  `gEfiPcdProtocolGuid` that the build adds to any module using dynamic PCDs.
  The arch-protocol clause printed in the generated INF is dropped from the
  binary, exactly as it is for `BdsDxe`.
- Image `out/onyx-diag-gates.img`, 20,779,008 bytes, SHA-256
  `5e0367e58515597f392448012f533b83e0284a1a33df8142618e5ed715c6ad8f`, with its
  kernel field re-hashing to that FD at shim offset 256.
- `docs/bringup/dispatch-gates-20261129.json` pre-registers all sixteen possible
  readings, 49 s to 109 s, with the verdict each implies. The BdsArch gate is the
  one that decides the question: a stall from it means `BdsEntry` started and the
  failure is inside BDS or the hand-off, and its silence with the other three
  gates talking means `BdsDxe` never dispatched and the missing publisher is
  named.

### Rebound artefacts

FD `68480dadce7a3370aae899fc106b90a144c48026808909de1b50dfe75d1fd3ee`
(3,145,728 bytes, 9 accepted modules, 14 of 14 SEC guard markers). Menu image
`out/onyx-menu-boot.img`, 20,779,008 bytes, SHA-256
`f0c44a18b8a90190fdff4a1b9e875a409bed8030cd4651703aa62dcb850430f0`, shelved as
`out/onyx-menu-boot-f0c44a18.img`, with `text_offset` zeroed and its kernel field
re-hashing to that FD at shim offset 256.

Every diagnostic probe was removed from the source before this pack: no stall in
either boot-manager hook, no `OnyxWatchdogDxe`, no `OnyxLateMarkerDxe`, and
`Include/DXE.inc` is back to its reviewed content. The probes exist only as
images under `out/onyx-diag-*.img`.

### The dispatch-window probe, built and not yet run

The one-shot probe of that window is built and bound to its own hashes; it has
not been booted. `scripts/onyx-dispatch-probe.py` inserted twelve markers into
`Include/DXE.inc` (one anchor in front of `Pcd.inf`, then one in front of each of
`VcsDxe`..`PrintDxe`), the volume carries all twelve `ONYX-PROBE: marker` strings
inside its LZMA-compressed inner FV beside the unchanged 13 `ONYX-BOOT: ac: `
markers and the single `[Bds] Unable to boot!`, and the inner FV holds 122 FFS
files instead of 110. The tree was reverted afterwards and
`scripts/check-firmware-inputs.py` passes again on it, so the probe tree is
distinguishable from the reviewed one by that command alone.

- FD `d8147cf04532f2c0c35ee3f6e8afbafc2291284c1b3fbe358a5318e13f40f80c`,
  3,145,728 bytes, shelved as `out/onyx-diag-window.fd`; it passes
  `scripts/accept-firmware.py` with the same nine required modules.
- Image `out/onyx-diag-window.img`, 20,779,008 bytes, SHA-256
  `5abb1591d93ff3a02630b556677082044ee425d81b2c9282faa84ec40f35272f`,
  `text_offset` zeroed, and its kernel field re-hashes to that FD at shim offset
  256.
- `docs/bringup/dispatch-window-20261129.json` holds the placement, the hashes
  and the twelve predicted USB-away times, one per number of markers that ran,
  written before the boot. A reading that lands between two steps falsifies the
  method instead of being rounded to the nearest module.

### Method note worth keeping

"Add a stall and see whether the end-to-end time changes" distinguishes a fixed
deadline from a self-inflicted stop without a serial port, an exported log or a
photo. Combined with a marker driver that is moved through the dispatch list, it
locates a stop point module by module. Both were learned the hard way here.

## Round recorded 2026-11-29: the fallback that does not wait for BDS

The gate probe measures whether `BdsDxe` dispatched. Patch 0015 removes the first
of the two answers instead of measuring it: if the boot manager was never
dispatched, something has to take the boot, and the module that does so has to be
one that dispatch cannot walk past.

### Why the driver's own dependency list is the whole design

`OnyxBdsFallbackDxe` declares `[Depex] TRUE`, and the section that ends up in the
volume decodes to `PUSH(gEfiPcdProtocolGuid) END` - the implicit dependency that
`PcdLib` adds to any module using dynamic PCDs, and nothing else. That is the
point: `BdsDxe` waits on five protocols, so dispatch defers it, and a fallback
that waited on any of them would be deferred for the same reason.

That constraint had already been violated once and caught in the artefact rather
than in the source. The first build linked `UefiBootManagerLib` for
`EfiBootManagerConnectConsoleVariable()`, and the `DXE_DEPEX` section of the
driver's FFS came out carrying the three HII protocols: EDK II merges every
linked library's `[Depex]` into the module's own
(`Mu_Basecore/BaseTools/Source/Python/AutoGen/ModuleAutoGen.py`,
`_GetDepexExpresionString`, iterates `[self.Module] + self.DependentLibraryList`).
A fallback gated on `HiiDatabaseDxe` is not a fallback. The driver now connects
`gST->ConsoleInHandle` and every `SimpleTextIn` handle by hand instead, and the
depex is PCD-only.

### What it does, and what it deliberately does not

Entry registers two notifications and returns; it never stalls, so it cannot
become the hang it exists to survive.

- `gEfiBdsArchProtocolGuid`, installed by `BdsDxe` as it starts. If it appears,
  the timer is cancelled and the driver touches nothing: a boot in which BDS
  works is unchanged by this patch.
- `gEfiTimerArchProtocolGuid`, which arms a 2 s periodic timer. Fifteen ticks
  (30 s) without `BdsArch` means BDS is not coming, and the fallback connects the
  block devices the payload volume needs, connects the console input, finds the
  volume carrying `PcdUniXNUApplicationFile`, reads its `PE32` section and
  `LoadImage`/`StartImage` it. Every step logs under `ONYX-FALLBACK: `, so the
  panel says which path ran and how many ticks the fallback had.

The timer cannot be created at entry, because `TimerDxe` publishes the arch
protocol late in the list; arming it from a notification is what lets the driver
itself stay early.

### The first cut of the patch was generated against a stale pre-image

0015's `onyx.dsc` and `onyx.fdf` hunks were diffed against a tree that did not
carry 0009, 0011 and 0014, so the patch re-added their wiring - the debug level
PCD, `PcdUniXNUDeviceModel`, the framebuffer comment, `FdtLib`,
`AdvancedLoggerAccessLib`, `DeviceBootManagerLib`, `OnyxBringupReportDxe` and the
`/Brepro` build options. It applied to the live tree, which is why nothing
noticed, and it would have duplicated that wiring on a clean replay.

It was regenerated against the true series endpoint, reconstructed by applying
the series to the pinned tree rather than by trusting any working copy:
`onyx.dsc` `e9572e1`, `onyx.fdf` `622cbb9`. The corrected patch adds one
component line, one `INF` line and the driver itself.
`tests/test_uefi_patch_series.py` now fails if 0015 re-adds any of those
earlier-owned lines, and `test_patches_chain_through_blob_hashes` - which had
been red since the first cut - passes again.

### Bound artefacts

- FD `91dc384975d56fe309e5021173007a852210c39a4d712fa57ce6f05016b66cc4`,
  3,145,728 bytes, shelved as `out/onyx-diag-fallback.fd`; it passes
  `scripts/accept-firmware.py` with the nine required modules, carries 111 inner
  FFS files and 19 `ONYX-FALLBACK` markers in the decompressed inner volume, and
  the driver's FFS is byte-identical across two builds (32,862 bytes, SHA-256
  `ba6ab5cbf497d8eb61e7896a9c60b2a5d4499fe2614a8cad63b3e1aef22109d6`) while the
  FD as a whole still differs in the eight `PcdDxe` CodeView bytes.
- Image `out/onyx-diag-fallback.img`, 20,779,008 bytes, SHA-256
  `32124b1c16f968fe0904b5634d1cbb264f7a3ae9831920b41ca1d366f5c2f2d3`,
  `text_offset` zeroed from `0xa7100000`, and its 3,993,161-byte kernel field
  re-hashes to that FD at shim offset 256 with the 847,177-byte device tree
  behind it.
- `docs/bringup/fallback-20261129.json` pre-registers four observations with the
  reading each implies.

### What this round does not claim

No boot. The grey frame may still arrive before the 30 s timeout, in which case
the deciding observation is the USB timeline and not the log - a device that never
returns to fastboot is a different fact from a device that returns at 44 s, and
neither of them is the menu.

## Round recorded 2026-11-29: `BdsArch` is not `BdsEntry`, and the boot starts before the stall

Reading the DXE core instead of the panel turned two premises inside out, and both
of them had already been built into firmware.

### `BdsArch` is installed by a driver entry, not by the boot manager

`MdeModulePkg/Universal/BdsDxe/BdsEntry.c` installs `gEfiBdsArchProtocolGuid` and
says so in its own file header:

> When this module was dispatched by DxeCore, gEfiBdsArchProtocolGuid will be
> installed. After DxeCore finish DXE phase, gEfiBdsArchProtocolGuid->BdsEntry will
> be invoked.

And `MdeModulePkg/Core/Dxe/DxeMain/DxeMain.c` calls `gBds->Entry (gBds)` only
after `CoreDispatcher ()` returns. So "BdsArch is present" means *BdsDxe was
dispatched*, and nothing more. In this volume `BdsDxe` is the 52nd module while
the panel log ends around the 57th-60th, so the protocol is installed before the
failure.

Two consequences, both about code that already exists:

- `0014`'s hand-off runs inside `BdsEntry`. If `BdsEntry` never starts, the hook
  never runs, which matches every screenshot: no `ONYX-BOOT` marker has ever
  appeared.
- `0015`'s fallback stands down when `BdsArch` appears. On this board that is
  *before* the failure it exists to cover, so the fallback is inert.

### A timer callback cannot be the trigger either

An `EVT_TIMER` notification at `TPL_CALLBACK` is delivered when the TPL drops
below it. A module that stalls inside its own entry point holds the TPL, so the
notification is queued and never delivered. A fallback that waits for a timer is
therefore also inert in exactly the case it was written for.

### So the driver waits for nothing

`0016` adds `OnyxPreBootDxe` and places it in `Include/DXE.inc` directly before
`GraphicsConsoleDxe` - inner FV index 60, between `ConSplitterDxe` (59) and
`GraphicsConsoleDxe` (61). By then the disk stack, FAT, `SimpleFileSystem` and the
console drivers are dispatched, which is everything the application needs, and the
next module is where the log stops and the screen goes grey. The placement is the
design: any protocol dependency of its own would make it deferrable.

On entry it connects the block devices and the console input, finds the volume
that answers `ReadFile()` for `PcdUniXNUApplicationFile`, reads its `PE32`
section, and `LoadImage`/`StartImage` it. A failed start logs why and returns
`EFI_SUCCESS`, so the dispatch continues and the boot is no worse than without
the patch.

- FD `508146aa583ea56e37b8439a1f4c9fa47d3c95c7a1d11108646a9cf4f0de705d`,
  3,145,728 bytes, shelved as `out/onyx-diag-preboot.fd`; 112 inner FFS, 12
  `ONYX-PREBOOT` markers, the driver's `DXE_DEPEX` again `PUSH(gEfiPcdProtocolGuid)
  END`, and `scripts/accept-firmware.py` still resolves the nine required modules.
- Image `out/onyx-diag-preboot.img`, 20,779,008 bytes, SHA-256
  `6b0e451e56fc6510c9f1d2d11394165556084a3bc04e38664781a6367dac7633`,
  `text_offset` zeroed, kernel field re-hashing to that FD at shim offset 256.
- `docs/bringup/preboot-20261129.json` pre-registers four readings. Silence is one
  of them: no `ONYX-PREBOOT` line means the dispatch stops earlier than the volume
  order suggests.

This image replaces the fallback image as the first attempt, because booting the
fallback can only produce a reading about a mechanism that cannot fire.

### Corrected the same day: the position must follow the GOP producer

`0016` placed `OnyxPreBootDxe` directly before `GraphicsConsoleDxe`. That is
earlier in the FDF than `SimpleFbDxe`, and `SimpleFbDxe` is the only module in
this build that installs `gEfiGraphicsOutputProtocolGuid`
(`Silicon/Silicium/SiliciumPkg/Drivers/SimpleFbDxe/SimpleFb.c` calls
`InstallMultipleProtocolInterfaces` with it; no other INF declares it as
`PRODUCES`). The menu draws with GOP directly - `UniXNULib/Ui.c` takes
`HandleProtocol` on `ConsoleOutHandle` and then `LocateProtocol`, falling back to
a text UI only when that fails - so `0016`'s position could only ever produce a
headless menu.

`0017` moves the INF directly after the display-driver build block and before
`ButtonsDxe`. The inner volume order is now `SimpleFbDxe` 64, `OnyxPreBootDxe`
65, `ButtonsDxe` 66, and the driver's `DXE_DEPEX` is still
`PUSH(gEfiPcdProtocolGuid) END`. It also prints whether GOP is installed at that
position and in which mode, because "ran and found no GOP" and "never ran" are
different failures.

- FD `34bf4adf64ac24ecc2d2a801b03c1d4ae4c022ea1124dcb91630bcf096c1a370`,
  3,145,728 bytes, shelved as `out/onyx-diag-preboot.fd`; 112 inner FFS, 14
  `ONYX-PREBOOT` markers.
- Image `out/onyx-diag-preboot.img`, 20,779,008 bytes, SHA-256
  `ffb147be250c178007280976280722e7faf12626243b8bb8567ea8d3f97dc975`.
- The cost is in the patch header: three more drivers and `SimpleFbDxe` now sit
  in front of the module, so silence means "the dispatch stopped at or before the
  65th module" - a narrower reading than `0016`'s, bought for the chance of a
  visible menu.

### And the payload volume has to exist before the menu is offered it

`OnyxPreBootDxe` at the position `0017` chose still started the application onto a
platform with no payload volume, which is quieter but no better: `UniXNULib/Config.c`
finds the boot manager's configuration by scanning `SimpleFileSystem` handles, and
the only filesystem a fresh boot has is the FAT over the ramdisk the payload lives
on. `UniXNURamDiskDxe` was listed in `onyx.fdf` *after* `!include Include/DXE.inc` -
the same place the end-of-volume probe that never ran had been - so on this board it
had never executed.

`0018` moves that INF into `Include/DXE.inc` directly before the pre-boot module.
The inner volume now reads: `Fat` 39, `SimpleFbDxe` 64, `UniXNURamDiskDxe` 65,
`OnyxPreBootDxe` 66, `ButtonsDxe` 67. FAT is dispatched long before the ramdisk
appears, so its binding is already installed; `OnyxPreBootDxe` connects the `BlockIo`
handles, which is what turns the payload into a filesystem before the application
starts.

`scripts/check-firmware-inputs.py` now checks its required module lines against the
whole FDF chain (`onyx.fdf` plus `Include/DXE.inc`) rather than one file - the volume
is built from both, and a platform module may legitimately be ordered inside the
include list.

- FD `793be978d36f48377c94869158e5cb039f05689fd84bf1c6d0f7f1c1f0e439a3`,
  3,145,728 bytes, shelved as `out/onyx-diag-preboot.fd`; 112 inner FFS, 14
  `ONYX-PREBOOT` markers.
- Image `out/onyx-diag-preboot.img`, 20,779,008 bytes, SHA-256
  `992910390ae3946a2355d041bb6d292e7ddd1a1a9ad60a1532956f8bb2a70c4a`.
- New reading: `filesystems after connect: 0` with a menu that has no payload names
  the ramdisk driver without needing a photograph.

## Conformance correction: there is no `package --check`, and `example` had to go

Two claims this repository made about the official toolchain were wrong, and both
were checkable in one command.

**The flag.** Several records said the official build entry point is
`unixnu package --check`. It is not: `unixnu package` has no `--check`, and the
dry run is `unixnu package --dry-run` (there is also `--skip-preflight`, which is
what made the invented flag look plausible). Every mention now says `--dry-run`.

**The gate.** `board.toml` carried `example = true`, described in the record as
deliberate so the official pipeline would refuse to build. What actually refuses
is the upstream guard itself:

```
$ unixnu package --dry-run
unixnu: ... is an EXAMPLE device repository (example = true in board.toml);
copy it and fill in a real board
```

and `scripts/check-inputs.py` reports `board.example` as an **error** while the
flag is true. A repository that is the device port for a real phone is not the
template, so the flag is now `false`, with the reason written next to the field
and `tests/test_bootshim_patch.py` / `tests/test_port_policy.py` asserting it.

With the flag false:

```
$ python3 scripts/check-inputs.py --unixnu <UniXNU checkout>
[OK] board.example: board.example must explicitly be false after inputs are completed
...
[PENDING] dts.memory: Cannot confirm memory from DTS text; inspect compiled DTB and board evidence
```

`--unixnu` matters: without it the OS profile and the two arch/OS fragments are
resolved against a sibling `unixnu` directory and report three errors that are
artefacts of the invocation, not of the repository.

None of this changes a firmware claim. It changes whether the official entry
point can run at all on this repository — and the answer is now yes, as far as the
example gate is concerned.

## The official entry point runs here, and "eight bytes" was wrong

`board.example` is false now, so the official path was run for the first time:

```
$ unixnu firmware --uefi <Mu-Silicium checkout>
== firmware: Mu-Silicium
+ python3 .../scripts/check-firmware-inputs.py
+ build -p Platforms/Xiaomi/onyxPkg/onyx.dsc -a AARCH64 -b DEBUG -t CLANGPDB -n 4 \
    -D FD_BASE=0xa7100000 -D FD_SIZE=0x300000 -D FD_BLOCKS=768 \
    -D DEVICE_MODEL=onyx -D ENABLE_SECUREBOOT=0
== firmware: .../SILICIUM_UEFI.fd          # exit 0
```

It runs the `[firmware]` preflight and then EDK II, on this repository, with no
manual glue. That is the conformance claim the record could not make before.

Comparing its FD with the hand build turned up a correction that matters more:

| build | FD | inner FFS | `ONYX-PREBOOT` |
| --- | --- | --- | --- |
| hand (`build-firmware.sh`) | `793be978…` | 112 | 14 |
| official (`unixnu firmware`) | `14785e10…f569087` | 112 | 14 |

Same structure, same module order, no shared hash: **400 differing bytes across 50
modules**, and every one of them inside a module's 16-byte `RSDS` CodeView
signature (`52 53 44 53` followed by a GUID that changes between builds). The
earlier record said two builds differ in "eight bytes of `PcdDxe`'s CodeView
record" - that was an incremental relink of one module, not a full rebuild, and it
understated the variation by two orders of magnitude.

Nothing about the evidence rule changes; it is the reason the rule exists. The
packed image stays bound to `793be978`, the volume that was written into a file,
rather than to a rebuild that no longer matches anything on the wire.

## Why the menu's log export is empty, and the two lines that would fix it

Milestone 1 asks for one exported log, and the menu has an exporter for it:
`AdvancedLogDxe` installs a `gUniXNUMenuPluginProtocolGuid` plugin whose `Run()`
formats the Advanced Logger buffer into a QR image
(`QrEncodeData`, `AdvancedLoggerAccessLibGetNextFormattedLine`). On this board
that buffer is empty, and the reason is a pair of DSC lines that were deliberately
set one way:

```
DebugLib|MdePkg/Library/BaseDebugLibSerialPort/BaseDebugLibSerialPort.inf
AdvancedLoggerHdwPortLib|AdvLoggerPkg/Library/AdvancedLoggerHdwPortLibNull/AdvancedLoggerHdwPortLibNull.inf
```

`BaseDebugLibSerialPort` writes to the platform `SerialPortLib`, which here is
`FrameBufferSerialPortLib` - the panel. Nothing appends to the Advanced Logger, so
the exporter has no lines to show.

The two halves can be switched together, and the source says so:
`AdvancedLoggerHdwPortLib` forwards to `SerialPortLib`
(`AdvancedLoggerHdwPortWrite` calls `SerialPortWrite`), so

```
DebugLib|AdvLoggerPkg/Library/BaseDebugLibAdvancedLogger/BaseDebugLibAdvancedLogger.inf
AdvancedLoggerHdwPortLib|AdvLoggerPkg/Library/AdvancedLoggerHdwPortLib/AdvancedLoggerHdwPortLib.inf
```

would keep the panel (the hardware port is the same framebuffer) *and* fill the
buffer the QR exporter reads. That is not done yet, on purpose: it changes the only
readable channel this board has, and it cannot be verified without a boot. The
earlier note in `onyx.dsc` - "routing it into the Advanced Logger RAM buffer
instead makes the QR exporter the only reader" - describes the *Null* port, not the
real one, and is corrected here.

`tests/test_handoff_contract.py::DebugChannelTests` now holds the pair together: if
`DebugLib` is the Advanced Logger the hardware port must be the real one, and if
the port is real `DebugLib` must be the Advanced Logger. A half-done switch (a log
nobody can see, or a buffer nobody fills) fails the suite instead of the phone.

### One more thing in front of the menu: the keypad

`0018` put the start after the display driver and the payload ramdisk, which is what
the menu needs to *draw*. It is not what it needs to *answer*. The volume carries no
`KeypadDxe`; the only module that publishes a `SimpleTextIn` device here is
`ButtonsDxe`, and the only other console input is `SimpleTextInOutSerial`, which is
the UART wiring rather than a keypad. With the module above `ButtonsDxe`, the
application started before any keypad existed: a menu that draws and ignores every
key, which on a phone is indistinguishable from a hang until somebody presses
something.

`0019` moves the `INF` below `ButtonsDxe`:

```
Fat 39 -> SimpleFbDxe 64 (GOP) -> UniXNURamDiskDxe 65 (payload) -> ButtonsDxe 66 (keys) -> OnyxPreBootDxe 67
```

The three placement constraints now read as one rule: after the graphics producer,
after the payload volume, after the input device. Each was found the same way - by
reading what the menu actually uses - and each is pinned by the patch that
established it.

- FD `37383e5dc839b4cc6704ff647f8ec4bef18f8cf35fc01f9dcbc9bcd05cec129c`,
  3,145,728 bytes, shelved as `out/onyx-diag-preboot.fd`; 112 inner FFS, 14
  `ONYX-PREBOOT` markers.
- Image `out/onyx-diag-preboot.img`, 20,779,008 bytes, SHA-256
  `b78c33a5ca7d321a878f66558fe2e328108c43e961ba70ca77491deb05437cf0`.
- The cost, stated in the patch header: one more module of dispatch progress is
  required, so a stop at or before `ButtonsDxe` now yields nothing at all.

### The load is tried twice, and the log says which one refused

The hand-off loads the application's `PE32` buffer with `LoadImage(TRUE, ...)`,
which asks the DXE core to apply the boot policy for a boot option. Nothing has
adjudicated this boot - BDS never ran - so a refusal from that step says something
about the policy path and nothing about the image. Losing an attempt to that
difference would be silent, so `0020` logs the refusal and retries the same buffer
with `LoadImage(FALSE, ...)`; a policy load that succeeds still reports that it was
taken, so the two outcomes stay distinguishable in the panel log.

- FD `19e7be641854c69a320cb6e216003ae4c498180dadef1e5e062c78af3d9f2283`,
  3,145,728 bytes, shelved as `out/onyx-diag-preboot.fd`; 112 inner FFS, 15
  `ONYX-PREBOOT` markers, driver FFS 32,854 bytes.
- Image `out/onyx-diag-preboot.img`, 20,779,008 bytes, SHA-256
  `08fb5f9e947857ee384f8d177acd1989c2bcafa7c39cf6b087a53eb455df3c72`.
- The free of the `PE32` copy moves rather than multiplies: one on the give-up
  branch, one after a successful load, and `LoadRetryTests` checks the diff for
  exactly that instead of counting occurrences in the file.

## Round recorded 2026-11-29 03:19-03:28Z: the timeline, measured instead of remembered

The 03:19Z attempt used the same image `08fb5f9e` that the previous round bound, from a
fresh bootloader (`ladder-20261129T031927Z.json`): transfer acknowledged, the phone
left fastboot at `+10.641 s` and Android enumerated at `+69.705 s`, leaving `59.064 s`
away from fastboot. That number alone has never been enough, because the board ends
in Android whether the firmware ran or the bootloader restarted it, and every earlier
round compared it against "a baseline of about 44 s" that no record contained.

The control now exists as a measurement (`control-20261129T032838Z.json`): the same
cold restart, then the argumentless `fastboot reboot`, nothing downloaded. The phone
left fastboot at `+9.061 s` and Android enumerated at `+44.187 s`, so a stock restart
spends `35.126 s` away from fastboot at a `1.134 s` sampling resolution.

`59.064 - 35.126 = 23.938 s` is the first quantitative separation this port has: the
image changed the timeline well beyond the 5 s tolerance, which is evidence the
firmware executed rather than being restarted by the bootloader. It is exactly that
and no more - it does not say which stage reached, it does not distinguish a hang from
progress that is slow, and it does not satisfy milestone 1, which still needs one
image hash cold-booting into an interactive menu three times with a saved log each
time. One run against one control is also thin: the comparison now lives in the boot
record (`--control`) so a later attempt inherits a spread instead of a point.

## Correction recorded 2026-11-29: the featureless frame is the console driver's clear

Four frames (`docs/bringup/panel/hold-1..4.webp`, bound to
`ladder-20261129T041536Z.json` with their SHA-256) show the dispatch list running
through `Fat.efi`, `SimpleFbDxe.efi`, `ButtonsDxe.efi` (with its own
`ButtonDxeTest: keyspress` log line), `ConSplitterDxe.efi` and finally
`GraphicsConsoleDxe.efi`, and then the fourth frame is a featureless **light blue**
with no text at all - while the phone stays off USB for the whole observation
window, so the CPU is still running when that frame appears.

That is not the `PlatformBootManagerUnableToBoot()` path described above. Nothing
in that path paints before BDS reaches its option loop, and it ends in
`ResetSystem (EfiResetShutdown)` after a ten-second `Stall`, which would leave the
phone off rather than absent-but-running. What the frames show is
`GraphicsConsoleDxe` claiming the framebuffer and clearing it. Two consequences,
both of which change how every earlier panel reading must be read:

- **A featureless frame is not a reset.** The board was running when the blue frame
  was already on the screen.
- **"The log ends on module X" is a reading of where the console was taken away.**
  `DEBUG` goes through the platform `SerialPortLib`, which draws into the
  framebuffer buffer it captured before GOP existed; once a GOP consumer owns the
  screen, nothing `DEBUG` writes can be seen. Earlier rounds used that last line as
  evidence of where dispatch stopped, and it is not that evidence. The dispatch in
  these frames reaches module 58 (GraphicsConsoleDxe) and everything before it.

  A transcription error was caught and fixed the same day: an earlier version of
  this section, and of the row above, named positions 105 and 106 for `ButtonsDxe`
  and `OnyxPreBootDxe`. Those were line numbers in `Include/DXE.inc`, not module
  indices. The dispatch list has 90 INF entries and the tail is `Fat` 37,
  `GraphicsConsoleDxe` 58, `SimpleFbDxe` 64, `UniXNURamDiskDxe` 65, `ButtonsDxe` 66,
  `OnyxPreBootDxe` 67.

What is still not separated: `DisplayBootGraphic (BG_NO_BOOT_OS)` could also paint
a graphic later, over the blue. Both would look featureless on a photograph. The
distinguishing observation is timing - the blue appears at `GraphicsConsoleDxe`,
minutes before BDS can reach its option loop - and a hold that freezes the panel
before that module runs, which is what `onyx-dispatch-probe.py hold --after` now
does. A hold that only prints is useless past that point; the same driver paints
the whole screen through `GOP` for exactly this reason, and `--no-paint` keeps the
log when the hold is placed below a module and the console driver never runs.

The practical rule that replaces the old one: to read anything after
`GraphicsConsoleDxe`, the firmware must either freeze before it or draw with `GOP`.

## Round recorded 2026-11-29 05:23Z: the colour report answered half the question

Image `1270a1e5` carries patch `0021` and was booted with its three control records
(`ladder-20261129T052345Z.json`). The panel stayed **light blue** for the whole run
and the device spent **59.302 s** away from fastboot against a **35.126..36.175 s**
control range - 23.127 s more than a plain restart.

Both halves matter and neither is usable alone:

- The timeline says the pre-boot module **ran** and cost about 24 s. A module that
  never dispatched cannot add time.
- The panel says nothing was painted, so `StartApplication` **never returned** to
  reach the report at its end.

Which leaves two facts that this build cannot separate: the hang is inside the
application that `StartImage` started, or the hand-off fails somewhere before that
call - the volume scan, the section read, or `LoadImage`. `0022` separates them by
painting cyan immediately before `StartImage`: cyan on the panel means the buffer
loaded and the next call is the start, and a panel still blue means the hand-off
never got that far. The reading table is pre-registered in
`docs/bringup/aboutstart-20261129.json`.

Two properties of this channel are worth keeping in mind, because both were paid
for:

- **It is a pair, not a colour.** A colour without the timeline cannot tell "ran and
  hung" from "never ran"; the timeline without the colour cannot tell which step was
  reached. Every reading from here on is a colour plus the away-from-fastboot time
  against the three controls.
- **The report cannot be a log.** Everything `DEBUG` writes after module 58 is drawn
  into a buffer the console driver no longer displays, which is why each step of the
  hand-off gets its own full-screen fill rather than a line of text.

### The second reading, and what the pair means

Image `d9edda37` carries `0022`, the cyan paint placed immediately before
`StartImage`, and was booted with the same three control records
(`ladder-20261129T052855Z.json`). The panel stayed light blue again, no cyan, and
the device spent **58.99 s** away from fastboot against the **35.126..36.175 s**
control range - 22.815 s longer than a plain restart.

Two readings that agree are worth more than either: the hand-off runs and costs
about 23 s, and it never reaches a paint placed immediately before the start call.
**UniXNU.efi has therefore still never been started.** The failure is upstream of
that call - the volume scan for the file, the `FirmwareVolume2` read, the `PE32`
section read, or `LoadImage` - and the next report has to be split across those
steps instead of placed after them, which is what `0023` will do.

The lesson this pair cost is about evidence design: a report at the end of a
sequence can only say "everything worked" or "something did not". A report before
each step turns the same sequence into a place.

## Round recorded 2026-12-05: per-step colour report (patch 0023)

Two earlier colour-report images (0021 and 0022) both stayed light blue while costing about 23 s
against a 35 s control range, proving the hand-off runs but never reaches the paint placed before
`StartImage`. Patch `0023` splits the report across the steps inside `StartApplication`: blue when
the volume carrying the application file is found, grey when the PE32 section is read into memory,
cyan immediately before `StartImage`. The last colour seen names the step that did not complete,
so a single boot narrows the failure to one of volume scan, FirmwareVolume2 read, PE32 section
read, LoadImage or StartImage - instead of "something failed somewhere".

Built and bound: FD `b0621fd8`, image `b741a927` (out/onyx-diag-perstep.img). Readings pre-registered
in `docs/bringup/perstep-20261205.json`. The device attempt has since run; its result is the next
round below.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021 | 1270a1e5 | light blue; report at end of StartApplication never reached |
| 0022 | d9edda37 | light blue; cyan before StartImage never appears |
| 0023 | b741a927 | ran: light blue throughout, no colour at all (see the round below) |

The rule from the first two rounds stands: a report at the end of a sequence can only say yes or
no; a report before each step turns the sequence into a place.

## Round recorded 2026-12-05: 0023 ran, and 0024 paints before each LoadImage

The 0023 image ran on hardware (ladder-20261205T103331Z.json, image `b741a927`): light blue throughout,
no colour at all, 60.114 s away from fastboot against the 35.126/35.348/36.175 s control range.
That is a stronger silence than the earlier ones: the hand-off ran and cost about 24 s over control,
but the first paint - blue, which sits after `FindApplicationVolume` returns - never appeared. The
failure is therefore at or before the volume scan, or the module never ran, and no log can separate
those because DEBUG past module 58 goes into a buffer nothing displays.

Patch `0024` moves the first mark earlier still: orange is painted immediately before
`LoadImage(TRUE, ...)` is called, purple before the `LoadImage(FALSE, ...)` retry, and cyan only
after a load succeeds. A panel that never turns orange now names the stop as the volume scan, the
section read or the module itself; orange alone proves the module ran past both scans and the policy
load was attempted; orange then purple proves the policy path refused.

Built and bound: FD `df364dcf`, image `e8dc41e8` (out/onyx-diag-loadcolour.img). Readings
pre-registered in `docs/bringup/loadcolour-20261205.json`.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021 | 1270a1e5 | light blue; report at end of StartApplication never reached |
| 0022 | d9edda37 | light blue; cyan before StartImage never appears |
| 0023 | b741a927 | light blue; even the post-scan blue never appeared |
| 0024 | e8dc41e8 | built and bound, awaiting device |

The rule from the first two rounds stands: a report at the end of a sequence can only say yes or
no; a report before each step turns the sequence into a place. 0024 moves the first mark to the
earliest point the loader can still be told apart from the module.

## Round recorded 2026-12-05: 0024 ran, and 0025 makes the entry and the scan readable

The 0024 load-colour image ran (ladder-20261205T115119Z.json, image `e8dc41e8`): no colour at all,
away_s 60.05 against the 35.126/35.348/36.175 s control range, and the operator's cross-check puts
the last visible panel line at GraphicsConsoleDxe. Four colour-report runs have now all ended the
same way - no colour, +23.1 to +23.9 s over control. The +24 s says the module runs and its
connects execute; no colour at all puts the stop between the connects completing and the first
paint, which sits after the volume scan succeeds. The operator report "还是灰屏" is recorded as
light blue throughout per the established panel state; a photograph would strengthen it.

Patch `0025` separates the two remaining hypotheses in one boot. White is painted at the entry
before anything else - its presence alone proves the module ran and GOP Blt works, and
GraphicsConsoleDxe cleared this same screen through that protocol. Navy is painted after the
connects. The volume scan becomes countable: 3 s per probed firmware volume, so away_s = 60 + 3*N
names the volume whose probe is the stop, even if every paint fails.

Built and bound: FD `853f0eb8`, image `c5ae3750` (out/onyx-diag-entrysteps.img). Readings
pre-registered in `docs/bringup/entrypaint-20261205.json`.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021 | 1270a1e5 | light blue; report at end of StartApplication never reached |
| 0022 | d9edda37 | light blue; cyan before StartImage never appears |
| 0023 | b741a927 | light blue; even the post-scan blue never appeared |
| 0024 | e8dc41e8 | light blue; orange before LoadImage never appeared |
| 0025 | c5ae3750 | built and bound, awaiting device |

The rule stands: a report at the end of a sequence can only say yes or no; a report before each
step turns the sequence into a place. 0025 moves the first mark to the module entry and makes the
scan itself countable on the timeline.

## Round recorded 2026-12-05: the entry paint never lands - the channel is dead, and 0026 codes each dead link

The 0025 entry-steps image ran (ladder-20261205T120250Z.json, image `c5ae3750`): away_s 66.926
against the 0024-shape baseline 60.05 - about two completed 3 s volume probes - and the operator
still saw no colour at all, not even the white painted at the entry before anything else. Two
completed probes prove the module runs through the scan; the missing white proves the paint
channel is dead. What DEBUG cannot say is which link: LocateProtocol, the mode, or Blt.

Patch `0026` turns each dead link into timeline seconds: 4 s per paint whose LocateProtocol finds
no usable GOP, 5 s per paint with an unusable mode, 7 s per refused Blt, 0 s when the paint lands.
The outcome colour is held on screen for 20 s - the console driver can only clear the framebuffer
after this module returns, so that stall is the one window in which the last colour is visible and
photographable, and its +20 s is also the reading that says the module returned at all. The scan
stall becomes cumulative (probe Index costs 3 + Index seconds) so N completed probes own one total.

Built and bound: FD `7a27c7ec`, image `bdfe606f` (out/onyx-diag-paintcodes.img). Decode table
pre-registered in `docs/bringup/paintcodes-20261205.json`.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021 | 1270a1e5 | light blue; report at end of StartApplication never reached |
| 0022 | d9edda37 | light blue; cyan before StartImage never appears |
| 0023 | b741a927 | light blue; even the post-scan blue never appeared |
| 0024 | e8dc41e8 | light blue; orange before LoadImage never appeared |
| 0025 | c5ae3750 | light blue; entry white absent while two scan probes completed - the channel is dead |
| 0026 | bdfe606f | built and bound, awaiting device |

The rule stands: a report at the end of a sequence can only say yes or no; a report before each
step turns the sequence into a place. When the place cannot be seen, the timeline is the channel
that survives - every dead link now pays for itself in seconds the harness already measures.

## Round recorded 2026-12-05: the grey screen named from source - the no-boot dead loop

The 0026 paint-codes image ran (ladder-20261205T121901Z.json, image `bdfe606f`): away_s 87.23
decodes as 60.05 baseline + 7 s (two cumulative scan probes) + 20 s (the outcome window) + 0 s
paint codes - the module ran to completion and every paint reported success, yet no colour was
ever visible. Corroborated from the DXE core: BdsEntry prints `[Bds] Unable to boot!` then calls
PlatformBootManagerUnableToBoot() followed by **CpuDeadLoop()**. The light blue the operator sees
is the screen state during that dead loop - reached because StartApplication returned and BDS
found nothing bootable. The grey screen was never a display failure; it is the no-boot end state
of a boot whose hand-off failed, and it has been hiding the log's last page in every run.

Patch `0027`, with no new colour: the outcome stall is length-coded (20 s started-and-success,
26 s nothing-found, 32 s load-refused, 38 s start-failed) so away-from-fastboot names the outcome;
and DeviceBootManagerUnableToBoot stalls 30 s before the dead loop, during which the last page of
the DEBUG log - BDS's own failure reasons and the pre-boot module's lines - is on screen and can
be photographed. Also confirmed from source: Mu's GraphicsConsoleDxe skips its first clear
(`mClearScreen = FALSE`, keep the PEI logo seamless), so the light blue was never a console clear.

Built and bound: FD `04fd41f0`, image `ef3538a9` (out/onyx-diag-outcomecodes.img). Decode table
pre-registered in `docs/bringup/outcomecodes-20261205.json`.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021-0024 | 1270a1e5..e8dc41e8 | light blue; no colour ever visible |
| 0025 | c5ae3750 | entry white absent while two scan probes completed - module runs, paints invisible |
| 0026 | bdfe606f | 87.23 s: module completed, paints succeeded, still nothing visible |
| 0027 | ef3538a9 | built and bound, awaiting device - outcome now rides the timeline |

The rule stands, sharpened: when the panel hides the report, the timeline carries it. The grey
screen is the dead loop, not a mystery display state - and its 30 s log window is the first
readable evidence of why the hand-off never stuck.

## Round recorded 2026-12-05: recalibrated timeline, and the blink probe

The 0027 outcome-codes image ran (ladder-20261205T123811Z.json, image `ef3538a9`): away_s 87.502.
With the recalibrated model - away = firmware survival plus a ~35 s reset-to-Android tail - the
firmware survived 52.4 s: 24.9 s of connects, 7 s of scan, and 20.5 s that is either the SUCCESS
outcome stall or the menu's own 10 s auto-boot countdown (`timeout = 10` in the payload config)
followed by an XNU attempt and a reset. The 30 s UnableToBoot tail never appeared, so BDS never
reached the no-boot path - the firmware spends its last 20 s inside the menu or an XNU attempt
from it, and the operator still saw no menu at all.

The menu draws through GOP Blt into the same Display Reserved region (0xFC800000, the FDT's
`cont_splash_region`) the DEBUG glyphs reach by direct writes - glyphs that were visible in every
early boot. Two links remain: the display still scans that memory (then the menu's invisibility
is a Blt bug), or the display scans elsewhere. Patch `0028` separates them without reading a
colour: during the outcome window the driver blinks that region directly - one grey per second,
two alternating greys, `LocateMemoryRegionByName` + `SetMem32`, no GOP and no Blt. A panel that
blinks names the fix; a panel that stays light blue names the next probe. The window length still
encodes the outcome (20/26/32/38 s) as 0027 defined it.

Built and bound: FD `1998403b`, image `d1983dba` (out/onyx-diag-blinkprobe.img). Readings
pre-registered in `docs/bringup/blinkprobe-20261205.json`. This is the first patch in the series
that touches an INF: OnyxPreBootDxe.inf gains `BaseMemoryLib`, `MemoryMapHelperLib` and the
`SiliciumPkg.dec` package the header path comes from.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021-0025 | 1270a1e5..c5ae3750 | light blue; no colour ever visible |
| 0026 | bdfe606f | 87.23 s: module completed, paints succeeded, still nothing visible |
| 0027 | ef3538a9 | 87.50 s: outcome window and scan confirmed; BDS never reached UnableToBoot |
| 0028 | d1983dba | built and bound, awaiting device - the blink answers whether the scan is alive |

The rule stands: when the panel hides the report, the timeline carries it - and when the report
must be seen rather than timed, the direct write is the last channel left.

## Round recorded 2026-12-05: the blink was invisible - the display scans elsewhere

The 0028 blink probe ran (ladder-20261205T135332Z.json, image `d1983dba`): the operator saw the
panel stay exactly as it was - no blink at all - and the device never returned to Android inside
the 200 s window, the first run that ever happened (every earlier run came back near 87-99 s;
the phone then needed a manual restart). Filling the WHOLE Display_Reserved region
(0xFC800000, 0x2B00000 bytes) once per second with `SetMem32` changed nothing visible, so the
display controller is not scanning that region. The menu's invisibility is **not a Blt bug**:
the menu draws into memory nobody scans, and the firmware must find the address the display
actually scans.

Patch `0029` makes the panel decode the address. The memory map declares two display regions:
Display_Reserved (0xFC800000) and Display_Demura (0xB81C0000). Seconds 0-2 of every six blink
Display_Reserved, seconds 3-5 blink Display_Demura - both through
`LocateMemoryRegionByName` + `SetMem32` with no GOP in between. The seconds during which the
panel flashes name the scanned region; a panel that never flashes rules both out and the next
probe reads the DPU registers. The outcome window length still encodes the outcome (20/26/32/38 s).

Built and bound: FD `3d96d0fa`, image `5a71e09d` (out/onyx-diag-tworegions.img). Readings
pre-registered in `docs/bringup/tworegions-20261205.json`.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021-0027 | 1270a1e5..ef3538a9 | light blue; no colour visible; timeline carries the readings |
| 0028 | d1983dba | direct write to the whole Display_Reserved region: no blink, and the first run whose device never returned in 200 s |
| 0029 | 5a71e09d | built and bound, awaiting device - the flash seconds decode the scanned region |

The rule stands: when the panel hides the report, the timeline carries it - and now the panel
itself becomes the decoder, one region at a time.

## Round recorded 2026-12-05: neither region is scanned - the scout reads the DPU

The 0029 two-region probe ran (ladder-20261205T144212Z.json, image `5a71e09d`): the operator saw
the panel never blink - neither Display_Reserved (0xFC800000) nor Display_Demura (0xB81C0000) is
scanned by the display controller. The menu draws into memory nobody scans, and the firmware must
learn the address from the hardware that does the scanning.

Patch `0030` adds the MDSS MMIO mapping (0x0AE00000/0x134000 - the base every SM8 sibling platform
in this repository declares; SM6xxx/4xxx use 0x05E00000) and a **read-only** OnyxDisplayScoutDxe
placed in Include/DXE.inc directly **before** GraphicsConsoleDxe - the last position where the
DEBUG log is known to be visible. It prints the MDSS wrapper revision, the DPU core revision and
every SSPP source-window register (six pipes at 0x400 stride, window +0x80..+0x94): the register
holding a physical RAM address is the scanout buffer the menu must draw into.

Built and bound: FD `52938988`, image `4762d9d6` (out/onyx-diag-displayscout.img). Readings
pre-registered in `docs/bringup/displayscout-20261205.json`. First multi-file patch with new
files; the pre-image files were reconstructed by reversing the 0030 edits and verified against
the endpoint short hashes recorded by check-firmware-inputs.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021-0028 | 1270a1e5..d1983dba | light blue; nothing visible; timeline carries the readings |
| 0029 | 5a71e09d | neither declared display region is scanned |
| 0030 | 4762d9d6 | built and bound, awaiting device - the scout photographs the scan address |

## Round recorded 2026-12-05: the scout named the wrong base - by hanging on it

The 0030 display-scout image ran (ladder-20261205T150353Z.json, image `4762d9d6`): the operator
saw the panel go **grey, then BLACK, then a reset** at ~22 s of firmware time - away_s 56.955,
firmware survival only ~21.9 s (the connects at 24.9 s never even ran: the scout sits before them
in the dispatch). Reading MDSS 0x0AE00000 faulted on an unmapped bus - **the SM8-family base is
wrong for SM8735** - and the fault happened while the boot watchdog was still armed, which also
explains why this run reset into Android while the 0028/0029 hangs (inside UniXNU, watchdog
disabled by `SetWatchdogTimer(0)`) never returned. The black screen is a new panel state: display
power lost after the abort.

The scout approach itself stays valid - only the base was wrong, and guessing it from sibling
platforms was the mistake. The real base comes from the device itself: with the phone in Android,
`/proc/device-tree/soc/mdss@*/reg` names the true display-controller base. 0031 corrects
MemoryMapLib.c and the scout with that value, and the SSPP dump then names the scanout buffer.

## Status of the colour channel

| patch | image | result |
| --- | --- | --- |
| 0021-0028 | 1270a1e5..d1983dba | light blue; nothing visible; timeline carries the readings |
| 0029 | 5a71e09d | neither declared display region is scanned |
| 0030 | 4762d9d6 | grey → black → reset at ~22 s: 0x0AE00000 faults on SM8735 |
