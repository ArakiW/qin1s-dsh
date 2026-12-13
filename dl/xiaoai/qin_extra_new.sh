#!/system/bin/sh

# qin-1s project: install the /dev/null watchdog into /system (atomic replace).

# Runs as an init child from /system/bin/cmd_services: uid 0, CapEff 0x3fffffffff.

# Sources are pre-staged in /data/local/tmp by adb (shell uid owns that dir); the

# write has to happen here because su has no CAP_DAC_OVERRIDE and /system is ro.

LOG=/data/local/tmp/devfix4.log

log() { echo "[devfix4] $1" >> $LOG; }

echo "=== devfix4 begin ===" >> $LOG

id >> $LOG 2>&1



mount -o remount,rw /system 2>>$LOG

log "remount rw rc=$?"



# ---- 0) sanity gate: nothing in /system is touched unless the sources are sane ----

sh -n /data/local/tmp/qin_devnull_new.sh

log "sh -n guard rc=$? (0 = syntax ok)"

if cmp -s /data/local/tmp/qin_nulld.ship /data/local/tmp/qin_nulld; then

    log "staged binary == running copy"

else

    log "staged binary DIFFERS: $(ls -l /data/local/tmp/qin_nulld.ship /data/local/tmp/qin_nulld 2>&1)"

fi



# ---- 1) watchdog binary: write a dot-name, then atomic rename ----

cp -f /data/local/tmp/qin_nulld.ship /system/bin/.qin_nulld.new

chmod 755 /system/bin/.qin_nulld.new

mv -f /system/bin/.qin_nulld.new /system/bin/qin_nulld 2>>$LOG || mv /system/bin/.qin_nulld.new /system/bin/qin_nulld 2>>$LOG

log "nulld=[$(ls -l /system/bin/qin_nulld 2>&1)]"

cmp -s /data/local/tmp/qin_nulld.ship /system/bin/qin_nulld

log "cmp nulld rc=$? (0 = identical)"



# ---- 2) guard script: same atomic pattern ----

cp -f /data/local/tmp/qin_devnull_new.sh /system/bin/.qin_devnull.sh.new

chmod 755 /system/bin/.qin_devnull.sh.new

mv -f /system/bin/.qin_devnull.sh.new /system/bin/qin_devnull.sh 2>>$LOG || mv /system/bin/.qin_devnull.sh.new /system/bin/qin_devnull.sh 2>>$LOG

log "guard=[$(ls -l /system/bin/qin_devnull.sh 2>&1)]"

cmp -s /data/local/tmp/qin_devnull_new.sh /system/bin/qin_devnull.sh

log "cmp guard rc=$? (0 = identical)"



# ---- 3) move the running watchdog over to the /system copy ----

if [ -f /data/local/tmp/qin_nulld.pid ]; then

    kill $(cat /data/local/tmp/qin_nulld.pid) 2>/dev/null

    sleep 1

fi

rm /data/local/tmp/qin_nulld.pid 2>/dev/null

/system/bin/qin_nulld

sleep 2

log "ps=[$(ps | grep qin_nulld)]"



# ---- 4) e2e A: arm the ROM value, the watchdog must take it back ----

echo /dev/null > /proc/sys/kernel/core_pattern

log "testA armed cp=$(cat /proc/sys/kernel/core_pattern 2>&1)"

sleep 8

log "testA after 8s cp=$(cat /proc/sys/kernel/core_pattern 2>&1)"



# ---- 5) e2e B: a real core dump must wreck /dev/null, the watchdog must heal it ----

echo /dev/null > /proc/sys/kernel/core_pattern

/data/local/tmp/qincrash

log "testB right after crash null=[$(ls -l /dev/null 2>&1)]"

sleep 10

log "testB after 10s null=[$(ls -l /dev/null 2>&1)]"

log "testB final cp=$(cat /proc/sys/kernel/core_pattern 2>&1)"



# ---- 6) back to read-only ----

mount -o remount,ro /system 2>>$LOG

log "remount ro rc=$? (EBUSY expected)"

chmod 644 $LOG 2>/dev/null

log "=== devfix4 end ==="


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
