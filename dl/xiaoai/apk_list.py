import zipfile, re, io, os
W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
apk = W + "/dl/xiaoai/XiaoAi.apk"
z = zipfile.ZipFile(apk)
items = z.infolist()
print("APK entries:", len(items))
dex = [i for i in items if i.filename.endswith(".dex")]
print("dex entries:", [i.filename for i in dex])
libs = [i for i in items if i.filename.startswith("lib/")]
print("libs:")
for i in libs: print("   ", i.filename, i.file_size)
print("assets (dirs collapsed, top 60 by size):")
ass = sorted([i for i in items if i.filename.startswith("assets/")], key=lambda x: -x.file_size)
for i in ass[:60]: print("   ", i.filename, i.file_size)
print("assets total:", len(ass), "bytes:", sum(i.file_size for i in ass))