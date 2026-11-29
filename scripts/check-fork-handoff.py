#!/usr/bin/env python3
"""Check that a fork's work can be consumed here before it is offered upstream.

Why this exists
---------------
A fork is allowed to be messy. The upstream repository is not: `main` is
protected, the porting record is a deliverable, the UEFI patch series is
append-only, and every device claim is bound to an artefact hash. Work that is
green in a fork can still be unusable here - a branch cut from last week's
`main`, a patch series that rewrote patch 0009 instead of adding 0015, a
`findings` update that went into the wrong area, a bring-up record with no hash
in it - and each of those costs a review round to discover.

This script is the same check for the collaborator's agent and for the
maintainer. Run it before opening the pull request; run it again before merging.

What it proves, and what it does not
------------------------------------
A green run says the branch is on top of the upstream tip, the record check
passes against that base, the patch series only grew, the host suite passes, and
the bring-up records in the range parse and carry hashes. It says nothing about
hardware: no firmware claim is made or implied, and none of these checks can see
a phone.

Usage
-----
    python3 scripts/check-fork-handoff.py --base origin/main
    python3 scripts/check-fork-handoff.py --base origin/main --run-tests --json handoff.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_FAILED = 1

PATCH_DIR = Path('patches/uefi')
RECORD_GLOB = 'docs/bringup/*.json'
SHA256 = re.compile(r'\b[0-9a-f]{64}\b')
PATCH_NUMBER = re.compile(r'^(\d{4})-')
UNIXNU_VARIABLE = 'UNIXNU_HOME'
RECORD_CHECKER = 'scripts/porting-record.py'


class Report:
    def __init__(self, device: Path, base: str, verbose: bool):
        self.device = device
        self.base = base
        self.verbose = verbose
        self.failures: list[tuple[str, str]] = []
        self.skips: list[str] = []
        self.passes: list[str] = []
        self.handoff: dict = {'base': base, 'areas': [], 'artefacts': [], 'patches': []}

    def ok(self, message: str) -> None:
        self.passes.append(message)
        if self.verbose:
            print(f'ok   {message}')

    def fail(self, check: str, message: str) -> None:
        self.failures.append((check, message))
        print(f'FAIL {check}: {message}')

    def skip(self, message: str) -> None:
        self.skips.append(message)
        if self.verbose:
            print(f'skip {message}')


def git(device: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(['git', '-C', str(device), *args],
                            capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f'git {" ".join(args)}: {result.stderr.strip()}')
    return result.stdout


def resolve_base(device: Path, base: str) -> str:
    result = subprocess.run(['git', '-C', str(device), 'rev-parse', '--verify',
                             f'{base}^{{commit}}'], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ''


def check_ref(device: Path, base: str, report: Report) -> str:
    """The range this branch adds must be an extension of the base, not a fork of it."""
    revision = resolve_base(device, base)
    if not revision:
        report.fail('base', f'{base} does not resolve; fetch it (git fetch origin) first')
        return ''
    ancestor = subprocess.run(['git', '-C', str(device), 'merge-base', '--is-ancestor',
                               revision, 'HEAD']).returncode == 0
    if not ancestor:
        report.fail('base', f'{base} is not an ancestor of HEAD: rebase onto it before '
                            'offering this branch, or the review is of a different tree '
                            'than the one that will merge')
        return revision
    report.ok(f'HEAD extends {base} ({revision[:12]})')
    return revision


def changed_files(device: Path, base: str) -> list[str]:
    out = git(device, 'diff', '--name-only', f'{base}...HEAD')
    return [line.strip() for line in out.splitlines() if line.strip()]


def added_files(device: Path, base: str) -> list[str]:
    out = git(device, 'diff', '--name-only', '--diff-filter=A', f'{base}...HEAD')
    return [line.strip() for line in out.splitlines() if line.strip()]


def record_areas(device: Path) -> list[dict]:
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
        return []
    data = tomllib.loads((device / 'porting.toml').read_text())
    return [{'id': area['id'], 'paths': list(area.get('paths', []))}
            for area in data.get('area', [])]


def matches(path: str, patterns: list[str]) -> bool:
    from fnmatch import fnmatch
    if path in patterns:
        return True
    return any(fnmatch(path, pattern) for pattern in patterns)


def check_record_checker(device: Path, base: str, report: Report) -> None:
    unixnu = os.environ.get(UNIXNU_VARIABLE, '').strip()
    if not unixnu:
        report.skip(f'{UNIXNU_VARIABLE} is not set: the porting-record check needs a '
                    'UniXNU checkout and did not run')
        return
    checker = Path(unixnu) / RECORD_CHECKER
    if not checker.is_file():
        report.skip(f'{checker} does not exist; record check not run')
        return
    result = subprocess.run([sys.executable, str(checker), 'check',
                             '--device', str(device), '--base', base],
                            capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        report.fail('porting record',
                    detail[-1] if detail else 'record check failed')
        return
    report.ok('porting record: every owned path in the range has its area updated')


def check_areas_touched(device: Path, base: str, report: Report) -> None:
    files = changed_files(device, base)
    areas = record_areas(device)
    touched = sorted({area['id'] for area in areas
                      for path in files if matches(path, area['paths'])})
    report.handoff['areas'] = touched
    report.handoff['files'] = len(files)
    if touched:
        report.ok(f'range touches {len(files)} file(s) in {len(touched)} area(s): '
                  f'{", ".join(touched)}')
    else:
        report.ok(f'range touches {len(files)} file(s) and no owned area')


def check_patch_series(device: Path, base: str, report: Report) -> None:
    """The series is append-only: a rewritten patch is somebody else's work moving."""
    present = {path.name: path for path in (device / PATCH_DIR).glob('*.patch')}
    listed = subprocess.run(['git', '-C', str(device), 'ls-tree', '--name-only',
                             base, f'{PATCH_DIR.as_posix()}/'],
                            capture_output=True, text=True)
    base_names = {Path(line.strip()).name for line in listed.stdout.splitlines()
                  if line.strip().endswith('.patch')}

    def number(name: str) -> int:
        match = PATCH_NUMBER.match(name)
        return int(match.group(1)) if match else 0

    highest = max((number(name) for name in base_names), default=0)
    rewritten, appended = [], []
    for name in sorted(set(present) & base_names):
        ours = git(device, 'hash-object', str(present[name]))
        theirs = git(device, 'rev-parse', f'{base}:{PATCH_DIR.as_posix()}/{name}')
        if ours.strip() != theirs.strip():
            rewritten.append(name)
    for name in sorted(set(present) - base_names):
        appended.append(name)
        if number(name) and number(name) <= highest:
            report.fail('patch series',
                        f'{name} adds a number below {highest:04d}: a new patch must take '
                        'the next free number, never fill a gap in history')
    if rewritten:
        report.fail('patch series',
                    'these patches were rewritten instead of added: '
                    + ', '.join(rewritten)
                    + ' - keep the old patch byte-identical and put the change in a new one')
    else:
        report.ok('patch series: no existing patch rewritten')
    if appended:
        report.ok(f'patch series: {len(appended)} new patch(es): {", ".join(appended)}')
    report.handoff['patches'] = appended


