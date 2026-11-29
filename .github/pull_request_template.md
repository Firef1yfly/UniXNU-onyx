## What this changes

<!-- One paragraph. What is now true that was not true before? -->

## Which parts of the porting record moved

<!-- The areas from porting.toml whose findings or evidence you updated. A
     change under an owned path without its area updated fails the record check.
     tests/** belongs to configuration, firmware and diagnostics at once. -->

- [ ] `configuration`
- [ ] `firmware`
- [ ] `diagnostics`
- [ ] other areas: <!-- list them -->

## Checks

- [ ] `cd tests && python3 -m unittest discover` passes
- [ ] `python3 ../UniXNU/scripts/porting-record.py check --device . --base origin/main` passes
- [ ] `porting.toml` still parses (`python3 -c "import tomllib,pathlib;tomllib.loads(pathlib.Path('porting.toml').read_text())"`)

## Hardware

- [ ] This touches no device-facing path (ladder, images, firmware patches)
- [ ] If it does: no partition is written — `fastboot boot` only — and every
      observation is bound to the SHA-256 of the image that produced it

## Handoff

<!-- Paste the block that
     python3 scripts/check-fork-handoff.py --base origin/main --run-tests --json handoff.json
     prints: base, areas touched, new patches, records with their hashes, and what
     was not checked. If a check was skipped, say why - skips are not passes. -->

## Artefacts

<!-- FD and image SHA-256 values this change produced, or "none". State what the
     check does *not* prove: an FD acceptance is volume structure, a build is not
     a boot, and a photo is not a hash. -->
