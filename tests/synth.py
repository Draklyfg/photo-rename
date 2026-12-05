"""Builders that assemble small JPEG files byte-by-byte for the tests.

No real photos are used anywhere in the suite. Each builder lays out
a minimal but structurally honest TIFF block inside a JPEG APP1
segment, so the EXIF reader is exercised against the same layout a
camera would produce — including values stored out-of-line and both
byte orders.
"""

from __future__ import annotations

import struct

# TIFF field types
_ASCII = 2
_LONG = 4


def _format_datetime(dt_text: str) -> bytes:
    return dt_text.encode("ascii") + b"\x00"


def build_tiff(datetime_original: str | None = None,
               datetime_ifd0: str | None = None,
               byte_order: str = "II") -> bytes:
    """Assemble a TIFF block with an IFD0 and an Exif sub-IFD.

    ``datetime_original`` goes into the Exif IFD (tag 0x9003),
    ``datetime_ifd0`` into IFD0 (tag 0x0132), and IFD0 always carries
    the Exif IFD pointer when an original date is given.
    """
    endian = "<" if byte_order == "II" else ">"

    def u16(value: int) -> bytes:
        return struct.pack(endian + "H", value)

    def u32(value: int) -> bytes:
        return struct.pack(endian + "I", value)

    ifd0_entries = []   # (tag, type, count, raw_bytes)
    exif_entries = []
    if datetime_ifd0 is not None:
        raw = _format_datetime(datetime_ifd0)
        ifd0_entries.append((0x0132, _ASCII, len(raw), raw))
    if datetime_original is not None:
        raw = _format_datetime(datetime_original)
        exif_entries.append((0x9003, _ASCII, len(raw), raw))
        # The pointer's value is patched in once offsets are known.
        ifd0_entries.append((0x8769, _LONG, 1, None))
    ifd0_entries.sort(key=lambda e: e[0])
    exif_entries.sort(key=lambda e: e[0])

    def ifd_size(entries) -> int:
        return 2 + 12 * len(entries) + 4

    ifd0_offset = 8
    exif_offset = ifd0_offset + ifd_size(ifd0_entries)
    data_offset = exif_offset + ifd_size(exif_entries)

    data_area = bytearray()

    def render_ifd(entries, start: int) -> bytes:
        nonlocal data_area
        out = bytearray()
        out += u16(len(entries))
        for tag, ftype, count, raw in entries:
            if raw is None:  # the Exif IFD pointer
                value = u32(exif_offset)
                out += u16(tag) + u16(ftype) + u32(count) + value
                continue
            if len(raw) <= 4:
                field = raw.ljust(4, b"\x00")
            else:
                field = u32(data_offset + len(data_area))
                data_area += raw
                if len(data_area) % 2:
                    data_area += b"\x00"
            out += u16(tag) + u16(ftype) + u32(count) + field
        out += u32(0)  # no next IFD
        assert start + len(out) <= data_offset or not entries
        return bytes(out)

    header = byte_order.encode("ascii") + u16(42) + u32(ifd0_offset)
    body = render_ifd(ifd0_entries, ifd0_offset)
    body += render_ifd(exif_entries, exif_offset)
    return header + body + bytes(data_area)


def build_jpeg(datetime_original: str | None = None,
               datetime_ifd0: str | None = None,
               byte_order: str = "II") -> bytes:
    """A minimal JPEG: SOI, an Exif APP1 segment, a scan stub, EOI."""
    tiff = build_tiff(datetime_original, datetime_ifd0, byte_order)
    app1_payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(app1_payload) + 2) + app1_payload
    sos = b"\xff\xda" + struct.pack(">H", 8) + b"\x01\x01\x00\x00\x3f\x00"
    return b"\xff\xd8" + app1 + sos + b"\x11\x22\x33" + b"\xff\xd9"


def build_jpeg_no_exif() -> bytes:
    """A JPEG with a JFIF header and no EXIF at all."""
    app0_payload = b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    app0 = b"\xff\xe0" + struct.pack(">H", len(app0_payload) + 2) + app0_payload
    sos = b"\xff\xda" + struct.pack(">H", 8) + b"\x01\x01\x00\x00\x3f\x00"
    return b"\xff\xd8" + app0 + sos + b"\x44\x55" + b"\xff\xd9"


def build_jpeg_corrupt_exif() -> bytes:
    """An APP1 segment that claims to be Exif but is truncated junk."""
    payload = b"Exif\x00\x00II\x2a\x00\x08\x00\x00\x00\x02\x00"
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return b"\xff\xd8" + app1 + b"\xff\xd9"


def build_png() -> bytes:
    """The smallest structurally valid PNG (1x1, no metadata chunks)."""
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
