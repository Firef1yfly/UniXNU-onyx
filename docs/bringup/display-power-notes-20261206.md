# onyx display power notes (2026-12-06, offline research while the phone is down)

Status update, 2026-12-06: 0031 was attempted, but its power-state reading is
**inconclusive**. The raw record is `ladder-20261206T033239Z.json`; the governing
interpretation is [the observation review](gdsc-observation-review-20261206.json).
No GDSCR or SSPP values were captured. The device was absent from fastboot for
the final 119.372 seconds of the window; `away_s` and `android_s` are null.
The operator reported "灰屏没有闪烁". This does not establish that the scout ran,
that its accesses succeeded, that the menu was entered, or that any rail is off.
0032 remains built but unmeasured.

The research below predates that observation. Its assertions of a unique
root cause, unconditional MMIO safety and automatic display recovery are
**hypotheses, not established device results**. A command-mode panel can preserve
a frame without continued DPU updates, but the DT mode alone does not measure
ABL handoff power state. The historical approximately 57/68/80-second decoding
requires a completed, independently established reset path; no-return cannot
select those branches. An unchanged panel under 0032 cannot identify mmcx as
the cause. The next timing experiment needs a calibrated terminal action at the
scout boundary, or an independent channel capturing actual register values.

## Why the panel can be grey with the DPU dead

The stock dtbo declares the panel as `qcom,mdss-dsi-panel-type =
"dsi_cmd_mode"` (`nt37801 amoled cmd mode dsi csot panel with DSC`). A
command-mode panel self-refreshes from its own GRAM: once a frame has been
pushed, the panel keeps displaying it with the DPU fully powered down. This
is the only reading that unifies every observation so far:

- 0028/0029: direct writes to Display_Reserved (0xFC800000) and
  Display_Demura (0xB81C0000) never changed the panel;
- 0030: the very first MDSS read faulted the bus (grey, black, watchdog reset
  ~22 s) - reading registers inside a collapsed GDSC raises an SError;
- the 2026-11-29 boots DID show the DEBUG log: the DPU was alive and pushing
  frames from Display_Reserved then.

The visibility transition on 2026-11-29 itself (text visible at 04:15Z, light
blue from 05:23Z on) is recorded but not explained. Two candidates: the
ABL's display state at the jump differs between boot sessions (panel idle /
display-off before handoff), or the last pushed frame differs. Nothing in the
series touches MDSS, so the difference cannot be ours. The 0031 GDSCR reading
measures the state directly instead of guessing.

## The sanctioned re-power path does not exist in this tree

`QcomPkg/Drivers/DisplayReEnablerDxe` calls
`EFI_DISPLAY_POWER_PROTOCOL.SetDisplayPowerState(On)`
(`gEfiDisplayPowerStateProtocolGuid`, f352021d-9593-4432-bf04-67b9f3b76080,
header `EFIDisplayPwr.h`). Nothing in this tree publishes that protocol - it
is published by the bootloader's own display driver, and the bootloader's UEFI
environment is gone by the time BootShim runs. On onyx the re-enabler can only
log `LocateProtocol` failure and return. It is used by lavender/equuleus/
surya/miatoll, which rely on the ABL splash staying alive, not on this
protocol answering.

There is also no RPMh support in the tree: `rpmh` appears only as memory-map
region names. If a PMIC rail has to be re-enabled, nothing in this checkout
can do it.

## What the stock DT says about the display power chain (sm8735)

- MDSS top-level supply: `mmcx` only (qcom,platform-supply-entry@0 in the
  mdss_mdp node).
- MDSS core GDSC: `disp_cc_mdss_core_gdsc = /soc/qcom,gdsc@af09000`; int2:
  `gdsc@af0b000`. Both inside DISP_CC at 0x0AF00000 (mapped by patch 0031).
- DSI controller 0 (`qcom,mdss_dsi_ctrl0@ae94000`): reg-names `dsi_ctrl`,
  `disp_cc_base` (0x0AF0F000, 4 bytes), `mdp_intf_base` (0x0AE36000);
  `vdda-1p2-supply`.
- DSI PHYs at 0x0AE95500 / 0x0AE97500, each `vdda-0p9-supply`.
- Seven SSPP pipes at `qcom,sde-sspp-off` = 0x5000 0x7000 0x25000 0x27000
  0x29000 0x2B000 0x2D000 (the offsets 0030 guessed were wrong).

GDSCR (bit 31 POWER_ON, bit 0 SW_COLLAPSE) is a local register: powering the
MDSS core back on, if it is off, is a DISP_CC register write, not an RPMh
call. The vdda rails and mmcx are PMIC resources - if ABL dropped them,
this checkout has no way to raise them, and display bring-up is blocked at
the rails. Nothing observed so far says they are off (the panel is lit grey,
not dead), so the working assumption is: GDSCR state decides, rails stay.

