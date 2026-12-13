# -*- coding: utf-8 -*-
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex
raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")
fo = open(os.path.join(HERE, "_dis_send.txt"), "w", encoding="utf-8", errors="replace")
WANT = {1229528, 1229968, 1230464}
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if cn != "Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;":
        continue
    data = d._class_data(cd["class_data_off"])
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            if m["code_off"] not in WANT:
                continue
            sig = d.method(m["method_idx"])["sig"]
            fo.write("########## %s   code@dex %d ##########\n" % (sig, m["code_off"]))
            ci, lines = d.disasm(m["code_off"])
            for (cu, dodex, dofile, cuhex, rawb, text) in lines:
                fo.write("  %s dex %7d file %7d  %-22s %s\n" % (cuhex, dodex, dofile, rawb, text))
    break
fo.close()
print("ok")
