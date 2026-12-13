# -*- coding: utf-8 -*-
import sys, os, struct, zlib, hashlib, zipfile, json, re
HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TOOLS = os.path.join(W, "exploit", "androidapp", "icon-lab", "odex_tools")
sys.path.insert(0, TOOLS)
from dexparse import Dex, mutf8_decode, uleb128

ODX = os.path.join(HERE, "XiaoAi.odex")
APK = os.path.join(HERE, "XiaoAi.apk")

z = zipfile.ZipFile(APK)
names = z.namelist()
print("=== APK: entry count = %d ===" % len(names))
dexnames = [n for n in names if n.endswith(".dex")]
print("   *.dex entries : %r" % dexnames)
print("   classes.dex?  : %s" % ("classes.dex" in names))
print("   assets/ count : %d" % len([n for n in names if n.startswith("assets/")]))
print("   res/raw       : %r" % [n for n in names if n.startswith("res/raw")])
print("   lib/          : %r" % [n for n in names if n.startswith("lib/")])
print("   META-INF      : %r" % [n for n in names if n.startswith("META-INF/") and not n.endswith(".version")])

raw = open(ODX, "rb").read()
d = Dex(raw, ODX)
b = d.b
doff = d.odh["dexOffset"]

# ---- build string table ----
strs = []
for i in range(d.string_ids_size):
    try:
        off = struct.unpack_from("<I", b, d.string_ids_off + i * 4)[0]
        ulen, p = uleb128(b, off)
        e = b.index(b"\x00", p)
        bs = b[p:e]
        strs.append({"idx": i, "data_off": off, "data_file_off": doff + off,
                     "chars_off": p, "chars_file_off": doff + p,
                     "ulen": ulen, "blen": len(bs), "s": mutf8_decode(bs)})
    except Exception as ex:
        strs.append({"idx": i, "err": str(ex)})
print()
print("=== string table: %d entries ===" % len(strs))

def dump(title, pred, limit=400):
    hits = [x for x in strs if "err" not in x and pred(x["s"])]
    print()
    print("=== %s : %d hits ===" % (title, len(hits)))
    for x in hits[:limit]:
        print("   [%5d] file@%-9d chars@%-9d blen=%-4d ulen=%-4d %r" %
              (x["idx"], x["chars_file_off"], x["chars_off"], x["blen"], x["ulen"], x["s"]))
    if len(hits) > limit:
        print("   ... (%d more)" % (len(hits) - limit))
    return hits

dump("contains duoqin (any case)", lambda s: "duoqin" in s.lower())
dump("contains http:// or https://", lambda s: "http://" in s or "https://" in s)
json.dump(strs, open(os.path.join(HERE, "_all_strings.json"), "w", encoding="utf-8"), ensure_ascii=False)
print()
print("wrote _all_strings.json")
