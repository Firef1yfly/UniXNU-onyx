#!/usr/bin/env python3
"""Host-side tests for scripts/onyx-dispatch-probe.py.

These tests are host-side evidence only. They exercise the marker placement,
the revert guarantee and the stopwatch arithmetic against a synthetic
Mu-Silicium tree in a temporary directory. Nothing here proves that any marker
runs on onyx: the fixture decides what the dispatch list looks like, so a green
run says the tool edits and decodes what it claims to, not that the stop has
been located.

The one assertion that is not synthetic is the decode table: every reading the
2026-11-29 device runs actually produced (44 s baseline, 68 s with one anchor,
93 s with two) must come back as the module those runs located, or the tool
would have disagreed with the record it was written from.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEVICE = HERE.parent
SPEC = importlib.util.spec_from_file_location(
    "onyx_dispatch_probe", DEVICE / "scripts/onyx-dispatch-probe.py")
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)

DXE_INC = """  INF MdeModulePkg/Core/Dxe/DxeMain.inf
  INF MdeModulePkg/Universal/PCD/Dxe/Pcd.inf

  INF Binaries/onyx/QcomPkg/Drivers/ULogDxe/ULogDxe.inf
  INF Binaries/onyx/QcomPkg/Drivers/VcsDxe/VcsDxe.inf
  INF Binaries/onyx/QcomPkg/Drivers/ClockDxe/ClockDxe.inf
  INF Binaries/onyx/QcomPkg/Drivers/SPMIDxe/SPMIDxe.inf
  INF Binaries/onyx/QcomPkg/Drivers/ICBDxe/ICBDxe.inf
  INF Binaries/onyx/QcomPkg/Drivers/SmemDxe/SmemDxe.inf

  INF MdeModulePkg/Universal/BdsDxe/BdsDxe.inf

  INF Binaries/onyx/QcomPkg/Drivers/RscDxe/RscDxe.inf
  INF MdeModulePkg/Universal/PrintDxe/PrintDxe.inf
  INF MdeModulePkg/Universal/Console/ConPlatformDxe/ConPlatformDxe.inf

!if $(USE_CUSTOM_DISPLAY_DRIVER) == 1
  INF Binaries/onyx/QcomPkg/Drivers/DisplayDxe/DisplayDxe.inf
!endif
"""

DSC = """[Defines]
  PLATFORM_NAME = onyxPkg

[Components]
  MdeModulePkg/Universal/BdsDxe/BdsDxe.inf

[BuildOptions]
  CLANGPDB:*_*_*_DLINK_FLAGS = /FILEALIGN:0x1000 /Brepro
