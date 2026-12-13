# -*- coding: utf-8 -*-
import sys, os, struct, json
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, mutf8_decode

ODX = os.path.join(HERE, "XiaoAi.odex")
raw = open(ODX, "rb").read()
d = Dex(raw, ODX)

TARGETS = [
    "Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;",
    "Ly;",
]
out = open(os.path.join(HERE, "_disasm_xiaoai.txt"), "w", encoding="utf-8", errors="replace")
n = 0
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if cn not in TARGETS:
        continue
    data = d._class_data(cd["class_data_off"])
    out.write("\n########## CLASS %s ##########\n" % cn)
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            sig = d.method(m["method_idx"])["sig"]
            if not m["code_off"]:
                out.write("\n--- %s  (no code)\n" % sig)
                continue
            ci, lines = d.disasm(m["code_off"])
            out.write("\n--- %s   code_item@dex %d  insns_off@dex %d  size %d units\n" %
                      (sig, ci["offset"], ci["insns_off"], ci["insns_size"]))
            for (cu, dodex, dofile, cuhex, rawb, text) in lines:
                out.write("  %s  dex %7d file %7d  %-22s %s\n" % (cuhex, dodex, dofile, rawb, text))
            n += 1
out.close()
print("dumped %d methods to _disasm_xiaoai.txt" % n)
