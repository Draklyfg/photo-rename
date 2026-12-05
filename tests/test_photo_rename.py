"""Tests for photo-rename.

All photos are synthetic, built byte-by-byte by tests/synth.py.
File times are pinned with os.utime so mtime-based expectations hold
in any timezone.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

from synth import (build_jpeg, build_jpeg_corrupt_exif,
                   build_jpeg_no_exif, build_png)

from photo_rename.cli import main
from photo_rename.exif import read_photo_datetime
from photo_rename.ops import undo_map
from photo_rename.plan import build_plan

TAKEN = "2026:08:14 15:30:22"
TAKEN_DT = datetime(2026, 8, 14, 15, 30, 22)


def _write(path: Path, data: bytes, mtime: datetime | None = None) -> Path:
    path.write_bytes(data)
    if mtime is not None:
        ts = mtime.timestamp()
        os.utime(path, (ts, ts))
    return path


def _jpeg(path: Path, original=TAKEN, ifd0=None, mtime=None, **kw) -> Path:
    return _write(path, build_jpeg(original, ifd0, **kw), mtime)


# ---------------------------------------------------------------- EXIF

def test_reads_datetime_original():
    assert read_photo_datetime(build_jpeg(TAKEN)) == TAKEN_DT


def test_datetime_original_beats_ifd0_datetime():
    data = build_jpeg(TAKEN, datetime_ifd0="2020:01:01 00:00:01")
    assert read_photo_datetime(data) == TAKEN_DT


def test_falls_back_to_ifd0_datetime():
    data = build_jpeg(None, datetime_ifd0="2019:05:06 07:08:09")
    assert read_photo_datetime(data) == datetime(2019, 5, 6, 7, 8, 9)


def test_big_endian_tiff():
    data = build_jpeg(TAKEN, byte_order="MM")
    assert read_photo_datetime(data) == TAKEN_DT


def test_missing_exif_returns_none():
    assert read_photo_datetime(build_jpeg_no_exif()) is None


def test_corrupt_exif_returns_none():
    assert read_photo_datetime(build_jpeg_corrupt_exif()) is None


def test_zero_date_returns_none():
    assert read_photo_datetime(build_jpeg("0000:00:00 00:00:00")) is None


def test_not_a_jpeg_returns_none():
    assert read_photo_datetime(b"definitely not a jpeg") is None
    assert read_photo_datetime(b"") is None


# ---------------------------------------------------------------- plan

def test_plan_names_from_exif(tmp_path):
    _jpeg(tmp_path / "IMG_4021.jpg")
    plan = build_plan([tmp_path])
    assert len(plan.entries) == 1
    entry = plan.entries[0]
    assert entry.target.name == "2026-08-14_153022.jpg"
    assert entry.date_source == "exif"
    assert entry.status == "rename"


def test_same_second_gets_sequence_suffixes(tmp_path):
    _jpeg(tmp_path / "IMG_0003.jpg")
    _jpeg(tmp_path / "IMG_0001.jpg")
    _jpeg(tmp_path / "IMG_0002.jpg")
    plan = build_plan([tmp_path])
    names = [e.target.name for e in plan.entries]
    assert names == [
        "2026-08-14_153022.jpg",
        "2026-08-14_153022_2.jpg",
        "2026-08-14_153022_3.jpg",
    ]


def test_plan_is_chronological(tmp_path):
    _jpeg(tmp_path / "B.jpg", "2026:08:14 18:00:00")
    _jpeg(tmp_path / "A.jpg", "2026:08:14 09:00:00")
    plan = build_plan([tmp_path])
    assert [e.source.name for e in plan.entries] == ["A.jpg", "B.jpg"]


def test_jpeg_without_exif_falls_back_to_mtime(tmp_path):
    stamp = datetime(2024, 3, 2, 10, 20, 30)
    _write(tmp_path / "scan.jpg", build_jpeg_no_exif(), stamp)
    plan = build_plan([tmp_path])
    entry = plan.entries[0]
    assert entry.date_source == "mtime"
    assert entry.target.name == "2024-03-02_102030.jpg"


def test_png_uses_mtime(tmp_path):
    stamp = datetime(2025, 1, 3, 9, 0, 0)
    _write(tmp_path / "shot.png", build_png(), stamp)
    plan = build_plan([tmp_path])
    assert plan.entries[0].target.name == "2025-01-03_090000.png"
    assert plan.entries[0].date_source == "mtime"


def test_by_mtime_ignores_exif(tmp_path):
    stamp = datetime(2023, 12, 24, 23, 59, 58)
    _jpeg(tmp_path / "IMG_1.jpg", mtime=stamp)
    plan = build_plan([tmp_path], by_mtime=True)
    assert plan.entries[0].target.name == "2023-12-24_235958.jpg"
    assert plan.entries[0].date_source == "mtime"


def test_custom_pattern_and_prefix(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    plan = build_plan([tmp_path], pattern="%Y%m%d-%H%M%S", prefix="trip-")
    assert plan.entries[0].target.name == "trip-20260814-153022.jpg"


def test_collision_with_existing_file(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    # Something already occupies the target name and is not itself a
    # photo in the plan — here, a folder that happens to carry it.
    (tmp_path / "2026-08-14_153022.jpg").mkdir()
    plan = build_plan([tmp_path])
    assert plan.entries[0].status == "collision"


def test_already_named_file_keeps_the_plain_name(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    _jpeg(tmp_path / "2026-08-14_153022.jpg")
    plan = build_plan([tmp_path])
    by_name = {e.source.name: e for e in plan.entries}
    # The file that already has the right name is left alone, and the
    # newcomer takes the sequence suffix instead of colliding.
    assert by_name["2026-08-14_153022.jpg"].status == "unchanged"
    assert by_name["IMG_1.jpg"].target.name == "2026-08-14_153022_2.jpg"
    assert by_name["IMG_1.jpg"].status == "rename"


def test_unsupported_files_are_skipped(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    _write(tmp_path / "notes.txt", b"hello")
    plan = build_plan([tmp_path])
    assert len(plan.entries) == 1
    assert [s.path.name for s in plan.skipped] == ["notes.txt"]


def test_recursive_finds_subfolders(tmp_path):
    sub = tmp_path / "day1"
    sub.mkdir()
    _jpeg(sub / "IMG_1.jpg")
    assert build_plan([tmp_path]).entries == []
    plan = build_plan([tmp_path], recursive=True)
    assert len(plan.entries) == 1
    assert plan.entries[0].target.parent == sub


# ------------------------------------------------------------ CLI runs

def test_dry_run_changes_nothing(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_4021.jpg")
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out
    assert "IMG_4021.jpg -> " in out
    assert (tmp_path / "IMG_4021.jpg").exists()
    assert not (tmp_path / "2026-08-14_153022.jpg").exists()
    assert not (tmp_path / "photo-rename-map.csv").exists()


def test_apply_then_undo_round_trip(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_4021.jpg")
    _jpeg(tmp_path / "DSC_0093.jpg", "2026:08:14 09:15:00")
    assert main([str(tmp_path), "--apply"]) == 0
    capsys.readouterr()
    assert not (tmp_path / "IMG_4021.jpg").exists()
    assert (tmp_path / "2026-08-14_153022.jpg").exists()
    assert (tmp_path / "2026-08-14_091500.jpg").exists()
    map_path = tmp_path / "photo-rename-map.csv"
    assert map_path.is_file()

    assert main(["--undo", str(map_path)]) == 0
    capsys.readouterr()
    assert (tmp_path / "IMG_4021.jpg").exists()
    assert (tmp_path / "DSC_0093.jpg").exists()
    assert not (tmp_path / "2026-08-14_153022.jpg").exists()


def test_apply_skips_collisions(tmp_path, capsys):
    _jpeg(tmp_path / "IMG_1.jpg")
    (tmp_path / "2026-08-14_153022.jpg").mkdir()  # occupies the target
    assert main([str(tmp_path), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "collision" in out
    assert (tmp_path / "IMG_1.jpg").exists()  # not renamed
    assert (tmp_path / "2026-08-14_153022.jpg").is_dir()  # not clobbered


def test_undo_reports_missing_file(tmp_path):
    _jpeg(tmp_path / "IMG_1.jpg")
    assert main([str(tmp_path), "--apply"]) == 0
    (tmp_path / "2026-08-14_153022.jpg").unlink()
    result = undo_map(tmp_path / "photo-rename-map.csv")
    assert result.restored == []
    assert len(result.problems) == 1


# --------------------------------------- one undo map per apply run

def test_second_apply_never_overwrites_the_first_map(tmp_path, capsys):
    _jpeg(tmp_path / "x.jpg", "2019:05:06 07:08:09")
    assert main([str(tmp_path), "--apply"]) == 0
    capsys.readouterr()
    first_map = tmp_path / "photo-rename-map.csv"
    first_bytes = first_map.read_bytes()

    _jpeg(tmp_path / "y.jpg", "2020:01:02 03:04:05")
    assert main([str(tmp_path), "--apply"]) == 0
    out = capsys.readouterr().out

    second_map = tmp_path / "photo-rename-map-2.csv"
    assert second_map.is_file()
    # The run says exactly which map it wrote.
    assert f"Undo map: {second_map}" in out
    # The first run's undo record survives untouched, byte for byte.
    assert first_map.read_bytes() == first_bytes

    # Each map undoes exactly its own run.
    assert main(["--undo", str(first_map)]) == 0
    assert (tmp_path / "x.jpg").exists()
    assert (tmp_path / "2020-01-02_030405.jpg").exists()
    assert main(["--undo", str(second_map)]) == 0
    assert (tmp_path / "y.jpg").exists()


def test_third_apply_numbers_up_again(tmp_path):
    _jpeg(tmp_path / "a.jpg", "2019:05:06 07:08:09")
    assert main([str(tmp_path), "--apply"]) == 0
    _jpeg(tmp_path / "b.jpg", "2020:01:02 03:04:05")
    assert main([str(tmp_path), "--apply"]) == 0
    _jpeg(tmp_path / "c.jpg", "2021:03:04 05:06:07")
    assert main([str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "photo-rename-map.csv").is_file()
    assert (tmp_path / "photo-rename-map-2.csv").is_file()
    assert (tmp_path / "photo-rename-map-3.csv").is_file()


def test_recursive_runs_number_maps_per_folder(tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    _jpeg(tmp_path / "a.jpg", "2019:05:06 07:08:09")
    _jpeg(sub / "b.jpg", "2020:01:02 03:04:05")
    assert main([str(tmp_path), "-r", "--apply"]) == 0
    assert (tmp_path / "photo-rename-map.csv").is_file()
    assert (sub / "photo-rename-map.csv").is_file()

    _jpeg(tmp_path / "c.jpg", "2021:03:04 05:06:07")
    _jpeg(sub / "d.jpg", "2022:04:05 06:07:08")
    assert main([str(tmp_path), "-r", "--apply"]) == 0
    assert (tmp_path / "photo-rename-map-2.csv").is_file()
    assert (sub / "photo-rename-map-2.csv").is_file()


def test_map_files_are_not_reported_as_skipped(tmp_path):
    _jpeg(tmp_path / "x.jpg", "2019:05:06 07:08:09")
    assert main([str(tmp_path), "--apply"]) == 0
    _jpeg(tmp_path / "y.jpg", "2020:01:02 03:04:05")
    assert main([str(tmp_path), "--apply"]) == 0
    plan = build_plan([tmp_path])
    assert plan.skipped == []


def test_folder_named_like_a_map_does_not_break_the_run(tmp_path):
    (tmp_path / "photo-rename-map.csv").mkdir()  # pathological, but cheap to survive
    _jpeg(tmp_path / "x.jpg", "2019:05:06 07:08:09")
    assert main([str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "photo-rename-map.csv").is_dir()  # untouched
    assert (tmp_path / "photo-rename-map-2.csv").is_file()
