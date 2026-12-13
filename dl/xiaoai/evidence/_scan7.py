# -*- coding: utf-8 -*-
import os, re, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(HERE, "_conststring_xref.tsv")

rows = []
for line in open(P, encoding="utf-8", errors="replace"):
    parts = line.rstrip("\n").split("\t")
    if len(parts) < 6: continue
    si, val, cls, sig, co, io = parts[0], parts[1], parts[2], parts[3], parts[4], parts[5]
    rows.append((int(si), val, cls, sig, int(co), int(io)))
print("rows:", len(rows))

def is_app(cls):
    return cls.startswith("Lcom/duoqin/") or (cls.startswith("L") and cls.count("/") == 0)

app = [r for r in rows if is_app(r[2])]
sup = [r for r in rows if not is_app(r[2])]
print("app-code refs: %d   support/other refs: %d" % (len(app), len(sup)))

# which classes
cnt = collections.Counter(r[2] for r in app)
print()
print("=== app-code classes that reference const-strings (count) ===")
for c, n in cnt.most_common(80):
    print("   %-60s %d" % (c, n))

# unique strings used by app code, short ones
print()
print("=== unique const-strings used by APP code (short, sorted) ===")
uv = sorted(set(r[1] for r in app if len(r[1]) <= 70))
print("count:", len(uv))
for s in uv:
    print("   %r" % s)
