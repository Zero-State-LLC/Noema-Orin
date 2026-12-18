#!/bin/bash
# #337's native run (D-142, D-174): the start. Pre-check, back up the override files, provision the
# store, append the two lines to both files, mark the logs, set the end and reader timers, then roll.
set -eu
C=~/.config/noema-orin; D=~/noema-native-337; PY=~/noema-players/.venv/bin/python; L=~/noema-players/logs
n=$(pgrep -fc 'rolling-restar[t]' || true); [ "$n" = 0 ] || { echo "a roll is running"; exit 1; }
[ ! -e ~/noema-players/shared/inference-receipts.db ] || { echo "the store already exists"; exit 1; }
for f in $C/runtime-overrides.env $C/maint-overrides.env; do
  [ "$(grep -c '^NOEMA_SCHED_RECEIPTS' $f || true)" = 0 ] || { echo "receipt lines already in $f"; exit 1; }
  [ -z "$(tail -c1 $f)" ] || { echo "$f does not end in a newline"; exit 1; }
done
for u in noema-player@m0{1..6} noema-maint-patrol; do [ "$(systemctl --user is-active $u)" = active ] || { echo "$u not active"; exit 1; }; done
[ -s $D/reader.py ] && [ -x $D/end.sh ]
TS=$(date -u +%Y%m%dT%H%M%SZ)
cp -p $C/runtime-overrides.env ~/backups/runtime-overrides.$TS.env
cp -p $C/maint-overrides.env ~/backups/maint-overrides.$TS.env
$PY -m noema_orin.inference_scheduler init-receipts --root ~/noema-players
printf 'NOEMA_SCHED_RECEIPTS=1\nNOEMA_SCHED_RECEIPTS_LIMIT=100000\n' | tee -a $C/runtime-overrides.env >> $C/maint-overrides.env
echo "receipt lines: $(grep -c -x -E 'NOEMA_SCHED_RECEIPTS=1|NOEMA_SCHED_RECEIPTS_LIMIT=100000' $C/runtime-overrides.env $C/maint-overrides.env | tr '\n' ' ')"
for u in noema-player@m0{1..6} noema-maint-patrol; do echo "$u $(stat -c %s $L/$u.log)"; done > ~/backups/log-marks.$TS
echo ~/backups/log-marks.$TS > $D/marks
END=$(date -u -d '+23 hours 45 minutes' '+%Y-%m-%d %H:%M:%S UTC')
systemd-run --user --unit=noema-337-end --on-calendar="$END" /bin/bash $D/end.sh
systemd-run --user --unit=noema-337-read --on-active=1h --on-unit-active=1h $PY $D/reader.py
echo "T0=$TS END=$END"
systemctl --user list-timers --all --no-legend 'noema-337-*' | awk '{print $1,$2,$3,$(NF-1)}'
cd ~/noema-orin-src && nohup deploy/rolling-restart.sh --apply > ~/backups/rolling-restart.n337-start.$TS.log 2>&1 < /dev/null &
sleep 2; head -1 ~/backups/rolling-restart.n337-start.$TS.log
