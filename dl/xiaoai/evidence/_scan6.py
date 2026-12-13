# -*- coding: utf-8 -*-
import sys, os, struct, time
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
import dexparse
from dexparse import Dex, mutf8_decode, uleb128

ODX = os.path.join(HERE, "XiaoAi.odex")
raw = open(ODX, "rb").read()
d = Dex(raw, ODX)
b = d.b

# string table
S = []
for i in range(d.string_ids_size):
    off = struct.unpack_from("<I", b, d.string_ids_off + i * 4)[0]
    ulen, p = uleb128(b, off)
    e = b.index(b"\x00", p)
    S.append(mutf8_decode(b[p:e]))

out = open(os.path.join(HERE, "_conststring_xref.tsv"), "w", encoding="utf-8", errors="replace")
t0 = time.time()
nref = 0
for cd in d.class_defs():
    cname = d.type(cd["class_idx"])
    data = d._class_data(cd["class_data_off"])
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            if not m["code_off"]:
                continue
            ci = d.code_item(m["code_off"])
            ins = ci["insns"]
            sig = d.method(m["method_idx"])["sig"]
            i = 0
            while i < len(ins):
                unit = ins[i]
                if unit in (0x0100, 0x0200, 0x0300):
                    i += d._payload_size(ins, i, unit); continue
                op = unit & 0xFF
                si = -1
                if op == 0x1a:
                    si = ins[i+1]
                elif op == 0x1b:
                    si = ins[i+1] | (ins[i+2] << 16)
                if si >= 0 and si < len(S):
                    out.write("%d\t%s\t%s\t%s\t%d\t%d\n" % (si, S[si].replace("\t"," "), cname, sig.replace("\t"," "), m["code_off"], ci["insns_off"] + i*2))
                    nref += 1
                info = dexparse.OPCODES.get(op)
                sz = dexparse.FORMAT_SIZE.get(info[1], 1) if info else 1
                i += sz
out.close()
print("const-string refs written: %d  (%.1fs)" % (nref, time.time()-t0))
