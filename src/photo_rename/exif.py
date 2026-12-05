"""A small EXIF date reader for JPEG files.

photo-rename only needs one thing from a photo's metadata: when the
picture was taken. This module finds the Exif APP1 segment in a JPEG,
walks the TIFF structure inside it, and returns the capture time as a
``datetime``. It is written from scratch on purpose — no Pillow, no
third-party code — and it is deliberately forgiving: every read is
bounds-checked, and a file that is truncated, corrupt, or simply has
no EXIF block returns ``None`` instead of raising.
"""

from __future__ import annotations

import struct
from datetime import datetime
from pathlib import Path

_EXIF_HEADER = b"Exif\x00\x00"

# Byte sizes of the TIFF field types we may run into.
_TYPE_SIZES = {
    1: 1,   # BYTE
    2: 1,   # ASCII
    3: 2,   # SHORT
    4: 4,   # LONG
    5: 8,   # RATIONAL
    6: 1,   # SBYTE
    7: 1,   # UNDEFINED
    8: 2,   # SSHORT
    9: 4,   # SLONG
    10: 8,  # SRATIONAL
    11: 4,  # FLOAT
    12: 8,  # DOUBLE
}

_TAG_DATETIME = 0x0132           # IFD0: file change date/time
_TAG_EXIF_IFD = 0x8769           # IFD0: pointer to the Exif sub-IFD
_TAG_DATETIME_ORIGINAL = 0x9003  # Exif IFD: when the photo was taken
_TAG_DATETIME_DIGITIZED = 0x9004  # Exif IFD: when it was digitized


def _jpeg_exif_tiff(data: bytes) -> bytes | None:
    """Return the TIFF payload of the first Exif APP1 segment, or None."""
    if len(data) < 4 or data[0:2] != b"\xff\xd8":
        return None
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker in (0xDA, 0xD9):
            # Start of scan / end of image: the metadata is behind us.
            return None
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            pos += 2  # Standalone markers carry no length field.
            continue
        length = int.from_bytes(data[pos + 2:pos + 4], "big")
        if length < 2 or pos + 2 + length > len(data):
            return None
        segment = data[pos + 4:pos + 2 + length]
        if marker == 0xE1 and segment.startswith(_EXIF_HEADER):
            return segment[len(_EXIF_HEADER):]
        pos += 2 + length
    return None


class _Tiff:
    """Just enough TIFF reading to pull ASCII and LONG values from IFDs."""

    def __init__(self, data: bytes):
        if len(data) < 8:
            raise ValueError("TIFF block too short")
        if data[0:2] == b"II":
            self._endian = "<"
        elif data[0:2] == b"MM":
            self._endian = ">"
        else:
            raise ValueError("unknown TIFF byte order")
        self._data = data
        if self._u16(2) != 42:
            raise ValueError("bad TIFF magic")
        self.ifd0_offset = self._u32(4)

    def _u16(self, offset: int) -> int:
        return struct.unpack_from(self._endian + "H", self._data, offset)[0]

    def _u32(self, offset: int) -> int:
        return struct.unpack_from(self._endian + "I", self._data, offset)[0]

    def read_ifd(self, offset: int) -> dict[int, bytes]:
        """Map tag -> raw value bytes for the IFD at ``offset``."""
        entries: dict[int, bytes] = {}
        if offset < 0 or offset + 2 > len(self._data):
            return entries
        count = self._u16(offset)
        for i in range(count):
            entry_offset = offset + 2 + i * 12
            if entry_offset + 12 > len(self._data):
                break
            tag = self._u16(entry_offset)
            field_type = self._u16(entry_offset + 2)
            num = self._u32(entry_offset + 4)
            size = _TYPE_SIZES.get(field_type)
            if size is None:
                continue
            total = size * num
            if total <= 4:
                raw = self._data[entry_offset + 8:entry_offset + 8 + total]
            else:
                value_offset = self._u32(entry_offset + 8)
                if value_offset + total > len(self._data):
                    continue
                raw = self._data[value_offset:value_offset + total]
            entries[tag] = raw
        return entries

    def ascii_value(self, entries: dict[int, bytes], tag: int) -> str | None:
        raw = entries.get(tag)
        if raw is None:
            return None
        try:
            return raw.split(b"\x00")[0].decode("ascii").strip()
        except UnicodeDecodeError:
            return None

    def long_value(self, entries: dict[int, bytes], tag: int) -> int | None:
        raw = entries.get(tag)
        if raw is None or len(raw) < 4:
            return None
        return struct.unpack(self._endian + "I", raw[:4])[0]


def _parse_exif_datetime(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def read_photo_datetime(source) -> datetime | None:
    """Best-effort capture time of a JPEG photo.

    ``source`` is a path or a bytes object. DateTimeOriginal wins;
    DateTimeDigitized and the IFD0 DateTime are tried after it.
    Returns ``None`` when the file has no usable EXIF date.
    """
    if isinstance(source, (str, Path)):
        try:
            data = Path(source).read_bytes()
        except OSError:
            return None
    else:
        data = bytes(source)
    tiff_data = _jpeg_exif_tiff(data)
    if tiff_data is None:
        return None
    try:
        tiff = _Tiff(tiff_data)
        ifd0 = tiff.read_ifd(tiff.ifd0_offset)
        candidates: list[str | None] = []
        exif_offset = tiff.long_value(ifd0, _TAG_EXIF_IFD)
        if exif_offset:
            exif_ifd = tiff.read_ifd(exif_offset)
            candidates.append(tiff.ascii_value(exif_ifd, _TAG_DATETIME_ORIGINAL))
            candidates.append(tiff.ascii_value(exif_ifd, _TAG_DATETIME_DIGITIZED))
        candidates.append(tiff.ascii_value(ifd0, _TAG_DATETIME))
    except (ValueError, struct.error, IndexError):
        return None
    for text in candidates:
        parsed = _parse_exif_datetime(text)
        if parsed is not None:
            return parsed
    return None
