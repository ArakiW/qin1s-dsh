import re, os
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
b = open(W + "/dl/xiaoai/XiaoAi.odex", "rb").read()
print("odex bytes", len(b))
for pat in [b"http://ai.duoqin.com", b"https://ai.duoqin.com", b"ai.duoqin.com"]:
    offs = [m.start() for m in re.finditer(re.escape(pat), b)]
    print("PATTERN", pat, "count", len(offs), offs[:20])
    for o in offs[:6]:
        print("   @", o, b[max(0,o-48):o+72])
