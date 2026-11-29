# The milestone-1 on-device ladder

`scripts/device-ladder.py` turns 阶段 2.6 of the port design into a command that
records evidence instead of printing an opinion. It exists because the same
`fastboot boot` file has produced `Booting OKAY` and
`Failed to load/authenticate boot image: Load Error` on this board depending on
what the previous attempt left behind, because the ABL adds the arm64 header's
`text_offset` to the jump address, and because the panel is dark until the second
stage — so neither the acknowledgement, the header, nor the screen can be read as
"the firmware ran".

Three rules follow, and the script enforces all of them:

1. **Bind the image hash.** `boot` refuses unless the file's SHA-256 equals
   `--confirm-sha256`, so a result can never be attributed to "whatever was in
   `out/` at the time".
2. **Refuse a stale header.** `boot` refuses an image whose ARM64 `text_offset`
   (offset 8, little endian) is not `0`, naming the value it found. A non-zero
   field is downloaded and never executed: the CPU is sent past the end of RAM.
3. **Never write to the device.** There is no `flash`, `erase`, `oem`, `format`,
   `write`, `wipe`, `set_active`, `sideload`, `update` or `partition` path in
   the script. `safety` prints the audited allowlist:

   ```
   fastboot devices            fastboot -s <serial> devices
   fastboot -s <serial> getvar <name>       name from GETVAR_NAMES only
   fastboot -s <serial> reboot-bootloader   only with --cold-restart
   fastboot -s <serial> reboot              argumentless, control runs only
   fastboot -s <serial> boot <image>        only after the two checks above
   adb devices                 adb -s <serial> devices
   ```

   Forbidden argument substrings are also rejected positionally, so a future
   `fastboot` verb cannot be smuggled through the allowlist.

## Procedure

```sh
# 0. Read-only. What is attached, and in what state?
python3 scripts/device-ladder.py probe

# 1-2. One attempt, bound to one hash, from a fresh bootloader.
python3 scripts/device-ladder.py boot \
  --image /home/firefly/文档/onyx-porting/out/onyx-menu-boot.img \
  --confirm-sha256 f0c44a18b8a90190fdff4a1b9e875a409bed8030cd4651703aa62dcb850430f0 \
  --cold-restart
```

`boot` writes `docs/bringup/ladder-<UTC>.json` (schema_version 1) and prints the
verdict plus what it proves and does not prove. The record binds: the image path,
size, SHA-256 and parsed header; the `--confirm-sha256` the caller gave; the
safety allowlist actually in force; the pre- and post-bootloader state; the
`fastboot boot` command and its exit status; the polled timeline; and the
verdict with its interpretation.

`--cold-restart` first issues `reboot-bootloader` and waits for the bootloader to
come back, so the attempt is bound to a freshly re-initialised bootloader. Without
that flag the record says so, and a `load_error` can only be attributed to
"this bootloader state", not to the image.

`probe` is read-only and issues no `boot`. `safety` and `attach` issue no device
command at all.

### The measured control: `control`

A `disconnected_after_boot` verdict says the phone left fastboot, and the board
then ends up in Android whether or not the image did anything, so the verdict on
its own cannot separate "the firmware ran and changed the timeline" from "the
bootloader restarted the phone". `control` supplies the missing yardstick: it
cold-restarts the bootloader, issues the argumentless `fastboot reboot` (which
cannot name a target and never loads an image), and times how long the phone
stays away from fastboot before it reappears on USB as Android.

```sh
# 2-3 runs, each from its own cold restart, so there is a spread and not a point.
python3 scripts/device-ladder.py control --serial 5d7b86fd --observe-seconds 150

# Then hand every control record to the boot run it is a yardstick for.
python3 scripts/device-ladder.py boot \
  --image /home/firefly/文档/onyx-porting/out/onyx-diag-preboot.img \
  --confirm-sha256 08fb5f9e947857ee384f8d177acd1989c2bcafa7c39cf6b087a53eb455df3c72 \
  --cold-restart --control docs/bringup/control-20261129T032838Z.json
```

`control` writes `docs/bringup/control-<UTC>.json` with `record_kind
on_device_control`, `image: null`, the same polled timeline, and `timing`:
`left_fastboot_s`, `android_s`, `away_s` and the sampling `resolution_s` that
bounds what the numbers can mean. It can never report a pass.

`boot --control` re-hashes each control record, refuses a record of another kind
instead of silently comparing a run with itself, and stores the comparison and
the control's SHA-256 inside the boot record, so the yardstick is bound to the
attempt the same way the image is. The comparison is the image's `away_s`
against the **observed minimum and maximum** of the controls widened by
`CONTROL_TOLERANCE_S` (5 s):

