#!/bin/sh
# Records the phone's screen over USB while you demo. Ctrl-C to stop.
# The video lands in ~/Desktop/boliboli-recordings.
# Works without the cable: the phone is reached over Wi-Fi (set PHONE if its address changes).
PHONE=${PHONE:-192.168.31.224:5555}
adb connect "$PHONE" >/dev/null
adb -s "$PHONE" reverse tcp:4173 tcp:4173 >/dev/null
out=~/Desktop/boliboli-recordings/phone-$(date +%H%M%S).mkv
echo "Recording to $out  (Ctrl-C to stop)"
exec scrcpy -s "$PHONE" --no-playback --no-audio --max-fps=30 --video-bit-rate=6M --record="$out"