## Reading the sibling values

Display_Reserved addresses are per-device XBL splash regions, not a family
constant: same-SoC peridot uses 0xE3940000, onyx 0xFC800000; OnePlus
dodge/infiniti/macan/pagani and annibale share 0xFC800000. The 2026-11-29
visible-log boots prove 0xFC800000 was being scanned at least once on onyx,
so the declared region is not simply wrong. peridot's port being
display-working also shows sm8735-era ABL does keep the splash region alive
across the jump on this SoC family - which keeps the "transitional display
state at handoff" hypothesis alive for our Nov-29-to-Dec-5 change.

## What follows each 0031 reading (unchanged from the preregistration)

- GDSC ON: the SSPP dump names the live scanout address; repoint the menu
  (and, if needed, the serial framebuffer) at it. The dump also carries the
  geometry: SRC_SIZE (pipe+0x00) and SRC_YSTRIDE (pipe+0x10) give the real
  width/height/stride to set beside PcdFrameBufferWidth|Height - the current
  1280x2772 guess predates the panel knowledge (1220x2712).
- GDSC OFF: the milestone path is display power bring-up in our firmware -
  clear GDSCR SW_COLLAPSE, wait for POWER_ON, enable the disp_cc clocks
  (byte/pixel/esc/intf per the DSI clock-names list), program the DPU
  pipeline and push one frame to the already-initialized panel. Large, but
  every register it touches is now mapped.
- Fault at the GDSCR read itself: the display island is deeper off than
  assumed (DISP_CC gated too) - reconsider before touching anything.

## The minimal GDSC-OFF fix to try first (candidate 0032)

If 0031 reads the core GDSCR OFF, the smallest next step is not full
bring-up: ABL's exit path typically power-collapses the domain while leaving
the pipeline, clocks and PHY programming intact (the panel keeps displaying
the last pushed frame the whole time). Clearing SW_COLLAPSE (GDSCR bit 0 at
0x0AF09000) and waiting for POWER_ON (bit 31) may restore the live DPU with
all its programming - no clock or DSI work at all. The safe shape of that
patch mirrors 0031's gating: read GDSCR; if OFF, write bit0=0, poll bit31
with a bounded delay, and only after POWER_ON reads 1 touch MDSS (HW_REV,
then the SSPP dump). Outcomes are stall-coded again:

- un-collapse succeeds, HW_REV plausible, dump runs: the panel comes back
  showing the live DEBUG log (the DPU resumes pushing from wherever its
  pipeline still points) and the SSPP dump names the scanout buffer for the
  menu repoint;
- POWER_ON never rises: the domain is held off by its rail (mmcx) or by a
  missing parent vote - blocked at the rails in this checkout (no RPMh);
  escalate, do not touch MDSS;
- write itself refused/faults: DISP_CC registers are write-protected in this
  state - deeper off than assumed.

Bit definitions and the enable sequence were checked against the upstream
Linux `drivers/clk/qcom/gdsc.c` (2026-12-06, raw.githubusercontent.com) so
the candidate patch uses verified values, not remembered ones:

- `PWR_ON_MASK = BIT(31)`, `SW_COLLAPSE_MASK = BIT(0)` - both as assumed;
- `HW_CONTROL_MASK = BIT(1)`, `SW_OVERRIDE_MASK = BIT(2)`,
  `CFG_GDSCR_OFFSET = 0x4` (POWER_UP_COMPLETE BIT(16) / POWER_DOWN_COMPLETE
  BIT(15), used only by POLL_CFG_GDSCR domains - the stock DT gdsc nodes
  carry no such flag);
- the kernel enable sequence is: clear SW_COLLAPSE, poll PWR_ON with a
  2000 us budget, `RETAIN_MEM` (BIT(14)) | `RETAIN_PERIPH` (BIT(13)) forced
  on the domain's CXCs when the domain has PWRSTS_OFF, then `udelay(1)`;
  it also raises an interconnect vote (`icc_set_bw`) and an optional
  `rsupply` regulator first - neither exists in this checkout, which is
  exactly the mmcx/parent-supply limit described above. The stock DT nodes
  (`qcom,gdsc@af09000`, `@af0b000`) carry `parent-supply` - the kernel
  resolves it to a regulator, we cannot, so a rail-held domain stays
  unreachable.
- the gdsc node clocks (`<0x3d 0x14>`) point into the disp_cc clock driver,
  whose per-domain CXC offsets live in kernel source tables, not in the DT:
  the RETAIN forced writes of the full kernel sequence are not available
  offline. The minimal patch therefore does only the SW_COLLAPSE clear and
  the status poll, and treats retained register content as likely (the
  panel was still displaying when 0030 faulted, so the collapse - if real -
  happened late and clean).

If 0031 reads ON instead, skip straight to the repoint patch; no GDSC work
is needed.
