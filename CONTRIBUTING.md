# Contributing

**English** | [简体中文](CONTRIBUTING.zh-CN.md)

Contributions are welcome — especially test cases built from odd
real-world files (exported, re-saved, half-corrupt ones are the
interesting ones). A few rules below are load-bearing; the rest is
ordinary small-project process.

## Development setup

You need Python 3.11 or newer.

```sh
python3 -m venv .venv
.venv/bin/pip install -e . pytest
.venv/bin/python -m pytest -q
```

The whole suite should pass before you open a pull request. CI runs
the same tests on Python 3.11 and 3.12.

## Ground rules

- **Zero runtime dependencies is a hard rule.** The JPEG segment
  walk and the TIFF parser are hand-written on purpose. A PR that
  adds Pillow (or anything else) as a runtime dependency will be
  declined, however convenient it looks.
- **The safety invariants are not negotiable.** Dry run by default;
  nothing is ever overwritten; the undo map is updated after every
  rename, not at the end; `--undo` validates the whole map before
  moving a file. Changes that weaken any of these will be sent back.
- **The EXIF reader must never raise on file content.** Any byte
  sequence a file can contain is a valid input that ends in a date
  or in `None`. If you touch the parser, the truncation and
  byte-flip sweeps in `tests/test_hardening.py` are the bar.
- **No real photos in the test suite.** Tests build their images
  byte-by-byte with the builders in `tests/synth.py`. Extend those
  builders instead of committing sample photos.
- **Error messages are part of the interface.** If a change adds a
  failure mode, its message must say what happened and what the user
  can do next — in the CLI output and in the README's "When
  something goes wrong" section, in both languages.

## Pull requests

- Keep them small and single-purpose; say what user-visible
  behaviour changes.
- New behaviour needs tests; bug fixes need a regression test that
  fails without the fix.
- Update the README (both languages) and the CHANGELOG (both
  languages) when behaviour changes.
