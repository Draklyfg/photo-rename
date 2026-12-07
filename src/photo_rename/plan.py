"""Planning: work out every new name before a single file is touched.

The plan is built in full first — names, same-second sequence
suffixes, collisions — so the user can read exactly what would happen
(the default dry run) and so `--apply` never has to improvise.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .exif import read_photo_datetime

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
JPEG_EXTENSIONS = {".jpg", ".jpeg"}
DEFAULT_PATTERN = "%Y-%m-%d_%H%M%S"
MAP_FILENAME = "photo-rename-map.csv"
# A run never overwrites an existing undo map: when the plain name
# is taken, the map is numbered instead — photo-rename-map-2.csv,
# photo-rename-map-3.csv, and so on. This pattern matches them all.
_MAP_NAME_RE = re.compile(r"photo-rename-map(-\d+)?\.csv")


def is_map_filename(name: str) -> bool:
    """True for any undo-map file name, plain or numbered."""
    return _MAP_NAME_RE.fullmatch(name) is not None

# Characters Windows forbids in file names. A pattern or prefix that
# produces one of these would create files that cannot be copied to a
# Windows machine (or a FAT/exFAT card), so the plan refuses them.
ILLEGAL_NAME_CHARS = set('<>:"/\\|?*')
# Names Windows reserves outright, whatever the extension.
RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


class PlanError(Exception):
    """The plan cannot be built safely. Nothing has been renamed."""


def check_name_legal(base: str) -> str | None:
    """Explain why ``base`` is not a safe file name, or None if it is."""
    if not base:
        return "the pattern produced an empty name"
    bad = sorted({c for c in base if c in ILLEGAL_NAME_CHARS or ord(c) < 32})
    if bad:
        shown = ", ".join(repr(c) for c in bad)
        return (f"the name {base!r} contains characters that are not "
                f"allowed in file names on Windows: {shown}")
    if base.endswith((" ", ".")):
        return (f"the name {base!r} ends with a space or a dot, which "
                "Windows silently strips from file names")
    stem = base.split(".")[0].upper()
    if stem in RESERVED_NAMES:
        return (f"{stem} is a reserved name on Windows and cannot be "
                "used as a file name")
    return None


@dataclass
class Skipped:
    path: Path
    reason: str


@dataclass
class PlanEntry:
    source: Path
    target: Path
    taken: datetime
    date_source: str  # "exif" or "mtime"
    status: str = "rename"  # "rename" | "collision" | "unchanged"


@dataclass
class Plan:
    entries: list[PlanEntry] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)

    @property
    def renames(self) -> list[PlanEntry]:
        return [e for e in self.entries if e.status == "rename"]

    @property
    def collisions(self) -> list[PlanEntry]:
        return [e for e in self.entries if e.status == "collision"]

    @property
    def unchanged(self) -> list[PlanEntry]:
        return [e for e in self.entries if e.status == "unchanged"]

    @property
    def mtime_count(self) -> int:
        return sum(1 for e in self.entries if e.date_source == "mtime")


def collect_files(paths, recursive: bool) -> tuple[list[Path], list[Skipped]]:
    """Expand files and folders into a flat list of candidate photos.

    The same path given twice (a folder plus a file inside it, or the
    same argument repeated) is only collected once — otherwise the
    plan would list the file twice and the second entry could only
    fail, because the first rename already moved it.
    """
    files: list[Path] = []
    skipped: list[Skipped] = []
    seen: set[str] = set()

    def note_skipped(path: Path, reason: str) -> None:
        key = os.path.abspath(path)
        if key not in seen:
            seen.add(key)
            skipped.append(Skipped(path, reason))

    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            walker = path.rglob("*") if recursive else path.glob("*")
            try:
                children = sorted(walker)
            except OSError:
                note_skipped(path, "could not be read")
                continue
            for child in children:
                if child.is_dir() or is_map_filename(child.name):
                    continue
                if child.suffix.lower() in IMAGE_EXTENSIONS:
                    key = os.path.abspath(child)
                    if key not in seen:
                        seen.add(key)
                        files.append(child)
                else:
                    note_skipped(child, "unsupported file type")
        elif path.is_file():
            if path.suffix.lower() in IMAGE_EXTENSIONS:
                key = os.path.abspath(path)
                if key not in seen:
                    seen.add(key)
                    files.append(path)
            else:
                note_skipped(path, "unsupported file type")
        else:
            note_skipped(path, "not found")
    return files, skipped


def file_datetime(path: Path, by_mtime: bool) -> tuple[datetime, str]:
    """The date a photo counts as taken, and where that date came from."""
    if not by_mtime and path.suffix.lower() in JPEG_EXTENSIONS:
        taken = read_photo_datetime(path)
        if taken is not None:
            return taken, "exif"
    return datetime.fromtimestamp(path.stat().st_mtime), "mtime"


def build_plan(paths, *, recursive: bool = False,
               pattern: str = DEFAULT_PATTERN, prefix: str = "",
               by_mtime: bool = False) -> Plan:
    files, skipped = collect_files(paths, recursive)
    plan = Plan(skipped=skipped)

    dated = []
    for path in files:
        try:
            taken, source = file_datetime(path, by_mtime)
        except OSError:
            # Vanished or became unreadable between listing and now.
            skipped.append(Skipped(path, "could not be read"))
            continue
        dated.append((path, taken, source))
    # Chronological inside each folder; the name tie-break keeps the
    # order (and therefore the sequence suffixes) deterministic.
    dated.sort(key=lambda item: (str(item[0].parent), item[1],
                                 item[0].name.lower()))

    groups: dict[tuple[str, str], list] = {}
    for item in dated:
        path, taken, _source = item
        base = prefix + taken.strftime(pattern)
        problem = check_name_legal(base)
        if problem is not None:
            raise PlanError(
                f"{problem}. Check the --pattern and --prefix options.")
        # Sequence suffixes are per full target name: a .jpg and a
        # .png taken in the same second do not compete for one name,
        # so the group key includes the extension.
        groups.setdefault(
            (str(path.parent), base, path.suffix.lower()), []).append(item)

    entries: list[PlanEntry] = []
    for (_parent, base, _ext), items in groups.items():
        for index, (path, taken, source) in enumerate(items):
            suffix = "" if index == 0 else f"_{index + 1}"
            target = path.parent / f"{base}{suffix}{path.suffix.lower()}"
            entries.append(PlanEntry(path, target, taken, source))
    entries.sort(key=lambda e: (str(e.source.parent), e.taken,
                                e.source.name.lower()))

    for entry in entries:
        if entry.target == entry.source:
            entry.status = "unchanged"
        elif os.path.lexists(entry.target):
            # Never overwrite — not even a file that is itself about
            # to be renamed away. Conservative on purpose. lexists
            # also counts a dangling symlink as taken: exists() would
            # call it free, and the rename would silently replace the
            # link.
            entry.status = "collision"
    plan.entries = entries
    return plan
