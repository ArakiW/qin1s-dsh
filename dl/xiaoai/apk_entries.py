import zipfile, collections, os

W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
z = zipfile.ZipFile(W + "/dl/xiaoai/XiaoAi.apk")
infos = z.infolist()
ext = collections.Counter()
methods = collections.Counter()
for i in infos:
    e = os.path.splitext(i.filename)[1].lower()
    ext[e] += 1
    methods[i.compress_type] += 1
print("extensions:", dict(ext.most_common(15)))
print("compress methods:", dict(methods))
print("--- largest 15 entries ---")
for i in sorted(infos, key=lambda x: -x.file_size)[:15]:
    print("  %-45s method=%d comp=%7d uncomp=%8d" % (i.filename, i.compress_type, i.compress_size, i.file_size))
print("--- first 12 entries ---")
for i in infos[:12]:
    print("  %-45s method=%d uncomp=%8d" % (i.filename, i.compress_type, i.file_size))
