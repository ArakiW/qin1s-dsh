import re, os
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
b = open(W + "/dl/xiaoai/XiaoAi.odex","rb").read()
print("odex bytes", len(b))
runs = re.findall(rb"[\x20-\x7e]{5,}", b)
strs = sorted(set(s.decode("ascii","replace") for s in runs))
print("unique ascii runs:", len(strs))
def show(title, pat, cap=40):
    rx = re.compile(pat, re.I)
    hit = [s for s in strs if rx.search(s)]
    hit.sort(key=len)
    print("---", title, len(hit))
    for s in hit[:cap]: print("   ", s[:150])
show("URL/host", r"https?://|duoqin\.com|baidu\.com|iflytek|voicecloud|xiaoai|mico|xiaomi|volces|myqcloud")
show("TTS/speak", r"\btts\b|synthes|text2audio|to_speak|speak|utteranc")
show("ASR/recog", r"\basr\b|recogni|speech|voice|vad\b|wakeup|kws|hotword")
show("audio fmt", r"\bpcm\b|\bmp3\b|\bwav\b|\bamr\b|silk|opus|aac|sample_?rate|16000|8000")
show("offline/model", r"offline|\.dat\b|\.bin\b|\.irf|\.hts|lexicon|acoustic|grams|n-gram")