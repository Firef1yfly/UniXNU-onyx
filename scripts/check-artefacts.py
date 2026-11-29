#!/usr/bin/env python3
"""Check that hashes in the bring-up records are backed by real files.

Every record under `docs/bringup/` binds claims to SHA-256 values. A typo, a
copy-paste from the wrong run, or a hash written from memory is invisible until
somebody tries to reproduce an attempt — and that somebody is usually at the phone
with no time to spare. This tool hashes the directories the records name
(`--artefacts`, repeatable) and says, per hash, whether a file with exactly that
content is there.

It is a host-side integrity check on the records. It cannot tell whether a hash
belongs to the run the prose describes; it can only tell whether it exists at all,
which is the difference between "recorded" and "invented".
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

DEVICE = Path(__file__).resolve().parent.parent
RECORD_GLOB = 'docs/bringup/*.json'
SHA256 = re.compile(r'\b[0-9a-f]{64}\b')
#: A hash may legitimately be absent when the artefact lives outside the checkout,
#: but a record that never says so is claiming more than it shows.
NOT_SHELVED_KEYS = ('shelved_as', 'path')


def hashes_in(node, trail=''):
    """(json path, hash) for every 64-hex string anywhere in the document."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from hashes_in(value, f'{trail}.{key}' if trail else key)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from hashes_in(value, f'{trail}[{index}]')
    elif isinstance(node, str):
        for found in SHA256.findall(node):
            yield found, trail


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def survey(directories):
    known = {}
    for directory in directories:
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob('*')):
            if path.is_file():
                known.setdefault(digest(path), []).append(path.name)
    return known


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artefacts', type=Path, action='append', default=[],
                        help='directory holding shelved FDs and images (repeatable)')
    parser.add_argument('--device', type=Path, default=DEVICE)
    parser.add_argument('--strict', action='store_true',
                        help='fail when a record names a shelved_as/path that was not found')
    args = parser.parse_args(argv)

    known = survey(args.artefacts)
    records = sorted(args.device.glob(RECORD_GLOB))
    if not records:
        print('no records under docs/bringup/', file=sys.stderr)
        return 1

    total = present = 0
    unexplained = []
    for record in records:
        try:
            document = json.loads(record.read_text(encoding='utf-8'))
        except (OSError, ValueError) as error:
            print(f'FAIL {record}: unreadable record: {error}')
            return 1
        for value, trail in hashes_in(document):
            total += 1
            if value in known:
                present += 1
                print(f'ok   {record.name}: {value[:16]}… at {trail} -> {known[value][0]}')
            else:
                unexplained.append((record.name, value, trail))

    for name, value, trail in unexplained:
        print(f'..   {name}: {value[:16]}… at {trail} is not in any --artefacts directory')
    print(f'\n{total} hashes in {len(records)} records: {present} backed by a file here, '
          f'{len(unexplained)} not present')
    print('This checks existence only; it does not verify that a hash belongs to the run '
          'its prose describes.')
    if args.strict and args.artefacts and unexplained:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
