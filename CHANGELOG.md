# Changelog

**English** | [简体中文](CHANGELOG.zh-CN.md)

All notable changes to this project are documented in this file. The
format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic
Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.2] - 2026-12-14

### Fixed

- `--help` crashed with a traceback instead of printing usage: the
  default name pattern (`%Y-%m-%d_%H%M%S`) was interpolated into the
  `--pattern` help text, and argparse %-expands help strings, so the
  strftime codes were read as format specifiers. The percent signs
  are now escaped for display; the pattern itself is unchanged.

## [0.1.1] - 2026-12-07

### Fixed

- A dangling symbolic link with the target name was treated as free
  space — the plan, the re-check just before each rename, and
  `--undo` all used `exists()`, which is false for a link whose
  target is missing — and would have been silently replaced. All
  three now treat any directory entry with that name, link or not,
  as taken.
- Photos with different extensions taken in the same second no
  longer receive sequence suffixes meant for true name collisions:
  a lone `.png` could be named `..._153022_2.png` only because a
  `.jpg` shared its second. Suffixes are now assigned per full
  target name.
- Passing the same folder or file twice no longer plans every file
  twice. The duplicate entry could only fail, because the first
  rename had already moved the file.
- An undo map saved with a UTF-8 byte-order mark — the usual result
  of opening it in a spreadsheet editor — is accepted again instead
  of being refused as damaged.

## [0.1.0] - 2026-12-05

First release.

### Added

- Rename planning from EXIF capture dates: a hand-written JPEG
  segment walk and TIFF parser reads *DateTimeOriginal* (then
  *DateTimeDigitized*, then IFD0 *DateTime*) in either byte order.
  The default name is `YYYY-MM-DD_HHMMSS`, with `_2`, `_3`, ...
  suffixes for photos taken in the same second, assigned in
  chronological order.
- Dry run by default. The plan prints a scope line, every
  `old -> new` pair with its date source — `(EXIF)` or `(mtime)` —
  plus collisions, unchanged files and skipped files, and changes
  nothing on disk. `--apply` performs the renames.
- Modification-time fallback for PNG and WebP files and for JPEGs
  without a usable EXIF date, always labelled `(mtime)` in the plan;
  `--by-mtime` forces it for every file.
- `--pattern` (strftime-style) and `--prefix` for custom names, and
  `-r`/`--recursive` for folder trees.
- Undo: every `--apply` run writes its own undo map next to the
  renamed photos (`photo-rename-map.csv`; later runs in the same
  folder get numbered names instead of overwriting it), and
  `--undo` restores the original names.
- Safety behaviour:
  - Nothing is ever overwritten. Collisions are detected in the
    plan, reported, and skipped; the target is re-checked
    immediately before each rename as well.
  - Generated names are validated in the plan phase against Windows
    file-name rules (forbidden characters, trailing space or dot,
    reserved names such as `CON`), with a plain-language explanation
    when a pattern or prefix would produce an illegal name.
  - The undo map is written incrementally — one flushed row per
    completed rename — so an interrupted run (Ctrl-C, crash) still
    leaves a map that covers every rename that actually happened.
  - `--undo` validates the whole map before touching anything:
    a wrong header, missing or duplicated names, or rows pointing
    outside the folder abort the undo with an explanation.
  - Corrupt, truncated or unreadable EXIF blocks never raise; the
    file simply falls back to its modification time. Files that
    vanish or fail mid-run are reported, and the rest of the batch
    continues.
- Pure standard library, zero runtime dependencies. Tests build
  their JPEGs byte-by-byte and include truncation/byte-flip sweeps
  over the EXIF reader, a 30-photo same-second collision storm, and
  edited-map undo refusals.

### Fixed

- Found in pre-release review: an `--apply` run overwrote the
  previous run's undo map, silently leaving that earlier run with
  no way to undo it. A run now never overwrites an existing map:
  when `photo-rename-map.csv` is taken, the new map is numbered
  (`photo-rename-map-2.csv`, `-3`, ...), per folder in recursive
  runs too; the map file is created exclusively, so a namesake
  appearing at the last moment is not clobbered either; and the
  run prints the exact map path it wrote.
