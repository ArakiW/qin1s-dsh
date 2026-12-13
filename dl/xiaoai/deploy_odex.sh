#!/system/bin/sh
# Deploy a patched XiaoAi.odex into /system/vital-app, then remount ro.
# Usage: deploy_odex.sh <src_path_on_device>
LOG=/storage/sdcard0/dsharchive/xiaoai_deploy.log
DST=/system/vital-app/XiaoAi.odex
SRC=$1
: > $LOG
{
echo "== deploy start"
echo "src=$SRC"
echo "dst=$DST"
echo "-- before --"
ls -l "$DST"
md5 "$DST"
echo "-- remount rw --"
mount -o remount,rw /system
echo "remount_rw_rc=$?"
cp "$SRC" "$DST"
echo "cp_rc=$?"
chmod 644 "$DST"
sync
echo "-- after --"
ls -l "$DST"
md5 "$DST"
echo "-- remount ro --"
mount -o remount,ro /system
echo "remount_ro_rc=$?"
grep ubi0_system /proc/mounts
echo "== deploy end"
} >> $LOG 2>&1
