# -*- coding: utf-8 -*-
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex
raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if cn != "Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;":
        continue
    data = d._class_data(cd["class_data_off"])
    for key in ("direct_methods", "virtual_methods"):
        for m in data[key]:
            sig = d.method(m["method_idx"])["sig"]
            print("  %-9d %-9s %s" % (m["code_off"], key[:5], sig))
    break
