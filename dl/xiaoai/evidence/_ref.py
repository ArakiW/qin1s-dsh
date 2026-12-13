# -*- coding: utf-8 -*-
import sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(HERE, "_conststring_xref.tsv")
rows = []
for line in open(P, encoding="utf-8", errors="replace"):
    parts = line.rstrip("\n").split("\t")
    if len(parts) < 6: continue
    rows.append((int(parts[0]), parts[1], parts[2], parts[3], int(parts[4])))

def is_app(cls):
    return cls.startswith("Lcom/duoqin/") or (cls.startswith("L") and cls.count("/") == 0)

index = collections.defaultdict(list)
for si, val, cls, sig, co in rows:
    index[val].append((cls, sig, co))

QUERIES = sys.argv[1:] if len(sys.argv) > 1 else []
for q in QUERIES:
    hits = index.get(q, [])
    print("=== %r : %d refs ===" % (q, len(hits)))
    for cls, sig, co in hits:
        print("    code@%-9d %-52s %s" % (co, cls, sig))
    print()
