import subprocess, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(HERE))
ADB = os.environ.get('MM_ADB') or os.environ.get('ADB') or 'adb'
dst = os.path.join(HERE, "qin_extra_orig.sh")

p = subprocess.run([ADB, "shell", "su -c 'cat /data/local/tmp/qin_extra.sh'"],
                   capture_output=True)
data = p.stdout
open(dst, "wb").write(data)
print("captured bytes:", len(data))
print("has CR:", data.count(b"\r"), " LF:", data.count(b"\n"))
print("first 120:", repr(data[:120]))
print("tail 120:", repr(data[-120:]))
