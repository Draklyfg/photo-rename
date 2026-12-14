"""Adversarial tests: corrupt files, races, edited maps, bad patterns.

The promise under test: no input and no filesystem state produces a
traceback or a silent overwrite, and every failure is reported in
plain language.
"""

from __future__ import annotations

import os
import struct
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from synth import build_jpeg, build_png

import photo_rename.ops as ops_module
from photo_rename.cli import main
from photo_rename.exif import read_photo_datetime
from photo_rename.ops import apply_plan, load_map, MapError, undo_map
from photo_rename.plan import build_plan

TAKEN = "2026:08:14 15:30:22"


def _jpeg(path: Path, original=TAKEN) -> Path:
    path.write_bytes(build_jpeg(original))
    return path


def _wrap_tiff(tiff: bytes) -> bytes:
    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return b"\xff\xd8" + app1 + b"\xff\xd9"


# ------------------------------------------------------- corrupt EXIF

def test_no_truncation_of_a_valid_jpeg_raises():
    data = build_jpeg(TAKEN)
    for cut in range(len(data) + 1):
        read_photo_datetime(data[:cut])  # must never raise


def test_byte_flips_in_tiff_never_raise():
    data = bytearray(build_jpeg(TAKEN))
    tiff_start = data.index(b"Exif\x00\x00")
    for pos in range(tiff_start, len(data)):
        mutated = bytearray(data)
        mutated[pos] ^= 0xFF
        read_photo_datetime(bytes(mutated))  # must never raise


def test_bad_tiff_magic_returns_none():
    tiff = b"II" + struct.pack("<H", 43) + struct.pack("<I", 8)
    assert read_photo_datetime(_wrap_tiff(tiff)) is None


def test_ifd_offset_beyond_end_returns_none():
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 0xFFFFFF00)
    assert read_photo_datetime(_wrap_tiff(tiff)) is None


def test_huge_entry_count_returns_none():
    ifd = struct.pack("<H", 0xFFFF)  # claims 65535 entries, has none
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8) + ifd
    assert read_photo_datetime(_wrap_tiff(tiff)) is None


def test_bogus_exif_ifd_pointer_returns_none():
    entry = (struct.pack("<HHI", 0x8769, 4, 1) + struct.pack("<I", 999999))
    ifd = struct.pack("<H", 1) + entry + struct.pack("<I", 0)
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8) + ifd
    assert read_photo_datetime(_wrap_tiff(tiff)) is None


def test_bogus_value_offset_returns_none():
    # DateTime in IFD0 whose data offset points outside the file.
    entry = (struct.pack("<HHI", 0x0132, 2, 20) + struct.pack("<I", 888888))
    ifd = struct.pack("<H", 1) + entry + struct.pack("<I", 0)
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8) + ifd
    assert read_photo_datetime(_wrap_tiff(tiff)) is None


# ------------------------------------------------------ races & storms

def test_collision_storm_same_second(tmp_path):
    for i in range(30):
        _jpeg(tmp_path / f"IMG_{i:04d}.jpg")
    plan = build_plan([tmp_path])
    targets = [e.target.name for e in plan.entries]
    assert len(set(targets)) == 30
    assert "2026-08-14_153022_30.jpg" in targets
    assert main([str(tmp_path), "--apply"]) == 0
    assert len(list(tmp_path.glob("2026-08-14_153022*.jpg"))) == 30
    result = undo_map(tmp_path / "photo-rename-map.csv")
    assert len(result.restored) == 30
    assert result.problems == []


