"""Command-line interface for photo-rename.

The default is a dry run: you get the full plan and nothing on disk
changes. Renaming only happens with `--apply`, and every applied run
leaves a map file that `--undo` can reverse.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .ops import MapError, apply_plan, undo_map
from .plan import DEFAULT_PATTERN, PlanError, build_plan


def _print_plan(plan, roots, *, applying: bool) -> None:
    shown = ", ".join(str(r) for r in roots)
    print(f"Scope: {shown} - {len(plan.entries)} photo(s) found. "
          "Only image files (.jpg, .jpeg, .png, .webp) are ever renamed.")
    if applying:
        print("Plan (applying):")
    else:
        print("Plan (dry run - nothing will be changed):")
    for entry in plan.entries:
        label = "EXIF" if entry.date_source == "exif" else "mtime"
        line = f"  {entry.source} -> {entry.target} ({label})"
        if entry.status == "unchanged":
            line = f"  {entry.source} (already has that name)"
        elif entry.status == "collision":
            line += " !! collision: that name is already taken"
        print(line)
    for item in plan.skipped:
        print(f"  {item.path} - skipped ({item.reason})")
    print(
        f"Summary: {len(plan.renames)} to rename, "
        f"{len(plan.unchanged)} already named correctly, "
        f"{len(plan.collisions)} collision(s), {len(plan.skipped)} skipped."
    )
    if plan.mtime_count:
        print(
            f"Note: {plan.mtime_count} file(s) got their date from the "
            "file modification time (no usable EXIF date)."
        )


def _run_undo(map_path: Path) -> int:
    if not map_path.is_file():
        print(f"No such map file: {map_path}")
        print("The undo map is written next to the renamed photos by "
              "every --apply run. The first run in a folder names it "
              "photo-rename-map.csv; later runs use "
              "photo-rename-map-2.csv, -3, and so on, so an earlier "
              "run's map is never overwritten.")
        return 1
    try:
        result = undo_map(map_path)
    except MapError as exc:
        print(f"Cannot undo: {exc}.")
        print("Nothing was renamed. Fix the map file by hand, or "
              "rename the files back manually — the map lists the "
              "original name of every file in its 'old' column.")
        return 1
    for new_name, old_name in result.restored:
        print(f"  {new_name} -> {old_name}")
    for name, problem in result.problems:
        print(f"  !! {name}: could not restore ({problem})")
    print(f"Summary: {len(result.restored)} restored, "
          f"{len(result.problems)} problem(s).")
    return 0 if not result.problems else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="photo-rename",
        description="Rename photos by the date/time they were taken. "
                    "Dry run by default; pass --apply to rename.",
    )
    parser.add_argument("paths", nargs="*",
                        help="photo files and/or folders to scan")
    parser.add_argument("--apply", action="store_true",
                        help="actually rename (without this, only a plan "
                             "is printed)")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="recurse into sub-folders")
    parser.add_argument("--pattern", default=DEFAULT_PATTERN,
                        help="strftime-style name pattern "
                             # argparse %-expands help text, so the
                             # pattern's own % signs must be doubled
                             # or --help crashes with ValueError.
                             f"(default: {DEFAULT_PATTERN.replace('%', '%%')})")
    parser.add_argument("--prefix", default="",
                        help="text to put in front of every new name")
    parser.add_argument("--by-mtime", action="store_true",
                        help="use file modification time for every file, "
                             "ignoring EXIF")
    parser.add_argument("--undo", metavar="MAPFILE",
                        help="undo a previous --apply run using its "
                             "undo map (photo-rename-map.csv, or a "
                             "numbered photo-rename-map-N.csv from a "
                             "later run in the same folder)")
    args = parser.parse_args(argv)

    if args.undo:
        return _run_undo(Path(args.undo))
    if not args.paths:
        parser.error("give at least one file or folder (or --undo MAPFILE)")

    try:
        plan = build_plan(args.paths, recursive=args.recursive,
                          pattern=args.pattern, prefix=args.prefix,
                          by_mtime=args.by_mtime)
    except PlanError as exc:
        print(f"Cannot make a rename plan: {exc}")
        print("Nothing was renamed.")
        return 2
    _print_plan(plan, args.paths, applying=args.apply)
    if not args.apply:
        print("Re-run with --apply to rename for real.")
        return 0

    result = apply_plan(plan)
    for entry, error in result.failed:
        print(f"  !! {entry.source}: rename failed ({error})")
    print(f"Done: {len(result.renamed)} renamed, "
          f"{len(result.failed)} failed.")
    for map_path in result.maps:
        print(f"Undo map: {map_path} "
              f"(undo with: photo-rename --undo {map_path})")
    if result.map_errors:
        print("Warning: these renames could not be written to the "
              "undo map (the disk may be full), so they cannot be "
              "undone automatically:")
        for entry, _error in result.map_errors:
            print(f"  {entry.source.name} -> {entry.target.name}")
    if result.interrupted:
        print("Interrupted. The renames listed above did complete and "
              "are recorded in the undo map; undo them with "
              "photo-rename --undo <map file>.")
        return 130
    return 0 if not result.failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
