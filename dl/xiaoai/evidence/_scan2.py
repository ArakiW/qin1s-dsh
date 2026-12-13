# -*- coding: utf-8 -*-
import sys, os, struct, zlib, hashlib, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
APK = os.path.join(HERE, "XiaoAi.apk")
ODX = os.path.join(HERE, "XiaoAi.odex")

z = zipfile.ZipFile(APK)
print("=== APK entries (%d) ===" % len(z.infolist()))
for i in z.infolist():
    print("   %-60s %9d  crc %08x  method %d" % (i.filename, i.file_size, i.CRC, i.compress_type))

print()
for name in z.namelist():
    if name.endswith(".dex"):
        d = z.read(name)
        print("=== %s ===" % name)
        print("   len            = %d" % len(d))
        print("   magic          = %r" % d[:8])
        print("   adler stored   = 0x%08x" % struct.unpack_from("<I", d, 8)[0])
        print("   adler calc[12:]= 0x%08x  match=%s" % (zlib.adler32(d[12:]) & 0xffffffff,
              struct.unpack_from("<I", d, 8)[0] == (zlib.adler32(d[12:]) & 0xffffffff)))
        print("   sha1 stored    = %s" % d[12:32].hex())
        print("   sha1 calc[32:]= %s  match=%s" % (hashlib.sha1(d[32:]).hexdigest(),
              d[12:32] == hashlib.sha1(d[32:]).digest()))
        print("   file_size fld  = %d" % struct.unpack_from("<I", d, 32)[0])

raw = open(ODX, "rb").read()
doff, dlen = struct.unpack_from("<2I", raw, 8)
odex_dex = raw[doff:doff+dlen]
print()
print("=== compare odex-embedded dex vs apk classes.dex ===")
print("   odex dex len = %d" % len(odex_dex))
for name in z.namelist():
    if name.endswith(".dex"):
        a = z.read(name)
        print("   apk  %s len = %d" % (name, len(a)))
        n = min(len(a), len(odex_dex))
        same = sum(1 for i in range(n) if a[i] == odex_dex[i])
        print("   first %d bytes: %d identical, %d different" % (n, same, n-same))
        # find first difference
        for i in range(n):
            if a[i] != odex_dex[i]:
                print("   first diff at offset %d (0x%x): apk %02x odex %02x" % (i, i, a[i], odex_dex[i]))
                print("   apk  ctx: %s" % a[max(0,i-16):i+16].hex(" "))
                print("   odex ctx: %s" % odex_dex[max(0,i-16):i+16].hex(" "))
                break
        else:
            print("   no difference in common prefix")
