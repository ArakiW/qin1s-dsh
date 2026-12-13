# -*- coding: utf-8 -*-
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, mutf8_decode, uleb128

ODX = os.path.join(HERE, "XiaoAi.odex")
raw = open(ODX, "rb").read()
d = Dex(raw, ODX)
b = d.b

S = []
for i in range(d.string_ids_size):
    off = struct.unpack_from("<I", b, d.string_ids_off + i * 4)[0]
    ulen, p = uleb128(b, off)
    e = b.index(b"\x00", p)
    S.append(mutf8_decode(b[p:e]))

def is_app(cls):
    return cls.startswith("Lcom/duoqin/") or (cls.startswith("L") and cls.count("/") == 0)

# app code classes -> methods
appclasses = {}
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if is_app(cn):
        appclasses.setdefault(cn, []).append(cd)

out = open(os.path.join(HERE, "_app_strings.txt"), "w", encoding="utf-8", errors="replace")
seen = {}
for cn, cds in appclasses.items():
    for cd in cds:
        data = d._class_data(cd["class_data_off"])
        for key in ("direct_methods", "virtual_methods"):
            for m in data[key]:
                if not m["code_off"]: continue
                ci = d.code_item(m["code_off"])
                ins = ci["insns"]
                i = 0
                while i < len(ins):
                    unit = ins[i]
                    if unit in (0x0100, 0x0200, 0x0300):
                        i += d._payload_size(ins, i, unit); continue
                    op = unit & 0xFF
                    si = -1
                    if op == 0x1a: si = ins[i+1]
                    elif op == 0x1b: si = ins[i+1] | (ins[i+2] << 16)
                    if 0 <= si < len(S):
                        v = S[si]
                        seen.setdefault(v, []).append((cn, d.method(m["method_idx"])["sig"], m["code_off"]))
                    import dexparse
                    info = dexparse.OPCODES.get(op)
                    sz = dexparse.FORMAT_SIZE.get(info[1], 1) if info else 1
                    i += sz
out.write("=== unique const-strings referenced by app code (%d) ===\n" % len(seen))
for v in sorted(seen):
    out.write("%r\n" % v)
out.close()
print("app strings:", len(seen))

# dump disasm of methods of interest
INTEREST = ["ai.duoqin.com", "XIAOAI_NLP", "duoqin1221keapaw", "0000000000000000",
            "AES/CBC/PKCS5Padding", "application/octet-stream", "&deviceType=C6"]
meth = {}
for v, lst in seen.items():
    if v in INTEREST:
        for (cn, sig, co) in lst:
            meth[(cn, sig, co)] = v

fo = open(os.path.join(HERE, "_disasm_key.txt"), "w", encoding="utf-8", errors="replace")
for (cn, sig, co), v in sorted(meth.items(), key=lambda x: x[0][2]):
    fo.write("\n########## %s   (const-string %r)   code@dex %d ##########\n" % (sig, v, co))
    ci, lines = d.disasm(co)
    for (cu, dodex, dofile, cuhex, rawb, text) in lines:
        fo.write("  %s dex %7d file %7d  %-22s %s\n" % (cuhex, dodex, dofile, rawb, text))
fo.close()
print("wrote _disasm_key.txt for %d methods" % len(meth))
for k in sorted(meth, key=lambda x: x[2]):
    print("   code@%-9d %s" % (k[2], k[1]))