def check_bringup_records(device: Path, base: str, report: Report) -> None:
    from fnmatch import fnmatch
    files = [path for path in added_files(device, base) if fnmatch(path, RECORD_GLOB)]
    if not files:
        report.ok('bring-up records: none added in this range')
        return
    for name in files:
        path = device / name
        try:
            payload = json.loads(path.read_text())
        except (ValueError, OSError) as error:
            report.fail('bring-up record', f'{name} is not valid JSON: {error}')
            continue
        text = path.read_text()
        hashes = sorted(set(SHA256.findall(text)))
        if not hashes:
            report.fail('bring-up record',
                        f'{name} carries no SHA-256: a record that names no artefact '
                        'cannot be checked against a device run')
            continue
        if payload.get('schema_version') != 1:
            report.fail('bring-up record', f'{name} has no schema_version 1')
            continue
        report.ok(f'bring-up record {name}: schema 1, {len(hashes)} hash(es)')
        report.handoff['artefacts'].append({'record': name,
                                            'sha256': hashes[:4],
                                            'measured': payload.get('measured') is not None})


def run_tests(device: Path, report: Report) -> None:
    tests = device / 'tests'
    if not tests.is_dir():
        report.skip('no tests/ directory')
        return
    result = subprocess.run([sys.executable, '-m', 'unittest', 'discover'],
                            cwd=str(tests), capture_output=True, text=True)
    tail = (result.stderr or result.stdout).strip().splitlines()
    summary = next((line for line in reversed(tail) if line.startswith('Ran ')), 'no summary')
    if result.returncode != 0:
        report.fail('host suite', f'{summary} - rerun: cd tests && python3 -m unittest discover')
        return
    report.ok(f'host suite: {summary}')


def check_tree(device: Path, report: Report) -> None:
    dirty = git(device, 'status', '--porcelain').strip()
    if dirty:
        report.fail('worktree', 'uncommitted changes: a pull request is read from commits, '
                                'so anything only in the worktree does not travel')
    else:
        report.ok('worktree clean')


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--device', type=Path, default=Path('.'),
                        help='device repository checkout (default: .)')
    parser.add_argument('--base', default='origin/main',
                        help='upstream ref the work must extend (default: origin/main)')
    parser.add_argument('--run-tests', action='store_true',
                        help='also run the host suite (slow, but the PR needs it green)')
    parser.add_argument('--json', type=Path, help='write the handoff block here')
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args(argv)

    device = args.device.resolve()
    if not (device / 'porting.toml').is_file():
        print(f'check-fork-handoff: {device} has no porting.toml', file=sys.stderr)
        return EXIT_FAILED

    report = Report(device, args.base, args.verbose)
    revision = check_ref(device, args.base, report)
    if revision:
        check_tree(device, report)
        check_areas_touched(device, args.base, report)
        check_patch_series(device, args.base, report)
        check_bringup_records(device, args.base, report)
        check_record_checker(device, args.base, report)
        if args.run_tests:
            run_tests(device, report)

    print()
    print(f'{len(report.passes)} ok, {len(report.failures)} failed, {len(report.skips)} skipped')
    if report.skips:
        print('skips are not passes: ' + '; '.join(report.skips))

    block = ['## Handoff', '',
             f'- base `{report.base}` extends: {"yes" if revision else "no"}',
             f'- areas touched: {", ".join(report.handoff["areas"]) or "none"}',
             f'- new patches: {", ".join(report.handoff["patches"]) or "none"}']
    for artefact in report.handoff['artefacts']:
        block.append(f"- record `{artefact['record']}`: "
                     f"{', '.join(artefact['sha256'])}"
                     f"{' (measured)' if artefact['measured'] else ' (not yet measured)'}")
    if report.skips:
        block.append(f'- not checked: {"; ".join(report.skips)}')
    block.append('- no hardware claim is made by this block')
    text = '\n'.join(block)
    if args.json:
        args.json.write_text(json.dumps({**report.handoff,
                                         'failures': report.failures,
                                         'skips': report.skips}, indent=2) + '\n')
        print(f'handoff written to {args.json}')

    return EXIT_OK if not report.failures else EXIT_FAILED


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
