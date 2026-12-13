# -*- coding: utf-8 -*-
"""
patch_xiaoai.py -- offline equal-length patcher + checksum tool for XiaoAi.odex

Target : /system/vital-app/XiaoAi.odex  (com.duoqin.xiaoai), Android 4.4.4 / API 19.
Scope  : pure PC-side offline analysis.  Never touches a device, never writes
         to the input file.

Container layout (measured on this exact file, see ANALYSIS.md):
    0x00  magic "dey\n036\0"                (8 bytes)
    0x08  dexOffset   = 40
    0x0c  dexLength   = 2896916
    0x10  depsOffset  = 2896960
    0x14  depsLength  = 1012
    0x18  optOffset   = 2897976
    0x1c  optLength   = 365304
    0x20  flags       = 0
    0x24  checksum    = 0x760316c9
    0x28  dex image   (dex\n035\0)

Checksum chain (each one verified against this file):
    (1) dex  header offset 8   checksum  = adler32(dex[12:])              MATCHES
    (2) dex  header offset 12  signature = sha1(dex[32:])                 STALE by design
        AOSP 4.4 vm/analysis/DexPrepare.cpp updateChecksum():
            "Rewrite the checksum.  We leave the SHA-1 signature alone."
    (3) odex header offset 36  checksum  = adler32(file[depsOffset : optOffset+optLength])
                                                                        MATCHES
    (4) deps blob contains NO checksum of this app's own dex.  Layout
        (AOSP DexPrepare.cpp):
            u4 modWhen, u4 crc, u4 dalvikBuild, u4 numDeps
            per entry: u4 nameLen, name[nameLen], 20-byte SHA-1 of a BOOT CLASSPATH dex

Safety:
  * output path must differ from the input path (asserted).
  * every command is a dry-run unless an explicit write flag / selftest is used.
  * source is pure ASCII.

Commands:
  layout                 print (or emit --json) the machine readable layout
  strings                dump the string pool (--find SUBSTR / --index N)
  verify                 recompute every checksum of a file and report
  plan                   show what a set of replacements would change (no write)
  apply                  apply replacements (+ recompute checksums)
  selftest               closed-loop proof: harmless equal-length patch, recompute,
                         write XiaoAi.patched.test.odex, verify everything again
"""

import argparse
import hashlib
import json
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ODEX = os.path.join(HERE, "XiaoAi.odex")

# --------------------------------------------------------------------------
# minimal dex primitives
# --------------------------------------------------------------------------


def uleb128(buf, off):
    val = 0
    shift = 0
    while True:
        c = buf[off]
        off += 1
        val |= (c & 0x7F) << shift
        if not (c & 0x80):
            break
        shift += 7
        if shift > 28:
            break
    return val, off


def mutf8_decode(bs):
    out = []
    i = 0
    n = len(bs)
    while i < n:
        c = bs[i]
        if c < 0x80:
            out.append(chr(c))
            i += 1
        elif (c & 0xE0) == 0xC0 and i + 1 < n:
            out.append(chr(((c & 0x1F) << 6) | (bs[i + 1] & 0x3F)))
            i += 2
        elif (c & 0xF0) == 0xE0 and i + 2 < n:
            out.append(chr(((c & 0x0F) << 12) | ((bs[i + 1] & 0x3F) << 6) |
                            (bs[i + 2] & 0x3F)))
            i += 3
        else:
            out.append("\\x%02x" % c)
            i += 1
    return "".join(out)