"""


class Tree:
    """A throwaway Mu-Silicium checkout with just the files the tool edits."""

    def __init__(self, dxe_inc: str = DXE_INC, dsc: str = DSC):
        self.root = Path(tempfile.mkdtemp(prefix="onyx-probe-"))
        platform = self.root / PROBE.PLATFORM
        (platform / "Include").mkdir(parents=True)
        (platform / "Drivers").mkdir()
        (self.root / PROBE.DXE_INC).write_text(dxe_inc)
        (self.root / PROBE.DSC).write_text(dsc)

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def dxe_inc(self) -> str:
        return (self.root / PROBE.DXE_INC).read_text()

    def dsc(self) -> str:
        return (self.root / PROBE.DSC).read_text()

    def drivers(self) -> list[str]:
        target = self.root / PROBE.DRIVERS
        return sorted(path.name for path in target.iterdir()) if target.is_dir() else []


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tree = Tree()
        self.window = (3, 8)

    def tearDown(self):
        self.tree.close()

    def test_positions_are_the_dispatch_order(self):
        planned = PROBE.plan(self.tree.root, self.window)
        self.assertEqual([marker["index"] for marker in planned["markers"]],
                         [3, 4, 5, 6, 7, 8])
        self.assertEqual(planned["modules"][3],
                         "Binaries/onyx/QcomPkg/Drivers/ULogDxe/ULogDxe.inf")
        self.assertEqual(planned["modules"][8],
                         "Binaries/onyx/QcomPkg/Drivers/SmemDxe/SmemDxe.inf")
        self.assertEqual(planned["modules"][2],
                         "MdeModulePkg/Universal/PCD/Dxe/Pcd.inf",
                         "the map starts one module before the window")

    def test_window_is_bracketed_by_the_module_before_it(self):
        planned = PROBE.plan(self.tree.root, (4, 8))
        self.assertEqual(planned["modules"][3],
                         "Binaries/onyx/QcomPkg/Drivers/ULogDxe/ULogDxe.inf",
                         "the last module known to have run must stay in the map")

    def test_an_index_inside_a_build_switch_is_refused(self):
        with self.assertRaises(PROBE.ProbeError) as caught:
            PROBE.plan(self.tree.root, (13, 13))
        self.assertIn("!if", str(caught.exception))

    def test_a_window_past_the_last_module_is_refused(self):
        with self.assertRaises(PROBE.ProbeError):
            PROBE.plan(self.tree.root, (3, 99))

    def test_a_tree_without_the_dispatch_list_is_refused(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(PROBE.ProbeError):
                PROBE.plan(Path(empty), self.window)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.tree = Tree()

    def tearDown(self):
        self.tree.close()

    def test_each_marker_sits_directly_above_its_module(self):
        PROBE.apply(self.tree.root, (3, 8))
        lines = self.tree.dxe_inc().splitlines()
        for index in range(3, 9):
            driver = f"OnyxProbeDxe{index:02d}"
            position = lines.index(f"  INF onyxPkg/Drivers/{driver}/{driver}.inf")
            self.assertTrue(lines[position + 1].strip().startswith("INF "),
                            "a marker must be followed by the module it gates")
            self.assertNotIn("OnyxProbe", lines[position + 1])

    def test_the_anchor_runs_before_the_first_window_marker(self):
        PROBE.apply(self.tree.root, (3, 8))
        lines = self.tree.dxe_inc().splitlines()
        anchor = lines.index(
            "  INF onyxPkg/Drivers/OnyxProbeDxe02/OnyxProbeDxe02.inf")
        self.assertEqual(lines[anchor + 1].strip(),
                         "INF MdeModulePkg/Universal/PCD/Dxe/Pcd.inf")
        self.assertLess(anchor, lines.index(
            "  INF onyxPkg/Drivers/OnyxProbeDxe03/OnyxProbeDxe03.inf"))

    def test_without_the_anchor_the_window_is_still_placed(self):
        manifest = PROBE.apply(self.tree.root, (3, 8), anchor=False)
        self.assertIsNone(manifest["anchor"])
        self.assertEqual(manifest["anchor_stall_ms"], 0)
        self.assertNotIn("OnyxProbeDxe02", self.tree.dxe_inc())

    def test_the_dsc_gets_one_component_line_per_driver(self):
        manifest = PROBE.apply(self.tree.root, (3, 8))
        expected = len(manifest["markers"]) + 1
        self.assertEqual(self.tree.dsc().count("onyxPkg/Drivers/OnyxProbeDxe"),
                         expected)
        self.assertEqual(len(self.tree.drivers()), expected)

    def test_the_generated_driver_stalls_for_its_own_marker(self):
        PROBE.apply(self.tree.root, (3, 8), stall_ms=2500)
        source = (self.tree.root / PROBE.DRIVERS / "OnyxProbeDxe05"
                  / "OnyxProbeDxe05.c").read_text()
        self.assertIn("gBS->Stall (2500000U)", source)
        self.assertIn("ONYX-PROBE: marker 05", source)
        self.assertIn("before Binaries/onyx/QcomPkg/Drivers/ClockDxe/ClockDxe.inf", source)
        inf = (self.tree.root / PROBE.DRIVERS / "OnyxProbeDxe05"
               / "OnyxProbeDxe05.inf").read_text()
        self.assertIn("MODULE_TYPE                    = DXE_DRIVER", inf)
        self.assertIn("TRUE", inf.split("[Depex]")[1])

    def test_the_same_plan_gives_the_same_guids(self):
        other = Tree()
        try:
            PROBE.apply(self.tree.root, (3, 8))
            PROBE.apply(other.root, (3, 8))
            first = (self.tree.root / PROBE.DRIVERS / "OnyxProbeDxe07"
                     / "OnyxProbeDxe07.inf").read_text()
            second = (other.root / PROBE.DRIVERS / "OnyxProbeDxe07"
                      / "OnyxProbeDxe07.inf").read_text()
            self.assertEqual(first, second)
        finally:
            other.close()

    def test_a_second_apply_is_refused_until_revert(self):
        PROBE.apply(self.tree.root, (3, 8))
        with self.assertRaises(PROBE.ProbeError):
            PROBE.apply(self.tree.root, (3, 8))


class RevertTests(unittest.TestCase):
    def setUp(self):
        self.tree = Tree()
        self.original_dxe_inc = self.tree.dxe_inc()
        self.original_dsc = self.tree.dsc()

    def tearDown(self):
        self.tree.close()

    def test_revert_restores_both_files_byte_for_byte(self):
        PROBE.apply(self.tree.root, (3, 8))
        self.assertNotEqual(self.tree.dxe_inc(), self.original_dxe_inc)
        PROBE.revert(self.tree.root)
        self.assertEqual(self.tree.dxe_inc(), self.original_dxe_inc)
        self.assertEqual(self.tree.dsc(), self.original_dsc)

    def test_revert_removes_the_generated_drivers_and_the_state(self):
        PROBE.apply(self.tree.root, (3, 8))
        PROBE.revert(self.tree.root)
        self.assertEqual(self.tree.drivers(), [])
        self.assertFalse((self.tree.root / PROBE.STATE_DIR).exists())

    def test_revert_without_a_manifest_is_refused(self):
        with self.assertRaises(PROBE.ProbeError):
            PROBE.revert(self.tree.root)

    def test_apply_after_revert_is_clean(self):
        PROBE.apply(self.tree.root, (3, 8))
        PROBE.revert(self.tree.root)
        PROBE.apply(self.tree.root, (3, 8))
        markers = len(PROBE.plan(self.tree.root, (3, 8))["markers"])
        # one INF line per marker plus the anchor, two name occurrences per line
        self.assertEqual(self.tree.dxe_inc().count("OnyxProbeDxe"), 2 * (markers + 1))


def _manifest(window=(45, 55), count=11, stall_ms=5000, anchor_ms=5000,
              baseline=44.0, tolerance=2.0):
    modules = {str(index): f"Module{index}.inf" for index in range(window[0] - 1,
                                                                    window[1] + 1)}
    return {
        "schema_version": 1,
        "window": list(window),
        "stall_ms": stall_ms,
        "anchor_stall_ms": anchor_ms,
        "anchor": {"index": 2},
        "markers": [{"index": window[0] + offset} for offset in range(count)],
        "modules": modules,
        "baseline_seconds": baseline,
        "tolerance_seconds": tolerance,
    }


class DecodeTests(unittest.TestCase):
    def test_no_window_marker_ran_names_the_module_before_the_window(self):
        result = PROBE.decode(_manifest(), 49.0)
        self.assertEqual(result["markers_that_ran"], 0)
        self.assertEqual(result["culprit_index"], 44)
        self.assertIn("Module44.inf", result["verdict"])
        self.assertIn("before the window", result["verdict"])

    def test_each_extra_marker_moves_the_answer_one_module(self):
        for ran in range(12):
            result = PROBE.decode(_manifest(), 49.0 + 5.0 * ran)
            self.assertEqual(result["markers_that_ran"], ran, f"at {ran}")
            self.assertEqual(result["culprit_index"], 44 + ran)
            self.assertTrue(result["within_tolerance"])

    def test_the_last_marker_leaves_the_stop_open_ended(self):
        result = PROBE.decode(_manifest(), 49.0 + 55.0)
        self.assertEqual(result["markers_that_ran"], 11)
        self.assertEqual(result["culprit_index"], 55)
        self.assertIn("at or after the last window module", result["verdict"])
        self.assertIn("window needs extending", result["verdict"])

    def test_a_reading_below_the_baseline_is_refused(self):
        with self.assertRaises(PROBE.ProbeError):
            PROBE.decode(_manifest(), 30.0)

    def test_jitter_within_tolerance_still_decodes(self):
        result = PROBE.decode(_manifest(), 74.6)
        self.assertEqual(result["markers_that_ran"], 5)
        self.assertTrue(result["within_tolerance"])

    def test_a_reading_between_two_steps_is_flagged(self):
        result = PROBE.decode(_manifest(tolerance=0.5), 76.5)
        self.assertFalse(result["within_tolerance"])

    def test_the_recorded_device_readings_decode_against_the_record(self):
        # 2026-11-29: the accepted pack returns in 44 s; the same probe with a
        # 25 s stall as the volume's first module takes 68 s. Those two runs are
        # what established "no fixed watchdog", so the decode must reproduce them.
        manifest = _manifest(count=1, stall_ms=25000, anchor_ms=25000)
        result = PROBE.decode(manifest, 68.0)
        self.assertEqual(result["markers_that_ran"], 0)
        self.assertEqual(result["culprit_index"], 44)  # the module before the window
        self.assertTrue(result["within_tolerance"])


class GateTests(unittest.TestCase):
    """The dependency-gated markers: no marker position decides anything here."""

    def setUp(self):
        self.tree = Tree()
        self.original = self.tree.dxe_inc()
        self.manifest = PROBE.apply_gates(self.tree.root)

    def tearDown(self):
        PROBE.revert(self.tree.root)
        self.tree.close()

    def test_every_gate_is_its_own_dependency_gated_driver(self):
        expected = {gate["depex"] for gate in PROBE.GATES}
        self.assertEqual({marker["depex"] for marker in self.manifest["markers"]},
                         expected)
        for marker in self.manifest["markers"]:
            inf = (self.tree.root / PROBE.DRIVERS / marker["driver"]
                   / f"{marker['driver']}.inf").read_text()
            self.assertEqual(inf.split("[Depex]")[1].strip(), marker["depex"])

    def test_a_gate_driver_name_matches_its_file_then(self):
        gate = next(marker for marker in self.manifest["markers"]
                    if marker["gate"] == "bdsarch")
        inf = (self.tree.root / PROBE.DRIVERS / gate["driver"]
               / f"{gate['driver']}.inf").read_text()
        self.assertIn(f"BASE_NAME                      = {gate['driver']}", inf)
        self.assertIn(f"{gate['driver']}.c", inf)

    def test_the_bdsarch_gate_is_the_one_that_answers_whether_bds_ran(self):
        gate = next(marker for marker in self.manifest["markers"]
                    if marker["gate"] == "bdsarch")
        self.assertEqual(gate["depex"], "gEfiBdsArchProtocolGuid")

    def test_the_anchor_stays_true_dependency(self):
        anchor_inf = (self.tree.root / PROBE.DRIVERS
                      / self.manifest["anchor"]["driver"]
                      / f"{self.manifest['anchor']['driver']}.inf").read_text()
        self.assertEqual(anchor_inf.split("[Depex]")[1].strip(), "TRUE")

    def test_the_gate_drivers_go_in_front_of_the_anchor(self):
        lines = self.tree.dxe_inc().splitlines()
        anchor = lines.index(
            f"  INF onyxPkg/Drivers/{self.manifest['anchor']['driver']}"
            f"/{self.manifest['anchor']['driver']}.inf")
        for marker in self.manifest["markers"]:
            position = lines.index(
                f"  INF onyxPkg/Drivers/{marker['driver']}/{marker['driver']}.inf")
            self.assertLess(anchor, position)

    def test_the_stalls_are_binary_weights_so_a_subset_is_identifiable(self):
        weights = sorted(marker["stall_ms"] for marker in self.manifest["markers"])
        halves = [weight // 2 for weight in weights]
        for index, weight in enumerate(weights):
            self.assertEqual(weight, 2 ** (index + 2) * 1000 // 1000 * 1000,
                             "each weight must be twice the previous one")
            self.assertLess(sum(halves[:index]), weight,
                            "a weight must exceed the sum of every smaller one")
        totals = set()
        for mask in range(1 << len(weights)):
            totals.add(sum(weight for bit, weight in enumerate(weights)
                           if mask >> bit & 1))
        self.assertEqual(len(totals), 1 << len(weights),
                         "every subset must have its own total")


class HoldTests(unittest.TestCase):
    """The panel-hold driver: the one probe that exists for the reader, not the host."""

    def setUp(self):
        self.tree = Tree()
        self.manifest = PROBE.apply_hold(self.tree.root)

    def tearDown(self):
        PROBE.revert(self.tree.root)
        self.tree.close()

    def test_it_waits_for_the_framebuffer_before_freezing(self):
        inf = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
               / "OnyxHoldDxe.inf").read_text()
        self.assertEqual(inf.split("[Depex]")[1].strip(),
                         "gEfiGraphicsOutputProtocolGuid",
                         "freezing before GOP exists would leave a dark panel")

    def test_it_links_baselib_for_the_dead_loop(self):
        inf = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
               / "OnyxHoldDxe.inf").read_text()
        self.assertIn("BaseLib", inf.split("[LibraryClasses]")[1])
        source = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
                  / "OnyxHoldDxe.c").read_text()
        self.assertIn("CpuDeadLoop ();", source)
        self.assertIn("ONYX-HOLD", source)

    def test_the_string_escape_reaches_the_c_file_as_an_escape(self):
        source = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
                  / "OnyxHoldDxe.c").read_text()
        debug_line = [line for line in source.splitlines()
                      if "ONYX-HOLD" in line or "power key" in line]
        self.assertTrue(debug_line)
        for line in debug_line:
            self.assertEqual(line.count('"'), 2,
                             f"an unterminated literal: {line!r}")

    def test_it_paints_the_screen_because_debug_cannot_reach_the_panel_after_gop(self):
        source = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
                  / "OnyxHoldDxe.c").read_text()
        self.assertIn("#include <Protocol/GraphicsOutput.h>", source)
        self.assertIn("LocateProtocol (&gEfiGraphicsOutputProtocolGuid", source)
        self.assertIn("EfiBltVideoFill", source)
        self.assertIn("HorizontalResolution", source)
        inf = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
               / "OnyxHoldDxe.inf").read_text()
        self.assertIn("gEfiGraphicsOutputProtocolGuid", inf.split("[Protocols]")[1])

    def test_the_paint_keeps_its_colour_literal_on_one_line(self):
        source = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
                  / "OnyxHoldDxe.c").read_text()
        colour = [line for line in source.splitlines() if "Colour.Green" in line]
        self.assertEqual(len(colour), 1, colour)
        self.assertEqual(colour[0].count('"'), 0)

    def test_the_manifest_says_the_image_will_not_return(self):
        self.assertEqual(self.manifest["mode"], "hold")
        self.assertIn("does not return to USB", self.manifest["note"])


class HoldAfterTests(unittest.TestCase):
    """`hold --after X` turns a reset into a reading about module X."""

    MODULE = "Binaries/onyx/QcomPkg/Drivers/ClockDxe/ClockDxe.inf"

    def setUp(self):
        self.tree = Tree()
        self.manifest = PROBE.apply_hold(self.tree.root, after=self.MODULE)

    def tearDown(self):
        PROBE.revert(self.tree.root)
        self.tree.close()

    def test_the_hold_lands_directly_below_the_named_module(self):
        lines = [line.strip() for line in self.tree.dxe_inc().splitlines()]
        module = lines.index(f"INF {self.MODULE}")
        self.assertEqual(lines[module + 1],
                         "INF onyxPkg/Drivers/OnyxHoldDxe/OnyxHoldDxe.inf",
                         "the hold must sit below the module whose return it tests")

    def test_it_depends_on_nothing_when_it_is_placed_after_a_module(self):
        inf = (self.tree.root / PROBE.DRIVERS / "OnyxHoldDxe"
               / "OnyxHoldDxe.inf").read_text()
        self.assertEqual(inf.split("[Depex]")[1].strip(), "TRUE",
                         "a gated hold would report the gate, not that the module returned")

    def test_the_manifest_names_the_placement_so_the_reading_is_reproducible(self):
        self.assertEqual(self.manifest["placed_after"], self.MODULE)

    def test_an_unknown_module_is_refused_before_anything_is_edited(self):
        tree = Tree()
        self.addCleanup(tree.close)
        before = tree.dxe_inc()
        with self.assertRaises(PROBE.ProbeError) as caught:
            PROBE.apply_hold(tree.root, after="Binaries/onyx/QcomPkg/Drivers/Nope/Nope.inf")
        self.assertIn("no INF for", str(caught.exception))
        self.assertEqual(tree.dxe_inc(), before)
        self.assertFalse((tree.root / PROBE.STATE_DIR).exists(),
                         "a refused run must not leave probe state behind")

    def test_a_paintless_hold_keeps_the_log_the_console_driver_would_erase(self):
        tree = Tree()
        self.addCleanup(tree.close)
        manifest = PROBE.apply_hold(tree.root, after=self.MODULE, paint=False)
        source = (tree.root / PROBE.DRIVERS / "OnyxHoldDxe" / "OnyxHoldDxe.c").read_text()
        self.assertIn("ONYX-HOLD", source)
        self.assertIn("CpuDeadLoop ();", source)
        self.assertIn("if (FALSE && ", source,
                      "the fill has to be compiled out, not just skipped at run time")
        self.assertFalse(manifest["paints"])
        PROBE.revert(tree.root)

    def test_the_default_still_waits_for_the_framebuffer(self):
        tree = Tree()
        self.addCleanup(tree.close)
        manifest = PROBE.apply_hold(tree.root)
        PROBE.revert(tree.root)
        self.assertEqual(manifest["markers"][0]["depex"], "gEfiGraphicsOutputProtocolGuid")
        self.assertEqual(manifest["placed_after"],
                         "MdeModulePkg/Universal/PCD/Dxe/Pcd.inf")


class BaselineChannelTests(unittest.TestCase):
    """The two measurable channels do not share a zero, and the decode must say which."""

    AWAY = 35.126      # three cold control runs, leave-fastboot to reappear on USB
    COMMAND = 44.187   # the same three runs, fastboot command to Android enumerating

    def setUp(self):
        self.tree = Tree()
        self.manifest = PROBE.apply(self.tree.root, (3, 5), stall_ms=5000,
                                    anchor_stall_ms=0, anchor=False)
        self.assertEqual(len(self.manifest["markers"]), 3)

    def tearDown(self):
        PROBE.revert(self.tree.root)
        self.tree.close()

    def test_the_manifest_records_the_baseline_it_was_built_with(self):
        self.assertEqual(self.manifest["baseline_seconds"], PROBE.BASELINE_SECONDS)
        tree = Tree()
        self.addCleanup(tree.close)
        other = PROBE.apply(tree.root, (3, 5), stall_ms=5000, anchor_stall_ms=0,
                            baseline_seconds=self.AWAY)
        self.assertEqual(other["baseline_seconds"], self.AWAY)
        PROBE.revert(tree.root)

    def test_the_wrong_channel_gives_a_plausible_wrong_answer(self):
        # Three markers ran, so the away-channel reading is AWAY + 15. Read against
        # the command-to-Android baseline instead, the surplus looks like ~6 s of
        # stalls - one marker - and the decode reports it as a clean step with a
        # small residual. That is the hazard: tolerance cannot catch a channel mix,
        # only naming the channel can.
        seconds = self.AWAY + 15.0
        away = PROBE.decode(self.manifest, seconds, self.AWAY)
        command = PROBE.decode(self.manifest, seconds)
        self.assertEqual(away["markers_that_ran"], 3)
        self.assertTrue(away["within_tolerance"])
        self.assertEqual(command["markers_that_ran"], 1)
        self.assertLess(abs(command["residual_seconds"]), 1.5,
                        "the wrong channel is quietly self-consistent, which is why the "
                        "baseline is named in the manifest and printed in the result")

    def test_a_reading_below_the_baseline_is_refused_rather_than_clamped(self):
        with self.assertRaises(PROBE.ProbeError) as caught:
            PROBE.decode(self.manifest, 10.0, self.AWAY)
        self.assertIn("baseline", str(caught.exception))

    def test_the_gates_channel_takes_the_override_too(self):
        tree = Tree()
        self.addCleanup(tree.close)
        manifest = PROBE.apply_gates(tree.root)
        PROBE.revert(tree.root)
        weights = {marker["gate"]: marker["stall_ms"] / 1000.0
                   for marker in manifest["markers"]}
        gate = sorted(weights)[0]
        seconds = self.AWAY + manifest["anchor_stall_ms"] / 1000.0 + weights[gate]
        result = PROBE.decode(manifest, seconds, self.AWAY)
        self.assertEqual(result["gates_that_ran"], [gate])


class GateDecodeTests(unittest.TestCase):
    def setUp(self):
        self.tree = Tree()
        self.manifest = PROBE.apply_gates(self.tree.root)
        self.base = (self.manifest["baseline_seconds"]
                     + self.manifest["anchor_stall_ms"] / 1000.0)
        self.weights = {marker["gate"]: marker["stall_ms"] / 1000.0
                        for marker in self.manifest["markers"]}

    def tearDown(self):
        PROBE.revert(self.tree.root)
        self.tree.close()

    def read(self, ran):
        return PROBE.decode(self.manifest,
                            self.base + sum(self.weights[gate] for gate in ran))

    def test_an_anchor_alone_says_no_gate_ran(self):
        result = self.read([])
        self.assertEqual(result["gates_that_ran"], [])
        self.assertEqual(result["gates_that_did_not_run"],
                         sorted(self.weights))
        self.assertTrue(result["within_tolerance"])

    def test_the_bdsarch_gate_is_the_positive_answer(self):
        result = self.read(["pcd", "hii", "variablepolicy", "bdsarch"])
        self.assertIn("bdsarch", result["gates_that_ran"])
        self.assertIn("dispatched", result["verdict"])

    def test_a_silent_bdsarch_gate_names_the_missing_producer(self):
        result = self.read(["pcd", "hii"])
        self.assertEqual(result["gates_that_did_not_run"],
                         ["bdsarch", "variablepolicy"])
        self.assertIn("never dispatched", result["verdict"])

    def test_every_subset_decodes_to_itself(self):
        gates = sorted(self.weights)
        for mask in range(1 << len(gates)):
            ran = [gate for bit, gate in enumerate(gates) if mask >> bit & 1]
            result = self.read(ran)
            self.assertEqual(result["gates_that_ran"], sorted(ran), f"mask {mask}")

    def test_a_reading_below_the_anchor_is_refused(self):
        with self.assertRaises(PROBE.ProbeError):
            PROBE.decode(self.manifest,
                         self.manifest["baseline_seconds"] + 1.0)

    def test_the_gates_mode_is_chosen_by_the_manifest(self):
        self.assertEqual(self.manifest["mode"], "gates")
        self.assertEqual(self.read([])["mode"], "gates")


if __name__ == "__main__":
    unittest.main()
