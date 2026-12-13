import re, os
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
b = open(W + "/dl/xiaoai/XiaoAi.odex","rb").read()
strs = sorted(set(s.decode("ascii","replace") for s in re.findall(rb"[\x20-\x7e]{4,}", b)))
print("=== system TTS references ===")
n = 0
for s in strs:
    if re.search(r"android\.speech|TextToSpeech|TTS_SERVICE|tts_default|com\.android\.tts", s, re.I):
        print("   ", s[:140]); n += 1
print("   total", n)
print("=== duoqin.com context ===")
for s in strs:
    if "duoqin.com" in s: print("   ", s[:160])
print("=== path-like endpoints ===")
for s in strs:
    if re.fullmatch(r"/[A-Za-z0-9_\-./?=&]{3,80}", s) and re.search(r"asr|tts|voice|speech|audio|nlp|chat|ask|query|api|v1|v2|cgi", s, re.I):
        print("   ", s[:140])
print("=== voice record hints ===")
for s in strs:
    if re.search(r"VoiceRecord|recording|RecordThread|startRecord|stopRecord|AudioRecord|encode|fragment", s, re.I): print("   ", s[:140])