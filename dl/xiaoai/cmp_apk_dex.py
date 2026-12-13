import zipfile, struct, zlib, hashlib, os

W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
apk = W + "/dl/xiaoai/XiaoAi.apk"
odex = W + "/dl/xiaoai/XiaoAi.odex"

raw = open(odex, "rb").read()
(doff, dlen, depsoff, depslen, optoff, optlen, flags, osum) = struct.unpack_from("<8I", raw, 8)
dex_in_odex = raw[doff:doff+dlen]
print("odex dex len      :", dlen)
print("odex dex checksum : 0x%08x" % struct.unpack_from("<I", dex_in_odex, 8)[0])
print("odex dex sha1     :", hashlib.sha1(dex_in_odex[32:]).hexdigest())

z = zipfile.ZipFile(apk)
names = [i.filename for i in z.infolist()]
print("apk entries       :", len(names))
dexnames = [n for n in names if n.endswith(".dex")]
print("dex entries       :", dexnames)
for n in dexnames:
    info = z.getinfo(n)
    data = z.read(n)
    print("  %-30s method=%d comp=%d uncomp=%d" % (n, info.compress_type, info.compress_size, info.file_size))
    print("     adler32(bytes[12:]) = 0x%08x" % (zlib.adler32(data[12:]) & 0xffffffff))
    print("     identical to odex dex? ", data == dex_in_odex)
    print("     sha1(data) == sha1(odex dex)? ", hashlib.sha1(data).hexdigest() == hashlib.sha1(dex_in_odex).hexdigest())
