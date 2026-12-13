# -*- coding: utf-8 -*-
import sys, os, struct
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, uleb128

raw = open(os.path.join(HERE, "XiaoAi.odex"), "rb").read()
d = Dex(raw, "XiaoAi.odex")
b = d.b

def read_encoded_value(b, p):
    arg = p
    val = 0
    shift = 0
    while True:
        c = b[arg]; arg += 1
        val |= (c & 0x7f) << shift
        if not (c & 0x80): break
        shift += 7
    vtype = b[arg]; arg += 1
    if vtype == 0x1e:      # NULL
        return None, arg
    if vtype == 0x1f:      # BOOLEAN
        return bool(val & 1), arg
    if vtype in (0x00,):   # BYTE
        return (val if val < 128 else val - 256), arg
    if vtype == 0x02:      # SHORT
        return (val if val < 0x8000 else val - 0x10000), arg
    if vtype == 0x04:      # INT
        return val, arg
    if vtype == 0x06:      # LONG
        return val, arg
    if vtype == 0x17:      # STRING
        return "string#%d" % val, arg
    if vtype == 0x18:      # TYPE
        return "type#%d" % val, arg
    if vtype == 0x1c:      # ARRAY
        n, arg = uleb128(b, arg)
        out = []
        for _ in range(n):
            v, arg = read_encoded_value(b, arg)
            out.append(v)
        return out, arg
    return "<vt 0x%02x>" % vtype, arg

TARGETS = set(sys.argv[1:] or ["Lu;"])
for cd in d.class_defs():
    cn = d.type(cd["class_idx"])
    if cn not in TARGETS:
        continue
    data = d._class_data(cd["class_data_off"])
    print("=== %s  static_values_off=%d ===" % (cn, cd["static_values_off"]))
    names = []
    for sf in data["static_fields"]:
        names.append(d.field(sf["field_idx"])["sig"])
    if not cd["static_values_off"]:
        print("   (no static values)")
        continue
    p = cd["static_values_off"]
    n, p = uleb128(b, p)
    print("   encoded_array size = %d" % n)
    vals = []
    for _ in range(n):
        v, p = read_encoded_value(b, p)
        vals.append(v)
    for i, v in enumerate(vals):
        nm = names[i] if i < len(names) else "?"
        print("   %-46s = %r" % (nm, v))
