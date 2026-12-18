#!/bin/bash
# #337's native run (D-142): the end. Takes a final reading, sets NOEMA_SCHED_RECEIPTS=0 in both
# override files and rolls. Runs once at +24 h from its timer, or earlier when reader.py starts it on
# a stop rule. Idempotent: if receipts are already off it does nothing. Keeps the store (no pruning).
set -u
C=~/.config/noema-orin; D=~/noema-native-337; TS=$(date -u +%Y%m%dT%H%M%SZ)
echo "$TS end start" >> $D/end.log
if ! grep -qx 'NOEMA_SCHED_RECEIPTS=1' $C/runtime-overrides.env $C/maint-overrides.env; then
  echo "$TS receipts already off; nothing to do" >> $D/end.log; exit 0
fi
while pgrep -f 'rolling-restar[t]' > /dev/null; do sleep 30; done
systemctl --user stop noema-337-read.timer 2>/dev/null
~/noema-players/.venv/bin/python $D/reader.py --final
sed -i 's/^NOEMA_SCHED_RECEIPTS=1$/NOEMA_SCHED_RECEIPTS=0/' $C/runtime-overrides.env $C/maint-overrides.env
echo "$TS receipts lines now: $(grep -hx 'NOEMA_SCHED_RECEIPTS=[01]' $C/runtime-overrides.env $C/maint-overrides.env | tr '\n' ' ')" >> $D/end.log
cd ~/noema-orin-src && deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.n337-end.$TS.log 2>&1
echo "$(date -u +%Y%m%dT%H%M%SZ) roll exit $? ($(grep -c 'took a turn' ~/backups/rolling-restart.n337-end.$TS.log) took a turn)" >> $D/end.log