def test_names_with_spaces_and_unicode(tmp_path):
    _jpeg(tmp_path / "my photo (1).jpg")
    _jpeg(tmp_path / "照片 ①.jpg")
    assert main([str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "2026-08-14_153022.jpg").exists()
    assert (tmp_path / "2026-08-14_153022_2.jpg").exists()
    result = undo_map(tmp_path / "photo-rename-map.csv")
    assert len(result.restored) == 2
    assert (tmp_path / "my photo (1).jpg").exists()
    assert (tmp_path / "照片 ①.jpg").exists()


def test_file_vanishing_before_apply_is_reported_not_fatal(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    gone = _jpeg(tmp_path / "IMG_2.jpg", "2026:08:14 16:00:00")
    plan = build_plan([tmp_path])
    gone.unlink()
    result = apply_plan(plan)
    assert [e.source.name for e in result.renamed] == ["IMG_1.jpg"]
    assert [e.source.name for e, _ in result.failed] == ["IMG_2.jpg"]


def test_target_appearing_after_plan_is_never_overwritten(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    plan = build_plan([tmp_path])
    blocker = tmp_path / "2026-08-14_153022.jpg"
    blocker.write_bytes(b"precious, do not touch")
    result = apply_plan(plan)
    assert result.renamed == []
    assert len(result.failed) == 1
    assert blocker.read_bytes() == b"precious, do not touch"
    assert (tmp_path / "IMG_1.jpg").exists()


def test_interrupted_apply_leaves_an_undoable_map(tmp_path, monkeypatch):
    for name in ("IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg"):
        _jpeg(tmp_path / name, "2026:08:14 10:00:00")
    plan = build_plan([tmp_path])
    real_rename = os.rename
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", flaky)
    result = apply_plan(plan)
    assert result.interrupted
    assert len(result.renamed) == 1
    map_path = tmp_path / "photo-rename-map.csv"
    assert load_map(map_path) == [(result.renamed[0].source.name,
                                   result.renamed[0].target.name)]
    monkeypatch.undo()
    undone = undo_map(map_path)
    assert len(undone.restored) == 1


def test_map_write_failure_is_reported(tmp_path, monkeypatch):
    _jpeg(tmp_path / "IMG_1.jpg")
    plan = build_plan([tmp_path])

    def full_disk(fd):
        raise OSError("No space left on device")

    monkeypatch.setattr(os, "fsync", full_disk)
    result = apply_plan(plan)
    assert len(result.renamed) == 1  # the rename itself worked
    assert len(result.map_errors) == 1  # but it is loudly unrecorded


def test_second_run_is_a_harmless_no_op(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply"]) == 0
    capsys.readouterr()
    assert main([str(tmp_path), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "0 to rename" in out
    assert "1 already named correctly" in out
    assert (tmp_path / "2026-08-14_153022.jpg").exists()


# --------------------------------------------------------- bad patterns

@pytest.mark.parametrize("pattern", ["a:b", "what?", "x|y", 'say "hi"'])
def test_illegal_characters_in_pattern_are_refused(tmp_path, capsys,
                                                    pattern):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply", "--pattern", pattern]) == 2
    out = capsys.readouterr().out
    assert "Windows" in out
    assert "Nothing was renamed" in out
    assert (tmp_path / "IMG_1.jpg").exists()


def test_reserved_windows_name_is_refused(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply", "--pattern", "CON"]) == 2
    out = capsys.readouterr().out
    assert "reserved" in out
    assert (tmp_path / "IMG_1.jpg").exists()


def test_trailing_space_pattern_is_refused(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--pattern", "%Y "]) == 2
    assert "Nothing was renamed" in capsys.readouterr().out


def test_illegal_prefix_is_refused(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--prefix", "a/b"]) == 2
    assert "Nothing was renamed" in capsys.readouterr().out


# ------------------------------------------------------------ undo maps

def _applied_pair(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    _jpeg(tmp_path / "IMG_2.jpg", "2026:08:14 16:00:00")
    assert main([str(tmp_path), "--apply"]) == 0
    return tmp_path / "photo-rename-map.csv"


def test_undo_with_replaced_header_changes_nothing(tmp_path, capsys):
    map_path = _applied_pair(tmp_path)
    map_path.write_text("name,path\nIMG_1.jpg,x\n", encoding="utf-8")
    assert main(["--undo", str(map_path)]) == 1
    out = capsys.readouterr().out
    assert "Cannot undo" in out
    assert (tmp_path / "2026-08-14_153022.jpg").exists()
    assert not (tmp_path / "IMG_1.jpg").exists()


def test_undo_with_path_traversal_in_map_changes_nothing(tmp_path):
    map_path = _applied_pair(tmp_path)
    text = map_path.read_text(encoding="utf-8")
    map_path.write_text(text.replace("IMG_1.jpg", "../evil.jpg"),
                        encoding="utf-8")
    with pytest.raises(MapError):
        undo_map(map_path)
    assert (tmp_path / "2026-08-14_153022.jpg").exists()


def test_undo_with_duplicate_rows_changes_nothing(tmp_path):
    map_path = _applied_pair(tmp_path)
    lines = map_path.read_text(encoding="utf-8").splitlines()
    map_path.write_text("\n".join([lines[0], lines[1], lines[1]]) + "\n",
                        encoding="utf-8")
    with pytest.raises(MapError):
        undo_map(map_path)
    assert (tmp_path / "2026-08-14_153022.jpg").exists()


def test_undo_with_missing_value_changes_nothing(tmp_path):
    map_path = _applied_pair(tmp_path)
    map_path.write_text("old,new\nIMG_1.jpg,\n", encoding="utf-8")
    with pytest.raises(MapError):
        undo_map(map_path)


def test_undo_when_renamed_file_became_a_folder(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply"]) == 0
    renamed = tmp_path / "2026-08-14_153022.jpg"
    renamed.unlink()
    renamed.mkdir()
    result = undo_map(tmp_path / "photo-rename-map.csv")
    assert result.restored == []
    assert len(result.problems) == 1
    assert renamed.is_dir()


def test_scope_line_names_what_will_be_touched(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_1.jpg")
    (tmp_path / "song.mp3").write_bytes(b"not a photo")
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Scope:" in out
    assert "Only image files" in out
    assert "song.mp3 - skipped" in out


# ------------------------------------------- dangling symlink safety

def test_dangling_symlink_at_target_is_a_collision(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    target = tmp_path / "2026-08-14_153022.jpg"
    os.symlink("/nonexistent-target", target)
    plan = build_plan([str(tmp_path)])
    assert [e.status for e in plan.entries] == ["collision"]
    result = apply_plan(plan)
    assert result.renamed == []
    assert target.is_symlink()
    assert (tmp_path / "IMG_1.jpg").exists()


def test_dangling_symlink_appearing_after_plan_blocks_rename(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    plan = build_plan([str(tmp_path)])
    os.symlink("/nonexistent-target", tmp_path / "2026-08-14_153022.jpg")
    result = apply_plan(plan)
    assert result.renamed == []
    assert len(result.failed) == 1
    assert (tmp_path / "2026-08-14_153022.jpg").is_symlink()


def test_undo_never_replaces_a_dangling_symlink(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply"]) == 0
    os.symlink("/nonexistent-target", tmp_path / "IMG_1.jpg")
    result = undo_map(tmp_path / "photo-rename-map.csv")
    assert result.restored == []
    assert len(result.problems) == 1
    assert (tmp_path / "IMG_1.jpg").is_symlink()
    assert (tmp_path / "2026-08-14_153022.jpg").exists()


# ------------------------------------------- naming and plan hygiene

def test_same_second_different_extension_gets_no_suffix(tmp_path):
    _jpeg(tmp_path / "a.jpg")
    png = tmp_path / "b.png"
    png.write_bytes(build_png())
    stamp = datetime(2026, 8, 14, 15, 30, 22).timestamp()
    os.utime(png, (stamp, stamp))
    plan = build_plan([str(tmp_path)])
    targets = sorted(e.target.name for e in plan.entries)
    assert targets == ["2026-08-14_153022.jpg", "2026-08-14_153022.png"]


def test_same_folder_given_twice_plans_each_file_once(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    plan = build_plan([str(tmp_path), str(tmp_path)])
    assert len(plan.entries) == 1
    assert main([str(tmp_path), str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "2026-08-14_153022.jpg").exists()


def test_undo_accepts_map_with_byte_order_mark(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply"]) == 0
    map_path = tmp_path / "photo-rename-map.csv"
    map_path.write_bytes(b"\xef\xbb\xbf" + map_path.read_bytes())
    result = undo_map(map_path)
    assert result.problems == []
    assert (tmp_path / "IMG_1.jpg").exists()


def test_help_does_not_crash_on_pattern_percent_signs(capsys):
    # argparse %-expands help strings; the default pattern is full of
    # strftime % codes, which used to make --help die with ValueError.
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    assert "%Y-%m-%d_%H%M%S" in capsys.readouterr().out
