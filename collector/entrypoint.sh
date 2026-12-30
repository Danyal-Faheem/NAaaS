#!/bin/sh
# Runs the collector (fetching) and the extraction worker (text) side by side, and with PACK_PAGES=1 the packer.
# Extraction restarts itself if it dies; the collector exiting ends the container, and the
# restart policy brings it back after a pause.
mkdir -p /data/logs /data/state
cd /app
(
  while true; do
    python -u extract_worker.py >> /data/logs/extract.out 2>&1
    echo "$(date -u +%FT%TZ) extract_worker exited, restarting in 60 s" >> /data/logs/extract.out
    sleep 60
  done
) &
if [ "$PACK_PAGES" = 1 ]; then
  (
    while true; do
      nice -n 19 python -u pack_pages.py >> /data/logs/pack.out 2>&1
      echo "$(date -u +%FT%TZ) pack_pages exited, restarting in 60 s" >> /data/logs/pack.out
      sleep 60
    done
  ) &
fi
python -u collector.py >> /data/logs/collector.out 2>&1 &
CPID=$!
# docker stop sends SIGTERM to PID 1 (this shell): forward it so the collector flushes its state
STOPPING=0
trap 'STOPPING=1; kill -TERM $CPID 2>/dev/null' TERM INT
rc=0
while kill -0 "$CPID" 2>/dev/null; do wait "$CPID"; rc=$?; done
echo "$(date -u +%FT%TZ) collector exited rc=$rc stopping=$STOPPING" >> /data/logs/collector.out
if [ "$STOPPING" = 0 ]; then sleep 60; fi
exit $rc
