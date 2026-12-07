# photo-rename

**English** | [简体中文](README.zh-CN.md)

[![CI](https://github.com/Draklyfg/photo-rename/actions/workflows/ci.yml/badge.svg)](https://github.com/Draklyfg/photo-rename/actions/workflows/ci.yml)

**Rename a folder of camera dumps by the day and time each photo was taken.**

## Why this exists

Copy photos off a phone or camera and you get a folder like this:

```
IMG_4021.jpg   DSC_0093.jpg   IMG_4022.jpg   PXL_2024....jpg
```

The names tell you nothing, and they do not sort into the order the
photos were taken. But every photo quietly remembers when it was
taken — that information is stored inside the file as **EXIF
metadata**. `photo-rename` reads it and renames each file after its
moment:

```
2026-08-14_091500.jpg   2026-08-14_153022.jpg   2026-08-14_153022_2.jpg
```

Now the folder sorts chronologically in any file manager, and the
names actually mean something. It is the companion to
[photo-scrub](https://github.com/Draklyfg/photo-scrub): that one
removes hidden data from photos, this one puts the useful part of it
to work.

Two things are designed in from the start:

- **It shows you the plan before doing anything.** Running
  `photo-rename` on a folder changes *nothing* — it prints exactly
  which files would get which names. Renaming only happens when you
  add `--apply`.
- **Every rename can be undone.** An `--apply` run leaves a
  `photo-rename-map.csv` next to the photos, and
  `photo-rename --undo photo-rename-map.csv` puts every original
  name back. A later run in the same folder never overwrites that
  map — it writes `photo-rename-map-2.csv`, then `-3`, and so on —
  so every run stays undoable, and each run's output prints the
  exact map file it wrote.

## Install

You need Python 3.11 or newer. From this directory:

```sh
python3 -m venv .venv
.venv/bin/pip install .
```

That gives you a `photo-rename` command (inside the `.venv` folder,
or anywhere on your PATH if you install it into your usual Python).

## Use it

Look at the plan for a folder — this changes nothing:

```sh
photo-rename ~/Pictures/holiday
```

Happy with it? Do it for real:

```sh
photo-rename ~/Pictures/holiday --apply
```

Changed your mind afterwards:

```sh
photo-rename --undo ~/Pictures/holiday/photo-rename-map.csv
```

Include sub-folders:

```sh
photo-rename ~/Pictures --recursive --apply
```

## How the names are made

- The default name is `YYYY-MM-DD_HHMMSS` from the photo's EXIF
  *DateTimeOriginal* (falling back to the EXIF *DateTime*). The
  original extension is kept, lowercased.
- Several photos taken in the same second get sequence suffixes:
  `..._153022.jpg`, `..._153022_2.jpg`, `..._153022_3.jpg`, in the
  order they were taken. Files with different extensions do not
  compete for a name, so they never take each other's suffixes.
- A file that already has exactly the name it would get is left
  alone, so running the tool twice in a row is a harmless no-op.
- **PNG and WebP** files, and JPEGs with no readable EXIF date, are
  named from the file's modification time instead. The plan marks
  these `(mtime)` — as opposed to `(EXIF)` — and adds a note, so the
  plan never pretends a date came from somewhere it did not.
  `--by-mtime` forces modification time for every file.
- Files that are not images (`.txt`, `.mp3`, anything else) are
  listed as *skipped* and never touched. Only `.jpg`, `.jpeg`,
  `.png` and `.webp` files are ever renamed.

## Options

| Option | What it does |
| --- | --- |
| `--apply` | Actually rename. Without it, only the plan is printed. |
| `-r`, `--recursive` | Include sub-folders. |
| `--pattern PATTERN` | A strftime-style pattern for the new names, e.g. `--pattern "%Y%m%d-%H%M%S"`. Default: `%Y-%m-%d_%H%M%S`. |
| `--prefix TEXT` | Put TEXT in front of every new name, e.g. `--prefix "beach-"`. |
| `--by-mtime` | Use file modification time for all files, ignoring EXIF. |
| `--undo MAPFILE` | Undo a previous `--apply` run using its undo map (`photo-rename-map.csv`, or a numbered `photo-rename-map-N.csv` from a later run in the same folder). |

## Safety, in plain terms

Renaming a lifetime of photos is not something a tool should be
casual about. The rules:

- **Dry run by default.** No `--apply`, no changes — and the plan
  starts with a *Scope* line saying which folders were looked at and
  that only image files are ever renamed, so pointing the tool at
  the wrong folder is obvious before anything happens and harmless
  without `--apply`.
- **Nothing is ever overwritten.** If the name a photo would get is
  already taken, that photo is reported as a *collision* and skipped.
  The check happens again immediately before each rename, so a file
  that appears at the last second is safe too. A symbolic link with
  that name counts as taken, even if it points nowhere.
- **Names are checked for Windows legality before anything runs.**
  If your `--pattern` or `--prefix` would produce a name containing
  characters Windows forbids (`< > : " / \ | ? *`), a name ending in
  a space or dot, or a reserved name like `CON`, the whole run stops
  in the planning stage with an explanation — files named here stay
  copyable to Windows machines and memory cards.
- **Interruptions are recoverable.** The undo map is updated after
  every single rename, not once at the end. If you press Ctrl-C or
  the machine dies halfway through an `--apply` run, the map already
  lists every rename that did complete, and `--undo` can reverse
  exactly those.
- **Old undo maps are never overwritten.** Each `--apply` run
  writes its own map. If `photo-rename-map.csv` already exists in
  the folder, the new run's map is numbered instead —
  `photo-rename-map-2.csv`, `-3`, ... — per folder in recursive
  runs too, and the output prints the exact file it wrote. No
  earlier run ever loses its way back.
- **A damaged or edited map cannot cause damage.** `--undo` reads
  and validates the whole map before moving a single file. If the
  header is wrong, a name is missing or duplicated, or a row tries
  to point outside the folder, the undo refuses and explains why.
- **One bad file never stops the batch.** A photo that vanishes
  mid-run, cannot be read, or fails to rename is reported and the
  rest continue.

## When something goes wrong

Every failure prints what happened and what to do next. The common
ones:

- `Cannot make a rename plan: ... contains characters that are not
  allowed in file names on Windows` — your `--pattern` or `--prefix`
  produced an illegal name. Nothing was renamed; adjust the pattern
  and run again.
- `!! collision` in the plan — the target name is taken. That photo
  keeps its old name; rename or move the blocking file if you want
  it to have the date name.
- `Cannot undo: ...` — the map file is not in the state `--apply`
  left it in. Nothing was renamed. The message says what is wrong;
  you can fix the map by hand (it is a plain CSV: original name,
  new name) or rename files back manually.
- `Warning: these renames could not be written to the undo map` —
  the disk filled up while recording the run. The listed files
  *were* renamed; the message lists their old and new names so you
  can rename them back by hand if needed.

## Limitations

- EXIF dates are read from JPEG files. PNG and WebP photos are named
  from modification time (their EXIF equivalent is far less
  standardised in the wild); the plan always says which source a
  date came from.
- EXIF timestamps carry no timezone, so names use the wall-clock
  time the camera recorded — which is what you want for sorting a
  holiday, and worth knowing if you compare against UTC logs.
- HEIC/HEIF photos (the default on many phones) are not renamed yet;
  they are reported as skipped. Converting them to JPEG first works.
- Renaming happens in place, in the same folder. This is a naming
  tool, not a photo organiser — it does not sort into sub-folders.

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install -e . pytest
.venv/bin/python -m pytest -q
```

The EXIF reader is hand-written (JPEG segment walk plus a small TIFF
parser) and the whole tool is pure standard library — zero runtime
dependencies. Tests build their JPEGs byte-by-byte in `tests/synth.py`;
no real photos are used anywhere.

## License

MIT. See [LICENSE](LICENSE).
