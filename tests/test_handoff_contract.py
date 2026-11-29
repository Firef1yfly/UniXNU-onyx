"""The hand-off contract between Mu-Silicium SEC and the UniXNU ramdisk driver.

0018 moved UniXNURamDiskDxe in front of the module that starts the boot manager,
which makes the payload volume depend on a chain nobody had checked end to end:

    BootShim keeps x0 -> SEC validates it and publishes a GUID HOB carrying the
    FDT pointer -> UniXNURamDiskDxe reads that HOB, takes /chosen/linux,initrd-*
    out of the tree and publishes BlockIo -> FAT binds -> the menu finds
    \\EFI\\UniXNU\\unixnu.toml

Each link is in a different file, and two of them are in different repositories
held together only by a GUID literal. A typo in either copy does not fail a build;
it produces a boot with no payload volume and a log that says "filesystems after
connect: 0". These tests compare the two literals and the property names, and they
skip - naming the reason - when a checkout is not mounted.
"""
import os
import re
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
MU = Path(os.environ.get('ONYX_UEFI', DEVICE.parent / 'Mu-Silicium')).resolve()
UNIXNU = Path(os.environ.get('UNIXNU_HOME', '')).resolve() if os.environ.get('UNIXNU_HOME') else None

SEC_GUID_FILE = Path('Silicon/Silicium/SiliciumPkg/Sec/Sec.c')
DRIVER_FILE = Path('package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c')

GUID_BYTES = re.compile(r'0x([0-9A-Fa-f]{8}),\s*0x([0-9A-Fa-f]{4}),\s*0x([0-9A-Fa-f]{4}),'
                        r'\s*\{\s*((?:0x[0-9A-Fa-f]{2},\s*){7}0x[0-9A-Fa-f]{2})\s*\}')


def guid_literals(text):
    """Every 128-bit GUID initialiser in the file, normalised to one spelling."""
    found = []
    for match in GUID_BYTES.finditer(text):
        tail = [part.strip().lower() for part in match.group(4).split(',')]
        found.append((match.group(1).lower(), match.group(2).lower(), match.group(3).lower(),
                      tuple(tail)))
    return found


class HandoffContractTests(unittest.TestCase):
    def setUp(self):
        if UNIXNU is None:
            self.skipTest('set UNIXNU_HOME to the UniXNU checkout; the driver side is not here')
        if not (MU / SEC_GUID_FILE).is_file():
            self.skipTest(f'no Mu-Silicium checkout at {MU} (set ONYX_UEFI)')
        if not (UNIXNU / DRIVER_FILE).is_file():
            self.skipTest(f'no UniXNU checkout at {UNIXNU}')

    def test_sec_and_the_ramdisk_driver_agree_on_the_entry_argument_guid(self):
        sec = (MU / SEC_GUID_FILE).read_text(encoding='utf-8', errors='replace')
        driver = (UNIXNU / DRIVER_FILE).read_text(encoding='utf-8', errors='replace')
        sec_guids = guid_literals(sec)
        driver_guids = guid_literals(driver)
        self.assertTrue(sec_guids, 'SEC carries no GUID initialiser to compare')
        self.assertTrue(driver_guids, 'the driver carries no GUID initialiser to compare')
        shared = set(sec_guids) & set(driver_guids)
        self.assertTrue(
            shared,
            'the entry-argument HOB GUID differs between SEC and the ramdisk driver: SEC '
            f'{sec_guids} vs driver {driver_guids}. Nothing fails until the phone reaches '
            'the menu with no payload volume.')

    def test_sec_only_publishes_the_hob_for_a_validated_handoff(self):
        sec = (MU / SEC_GUID_FILE).read_text(encoding='utf-8', errors='replace')
        block = sec.split('#ifdef ONYX_FDT_HANDOFF', 1)
        self.assertEqual(len(block), 2, 'the SEC hand-off guard is not compiled in')
        region = block[1].split('#else', 1)[0]
        self.assertIn('HandoffValid', region,
                      'the HOB must be published only when the FDT hand-off validated; a '
                      'blanket publication would hand the driver an unvalidated pointer')
        self.assertIn('BuildGuidDataHob', region)

    def test_the_driver_takes_the_initrd_from_the_chosen_node(self):
        driver = (UNIXNU / DRIVER_FILE).read_text(encoding='utf-8', errors='replace')
        for prop in ('/chosen', 'linux,initrd-start', 'linux,initrd-end'):
            self.assertIn(prop, driver, f'the driver no longer reads {prop}')
        self.assertIn('gEfiBlockIoProtocolGuid', driver)
        self.assertIn('gEfiDevicePathProtocolGuid', driver)


if __name__ == '__main__':
    unittest.main()


LOG_DSC = Path('Platforms/Xiaomi/onyxPkg/onyx.dsc')


class DebugChannelTests(unittest.TestCase):
    """The debug channel has two halves and they have to be switched together.

    onyx routes DEBUG through the platform SerialPortLib, which draws into the
    framebuffer - that is the only readable channel before the menu. The Advanced
    Logger is what makes the buffer the menu QR exporter reads, and it captures
    only when DebugLib is BaseDebugLibAdvancedLogger *and* the hardware port is
    the real one (AdvancedLoggerHdwPortLib forwards to SerialPortLib, so the panel
    keeps working). Pairing the advanced DebugLib with the Null hardware port, or
    the other way round, produces either a log nobody can see or a buffer nobody
    fills.
    """

    def setUp(self):
        if not (MU / LOG_DSC).is_file():
            self.skipTest(f'no Mu-Silicium checkout at {MU} (set ONYX_UEFI)')

    def test_the_debug_library_and_the_hardware_port_agree(self):
        text = (MU / LOG_DSC).read_text(encoding='utf-8', errors='replace')
        advanced_debug = 'BaseDebugLibAdvancedLogger' in text
        real_port = 'AdvancedLoggerHdwPortLib|AdvLoggerPkg/Library/AdvancedLoggerHdwPortLib/' in text
        null_port = 'AdvancedLoggerHdwPortLibNull' in text
        if advanced_debug:
            self.assertTrue(
                real_port and not null_port,
                'DebugLib is the Advanced Logger but the hardware port is the Null one: the '
                'buffer fills and the panel goes blank, which is the combination the DSC '
                'comment warns about')
        else:
            self.assertFalse(
                real_port,
                'the hardware port is real while DebugLib is not the Advanced Logger: the '
                'QR buffer stays empty and the menu export has nothing to show')
