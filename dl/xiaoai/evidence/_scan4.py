# -*- coding: utf-8 -*-
import sys, os, struct, zlib, hashlib, json, re, time
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, mutf8_decode, uleb128

ODX = os.path.join(HERE, "XiaoAi.odex")
raw = open(ODX, "rb").read()
d = Dex(raw, ODX)
b = d.b
doff = d.odh["dexOffset"]

strs = []
for i in range(d.string_ids_size):
    try:
        off = struct.unpack_from("<I", b, d.string_ids_off + i * 4)[0]
        ulen, p = uleb128(b, off)
        e = b.index(b"\x00", p)
        bs = b[p:e]
        s = mutf8_decode(bs)
        strs.append({"idx": i, "data_off": off, "data_file_off": doff + off,
                     "chars_off": p, "chars_file_off": doff + p,
                     "ulen": ulen, "blen": len(bs), "s": s,
                     "raw": bs.decode("latin-1")})
    except Exception as ex:
        strs.append({"idx": i, "err": str(ex)})

with open(os.path.join(HERE, "_all_strings.tsv"), "w", encoding="utf-8", errors="replace") as f:
    for x in strs:
        if "err" in x:
            continue
        f.write("%d\t%d\t%d\t%d\t%d\t%s\n" % (x["idx"], x["chars_file_off"],
                x["blen"], x["ulen"], x["data_off"], x["s"].replace("\t", " ")))
print("wrote _all_strings.tsv")

KEYS = ["ai.duoqin.com", "duoqin1221keapaw", "http://", "service.duoqin.com"]
print()
print("=== xref scan (this takes a while) ===")
t0 = time.time()
ref = d.xref()
print("   xref done in %.1fs" % (time.time() - t0))
live = ref["string"]

# map string idx -> methods that reference it
print()
print("=== which methods reference the key strings? ===")
hits = {}
for cd in d.class_defs():
    data = d._class_data(cd["class_data_off"])
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            if not m["code_off"]:
                continue
            ci = d.code_item(m["code_off"])
            ins = ci["insns"]
            i = 0
            while i < len(ins):
                unit = ins[i]
                op = unit & 0xFF
                if unit in (0x0100, 0x0200, 0x0300):
                    i += d._payload_size(ins, i, unit); continue
                if op == 0x1a:
                    si = ins[i+1]
                    if si < len(strs) and strs[si]["s"] in KEYS:
                        hits.setdefault(strs[si]["s"], []).append(
                            (d.type(cd["class_idx"]), d.method(m["method_idx"])["sig"], m["code_off"]))
                elif op == 0x1b:
                    si = ins[i+1] | (ins[i+2] << 16)
                    if si < len(strs) and strs[si]["s"] in KEYS:
                        hits.setdefault(strs[si]["s"], []).append(
                            (d.type(cd["class_idx"]), d.method(m["method_idx"])["sig"], m["code_off"]))
                info = __import__("dexparse").OPCODES.get(op)
                sz = __import__("dexparse").FORMAT_SIZE.get(info[1], 1) if info else 1
                i += sz
for k in KEYS:
    lst = hits.get(k, [])
    print()
    print("  --- %r : %d referencing methods ---" % (k, len(lst)))
    for cls, sig, co in lst[:40]:
        print("      %-52s %s   code@dex %d" % (cls, sig, co))
    if len(lst) > 40:
        print("      ... %d more" % (len(lst)-40))

# dump full method list of com/duoqin/xiaoai
print()
print("=== all methods of com.duoqin.xiaoai classes ===")
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if not cn.startswith("Lcom/duoqin/xiaoai/"):
        continue
    data = d._class_data(cd["class_data_off"])
    print("  %s" % cn)
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            print("      [%s] %s" % (key[:5], d.method(m["method_idx"])["sig"]))