class Odex(object):
    """Container + embedded dex parser (dex 035 / odex 'dey\n036')."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as fh:
            self.raw = bytearray(fh.read())
        self.parse_odh()
        self.parse_dex_header()
        self._strings = None
        self._code = None

    # ---- odex (DexOptHeader) ----
    def parse_odh(self):
        r = self.raw
        self.magic = bytes(r[0:8])
        (self.dex_offset, self.dex_length, self.deps_offset,
         self.deps_length, self.opt_offset, self.opt_length,
         self.flags, self.odh_checksum) = struct.unpack_from("<8I", r, 8)
        self.odh_checksum_off = 36

    # ---- dex header ----
    def parse_dex_header(self):
        b = self.dex
        (self.dex_magic, self.dex_checksum, self.dex_signature,
         self.dex_file_size, self.dex_header_size, self.endian_tag,
         self.link_size, self.link_off, self.map_off,
         self.string_ids_size, self.string_ids_off,
         self.type_ids_size, self.type_ids_off,
         self.proto_ids_size, self.proto_ids_off,
         self.field_ids_size, self.field_ids_off,
         self.method_ids_size, self.method_ids_off,
         self.class_defs_size, self.class_defs_off,
         self.data_size, self.data_off) = struct.unpack_from("<8sI20s20I", b, 0)

    @property
    def dex(self):
        return self.raw[self.dex_offset:self.dex_offset + self.dex_length]

    # ---- string pool ----
    def strings(self):
        if self._strings is not None:
            return self._strings
        b = self.dex
        out = []
        for i in range(self.string_ids_size):
            off = struct.unpack_from("<I", b, self.string_ids_off + i * 4)[0]
            ulen, p = uleb128(b, off)
            end = b.index(b"\x00", p)
            raw = bytes(b[p:end])
            out.append({
                "index": i,
                "data_off": off,
                "data_file_off": self.dex_offset + off,
                "chars_off": p,
                "chars_file_off": self.dex_offset + p,
                "prefix_bytes": p - off,
                "utf16_len": ulen,
                "byte_len": len(raw),
                "text": mutf8_decode(raw),
                "raw": raw,
            })
        self._strings = out
        return out

    def find_string(self, needle, exact=True):
        res = []
        for s in self.strings():
            if (s["text"] == needle) if exact else (needle in s["text"]):
                res.append(s)
        return res

    # ---- type / method names ----
    def type_name(self, idx):
        if not (0 <= idx < self.type_ids_size):
            return "<bad-type>"
        si = struct.unpack_from("<I", self.dex, self.type_ids_off + idx * 4)[0]
        return self.strings()[si]["text"]

    def method_sig(self, idx):
        off = self.method_ids_off + idx * 8
        cls, _proto, name = struct.unpack_from("<HHI", self.dex, off)
        return "%s->%s" % (self.type_name(cls), self.strings()[name]["text"])

    # ---- code items ----
    def code_items(self):
        if self._code is not None:
            return self._code
        b = self.dex
        out = []
        for i in range(self.class_defs_size):
            cd_off = self.class_defs_off + i * 32
            (cls_idx, _flags, _sup, _ifs, _src, _anno,
             class_data_off, _sdata) = struct.unpack_from("<8I", b, cd_off)
            cname = self.type_name(cls_idx)
            if not class_data_off:
                continue
            p = class_data_off
            sf, p = uleb128(b, p)
            inf, p = uleb128(b, p)
            dm, p = uleb128(b, p)
            vm, p = uleb128(b, p)
            for _ in range(sf + inf):
                _d, p = uleb128(b, p)
                _f, p = uleb128(b, p)
            for kind, cnt in (("direct", dm), ("virtual", vm)):
                midx = 0
                for _ in range(cnt):
                    d, p = uleb128(b, p)
                    _af, p = uleb128(b, p)
                    code_off, p = uleb128(b, p)
                    midx += d
                    if not code_off:
                        continue
                    _r, _i, _o, _t, _d2, insns_size = struct.unpack_from(
                        "<HHHHII", b, code_off)
                    out.append({
                        "class": cname,
                        "kind": kind,
                        "method_idx": midx,
                        "sig": self.method_sig(midx),
                        "code_off": code_off,
                        "insns_off": code_off + 16,
                        "insns_size": insns_size,
                    })
        self._code = out
        return out

    def iter_insns(self, ci):
        b = self.dex
        for k in range(ci["insns_size"]):
            off = ci["insns_off"] + k * 2
            unit = struct.unpack_from("<H", b, off)[0]
            yield k, off, unit

    # ---- const-string xref ----
    def const_string_refs(self):
        refs = {}
        for ci in self.code_items():
            for k, off, unit in self.iter_insns(ci):
                op = unit & 0xFF
                si = -1
                if op == 0x1A:
                    # const-string vAA, string@BBBB   (format 21c)
                    si = struct.unpack_from("<H", self.dex, off + 2)[0]
                elif op == 0x1B:
                    # const-string/jumbo vAA, string@BBBBBBBB (format 31c)
                    si = struct.unpack_from("<I", self.dex, off + 2)[0]
                if si < 0 or si >= self.string_ids_size:
                    continue
                refs.setdefault(si, []).append({
                    "class": ci["class"], "sig": ci["sig"],
                    "insns_off": off, "code_off": ci["code_off"],
                })
        return refs

    # ---- checksums ----
    def calc_dex_checksum(self, raw=None):
        raw = self.raw if raw is None else raw
        d = raw[self.dex_offset:self.dex_offset + self.dex_length]
        return zlib.adler32(bytes(d[12:])) & 0xFFFFFFFF

    def calc_dex_signature(self, raw=None):
        raw = self.raw if raw is None else raw
        d = raw[self.dex_offset:self.dex_offset + self.dex_length]
        return hashlib.sha1(bytes(d[32:])).digest()

    def calc_odh_checksum(self, raw=None):
        raw = self.raw if raw is None else raw
        end = self.opt_offset + self.opt_length
        return zlib.adler32(bytes(raw[self.deps_offset:end])) & 0xFFFFFFFF

    def stored(self, raw=None):
        raw = self.raw if raw is None else raw
        d = raw[self.dex_offset:self.dex_offset + self.dex_length]
        return {
            "dex_checksum": struct.unpack_from("<I", d, 8)[0],
            "dex_signature": bytes(d[12:32]),
            "odh_checksum": struct.unpack_from("<I", raw, 36)[0],
        }

    def verify(self, raw=None):
        raw = self.raw if raw is None else raw
        st = self.stored(raw)
        dc = self.calc_dex_checksum(raw)
        ds = self.calc_dex_signature(raw)
        oc = self.calc_odh_checksum(raw)
        return {
            "dex_checksum_stored": "0x%08x" % st["dex_checksum"],
            "dex_checksum_calc": "0x%08x" % dc,
            "dex_checksum_ok": dc == st["dex_checksum"],
            "dex_signature_stored": st["dex_signature"].hex(),
            "dex_signature_calc": ds.hex(),
            "dex_signature_ok": ds == st["dex_signature"],
            "odh_checksum_stored": "0x%08x" % st["odh_checksum"],
            "odh_checksum_calc": "0x%08x" % oc,
            "odh_checksum_ok": oc == st["odh_checksum"],
        }

    # ---- deps blob ----
    def deps(self):
        raw = self.raw
        region = bytes(raw[self.deps_offset:self.deps_offset + self.deps_length])
        mod_when, crc, build, num = struct.unpack_from("<4I", region, 0)
        entries = []
        p = 16
        for k in range(num):
            if p + 4 > len(region):
                entries.append({"error": "truncated", "rel_off": p})
                break
            ln = struct.unpack_from("<I", region, p)[0]
            if p + 4 + ln + 20 > len(region):
                entries.append({"error": "nameLen out of range", "rel_off": p})
                break
            name = region[p + 4:p + 4 + ln].split(b"\x00")[0].decode("latin-1")
            sig = region[p + 4 + ln:p + 4 + ln + 20]
            entries.append({
                "name": name,
                "name_len": ln,
                "rel_off": p,
                "file_off": self.deps_offset + p,
                "sha1": sig.hex(),
            })
            p += 4 + ln + 20
        return {
            "header": {"modWhen": "0x%08x" % mod_when, "crc": "0x%08x" % crc,
                       "dalvikBuild": "0x%08x" % build, "numDeps": num},
            "consumed_bytes": p,
            "declared_bytes": self.deps_length,
            "entries": entries,
        }

    # ---- opt chunks ----
    def opt_chunks(self):
        raw = self.raw
        names = {0x434C4B50: "CLKP (class lookup)",
                 0x524D4150: "RMAP (register maps)",
                 0x41454E44: "AEND (end)"}
        out = []
        p = 0
        while p + 8 <= self.opt_length:
            typ, size = struct.unpack_from("<II", raw, self.opt_offset + p)
            out.append({"type": "0x%08x" % typ,
                        "name": names.get(typ, "unknown"),
                        "size": size,
                        "file_off": self.opt_offset + p,
                        "rel_off": p})
            p += 8 + size
            p += (-p) % 8
            if typ == 0x41454E44:
                break
        return out

    # ---- code literal scan ----
    def find_const16_after_string(self, string_index):
        """Return the (file_off, value) of the first const/16 that directly
        follows a const-string loading string_index.

        const-string is format 21c, i.e. exactly two 16-bit code units, so the
        following instruction always starts 4 bytes later."""
        hits = []
        for ci in self.code_items():
            units = list(self.iter_insns(ci))
            for n, (k, off, unit) in enumerate(units):
                op = unit & 0xFF
                if op != 0x1A:
                    continue
                si = struct.unpack_from("<H", self.dex, off + 2)[0]
                if si != string_index:
                    continue
                if n + 2 >= len(units):
                    continue
                k2, off2, unit2 = units[n + 2]
                if (unit2 & 0xFF) != 0x13:
                    continue
                val = struct.unpack_from("<h", self.dex, off2 + 2)[0]
                hits.append({
                    "class": ci["class"], "sig": ci["sig"],
                    "code_off": ci["code_off"],
                    "insn_file_off": self.dex_offset + off2,
                    "literal_file_off": self.dex_offset + off2 + 2,
                    "value": val,
                })
        return hits


# --------------------------------------------------------------------------
# patching
# --------------------------------------------------------------------------


class Patch(object):
    """One equal-length replacement."""

    def __init__(self, kind, target, new_text, note=""):
        self.kind = kind
        self.target = target
        self.new_text = new_text
        self.note = note
        self.file_off = None
        self.old_bytes = None
        self.new_bytes = None

    def apply(self, buf):
        if self.old_bytes is None:
            raise RuntimeError("patch not located")
        if len(self.old_bytes) != len(self.new_bytes):
            raise ValueError("not equal length")
        buf[self.file_off:self.file_off + len(self.new_bytes)] = self.new_bytes


def locate_string_patch(od, old_text, new_text):
    hits = od.find_string(old_text, exact=True)
    if not hits:
        raise SystemExit("string not found in string pool: %r" % old_text)
    if len(hits) > 1:
        raise SystemExit("string %r is not unique (%d hits)" % (old_text, len(hits)))
    s = hits[0]
    p = Patch("string", old_text, new_text)
    p.file_off = s["chars_file_off"]
    p.old_bytes = s["raw"]
    p.new_bytes = new_text.encode("utf-8")
    p.string_index = s["index"]
    p.prefix_bytes = s["prefix_bytes"]
    p.utf16_len = s["utf16_len"]
    return p


def locate_index_patch(od, index, new_text):
    s = od.strings()[index]
    p = Patch("string-index", index, new_text)
    p.file_off = s["chars_file_off"]
    p.old_bytes = s["raw"]
    p.new_bytes = new_text.encode("utf-8")
    p.string_index = index
    p.prefix_bytes = s["prefix_bytes"]
    p.utf16_len = s["utf16_len"]
    return p


def locate_const16_patch(od, string_index, new_value):
    hits = od.find_const16_after_string(string_index)
    if not hits:
        raise SystemExit("no const/16 found after the target const-string")
    if len(hits) > 1:
        raise SystemExit("const/16 not unique (%d hits)" % len(hits))
    h = hits[0]
    p = Patch("const16", string_index, new_value)
    p.file_off = h["literal_file_off"]
    p.old_bytes = struct.pack("<h", h["value"])
    p.new_bytes = struct.pack("<h", new_value)
    p.const16 = h
    return p


def byte_search_all(buf, pattern):
    """Return every absolute file offset at which pattern occurs."""
    hits = []
    start = 0
    while True:
        i = buf.find(pattern, start)
        if i < 0:
            break
        hits.append(i)
        start = i + 1
    return hits


def locate_endpoint_patch(od, old_host, new_host):
    """Locate the endpoint host by a raw byte search of the whole file and
    build an equal-length patch for it.

    No offset is hardcoded: the pattern is searched for at run time and the
    hit offset is printed.
    """
    pat = old_host.encode("ascii")
    hits = byte_search_all(od.raw, pat)
    print("byte search %r in %s : %d hit(s) at offset(s) %s"
          % (pat, os.path.basename(od.path), len(hits),
             ", ".join(str(h) for h in hits) if hits else "-"))
    if not hits:
        raise SystemExit("host %r not found by byte search" % old_host)
    if len(hits) > 1:
        raise SystemExit("host %r is not unique (%d hits)" % (old_host, len(hits)))
    off = hits[0]
    if len(new_host) != len(old_host):
        raise SystemExit("host replacement must be equal length (%d -> %d)"
                         % (len(old_host), len(new_host)))
    p = Patch("endpoint", old_host, new_host)
    p.file_off = off
    p.old_bytes = pat
    p.new_bytes = new_host.encode("ascii")
    # remember the string-pool entry (used to locate the TCP port literal)
    ss = od.find_string(old_host, exact=True)
    p.string_index = ss[0]["index"] if ss else None
    p.prefix_bytes = ss[0]["prefix_bytes"] if ss else None
    p.prefix_file_off = off - ss[0]["prefix_bytes"] if ss else None
    return p


def locate_port_patch(od, host_string_index, new_port):
    """Patch the TCP port literal that is loaded right after the const-string
    that pushes the endpoint host (new Socket(host, port))."""
    hits = od.find_const16_after_string(host_string_index)
    print("const/16 scan after const-string #%d : %d hit(s), value(s) %s"
          % (host_string_index, len(hits),
             ", ".join(str(h["value"]) for h in hits) if hits else "-"))
    if not hits:
        raise SystemExit("no const/16 port literal found")
    if len(hits) > 1:
        raise SystemExit("port literal is not unique (%d hits)" % len(hits))
    h = hits[0]
    p = Patch("const16", host_string_index, new_port)
    p.file_off = h["literal_file_off"]
    p.old_bytes = struct.pack("<h", h["value"])
    p.new_bytes = struct.pack("<h", new_port)
    p.const16 = h
    return p


def apply_patches(od, patches, fix_signature=False):
    """Return a new bytearray with the patches applied and all checksums
    recomputed.  The input object is not modified."""
    buf = bytearray(od.raw)
    applied = []
    for p in patches:
        if len(p.old_bytes) != len(p.new_bytes):
            raise SystemExit(
                "replacement for %r is not equal length (%d -> %d); "
                "this tool only performs equal-length in-place patches"
                % (p.target, len(p.old_bytes), len(p.new_bytes)))
        p.apply(buf)
        applied.append(p)

    doff = od.dex_offset
    dlen = od.dex_length
    if fix_signature:
        sig = hashlib.sha1(bytes(buf[doff + 32:doff + dlen])).digest()
        buf[doff + 12:doff + 32] = sig
    adler = zlib.adler32(bytes(buf[doff + 12:doff + dlen])) & 0xFFFFFFFF
    struct.pack_into("<I", buf, doff + 8, adler)
    end = od.opt_offset + od.opt_length
    osum = zlib.adler32(bytes(buf[od.deps_offset:end])) & 0xFFFFFFFF
    struct.pack_into("<I", buf, 36, osum)
    return buf, applied


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def cmd_layout(args):
    od = Odex(args.odex)
    strings = od.strings()
    refs = od.const_string_refs()
    used = set(refs.keys())
    v = od.verify()
    layout = {
        "file": os.path.basename(args.odex),
        "file_size": len(od.raw),
        "sha1_file": hashlib.sha1(bytes(od.raw)).hexdigest(),
        "md5_file": hashlib.md5(bytes(od.raw)).hexdigest(),
        "odex_header": {
            "magic": od.magic.decode("latin-1"),
            "dexOffset": od.dex_offset,
            "dexLength": od.dex_length,
            "depsOffset": od.deps_offset,
            "depsLength": od.deps_length,
            "optOffset": od.opt_offset,
            "optLength": od.opt_length,
            "flags": od.flags,
            "checksum": "0x%08x" % od.odh_checksum,
            "checksum_file_offset": od.odh_checksum_off,
        },
        "dex_header": {
            "magic": od.dex_magic.decode("latin-1"),
            "file_size_field": od.dex_file_size,
            "header_size": od.dex_header_size,
            "endian_tag": "0x%08x" % od.endian_tag,
            "map_off": od.map_off,
            "string_ids_size": od.string_ids_size,
            "string_ids_off": od.string_ids_off,
            "type_ids_size": od.type_ids_size,
            "proto_ids_size": od.proto_ids_size,
            "field_ids_size": od.field_ids_size,
            "method_ids_size": od.method_ids_size,
            "class_defs_size": od.class_defs_size,
            "data_off": od.data_off,
            "data_size": od.data_size,
        },
        "dex_count": 1,
        "checksums": v,
        "checksum_algorithms": {
            "dex_checksum": {
                "offset_in_dex": 8,
                "file_offset": od.dex_offset + 8,
                "algorithm": "adler32(dex[12:dexLength])",
                "verified": v["dex_checksum_ok"],
            },
            "dex_signature": {
                "offset_in_dex": 12,
                "file_offset": od.dex_offset + 12,
                "algorithm": "sha1(dex[32:dexLength])",
                "verified": v["dex_signature_ok"],
                "note": ("AOSP 4.4 DexPrepare.cpp updateChecksum() rewrites the "
                         "adler32 only and explicitly leaves the SHA-1 signature "
                         "alone, so a stale signature inside an odex is expected."),
            },
            "odex_header_checksum": {
                "file_offset": 36,
                "algorithm": "adler32(file[depsOffset : optOffset+optLength])",
                "verified": v["odh_checksum_ok"],
                "note": ("covers deps+opt only; the embedded dex region is NOT "
                         "covered, so patching the dex does not change it."),
            },
            "deps_blob": {
                "file_offset": od.deps_offset,
                "length": od.deps_length,
                "contains_own_dex_checksum": False,
                "note": ("per entry: u4 nameLen, name[nameLen], 20-byte SHA-1 of a "
                         "BOOT CLASSPATH dex.  No checksum of this app's own dex."),
            },
        },
        "deps": od.deps(),
        "opt_chunks": od.opt_chunks(),
        "string_pool": {
            "count": len(strings),
            "referenced_by_const_string": len(used),
            "unreferenced": len(strings) - len(used),
        },
    }
    keys = {}
    want = ("ai.duoqin.com", "duoqin1221keapaw", "0000000000000000",
            "AES/CBC/PKCS5Padding", "AES", "http://",
            "http://service.duoqin.com/location/ip",
            "http://service.duoqin.com/resource/url?cp=",
            "http://service.duoqin.com/rest/loadMore?sid=",
            "http://service.duoqin.com/rest/track?did=",
            "XIAOAI_NLP")
    for s in strings:
        if s["text"] in want:
            keys[s["text"]] = {
                "string_index": s["index"],
                "data_file_off": s["data_file_off"],
                "chars_file_off": s["chars_file_off"],
                "byte_len": s["byte_len"],
                "prefix_bytes": s["prefix_bytes"],
                "referenced_by_const_string": s["index"] in used,
            }
    layout["key_strings"] = keys
    ai = [s for s in strings if s["text"] == "ai.duoqin.com"]
    if ai:
        ports = od.find_const16_after_string(ai[0]["index"])
        layout["socket_connect"] = {
            "host_string_index": ai[0]["index"],
            "host_chars_file_off": ai[0]["chars_file_off"],
            "port_literals": [
                {"value": h["value"],
                 "literal_file_off": h["literal_file_off"],
                 "insn_file_off": h["insn_file_off"],
                 "code_off": h["code_off"],
                 "class": h["class"],
                 "sig": h["sig"]} for h in ports],
        }
    txt = json.dumps(layout, indent=2, sort_keys=False)
    if args.json:
        with open(args.json, "w") as fh:
            fh.write(txt)
        sys.stderr.write("wrote %s\n" % args.json)
    else:
        print(txt)
    return 0


def cmd_strings(args):
    od = Odex(args.odex)
    ss = od.strings()
    if args.index is not None:
        print(json.dumps(ss[args.index], indent=2))
        return 0
    if args.find:
        n = 0
        for s in ss:
            if args.find in s["text"]:
                n += 1
                if n <= args.limit:
                    print("[%5d] chars_file_off=%-9d data_file_off=%-9d "
                          "prefix=%d utf16len=%d blen=%-4d %r"
                          % (s["index"], s["chars_file_off"], s["data_file_off"],
                             s["prefix_bytes"], s["utf16_len"], s["byte_len"],
                             s["text"]))
        sys.stderr.write("(%d matches)\n" % n)
        return 0
    for s in ss[:args.limit]:
        print("[%5d] chars_file_off=%-9d blen=%-4d %r"
              % (s["index"], s["chars_file_off"], s["byte_len"], s["text"]))
    return 0


def cmd_verify(args):
    od = Odex(args.odex)
    v = od.verify()
    print("file            : %s  (%d bytes)" % (args.odex, len(od.raw)))
    print("sha1(file)      : %s" % hashlib.sha1(bytes(od.raw)).hexdigest())
    print("dex checksum    : stored %s  calc %s  -> %s"
          % (v["dex_checksum_stored"], v["dex_checksum_calc"],
             "OK" if v["dex_checksum_ok"] else "MISMATCH"))
    print("dex signature   : stored %s" % v["dex_signature_stored"])
    print("                  calc   %s  -> %s"
          % (v["dex_signature_calc"],
             "OK" if v["dex_signature_ok"] else
             "STALE (expected: AOSP updateChecksum() leaves the SHA-1 alone)"))
    print("odex hdr cksum  : stored %s  calc %s  -> %s"
          % (v["odh_checksum_stored"], v["odh_checksum_calc"],
             "OK" if v["odh_checksum_ok"] else "MISMATCH"))
    return 0 if (v["dex_checksum_ok"] and v["odh_checksum_ok"]) else 1


def build_patches(od, args):
    patches = []
    for spec in getattr(args, "replace", None) or []:
        if "=" not in spec:
            raise SystemExit("--replace expects OLD=NEW, got %r" % spec)
        old, new = spec.split("=", 1)
        patches.append(locate_string_patch(od, old, new))
    for spec in getattr(args, "replace_index", None) or []:
        if "=" not in spec:
            raise SystemExit("--replace-index expects INDEX=NEW, got %r" % spec)
        idx, new = spec.split("=", 1)
        patches.append(locate_index_patch(od, int(idx), new))
    for spec in getattr(args, "replace_const16", None) or []:
        if "=" not in spec:
            raise SystemExit("--replace-const16 expects STRING_INDEX=VALUE, got %r" % spec)
        idx, val = spec.split("=", 1)
        patches.append(locate_const16_patch(od, int(idx), int(val)))
    ep = getattr(args, "endpoint", None)
    if ep:
        old_host = getattr(args, "old_host", None) or "ai.duoqin.com"
        p = locate_endpoint_patch(od, old_host, ep)
        patches.append(p)
        if getattr(args, "port", None) is not None and p.string_index is not None:
            patches.append(locate_port_patch(od, p.string_index, args.port))
    return patches


def describe_patch(p):
    if p.kind == "const16":
        return ("const/16 literal @file %d : %d -> %d"
                % (p.file_off,
                   struct.unpack("<h", p.old_bytes)[0],
                   struct.unpack("<h", p.new_bytes)[0]))
    return ("string %r @file %d : %r -> %r  (equal length %d bytes)"
            % (p.target, p.file_off, p.old_bytes.decode("latin-1"),
               p.new_bytes.decode("latin-1"), len(p.old_bytes)))


def cmd_plan(args):
    od = Odex(args.odex)
    patches = build_patches(od, args)
    print("=== dry run: %d replacement(s) ===" % len(patches))
    for p in patches:
        print("  " + describe_patch(p))
    buf, _ = apply_patches(od, patches, fix_signature=args.fix_signature)
    diff = [i for i in range(len(od.raw)) if od.raw[i] != buf[i]]
    print("bytes changed   : %d" % len(diff))
    print("length same     : %s" % (len(buf) == len(od.raw)))
    v = od.verify(buf)
    print("after checksums :")
    for k in ("dex_checksum_stored", "dex_checksum_calc", "dex_checksum_ok",
              "dex_signature_stored", "dex_signature_calc", "dex_signature_ok",
              "odh_checksum_stored", "odh_checksum_calc", "odh_checksum_ok"):
        print("   %-22s %s" % (k, v[k]))
    print("(no file written -- dry run)")
    return 0


def cmd_apply(args):
    od = Odex(args.odex)
    out = os.path.abspath(args.out)
    if out == os.path.abspath(args.odex):
        raise SystemExit("refusing to overwrite the input file")
    patches = build_patches(od, args)
    buf, _ = apply_patches(od, patches, fix_signature=args.fix_signature)
    print("=== apply ===")
    for p in patches:
        print("  " + describe_patch(p))
    diff = [i for i in range(len(od.raw)) if od.raw[i] != buf[i]]
    print("bytes changed   : %d" % len(diff))
    print("length same     : %s" % (len(buf) == len(od.raw)))
    v = od.verify(buf)
    print("dex checksum    : stored %s calc %s -> %s"
          % (v["dex_checksum_stored"], v["dex_checksum_calc"],
             "OK" if v["dex_checksum_ok"] else "MISMATCH"))
    print("dex signature   : %s" % ("OK" if v["dex_signature_ok"]
                                     else "STALE (AOSP leaves it alone)"))
    print("odex hdr cksum  : stored %s calc %s -> %s"
          % (v["odh_checksum_stored"], v["odh_checksum_calc"],
             "OK" if v["odh_checksum_ok"] else "MISMATCH"))
    if not args.write:
        print("(dry run -- pass --write to write %s)" % out)
        return 0
    with open(out, "wb") as fh:
        fh.write(bytes(buf))
    print("wrote %s (%d bytes)" % (out, len(buf)))
    return 0


def cmd_selftest(args):
    """Closed-loop proof of the checksum chain.

    step 1  verify the ORIGINAL file: every checksum must recompute to its
            stored value (except the dex SHA-1, which AOSP deliberately leaves
            stale).
    step 2  apply a harmless equal-length replacement to a string that no
            const-string instruction references.
    step 3  recompute all checksums and write XiaoAi.patched.test.odex.
    step 4  re-open the written file and verify everything again.
    """
    od = Odex(args.odex)
    out = os.path.abspath(args.out)
    if out == os.path.abspath(args.odex):
        raise SystemExit("refusing to overwrite the input file")

    print("=" * 72)
    print("STEP 1  verify the ORIGINAL file (proves the algorithms are right)")
    print("=" * 72)
    v0 = od.verify()
    print("  file size            : %d" % len(od.raw))
    print("  sha1(file)           : %s" % hashlib.sha1(bytes(od.raw)).hexdigest())
    print("  dex  checksum  @%d   : stored %s calc %s  -> %s"
          % (od.dex_offset + 8, v0["dex_checksum_stored"], v0["dex_checksum_calc"],
             "MATCH" if v0["dex_checksum_ok"] else "MISMATCH"))
    print("  dex  signature @%d   : stored %s" % (od.dex_offset + 12,
                                                   v0["dex_signature_stored"]))
    print("                        calc   %s  -> %s"
          % (v0["dex_signature_calc"],
             "MATCH" if v0["dex_signature_ok"] else
             "STALE (AOSP 4.4 updateChecksum() leaves the SHA-1 alone)"))
    print("  odex hdr cksum @36   : stored %s calc %s  -> %s"
          % (v0["odh_checksum_stored"], v0["odh_checksum_calc"],
             "MATCH" if v0["odh_checksum_ok"] else "MISMATCH"))
    if not (v0["dex_checksum_ok"] and v0["odh_checksum_ok"]):
        print("  FAIL: the algorithms do not reproduce the stored values")
        return 1

    print("")
    print("=" * 72)
    print("STEP 2  pick a harmless equal-length target (unreferenced string)")
    print("=" * 72)
    refs = od.const_string_refs()
    used = set(refs.keys())
    ss = od.strings()
    victim = None
    for s in ss:
        if s["index"] in used:
            continue
        if s["byte_len"] < 8 or s["byte_len"] > 60:
            continue
        if not all(32 <= c < 127 for c in s["raw"]):
            continue
        victim = s
        break
    if victim is None:
        print("  FAIL: no unreferenced ASCII string found")
        return 1
    old = victim["text"]
    new = old[:-1] + ("Z" if old[-1] != "Z" else "Y")
    print("  victim string index  : %d" % victim["index"])
    print("  victim chars file off: %d" % victim["chars_file_off"])
    print("  referenced by code?  : no (safe to mutate)")
    print("  old                  : %r" % old)
    print("  new                  : %r" % new)
    print("  equal length         : %s (%d bytes)"
          % (len(old.encode("utf-8")) == len(new.encode("utf-8")), victim["byte_len"]))

    p = locate_index_patch(od, victim["index"], new)
    buf, _applied = apply_patches(od, [p], fix_signature=args.fix_signature)

    print("")
    print("=" * 72)
    print("STEP 3  recompute checksums")
    print("=" * 72)
    v1 = od.verify(buf)
    print("  dex  checksum  @%d   : new %s  (written into the file)"
          % (od.dex_offset + 8, v1["dex_checksum_calc"]))
    print("  dex  signature @%d   : %s" % (od.dex_offset + 12,
                                           "recomputed" if args.fix_signature
                                           else "left as-is (AOSP behaviour)"))
    print("  odex hdr cksum @36   : new %s  (written into the file)"
          % v1["odh_checksum_calc"])
    print("  note: the odex header checksum covers deps+opt only, so patching")
    print("        the embedded dex leaves it numerically unchanged.")

    diff = [i for i in range(len(od.raw)) if od.raw[i] != buf[i]]
    print("")
    print("  bytes changed        : %d" % len(diff))
    print("  changed offsets      : %s" % diff[:32])
    print("  length same          : %s (%d vs %d)"
          % (len(buf) == len(od.raw), len(buf), len(od.raw)))

    if args.no_write:
        print("")
        print("(--no-write: nothing written)")
        return 0

    with open(out, "wb") as fh:
        fh.write(bytes(buf))
    print("  wrote                : %s (%d bytes)" % (out, len(buf)))

    print("")
    print("=" * 72)
    print("STEP 4  re-open the written file and verify everything again")
    print("=" * 72)
    od2 = Odex(out)
    v2 = od2.verify()
    print("  file size            : %d  (same as original: %s)"
          % (len(od2.raw), len(od2.raw) == len(od.raw)))
    print("  dex  checksum        : stored %s calc %s -> %s"
          % (v2["dex_checksum_stored"], v2["dex_checksum_calc"],
             "MATCH" if v2["dex_checksum_ok"] else "MISMATCH"))
    print("  odex hdr cksum       : stored %s calc %s -> %s"
          % (v2["odh_checksum_stored"], v2["odh_checksum_calc"],
             "MATCH" if v2["odh_checksum_ok"] else "MISMATCH"))
    ok_ck = v2["dex_checksum_ok"] and v2["odh_checksum_ok"]
    s2 = od2.strings()[victim["index"]]
    print("  patched string back  : %r (expected %r) -> %s"
          % (s2["text"], new, "OK" if s2["text"] == new else "FAIL"))
    print("  string count same    : %s (%d)"
          % (len(od2.strings()) == len(ss), len(od2.strings())))
    print("  string offsets same  : %s"
          % all(a["data_off"] == b["data_off"]
                for a, b in zip(od.strings(), od2.strings())))
    print("  uleb prefix intact   : %s (%d byte(s), utf16 len %d)"
          % (s2["prefix_bytes"] == victim["prefix_bytes"],
             s2["prefix_bytes"], s2["utf16_len"]))

    # ---- STEP 5: the real thing -- patch the endpoint host --------------
    print("")
    print("=" * 72)
    print("STEP 5  real replacement: endpoint host (byte-search located)")
    print("=" * 72)
    ep_out = os.path.abspath(args.endpoint_out)
    if ep_out == os.path.abspath(args.odex):
        raise SystemExit("refusing to overwrite the input file")
    patches = [locate_endpoint_patch(od, args.old_host, args.endpoint)]
    if args.port is not None and patches[0].string_index is not None:
        patches.append(locate_port_patch(od, patches[0].string_index, args.port))
    for p in patches:
        print("  " + describe_patch(p))
    ebuf, _eapplied = apply_patches(od, patches, fix_signature=args.fix_signature)

    ediff = [i for i in range(len(od.raw)) if od.raw[i] != ebuf[i]]
    segments = []
    for off in ediff:
        if segments and off == segments[-1][1] + 1:
            segments[-1][1] = off
        else:
            segments.append([off, off])
    print("  changed segments     : %d" % len(segments))
    for a, b in segments:
        print("      file %d .. %d  (%d bytes)  %r -> %r"
              % (a, b, b - a + 1,
                 bytes(od.raw[a:b + 1]).decode("latin-1"),
                 bytes(ebuf[a:b + 1]).decode("latin-1")))
    print("  changed bytes total  : %d" % len(ediff))
    print("  length same          : %s (%d vs %d)"
          % (len(ebuf) == len(od.raw), len(ebuf), len(od.raw)))
    ev = od.verify(ebuf)
    print("  new dex checksum     : 0x%08x  (written @%d)"
          % (int(ev["dex_checksum_calc"], 16), od.dex_offset + 8))
    print("  new odex hdr cksum   : %s  (written @36)"
          % ev["odh_checksum_calc"])
    print("  new dex signature    : %s"
          % ("recomputed (--fix-signature)" if args.fix_signature
             else "unchanged (AOSP leaves the SHA-1 alone)"))

    if not args.no_write:
        with open(ep_out, "wb") as fh:
            fh.write(bytes(ebuf))
        print("  wrote                : %s (%d bytes)" % (ep_out, len(ebuf)))
        od3 = Odex(ep_out)
        ev2 = od3.verify()
        print("  re-open verify       : dex checksum %s | odex checksum %s | len %d"
              % ("MATCH" if ev2["dex_checksum_ok"] else "MISMATCH",
                 "MATCH" if ev2["odh_checksum_ok"] else "MISMATCH",
                 len(od3.raw)))
        hits = od3.find_string(args.endpoint, exact=True)
        print("  endpoint string back : %r  (string index %s) -> %s"
              % (args.endpoint,
                 hits[0]["index"] if hits else "?",
                 "OK" if hits else "FAIL"))
        print("  uleb prefix still ok : %s"
              % (hits[0]["prefix_bytes"] == patches[0].prefix_bytes
                 if hasattr(patches[0], "prefix_bytes") and hits else "FAIL"))
        print("  bytes at host offset : %r"
              % bytes(od3.raw[patches[0].file_off:
                              patches[0].file_off + len(patches[0].new_bytes)])
              .decode("latin-1"))
        ok_ep = (ev2["dex_checksum_ok"] and ev2["odh_checksum_ok"] and hits
                 and len(od3.raw) == len(od.raw))
    else:
        ok_ep = True
        print("  (--no-write: nothing written)")

    print("")
    all_ok = ok_ck and s2["text"] == new and ok_ep
    print("SELFTEST %s" % ("PASSED" if all_ok else "FAILED"))
    return 0 if all_ok else 1


def main(argv):
    ap = argparse.ArgumentParser(description="offline odex patcher for XiaoAi")
    ap.add_argument("--odex", default=DEFAULT_ODEX,
                    help="input odex (never modified)")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("layout")
    p.add_argument("--json", help="write the layout JSON here")
    p.set_defaults(func=cmd_layout)

    p = sub.add_parser("strings")
    p.add_argument("--find")
    p.add_argument("--index", type=int)
    p.add_argument("--limit", type=int, default=80)
    p.set_defaults(func=cmd_strings)

    p = sub.add_parser("verify")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("plan")
    p.add_argument("--replace", action="append", help="OLD=NEW (string pool)")
    p.add_argument("--replace-index", action="append", help="INDEX=NEW")
    p.add_argument("--replace-const16", action="append", help="STRING_INDEX=VALUE")
    p.add_argument("--endpoint", help="new endpoint host, equal length to --old-host")
    p.add_argument("--old-host", default="ai.duoqin.com",
                   help="host to byte-search for (default: ai.duoqin.com)")
    p.add_argument("--port", type=int,
                   help="also patch the TCP port literal loaded after the host")
    p.add_argument("--fix-signature", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("apply")
    p.add_argument("--replace", action="append", help="OLD=NEW (string pool)")
    p.add_argument("--replace-index", action="append", help="INDEX=NEW")
    p.add_argument("--replace-const16", action="append", help="STRING_INDEX=VALUE")
    p.add_argument("--endpoint", help="new endpoint host, equal length to --old-host")
    p.add_argument("--old-host", default="ai.duoqin.com",
                   help="host to byte-search for (default: ai.duoqin.com)")
    p.add_argument("--port", type=int,
                   help="also patch the TCP port literal loaded after the host")
    p.add_argument("--fix-signature", action="store_true")
    p.add_argument("--out", default=os.path.join(HERE, "XiaoAi.patched.odex"))
    p.add_argument("--write", action="store_true",
                   help="actually write the output file (default: dry run)")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("selftest")
    p.add_argument("--out", default=os.path.join(HERE, "XiaoAi.patched.test.odex"))
    p.add_argument("--endpoint-out",
                   default=os.path.join(HERE, "XiaoAi.patched.endpoint.odex"))
    p.add_argument("--endpoint", default="192.168.0.xxx")
    p.add_argument("--old-host", default="ai.duoqin.com")
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--no-write", action="store_true")
    p.add_argument("--fix-signature", action="store_true")
    p.set_defaults(func=cmd_selftest)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
