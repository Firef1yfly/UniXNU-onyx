"""The documents must agree with each other about which volume is current.

Two files describe the same firmware: `docs/firmware-acceptance.json` (what
`scripts/accept-firmware.py` parsed out of the bytes) and the pre-registered record
under `docs/bringup/` that a device attempt is bound to. When they disagree, one of
them is stale, and a stale acceptance manifest is the kind of file that gets quoted
in a later round as if it were current - which is exactly what happened to the
68480dad manifest before this test existed.
"""
import json
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
MANIFEST = DEVICE / 'docs' / 'firmware-acceptance.json'
RECORD = DEVICE / 'docs' / 'bringup' / 'preboot-20261129.json'
REQUIRED_MODULES = ('UniXNU', 'UniXNUDxe', 'DarwinBoot', 'UniXNURamDiskDxe', 'DiskIoDxe',
                    'PartitionDxe', 'Fat', 'EnglishDxe', 'AdvancedLogDxe')


class DocumentConsistencyTests(unittest.TestCase):
    def setUp(self):
        for path in (MANIFEST, RECORD):
            if not path.is_file():
                self.skipTest(f'{path.name} is not in this checkout')

    def test_the_acceptance_manifest_describes_the_volume_the_record_binds(self):
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        record = json.loads(RECORD.read_text(encoding='utf-8'))
        self.assertEqual(
            manifest['fd_sha256'], record['artefacts']['fd']['sha256'],
            'the acceptance manifest describes a different FD than the record a device attempt '
            'is bound to: regenerate it with accept-firmware.py --json, do not edit it by hand')

    def test_the_manifest_still_lists_every_required_module_once(self):
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        for name in REQUIRED_MODULES:
            self.assertIn(name, manifest['modules'], f'{name} disappeared from the manifest')
            self.assertEqual(manifest['modules'][name]['count'], 1,
                             f'{name} appears more than once in the volume')
        self.assertEqual(manifest['fd_bytes'], 3 * 1024 * 1024)

    def test_the_manifest_never_claims_hardware_evidence(self):
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
        self.assertIs(manifest['hardware_tested'], False,
                      'this port has no boot result to attach to a manifest; if that changes, the '
                      'change belongs in the record first')
        self.assertIn('note', manifest, 'the manifest has to say what it does not prove')


if __name__ == '__main__':
    unittest.main()
