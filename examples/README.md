# Example: tidying a holiday folder

**English** | [简体中文](README.zh-CN.md)

This is a real terminal session, run with the current code. The
photos are synthetic — assembled byte-by-byte with the test suite's
builders (`tests/synth.py`) — but their EXIF dates, names and the
PNG's modification time are set up to look like a real camera dump:
two shots in the same second, an older screenshot, and a stray text
file that has no business being renamed.

Make them (run from the repository root, so `tests` resolves):

```sh
mkdir -p holiday
python3 - <<'EOF'
import os, sys
sys.path.insert(0, 'tests')
from synth import build_jpeg, build_png
from datetime import datetime

open('holiday/IMG_4021.jpg', 'wb').write(build_jpeg("2026:08:14 15:30:22"))
open('holiday/IMG_4022.jpg', 'wb').write(build_jpeg("2026:08:14 15:30:22"))
open('holiday/DSC_0093.jpg', 'wb').write(build_jpeg("2026:08:14 09:15:00"))
open('holiday/screenshot.png', 'wb').write(build_png())
ts = datetime(2025, 1, 3, 9, 0, 0).timestamp()
os.utime('holiday/screenshot.png', (ts, ts))
open('holiday/notes.txt', 'w').write('hotel wifi password is on the fridge\n')
EOF
```

## 1. Look at the plan first (dry run)

```console
$ photo-rename holiday
Scope: holiday - 4 photo(s) found. Only image files (.jpg, .jpeg, .png, .webp) are ever renamed.
Plan (dry run - nothing will be changed):
  holiday/screenshot.png -> holiday/2025-01-03_090000.png (mtime)
  holiday/DSC_0093.jpg -> holiday/2026-08-14_091500.jpg (EXIF)
  holiday/IMG_4021.jpg -> holiday/2026-08-14_153022.jpg (EXIF)
  holiday/IMG_4022.jpg -> holiday/2026-08-14_153022_2.jpg (EXIF)
  holiday/notes.txt - skipped (unsupported file type)
Summary: 4 to rename, 0 already named correctly, 0 collision(s), 1 skipped.
Note: 1 file(s) got their date from the file modification time (no usable EXIF date).
Re-run with --apply to rename for real.
```

Everything worth knowing is in this output: the folder is scanned in
chronological order; the two 15:30:22 shots get the plain name and
the `_2` suffix; the PNG is honestly labelled `(mtime)`; and
`notes.txt` is listed as skipped, not silently ignored. Nothing on
disk has changed yet.

## 2. Apply it

```console
$ photo-rename holiday --apply
Scope: holiday - 4 photo(s) found. Only image files (.jpg, .jpeg, .png, .webp) are ever renamed.
Plan (applying):
  holiday/screenshot.png -> holiday/2025-01-03_090000.png (mtime)
  holiday/DSC_0093.jpg -> holiday/2026-08-14_091500.jpg (EXIF)
  holiday/IMG_4021.jpg -> holiday/2026-08-14_153022.jpg (EXIF)
  holiday/IMG_4022.jpg -> holiday/2026-08-14_153022_2.jpg (EXIF)
  holiday/notes.txt - skipped (unsupported file type)
Summary: 4 to rename, 0 already named correctly, 0 collision(s), 1 skipped.
Note: 1 file(s) got their date from the file modification time (no usable EXIF date).
Done: 4 renamed, 0 failed.
Undo map: holiday/photo-rename-map.csv (undo with: photo-rename --undo holiday/photo-rename-map.csv)

$ ls holiday
2025-01-03_090000.png
2026-08-14_091500.jpg
2026-08-14_153022.jpg
2026-08-14_153022_2.jpg
notes.txt
photo-rename-map.csv
```

The folder now sorts by when each photo was taken. The map file is
a plain CSV — worth a look, since it is the undo button:

```console
$ cat holiday/photo-rename-map.csv
old,new
screenshot.png,2025-01-03_090000.png
DSC_0093.jpg,2026-08-14_091500.jpg
IMG_4021.jpg,2026-08-14_153022.jpg
IMG_4022.jpg,2026-08-14_153022_2.jpg
```

## 3. Undo it

```console
$ photo-rename --undo holiday/photo-rename-map.csv
  2025-01-03_090000.png -> screenshot.png
  2026-08-14_091500.jpg -> DSC_0093.jpg
  2026-08-14_153022.jpg -> IMG_4021.jpg
  2026-08-14_153022_2.jpg -> IMG_4022.jpg
Summary: 4 restored, 0 problem(s).

$ ls holiday
DSC_0093.jpg
IMG_4021.jpg
IMG_4022.jpg
notes.txt
photo-rename-map.csv
screenshot.png
```

Every original name is back. The map file stays behind — delete it,
keep it as a record, or use it again; running `--undo` twice simply
reports that the renamed files are no longer there.
