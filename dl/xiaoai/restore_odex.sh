#!/system/bin/sh
# Restore the stock XiaoAi.odex from the TF card backup.
LOG=/data/local/tmp/xiaoai_restore.log
DST=/system/vital-app/XiaoAi.odex
BAK=/storage/sdcard0/dsharchive/xiaoai/XiaoAi.odex.orig
: > $LOG
{
echo "== restore start"
echo "bak=$BAK"
mount -o remount,rw /system
echo "remount_rw_rc=$?"
cp "$BAK" "$DST"
echo "cp_rc=$?"
chmod 644 "$DST"
sync
ls -l "$DST"
md5 "$DST"
mount -o remount,ro /system
echo "remount_ro_rc=$?"
grep ubi0_system /proc/mounts
echo "== restore end"
} >> $LOG 2>&1
cat $LOG
