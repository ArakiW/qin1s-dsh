# -*- coding: utf-8 -*-
import sys, os, struct, zlib, hashlib, json
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, mutf8_decode, uleb128

ODX = os.path.join(HERE, "XiaoAi.odex")
raw = open(ODX, "rb").read()
d = Dex(raw, ODX)
print("file len", len(raw))
odh = d.odh
doff = odh["dexOffset"]; dlen = odh["dexLength"]
depsoff = odh["depsOffset"]; depslen = odh["depsLength"]
optoff = odh["optOffset"]; optlen = odh["optLength"]
osum = odh["checksum"]
print("odh", odh)

print()
print("=== A. odex header checksum formula hunt ===")
cands = [
    ("adler32[depsOff .. optOff+optLen]", zlib.adler32(raw[depsoff:optoff+optlen]) & 0xffffffff),
    ("adler32[depsOff .. EOF]", zlib.adler32(raw[depsoff:]) & 0xffffffff),
    ("adler32[dexOff .. EOF]", zlib.adler32(raw[doff:]) & 0xffffffff),
    ("adler32[0 .. EOF]", zlib.adler32(raw) & 0xffffffff),
    ("adler32[optOff .. EOF]", zlib.adler32(raw[optoff:]) & 0xffffffff),
    ("adler32[dexOff .. dexOff+dexLen]", zlib.adler32(raw[doff:doff+dlen]) & 0xffffffff),
    ("adler32[36 .. EOF]", zlib.adler32(raw[36:]) & 0xffffffff),
    ("adler32[40 .. EOF]", zlib.adler32(raw[40:]) & 0xffffffff),
    ("crc32[depsOff .. optOff+optLen]", zlib.crc32(raw[depsoff:optoff+optlen]) & 0xffffffff),
]
for nm, v in cands:
    print("   %-42s = 0x%08x %s" % (nm, v, "  <== MATCH" if v == osum else ""))
print("   stored osum                                 = 0x%08x" % osum)

print()
print("=== B. deps blob raw ===")
dep = raw[depsoff:depsoff+depslen]
print("   len", len(dep))
for i in range(0, min(len(dep), 64), 16):
    ch = dep[i:i+16]
    print("   +%04d %-47s |%s|" % (i, " ".join("%02x" % c for c in ch),
          "".join(chr(c) if 32 <= c < 127 else "." for c in ch)))
print("   header u4: " + " ".join("%08x" % v for v in struct.unpack_from("<4I", dep, 0)))

print()
print("=== C. dex embedded header fields ===")
b = d.b
print("   dex file_size field  = %d   actual dex region len = %d" % (d.file_size, dlen))
print("   dex adler32 stored  = 0x%08x  calc adler32(b[12:]) = 0x%08x" % (d.checksum, zlib.adler32(b[12:]) & 0xffffffff))
print("   dex sha1 stored      = %s" % d.signature.hex())
print("   dex sha1 calc(b[32:])= %s" % hashlib.sha1(b[32:]).hexdigest())
print("   dex sha1 calc(b[12:])= %s" % hashlib.sha1(b[12:]).hexdigest())
print("   dex sha1 calc(b[0:]) = %s" % hashlib.sha1(b[0:]).hexdigest())
print("   dex sha1 calc(b[8:])  = %s" % hashlib.sha1(b[8:]).hexdigest())

print()
print("=== D. whole-file digest ===")
print("   sha1(file)  =", hashlib.sha1(raw).hexdigest())
print("   md5(file)   =", hashlib.md5(raw).hexdigest())
print("   crc32(file) = 0x%08x" % (zlib.crc32(raw) & 0xffffffff))