| comparison | reading |
| --- | --- |
| `slower_than_control` | the firmware changed the timeline by more than the tolerance; this says nothing about which stage ran, and a crash that costs seconds looks the same as progress |
| `within_control_spread` | not distinguishable from a plain restart: the timeline offers no evidence the image executed |
| `faster_than_control` | the phone came back sooner than a stock boot does, which is the signature of an early reset |
| `control_never_reached_android` / `image_never_reached_android` | one side of the subtraction is missing; nothing is compared |

A single control run has no spread, and both the record and the run's warnings
say so: with one control the tolerance is the entire basis of the comparison.


### Binding the panel to the same record

The stages the host cannot see - BDS starting `UniXNU.efi`, the menu appearing,
keys working, the payload volume being listed - are read from the panel, so a
photograph has to be bound to the attempt that produced it or it is a picture of
an unnamed image:

```sh
python3 scripts/device-ladder.py attach \
  --record docs/bringup/ladder-20261129T013000Z.json \
  --photo ~/shots/page1-dxe-start.png --photo ~/shots/page3-last-before-grey.png \
  --note "the DXE dispatch log, ending on ConSplitterDxe" \
  --note "the last frame before the panel goes featureless grey" \
  --observer "device owner"
```

`attach` requires one label per photograph (or a single label that covers all of
them), refuses anything that is not a PNG/JPEG/GIF/WebP, stores each file's size
and SHA-256, and re-hashes the image the record was made against: `match`,
`image_gone` or `MISMATCH`, in which case it says so and exits non-zero. It never
rewrites the record's verdict, its image hash or its hash confirmation - the
panel cannot upgrade a verdict, only fill in what the host could not observe.

## Reading the verdict

Only one verdict is positive:

| verdict | meaning | rule |
| --- | --- | --- |
| `disconnected_after_boot` | download acknowledged, device left USB and stayed away for the whole window | the strongest host-side signal that the image was executed; still says nothing about which stage it reached |
| `accepted_and_returned_to_fastboot` | device never left USB | **not a pass.** This is the signature of an image that was downloaded and never executed |
| `disconnected_then_returned_to_fastboot` | left USB, came back inside the window | a reset, not progress |
| `load_error` | refused before execution (or exited non-zero) | the bootloader state, not necessarily the image, may be the cause; retry only after `--cold-restart` |
| `boot_command_timeout` | the transfer itself stalled | cold restart before the next attempt |
| `cold_restart_failed` | bootloader did not come back | not a usable test target this run |
| `no_device` | nothing attached | nothing was touched |
| `plain_reboot_control` | a `control` run measured a stock restart | a yardstick, never a pass |

Two consequences worth stating plainly, because both were paid for in device
time:

- **A single `Booting OKAY` is never a pass.** The record stores
  `acknowledged_booting_okay` beside the verdict precisely so the two cannot be
  confused later.
- **The screen is not a signal.** A stock boot shows no logo until its second
  stage, so a dark or grey panel is consistent with progress, with a hang and
  with a watchdog reset. The verdict is derived from the polled device-presence
  sequence, not from pixels and not from the transfer string.

## Locating a dispatch stop in one boot

The grey panel cannot say which driver the DXE dispatch stopped in, and the
dispatch list is eighty modules long. `scripts/onyx-dispatch-probe.py` answers it
with the same two signals the ladder already uses - the module order in the
volume and how long the board stays off USB - but it places a whole window of
markers at once instead of moving one marker per build and per boot.

```sh
# 1. Host-side only. Put a marker in front of every module of the window, plus
#    an anchor known to run, and keep the originals under .onyx-dispatch-probe/.
python3 scripts/onyx-dispatch-probe.py --mu ../Mu-Silicium apply --window 45-55

# 2. Build the volume and pack it exactly like any other image, then boot it
#    through the ladder with its own hash.
```

Every marker prints `ONYX-PROBE: marker NN, stall 5000 ms before <module>` and
then stalls for five seconds. `Stall()` is monotonic, so the end-to-end USB time
grows by one step per marker that actually ran, and the count of steps is the
index of the module the dispatch stopped in:

```sh
# 3. One stopwatch reading, turned into a module name.
python3 scripts/onyx-dispatch-probe.py --mu ../Mu-Silicium decode --seconds 74
```

The anchor is what makes a single reading trustworthy. A build that stalls
nowhere and a build whose first window marker never ran both come back at the
baseline of 44 s; the anchor sits at the second module of the volume, is known to
run, and adds its own stall, so "baseline plus the anchor alone" means *the stop
is in the first window module* rather than *this build is broken*. The decoder
also returns the residual against the expected total, flags a reading that does
not land on a step, and refuses a reading below the baseline, which is the
signature of an image that never executed.

`revert` restores `Include/DXE.inc` and `onyx.dsc` byte for byte - the second is
already modified by `patches/uefi/`, so a `git checkout` is not enough - and
deletes the generated drivers. Run `scripts/check-firmware-inputs.py` before
`apply`: with the markers in place the preflight refuses the checkout, correctly,
because the probe tree is not the reviewed one. The probe image therefore belongs
to its own hash and to no milestone claim.

