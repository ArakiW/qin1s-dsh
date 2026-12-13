# -*- coding: utf-8 -*-
import sys, os, struct
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
import dexparse
from dexparse import Dex

raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")

TARGET_SIGS = [
    "Ly;->a([B)[B",
    "Ly;->a()Ljavax/crypto/spec/SecretKeySpec;",
    "Lt;->a(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)[B",
    "Lm;->a(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;",
    "Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;->a(Ljava/lang/String;Ljava/lang/String;Lorg/json/JSONObject;Ljava/lang/String;)V",
    "Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;->i(Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;)Ljava/io/OutputStream;",
    "Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;->h(Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;)Ljava/io/InputStream;",
]
target_ids = set()
for i in range(d.method_ids_size):
    sig = d.method(i)["sig"]
    if sig in TARGET_SIGS:
        target_ids.add(i)
        print("method_id %-6d %s" % (i, sig))

callers = {i: [] for i in target_ids}
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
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
                idx = -1
                if op in (0x6e,0x6f,0x70,0x71,0x72):
                    idx = ins[i+1]
                elif op in (0x74,0x75,0x76,0x77,0x78):
                    idx = ins[i+1]
                if idx in callers:
                    callers[idx].append((cn, sig, m["code_off"]))
                info = dexparse.OPCODES.get(op)
                sz = dexparse.FORMAT_SIZE.get(info[1], 1) if info else 1
                i += sz
print()
for i in sorted(callers):
    print("=== method_id %d : %s ===" % (i, d.method(i)["sig"]))
    for cn, sig, co in callers[i]:
        print("     caller code@%-9d %-46s %s" % (co, cn, sig))
    print()
