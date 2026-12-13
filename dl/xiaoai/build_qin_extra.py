import os
HERE = os.path.dirname(os.path.abspath(__file__))
orig = open(os.path.join(HERE, "qin_extra_orig.sh"), "rb").read()
orig = orig.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
print("orig normalized -> LF, bytes:", len(orig))
print("has CR left:", orig.count(b"\r"))

extra = b"""
echo "=== xiaoai odex deploy begin ===" >> /data/local/tmp/xiaoai_deploy.log
id >> /data/local/tmp/xiaoai_deploy.log 2>&1
ls -l /data/local/tmp/XiaoAi.patched.odex >> /data/local/tmp/xiaoai_deploy.log 2>&1
md5 /data/local/tmp/XiaoAi.patched.odex >> /data/local/tmp/xiaoai_deploy.log 2>&1
mount -o remount,rw /system >> /data/local/tmp/xiaoai_deploy.log 2>&1
echo "remount rw rc=$?" >> /data/local/tmp/xiaoai_deploy.log
cp -f /data/local/tmp/XiaoAi.patched.odex /system/vital-app/XiaoAi.odex >> /data/local/tmp/xiaoai_deploy.log 2>&1
echo "cp rc=$?" >> /data/local/tmp/xiaoai_deploy.log
chmod 644 /system/vital-app/XiaoAi.odex >> /data/local/tmp/xiaoai_deploy.log 2>&1
sync
ls -l /system/vital-app/XiaoAi.odex >> /data/local/tmp/xiaoai_deploy.log 2>&1
md5 /system/vital-app/XiaoAi.odex >> /data/local/tmp/xiaoai_deploy.log 2>&1
mount -o remount,ro /system >> /data/local/tmp/xiaoai_deploy.log 2>&1
echo "remount ro rc=$?" >> /data/local/tmp/xiaoai_deploy.log
grep ubi0_system /proc/mounts >> /data/local/tmp/xiaoai_deploy.log 2>&1
echo "=== xiaoai odex deploy end ===" >> /data/local/tmp/xiaoai_deploy.log
"""

out = orig + extra
open(os.path.join(HERE, "qin_extra_new.sh"), "wb").write(out)
print("new bytes:", len(out), " CR count:", out.count(b"\r"))
