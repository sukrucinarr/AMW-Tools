"""Independent CESV/PNG reader for tests only; not the future client application."""

import hashlib
import io
import zlib

from PIL import Image


def restore(packet):
    if not isinstance(packet, bytes) or not 56 <= len(packet) <= 512 * 1024 * 1024 + 48:
        raise ValueError("Invalid file length")
    if packet[:4] != b"CESV" or packet[4] != 1 or packet[5] == 0 or packet[6:8] != b"\x00\x00":
        raise ValueError("Invalid CESV header")
    if int.from_bytes(packet[8:16], "big") != len(packet) - 48:
        raise ValueError("Invalid payload length")
    png = bytes(byte ^ packet[5] for byte in packet[48:])
    if hashlib.sha256(png).digest() != packet[16:48]:
        raise ValueError("PNG checksum mismatch")
    verify_png(png)
    return png


def verify_png(png):
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not PNG")
    cursor = 8
    saw_header = saw_data = saw_end = data_ended = False
    expected = produced = 0
    inflater = zlib.decompressobj()
    while cursor < len(png):
        if cursor + 12 > len(png):
            raise ValueError("Truncated PNG chunk")
        size = int.from_bytes(png[cursor:cursor + 4], "big")
        kind = png[cursor + 4:cursor + 8]
        end = cursor + 12 + size
        if end > len(png):
            raise ValueError("Truncated PNG data")
        data = png[cursor + 8:end - 4]
        crc = zlib.crc32(data, zlib.crc32(kind)) & 0xffffffff
        if crc != int.from_bytes(png[end - 4:end], "big"):
            raise ValueError("PNG CRC mismatch")
        if not saw_header and kind != b"IHDR":
            raise ValueError("IHDR must be first")
        if kind == b"IHDR":
            if saw_header or size != 13:
                raise ValueError("Invalid IHDR")
            width, height = int.from_bytes(data[:4], "big"), int.from_bytes(data[4:8], "big")
            channels = {0: 1, 2: 3, 6: 4}.get(data[9])
            if not width or not height or width * height > 67_108_864 or data[8] != 8 or channels is None or data[10:] != b"\x00\x00\x00":
                raise ValueError("Unsupported PNG dimensions or format")
            expected = height * (1 + width * channels)
            saw_header = True
        elif kind == b"IDAT":
            if data_ended:
                raise ValueError("Non-contiguous IDAT")
            saw_data = True
            remaining = data
            while remaining:
                output = inflater.decompress(remaining, min(65536, expected - produced + 1))
                produced += len(output)
                if produced > expected or inflater.unused_data:
                    raise ValueError("Excess PNG pixel data")
                remaining = inflater.unconsumed_tail
        elif kind == b"IEND":
            if size or not saw_data or end != len(png) or not inflater.eof or produced != expected:
                raise ValueError("Incomplete PNG")
            saw_end = True
        elif not kind[0] & 32:
            raise ValueError("Unknown critical PNG chunk")
        if saw_data and kind != b"IDAT":
            data_ended = True
        cursor = end
    if not saw_end:
        raise ValueError("Missing PNG IEND")
    with Image.open(io.BytesIO(png)) as image:
        image.verify()
    with Image.open(io.BytesIO(png)) as image:
        image.load()


def wrap_for_test(png, mask=165):
    return b"CESV\x01" + bytes([mask]) + b"\x00\x00" + len(png).to_bytes(8, "big") + hashlib.sha256(png).digest() + bytes(byte ^ mask for byte in png)
