import zipfile, re, os
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
z = zipfile.ZipFile(W + "/dl/xiaoai/XiaoAi.apk")
items = z.infolist()
print("=== entries > 20KB ===")
for i in sorted(items, key=lambda x: -x.file_size)[:25]:
    if i.file_size > 20000: print("   ", i.filename, i.file_size)
print("=== res/raw + voice-ish names ===")
rx = re.compile(r"raw/|voice|tts|asr|speech|model|\.dat$|\.bin$|\.irf$|\.hts$", re.I)
for i in items:
    if rx.search(i.filename): print("   ", i.filename, i.file_size)
b = open(W + "/dl/xiaoai/XiaoAi.odex","rb").read()
strs = sorted(set(s.decode("ascii","replace") for s in re.findall(rb"[\x20-\x7e]{5,}", b)))
print("=== all host-like strings ===")
hosts = sorted(set(s for s in strs if re.fullmatch(r"[a-z0-9][a-z0-9.\-]{3,60}\.(com|cn|net|org|io|xyz)", s)))
for s in hosts: print("   ", s)
print("=== duoqin voice/intent bridge ===")
for s in strs:
    if "duoqin.voice" in s or "VoiceInput" in s or "voiceinput" in s: print("   ", s[:140])