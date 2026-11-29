"""The artefact check has to be able to say no.

Its whole value is the difference between "this hash is on disk" and "this hash was
written from memory", so the tests build a record whose hash matches a real file and
one whose hash matches nothing, and assert both verdicts. A checker that only ever
reports `ok` would pass this file today and catch nothing.
"""
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_artefacts', DEVICE / 'scripts' / 'check-artefacts.py')
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


class ArtefactCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.device = self.root / 'device'
        (self.device / 'docs' / 'bringup').mkdir(parents=True)
        self.shelf = self.root / 'out'
        self.shelf.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def write_record(self, name, document):
        (self.device / 'docs' / 'bringup' / name).write_text(json.dumps(document))

    def run_check(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            code = CHECK.main(['--device', str(self.device), '--artefacts', str(self.shelf), *extra])
        return code, out.getvalue()

    def test_a_hash_backed_by_a_file_is_reported_as_present(self):
        payload = b'not a real firmware volume'
        (self.shelf / 'onyx-diag-x.img').write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        self.write_record('a.json', {'artefacts': {'image': {'sha256': digest}}})
        code, stdout = self.run_check()
        self.assertEqual(code, 0)
        self.assertIn(f'{digest[:16]}', stdout)
        self.assertIn('1 backed by a file', stdout)

    def test_a_hash_with_no_file_is_reported_and_strict_mode_fails(self):
        self.write_record('b.json', {'artefacts': {'image': {'sha256': 'a' * 64}}})
        code, stdout = self.run_check()
        self.assertEqual(code, 0, 'a plain run reports but does not fail')
        self.assertIn('not in any --artefacts directory', stdout)
        code, _ = self.run_check('--strict')
        self.assertEqual(code, 1, 'the strict run is what a release would gate on')

    def test_hashes_are_found_anywhere_in_the_document(self):
        self.write_record('c.json', {'why': 'see ' + 'b' * 64, 'nested': [{'x': 'c' * 64}]})
        _, stdout = self.run_check()
        self.assertIn('2 hashes', stdout)

    def test_no_records_is_a_failure_instead_of_silence(self):
        code, _ = self.run_check()
        self.assertEqual(code, 1)

    def test_an_unreadable_record_fails(self):
        (self.device / 'docs' / 'bringup' / 'd.json').write_text('{not json')
        code, stdout = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('unreadable record', stdout)


if __name__ == '__main__':
    unittest.main()
