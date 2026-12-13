# -*- coding: utf-8 -*-
import sys, os, struct
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
import dexparse
from dexparse import Dex, mutf8_decode, uleb128

raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")
b = d.b
S = []
for i in range(d.string_ids_size):
    off = struct.unpack_from("<I", b, d.string_ids_off + i * 4)[0]
    ulen, p = uleb128(b, off)
    e = b.index(b"\x00", p)
    S.append(mutf8_decode(b[p:e]))

names = set(sys.argv[1:])
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if cn not in names:
        continue
    data = d._class_data(cd["class_data_off"])
    print("################ %s ################" % cn)
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            if not m["code_off"]:
                continue
            sig = d.method(m["method_idx"])["sig"]
            ci = d.code_item(m["code_off"])
            ins = ci["insns"]
            got = []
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
                    got.append(S[si])
                info = dexparse.OPCODES.get(op)
                sz = dexparse.FORMAT_SIZE.get(info[1], 1) if info else 1
                i += sz
            print("  %s  (code@%d)" % (sig, m["code_off"]))
            if got:
                print("      %s" % got)
    print()
