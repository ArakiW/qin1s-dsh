# -*- coding: utf-8 -*-
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex
raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")
fo = open(os.path.join(HERE, "_dis_lt.txt"), "w", encoding="utf-8", errors="replace")
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if cn not in ("Lt;", "Lu;"):
        continue
    data = d._class_data(cd["class_data_off"])
    fo.write("######## CLASS %s ########\n" % cn)
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            sig = d.method(m["method_idx"])["sig"]
            if not m["code_off"]:
                fo.write("--- %s (no code)\n" % sig)
                continue
            fo.write("--- %s   code@dex %d\n" % (sig, m["code_off"]))
            ci, lines = d.disasm(m["code_off"])
            for (cu, dodex, dofile, cuhex, rawb, text) in lines:
                fo.write("  %s dex %7d file %7d  %-22s %s\n" % (cuhex, dodex, dofile, rawb, text))
    break
fo.close()
print("ok")
