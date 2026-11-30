#!/usr/bin/env bash
# Records the SIM vendors' clips with offline macOS voices (no keys needed).
# Run on a Mac: ./scripts/make_sim_clips.sh
set -euo pipefail
out="$(cd "$(dirname "$0")/.." && pwd)/src/boliboli/sim_clips"
tmp="$(mktemp -d)"
clip() { # name voice text
  say -v "$2" -r 165 -o "$tmp/$1.aiff" "$3"
  afconvert -f m4af -d aac -b 64000 "$tmp/$1.aiff" "$out/$1.m4a"
}
clip kn-quote  Soumya "ಸಿಂಗಲ್ ರೂಮ್ ಹದಿನಾಲ್ಕು ಸಾವಿರ, ಪವರ್ ಬ್ಯಾಕಪ್ ಇದೆ."
clip kn-hidden Soumya "ಡೆಪಾಸಿಟ್ ಎರಡು ತಿಂಗಳು, ಕರೆಂಟ್ ಬಿಲ್ ಬೇರೆ."
clip kn-refuse Soumya "ಇಲ್ಲ ಸಾರ್, ಹದಿನಾಲ್ಕು ಫಿಕ್ಸ್."
clip hi-quote  Lekha  "सिंगल रूम साढ़े तेरह हज़ार, पावर बैकअप है।"
clip hi-hidden Lekha  "डिपॉज़िट एक महीना, बिजली शामिल है।"
clip hi-concede Lekha "ठीक है, साढ़े बारह हज़ार कर देंगे।"
clip ta-quote  Vani   "சிங்கிள் ரூம் பதிமூன்றாயிரம், பவர் பேக்கப் இருக்கு."
clip ta-hidden Vani   "அட்வான்ஸ் ஒரு மாசம், கரண்ட் பில் தனி."
clip ta-refuse Vani   "பதிமூன்றாயிரம் தான் கடைசி."
clip en-indexed Rishi "Single room is thirteen thousand eight hundred, with power backup."
rm -rf "$tmp"
ls -la "$out"
