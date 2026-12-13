# -*- coding: utf-8 -*-
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, mutf8_decode, uleb128

raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")
b = d.b

print("=== raw bytes around 2354755 ===")
for i in range(2354744, 2354776):
    c = raw[i]
    print("  file %7d  0x%06x  %02x  %r" % (i, i, c, chr(c) if 32 <= c < 127 else "."))

print()
print("=== TSV lines 12534..12540 ===")
lines = open(os.path.join(HERE, "_all_strings.tsv"), encoding="utf-8", errors="replace").read().split("\n")
for n in range(12533, 12540):
    if n < len(lines):
        print("  line %d: %r" % (n + 1, lines[n][:130]))

print()
print("=== string_ids entries pointing at dex offset 2354690..2354740 ===")
rows = []
for i in range(d.string_ids_size):
    off = struct.unpack_from("<I", b, d.string_ids_off + i * 4)[0]
    if 2354690 <= off <= 2354740:
        ulen, p = uleb128(b, off)
        e = b.index(b"\x00", p)
        rows.append((i, d.dex_offset + off, b[off:p].hex(" "), ulen, e - p,
                     mutf8_decode(b[p:e]), d.dex_offset + e))
for i, foff, pref, ulen, alen, txt, nfoff in rows:
    print("  idx %5d  data_item file_off %d  prefix[%s] uleb=%d  actual=%d  NUL@%d"
          % (i, foff, pref, ulen, alen, nfoff))
    print("        text %r" % txt)