### When position cannot answer the question

`BdsDxe` is a deferred module - its binary dependency is `gEfiPcdProtocolGuid AND`
the three HII protocols `AND gEdkiiVariablePolicyProtocolGuid` - so dispatch walks
past it and runs it later, or never. No placement of a dependent marker can say
whether it was reached. `gates` places markers whose *dependency is the protocol*,
which makes them run exactly when that protocol is published, wherever they sit in
the volume:

```sh
python3 scripts/onyx-dispatch-probe.py --mu ../Mu-Silicium gates
python3 scripts/onyx-dispatch-probe.py --mu ../Mu-Silicium decode --seconds 81
```

| gate | dependency | what a stall from it proves |
| --- | --- | --- |
| `pcd` (4 s) | `gEfiPcdProtocolGuid` | the gating itself works; `PcdDxe` is early, so silence here is a broken build |
| `hii` (8 s) | `gEfiHiiDatabaseProtocolGuid` | `HiiDatabaseDxe` ran and published the three HII protocols |
| `variablepolicy` (16 s) | `gEdkiiVariablePolicyProtocolGuid` | `VariableRuntimeDxe` ran |
| `bdsarch` (32 s) | `gEfiBdsArchProtocolGuid` | `BdsDxe` dispatched and `BdsEntry` started - it installs that protocol itself |

The stalls are binary weights, so the total identifies the *set* of gates that ran,
not merely how many: this decode assumes no dispatch order at all. An anchor with
the early dependency (the implicit `gEfiPcdProtocolGuid`) still runs first, so a
reading at the baseline means the build did not execute, not that every gate is
silent. Build-side verification is the same discipline as everywhere else: the
dependency of each generated driver is decoded back out of the `DXE_DEPEX`
section of the FFS inside the compressed inner volume, never read off the INF -
the generated INF prints an arch-protocol clause that the binary drops.

One limit is built into the decode: the count of markers that ran is exact, but
mapping it to a module assumes the ready queue follows the volume order. That
holds for the `TRUE`-dependency modules the window is made of; it does not hold
for a module that is deferred, and `BdsDxe` is one - its binary dependency is
`gEfiPcdProtocolGuid AND` the three HII protocols `AND
gEdkiiVariablePolicyProtocolGuid`, so dispatch walks past it (`docs/TAKEOVER-UEFI.md`,
"Two facts that correct the window reading"). Find out *whether* a deferred
module dispatched before asking where in the list it stopped.

A decoded module is *where* the dispatch stopped, not *why*. It says nothing
about whether that module hung, asserted or reset the board; the next step reads
that module. `tests/test_onyx_dispatch_probe.py` covers the placement, the revert
guarantee and the arithmetic, including the two 2026-11-29 readings that
established there is no fixed watchdog.

## Keeping the log on the panel

The grey frame is the panel's own state after the board resets, so the only way
to keep the dispatch log readable is to not reset:

```sh
python3 scripts/onyx-dispatch-probe.py --mu ../Mu-Silicium hold
```

That places one driver whose dependency is `gEfiGraphicsOutputProtocolGuid` - a
hold that fired before the framebuffer existed would freeze a dark screen, which
is no better than the reset - prints `ONYX-HOLD:` and spins. The image does not
return to USB while it runs, which is the signal that it fired, and the panel
keeps whatever DEBUG wrote above it until the power key is held. It is a
diagnostic: the board has to be power-cycled afterwards, and it says nothing
about whether the firmware managed to boot anything.

## The positive control

Before trusting a negative result from a real image, run a shim that branches to
itself forever with `text_offset` 0. It cannot return, so if the device stays off
USB the harness's `disconnected_after_boot` reading is demonstrated end to end.
That experiment is what showed the ABL was jumping to `load_address +
text_offset`: with the firmware base in that field the device came back to
fastboot in about a second, and with the field zeroed it did not come back at all.

## What milestone 1 still requires

The ladder is the evidence channel, not the milestone. Milestone 1 is met only
when **the same SHA-256** cold-boots to an interactive UniXNU menu three times
with a saved log each time (阶段 2.6 step 3-5: BDS starts `UniXNU.efi`, the menu
is visible and accepts input, and the payload volume is listed). Steps 3-5 are
read from the panel and the QR log export, because the host-side harness cannot
see them; their frames belong in the same record through `attach`, so the
observation and the artefact hash it describes cannot drift apart.

The harness's own unit tests are mocked host-side evidence: `tests/test_device_ladder.py`
drives stub `fastboot`/`adb` binaries in a temporary directory and proves the
refusals, the verdict state machine and the record shape. It says nothing about
the phone, and neither does this document.
