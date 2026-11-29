#!/usr/bin/env python3
"""Host-side tests for scripts/check-fork-handoff.py.

The script answers one question - can this branch be merged here - and every case
below is a branch that is *not* like that, taken from the ways a collaborator's
agent actually produces one: a branch cut from last week's main, a patch series
that rewrote 0009 instead of adding 0015, a new patch that filled a gap in the
numbering, a bring-up record with no hash, work that was never committed.

These are synthetic repositories, so a green run says the checker classifies what
it was given. It says nothing about any real fork, and nothing about hardware.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEVICE = HERE.parent
SPEC = importlib.util.spec_from_file_location(
    "check_fork_handoff", DEVICE / "scripts/check-fork-handoff.py")
HANDOFF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HANDOFF)

PORTING = """schema_version = 1

[[area]]
id = "firmware"
status = "planned"
components = []
paths = ["patches/uefi/**", "scripts/check-*", "docs/TAKEOVER-UEFI.md"]
inputs = ["x"]
configuration = ["x"]
procedure = ["x"]
findings = ["f"]
completion = ["c"]
limits = ["l"]
next_action = ["n"]
evidence = []

[[area]]
id = "diagnostics"
status = "planned"
components = []
paths = ["tests/**", "docs/**", "scripts/check-*"]
inputs = ["x"]
configuration = ["x"]
procedure = ["x"]
findings = ["f"]
completion = ["c"]
limits = ["l"]
next_action = ["n"]
evidence = []
"""

PATCH_0009 = """diff --git a/file b/file
--- a/file
+++ b/file
@@ -1 +1 @@
-old
+new
"""


class Repo:
    """A throwaway repository with an `upstream` ref standing in for origin/main."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix='onyx-handoff-'))
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 'a@example.invalid')
        self.git('config', 'user.name', 'onyx test')
        (self.root / 'porting.toml').write_text(PORTING)
        (self.root / 'patches/uefi').mkdir(parents=True)
        (self.root / 'patches/uefi/0009-existing.patch').write_text(PATCH_0009)
        (self.root / 'docs/bringup').mkdir(parents=True)
        self.commit('base')
        self.git('branch', 'upstream')

    def close(self):
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)

    def git(self, *args, check=True) -> str:
        result = subprocess.run(['git', '-C', str(self.root), *args],
                                capture_output=True, text=True)
        if check and result.returncode != 0:
            raise RuntimeError(f'git {" ".join(args)}: {result.stderr}')
        return result.stdout

    def commit(self, message: str) -> None:
        self.git('add', '-A')
        self.git('commit', '-q', '-m', message)

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def run(repo: Repo, *args) -> tuple[int, str]:
    """Run the checker against a throwaway repository, without the real checkout.

    ``UNIXNU_HOME`` is cleared on purpose: the fixture's porting.toml is a stub
    with no board.toml, so pointing the shared record checker at it would test the
    checker's error paths rather than this script's. The skip is asserted
    separately by the one test that wants it.
    """
    import contextlib
    import io
    captured = io.StringIO()
    previous = os.environ.pop('UNIXNU_HOME', None)
    try:
        with contextlib.redirect_stdout(captured):
            code = HANDOFF.main(['--device', str(repo.root), '--base', 'upstream', *args])
    finally:
        if previous is not None:
            os.environ['UNIXNU_HOME'] = previous
    return code, captured.getvalue()


class CleanBranchTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def test_a_branch_on_top_of_the_base_passes(self):
        self.repo.git('switch', '-q', '-c', 'fix/topic')
        self.repo.write('docs/TAKEOVER-UEFI.md', 'updated\n')
        self.repo.commit('docs: update the takeover record')
        code, output = run(self.repo, '--verbose')
        self.assertEqual(code, 0, output)
        self.assertIn('HEAD extends upstream', output)

    def test_the_skipped_record_check_is_reported_as_a_skip_not_a_pass(self):
        self.repo.git('switch', '-q', '-c', 'fix/topic')
        self.repo.write('docs/TAKEOVER-UEFI.md', 'updated\n')
        self.repo.commit('docs: update')
        code, output = run(self.repo)
        self.assertEqual(code, 0, output)
        self.assertIn('skips are not passes', output)
        self.assertIn('UNIXNU_HOME', output)


class BranchShapeTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def test_a_branch_that_does_not_extend_the_base_fails_with_rebase_advice(self):
        self.repo.git('switch', '-q', '-c', 'fix/topic')
        self.repo.write('docs/TAKEOVER-UEFI.md', 'mine\n')
        self.repo.commit('docs: mine')
        # upstream moves on without us
        self.repo.git('switch', '-q', 'main')
        self.repo.write('docs/OTHER.md', 'theirs\n')
        self.repo.commit('docs: theirs')
        self.repo.git('branch', '-f', 'upstream', 'main')
        self.repo.git('switch', '-q', 'fix/topic')
        code, output = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('rebase', output.lower())

    def test_uncommitted_work_fails_because_it_does_not_travel(self):
        self.repo.git('switch', '-q', '-c', 'fix/topic')
        self.repo.write('docs/TAKEOVER-UEFI.md', 'not committed\n')
        code, output = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('uncommitted', output)


class PatchSeriesTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.repo.git('switch', '-q', '-c', 'fix/topic')

    def tearDown(self):
        self.repo.close()

    def test_rewriting_an_existing_patch_fails(self):
        self.repo.write('patches/uefi/0009-existing.patch', PATCH_0009 + '\n')
        self.repo.commit('firmware: edit 0009')
        code, output = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('rewritten', output)

    def test_appending_the_next_number_passes(self):
        self.repo.write('patches/uefi/0015-new-thing.patch', PATCH_0009)
        self.repo.commit('firmware: add 0015')
        code, output = run(self.repo, '--verbose')
        self.assertEqual(code, 0, output)
        self.assertIn('0015-new-thing.patch', output)

    def test_filling_a_gap_in_the_numbering_fails(self):
        self.repo.write('patches/uefi/0002-late-arrival.patch', PATCH_0009)
        self.repo.commit('firmware: add 0002')
        code, output = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('next free number', output)


class BringupRecordTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.repo.git('switch', '-q', '-c', 'fix/topic')

    def tearDown(self):
        self.repo.close()

    def test_a_record_without_a_hash_fails(self):
        self.repo.write('docs/bringup/ladder-x.json',
                        json.dumps({'schema_version': 1, 'verdict': 'fine'}))
        self.repo.commit('docs: record')
        code, output = run(self.repo)
        self.assertEqual(code, 1)
        self.assertIn('no SHA-256', output)

    def test_a_hash_bound_record_passes_and_reaches_the_handoff_block(self):
        digest = 'a' * 64
        self.repo.write('docs/bringup/ladder-x.json', json.dumps(
            {'schema_version': 1, 'image': {'sha256': digest}, 'measured': 44.0}))
        self.repo.commit('docs: record')
        out = self.repo.root / 'handoff.json'
        code, output = run(self.repo, '--json', str(out))
        self.assertEqual(code, 0, output)
        payload = json.loads(out.read_text())
        self.assertEqual(payload['artefacts'][0]['record'], 'docs/bringup/ladder-x.json')
        self.assertIn(digest, payload['artefacts'][0]['sha256'])
        self.assertTrue(payload['artefacts'][0]['measured'])


class AreaTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.repo.git('switch', '-q', '-c', 'fix/topic')

    def tearDown(self):
        self.repo.close()

    def test_the_handoff_names_the_areas_a_range_touches(self):
        self.repo.write('tests/test_something.py', '# x\n')
        self.repo.write('patches/uefi/0015-new.patch', PATCH_0009)
        self.repo.commit('test+firmware')
        out = self.repo.root / 'handoff.json'
        code, output = run(self.repo, '--json', str(out))
        self.assertEqual(code, 0, output)
        payload = json.loads(out.read_text())
        self.assertEqual(sorted(payload['areas']), ['diagnostics', 'firmware'])
        self.assertEqual(payload['patches'], ['0015-new.patch'])

    def test_a_range_touching_no_owned_path_says_so(self):
        self.repo.write('README.md', 'doc tweak\n')
        self.repo.commit('docs: readme')
        code, output = run(self.repo, '--verbose')
        self.assertEqual(code, 0, output)
        self.assertIn('no owned area', output)


if __name__ == '__main__':
    unittest.main()
