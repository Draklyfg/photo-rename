"""Doing the work: applying a plan, and undoing it from its map file.

Safety rules that live here:

- A target name is re-checked immediately before each rename, so a
  file that appeared after the plan was made is never overwritten.
- A run never overwrites an existing undo map. If the folder already
  has a `photo-rename-map.csv`, the new map is numbered instead —
  `photo-rename-map-2.csv`, `-3`, ... — so every earlier run stays
  undoable. The file is created exclusively, so a map that appears
  at the last moment is not clobbered either.
- The undo map is written incrementally — one row per rename, flushed
  to disk as it happens. If the run is interrupted (Ctrl-C, crash,
  power loss), the map already lists every rename that did complete,
  and `--undo` can put those back.
- `--undo` validates the whole map file before touching anything:
  a map that was edited into a bad state aborts the undo outright
  instead of renaming the wrong things.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from pathlib import Path

from .plan import MAP_FILENAME, Plan, PlanEntry


class MapError(Exception):
    """The undo map is not safe to act on. Nothing has been renamed."""


@dataclass
class ApplyResult:
    renamed: list[PlanEntry] = field(default_factory=list)
    failed: list[tuple[PlanEntry, str]] = field(default_factory=list)
    maps: list[Path] = field(default_factory=list)
    map_errors: list[tuple[PlanEntry, str]] = field(default_factory=list)
    interrupted: bool = False


def _open_new_map(folder: Path):
    """Create a brand-new undo map in ``folder``; never overwrites.

    Returns ``(path, handle)``. The first run in a folder gets the
    plain `photo-rename-map.csv`; later runs get `-2`, `-3`, ...
    The file is opened with exclusive creation, so if a map with
    the candidate name appears between the check and the open, the
    next number is tried instead of truncating it.
    """
    number = 1
    while True:
        if number == 1:
            map_path = folder / MAP_FILENAME
        else:
            map_path = folder / f"photo-rename-map-{number}.csv"
        try:
            handle = open(map_path, "x", newline="", encoding="utf-8")
        except (FileExistsError, IsADirectoryError):
            # The name is taken — by an earlier map, or by something
            # else entirely (even a folder with that name). Move on
            # to the next number rather than touching it.
            number += 1
            continue
        return map_path, handle


def apply_plan(plan: Plan) -> ApplyResult:
    result = ApplyResult()
    handles: dict[Path, tuple] = {}

    def record(entry: PlanEntry) -> None:
        folder = entry.source.parent
        if folder not in handles:
            map_path, handle = _open_new_map(folder)
            try:
                writer = csv.writer(handle)
                writer.writerow(["old", "new"])
                handle.flush()
                os.fsync(handle.fileno())
            except OSError:
                handle.close()
                raise
            handles[folder] = (handle, writer)
            result.maps.append(map_path)
        handle, writer = handles[folder]
        writer.writerow([entry.source.name, entry.target.name])
        handle.flush()
        os.fsync(handle.fileno())

    try:
        for entry in plan.entries:
            if entry.status != "rename":
                continue
            if os.path.lexists(entry.target):
                # lexists, not exists: a dangling symlink counts as
                # taken too, or the rename would silently replace it.
                result.failed.append((
                    entry,
                    "a file with that name appeared after the plan "
                    "was made, so this one was left alone"))
                continue
            try:
                os.rename(entry.source, entry.target)
            except OSError as exc:
                result.failed.append((entry, str(exc)))
                continue
            result.renamed.append(entry)
            try:
                record(entry)
            except OSError as exc:
                # The rename happened but is not in the map. Report it
                # loudly; the CLI lists these names so the user still
                # knows exactly what changed.
                result.map_errors.append((entry, str(exc)))
    except KeyboardInterrupt:
        result.interrupted = True
    finally:
        for handle, _writer in handles.values():
            try:
                handle.close()
            except OSError:
                pass
    return result


def load_map(map_path) -> list[tuple[str, str]]:
    """Read and fully validate an undo map before anything is renamed.

    Raises MapError with a plain-language reason if the file is not a
    well-formed photo-rename map.
    """
    map_path = Path(map_path)
    try:
        # utf-8-sig: a map that went through a spreadsheet editor may
        # have picked up a byte-order mark; that alone is not damage.
        with open(map_path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if (reader.fieldnames is None
                    or "old" not in reader.fieldnames
                    or "new" not in reader.fieldnames):
                raise MapError(
                    "the first line is not the expected 'old,new' "
                    "header — this does not look like an untouched "
                    "photo-rename map file")
            rows = [(row.get("old"), row.get("new")) for row in reader]
    except MapError:
        raise
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        raise MapError(f"the map file could not be read ({exc})") from exc

    if not rows:
        raise MapError("the map file has no entries")
    seen_old: set[str] = set()
    seen_new: set[str] = set()
    for old_name, new_name in rows:
        for label, name in (("old", old_name), ("new", new_name)):
            if not name:
                raise MapError(f"a row is missing its {label} name")
            if name in (".", "..") or "/" in name or "\\" in name:
                raise MapError(
                    f"{name!r} is not a plain file name — the map "
                    "looks edited, so nothing was changed")
        if new_name in seen_new:
            raise MapError(
                f"{new_name!r} appears twice in the map — the map "
                "looks edited, so nothing was changed")
        if old_name in seen_old:
            raise MapError(
                f"{old_name!r} appears twice in the map — the map "
                "looks edited, so nothing was changed")
        seen_old.add(old_name)
        seen_new.add(new_name)
    return rows


@dataclass
class UndoResult:
    restored: list[tuple[str, str]] = field(default_factory=list)
    problems: list[tuple[str, str]] = field(default_factory=list)


def undo_map(map_path) -> UndoResult:
    """Rename everything in a map file back to its original name."""
    map_path = Path(map_path)
    folder = map_path.parent
    rows = load_map(map_path)  # raises MapError before anything moves
    result = UndoResult()
    for old_name, new_name in rows:
        current, original = folder / new_name, folder / old_name
        if current.is_dir():
            result.problems.append(
                (new_name, "that name now belongs to a folder"))
        elif not os.path.lexists(current):
            result.problems.append((new_name, "file not found"))
        elif os.path.lexists(original):
            # lexists: even a dangling symlink with the original name
            # is never silently replaced.
            result.problems.append(
                (new_name, f"{old_name} already exists"))
        else:
            try:
                os.rename(current, original)
                result.restored.append((new_name, old_name))
            except OSError as exc:
                result.problems.append((new_name, str(exc)))
    return result
