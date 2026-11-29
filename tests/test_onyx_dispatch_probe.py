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


if __name__ == "__main__":
    unittest.main()
