"""
Byte-exact archive rebuilder, replacing the zipfile-module-based build_full_base.py.

Why: comparing our zipfile-rebuilt base.scs against the original with a raw struct-level
header dump found that Python's zipfile module silently changes metadata on EVERY entry,
not just the ones we touch -- version-needed-to-extract goes from 10 to 20, and
external_attr gets forced from 0 to 0o600<<16 (25165824) by zipfile's own internals even
when we explicitly set it to match). Those specific fields are very likely harmless (the
DOS-relevant low byte of external_attr is 0x00 either way, and most minimal zip readers
ignore version-needed), but since we have an in-game report that overrides aren't taking
effect, we remove this whole class of doubt: unmodified entries are now copied as raw
bytes straight from the original file (local header + data, untouched), and only
modified/added entries get freshly constructed 1.0-spec local headers. The central
directory is rebuilt from scratch but copies every field verbatim from the original for
unmodified entries (only patching the 4-byte offset, which necessarily shifts when any
earlier entry changes size) -- so nothing about an unmodified file's record differs from
the original in any way except its position in the file.

This does not prove the zip metadata was the actual problem -- it just removes it as a
suspect entirely, so if content still doesn't show up in-game after this, we know for
certain the cause is somewhere else (career unlock state, a separate mission registry,
etc.) rather than an artifact of how we built the archive.
"""
import struct
import zlib
from pathlib import Path

LFH_SIG = b"PK\x03\x04"
CDH_SIG = b"PK\x01\x02"
EOCD_SIG = b"PK\x05\x06"


def parse_central_directory(data: bytes):
    """Return list of dicts describing every entry, parsed from the CD (authoritative),
    each carrying enough info to locate + reslice its raw local-header+data block."""
    eocd_idx = data.rfind(EOCD_SIG)
    if eocd_idx == -1:
        raise ValueError("No EOCD record found -- not a valid zip/scs archive.")
    (_, _, _, _, total_entries, cd_size, cd_offset, comment_len) = struct.unpack_from(
        "<IHHHHIIH", data, eocd_idx)

    entries = []
    pos = cd_offset
    for _ in range(total_entries):
        sig = data[pos:pos + 4]
        if sig != CDH_SIG:
            raise ValueError(f"Expected central directory header at {pos}, got {sig!r}")
        (_, ver_made_by, ver_needed, flags, method, mtime, mdate, crc, csize, usize,
         nlen, elen, clen, disk_start, internal_attr, external_attr,
         local_offset) = struct.unpack_from("<IHHHHHHIIIHHHHHII", data, pos)
        name_start = pos + 46
        name = data[name_start:name_start + nlen].decode("utf-8", "replace")
        entries.append({
            "name": name, "ver_made_by": ver_made_by, "ver_needed": ver_needed,
            "flags": flags, "method": method, "mtime": mtime, "mdate": mdate,
            "crc": crc, "csize": csize, "usize": usize, "nlen": nlen, "elen": elen,
            "clen": clen, "disk_start": disk_start, "internal_attr": internal_attr,
            "external_attr": external_attr, "local_offset": local_offset,
            "cd_record_start": pos,
        })
        pos = name_start + nlen + elen + clen
    return entries


def local_header_block(data: bytes, entry: dict) -> bytes:
    """Raw bytes of one entry's local file header + data, sliced straight from the
    original file -- byte-identical to how the original archiver wrote it."""
    off = entry["local_offset"]
    sig = data[off:off + 4]
    if sig != LFH_SIG:
        raise ValueError(f"Expected local file header at {off} for {entry['name']!r}, got {sig!r}")
    nlen, elen = struct.unpack_from("<HH", data, off + 26)
    block_len = 30 + nlen + elen + entry["csize"]
    return data[off:off + block_len]


def build_new_local_header(name: str, data: bytes, mtime: int, mdate: int) -> bytes:
    """Fresh local header matching the original archive's own conventions (version 1.0,
    no flags, Stored, no extra field) for a new/replaced entry."""
    crc = zlib.crc32(data) & 0xFFFFFFFF
    name_b = name.encode("utf-8")
    header = struct.pack(
        "<IHHHHHIIIHH", 0x04034b50, 10, 0, 0, mtime, mdate, crc, len(data), len(data),
        len(name_b), 0)
    return header + name_b + data


def build_new_central_record(name: str, data: bytes, mtime: int, mdate: int,
                              local_offset: int) -> bytes:
    crc = zlib.crc32(data) & 0xFFFFFFFF
    name_b = name.encode("utf-8")
    return struct.pack(
        "<IHHHHHHIIIHHHHHII", 0x02014b50, 10, 10, 0, 0, mtime, mdate, crc,
        len(data), len(data), len(name_b), 0, 0, 0, 0, 0, local_offset) + name_b


def rebuild(base_scs: Path, staging_dir: Path, output_path: Path,
            new_file_datetime=None) -> tuple[int, int]:
    data = base_scs.read_bytes()
    entries = parse_central_directory(data)

    staged_files = {p.relative_to(staging_dir).as_posix(): p
                    for p in staging_dir.rglob("*") if p.is_file()}
    existing_names = {e["name"] for e in entries}

    overridden = 0
    out = bytearray()
    new_offsets: dict[str, int] = {}
    new_central_bytes: dict[str, bytes] = {}

    for entry in entries:
        name = entry["name"]
        new_offsets[name] = len(out)
        if name in staged_files:
            new_data = staged_files[name].read_bytes()
            out += build_new_local_header(name, new_data, entry["mtime"], entry["mdate"])
            new_central_bytes[name] = build_new_central_record(
                name, new_data, entry["mtime"], entry["mdate"], new_offsets[name])
            overridden += 1
        else:
            block = local_header_block(data, entry)
            out += block
            # Reuse the ORIGINAL central directory record verbatim, patching only the
            # 4-byte local-header-offset field (bytes 42..46 within the 46-byte fixed
            # portion) -- every other byte (version, attrs, dates, crc...) stays exactly
            # as the original archiver wrote it.
            cd_start = entry["cd_record_start"]
            fixed_len = 46
            name_len_total = entry["nlen"] + entry["elen"] + entry["clen"]
            rec = bytearray(data[cd_start:cd_start + fixed_len + name_len_total])
            struct.pack_into("<I", rec, 42, new_offsets[name])
            new_central_bytes[name] = bytes(rec)

    added = 0
    now = new_file_datetime or (2020, 1, 1, 0, 0, 0)
    dos_time = ((now[3] << 11) | (now[4] << 5) | (now[5] // 2)) & 0xFFFF
    dos_date = (((now[0] - 1980) << 9) | (now[1] << 5) | now[2]) & 0xFFFF
    for name, path in staged_files.items():
        if name in existing_names:
            continue
        new_data = path.read_bytes()
        new_offsets[name] = len(out)
        out += build_new_local_header(name, new_data, dos_time, dos_date)
        new_central_bytes[name] = build_new_central_record(
            name, new_data, dos_time, dos_date, new_offsets[name])
        added += 1

    cd_start_offset = len(out)
    ordered_names = [e["name"] for e in entries] + [
        n for n in staged_files if n not in existing_names]
    for name in ordered_names:
        out += new_central_bytes[name]
    cd_size = len(out) - cd_start_offset

    eocd = struct.pack(
        "<IHHHHIIH", 0x06054b50, 0, 0, len(ordered_names), len(ordered_names),
        cd_size, cd_start_offset, 0)
    out += eocd

    output_path.write_bytes(bytes(out))
    return overridden, added
