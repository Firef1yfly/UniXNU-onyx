import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DevicePortPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = tomllib.loads((ROOT / "board.toml").read_text(encoding="utf-8"))
        cls.dts = (ROOT / "dts/onyx-bringup.dts").read_text(encoding="utf-8")

    def test_the_example_gate_is_off_because_this_is_the_device_port(self):
        """Example = true is for a copy of the template, not for this repository.

        The upstream guard refuses every build path while it is true
        (scripts/unixnu/config.py refuse_example) and scripts/check-inputs.py
        reports board.example as an error, so leaving it on would keep the
        official pipeline unable to run on a repository that is a real port.
        """
        self.assertIs(self.board["board"]["example"], False)
        self.assertIn("reg = <0 0 0 0>;", self.dts,
                      "the memory placeholder stays until the compiled DTB carries it")

    def test_menu_payload_enables_tools_without_guessing_private_inputs(self):
        self.assertIs(self.board["payload"].get("tools"), True)
        self.assertEqual(self.board["package"]["unixnu"], "../UniXNU")
        self.assertEqual(self.board["payload"]["adt"]["unique_chip_id"], "required")
        bootimg = self.board.get("bootimg", {})
        self.assertNotIn("dtb", bootimg)
        self.assertNotIn("firmware_dtb", bootimg)


if __name__ == "__main__":
    unittest.main()
