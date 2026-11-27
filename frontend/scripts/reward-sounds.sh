#!/usr/bin/env bash
# Builds the reward sounds' recordings (src/reward/sound/samples/*.mp3) from the original CC0
# one-shots, in two stages, so the WAV masters can be kept (and listened to) outside the repository:
#
#   scripts/reward-sounds.sh masters <originals> <masters>   the originals -> 44.1 kHz mono WAV masters
#   scripts/reward-sounds.sh encode <masters>                the masters -> src/reward/sound/samples/*.mp3
#
# <originals> holds the files as published (src/reward/sound/samples/README.md lists each one,
# its source and its licence, CC0 1.0): Kenney's Interface Sounds (`bong_001.wav`,
# `glass_001.wav`) and VS Chamber Orchestra 2 Community Edition's percussion (the rest), in any
# folder layout, found by name.
#
# A master is the one-shot from its first sound (the leading silence trimmed), summed to mono,
# high passed below the instrument, cut to the length the phrases use with a short fade (no
# click), and normalised to a peak of -1 dBFS (the app sets every note's level). The glass tap is
# also retuned down (a resample), so the app retunes it by at most seven semitones either way, and
# the chimes an octave down, into the band of the other instruments.
# The encode is MP3 (LAME VBR, mono, 44.1 kHz): the one format every target browser decodes
# with the Web Audio API (Safari, Chrome, Firefox, and the open source Chromium the end to end
# tests run).
#
# Made with ffmpeg 9.0.2 and LAME 4.0 (libmp3lame). Other versions encode slightly different
# bytes; the sound is the same.
set -euo pipefail

# id | original file | length (s) | fade out (s) | high pass (Hz) | retune (playback rate, 1 = none) | shaping (an ffmpeg filter, or -)
RECIPES='
felt|bong_001.wav|0.13|0.04|60|1|-
glass|glass_001.wav|0.45|0.12|150|0.4593|acompressor=threshold=0.125:ratio=3:attack=0.2:release=40
marimba-c5|Marimba_hit_Outrigger_C4_loud_01.wav|0.62|0.2|150|1|-
marimba-g5|Marimba_hit_Outrigger_G4_loud_01.wav|0.62|0.2|150|1|-
marimba-b5|Marimba_hit_Outrigger_B4_loud_01.wav|0.62|0.2|150|1|-
marimba-f6|Marimba_hit_Outrigger_F5_loud_01.wav|0.62|0.2|150|1|-
marimba-c7|Marimba_hit_Outrigger_C6_loud_01.wav|0.62|0.2|150|1|-
glock-c6|glock_medium_C5.wav|1.9|0.5|300|1|-
glock-g6|glock_medium_G5.wav|1.8|0.5|300|1|-
glock-c7|glock_medium_C6.wav|1.6|0.5|300|1|-
bell-c6|TB_hit_C5_v4_rr1.wav|2.1|0.6|200|1|-
chimes|windchimes_asc1.wav|1.9|0.6|300|0.5|-
chimes-slow|windchimes_slowAsc1.wav|2.4|0.8|300|0.5|-
'

RATE=44100
here=$(cd "$(dirname "$0")/.." && pwd)
samples="$here/src/reward/sound/samples"

peak_of() {
  ffmpeg -hide_banner -nostats -i "$1" -af volumedetect -f null - 2>&1 | sed -n 's/.*max_volume: \(-\{0,1\}[0-9.]*\) dB.*/\1/p'
}

masters() {
  local originals=$1 out=$2
  mkdir -p "$out"
  echo "$RECIPES" | while IFS='|' read -r id file length fade highpass retune shaping; do
    [ -n "$id" ] || continue
    local source
    source=$(find "$originals" -name "$file" -print -quit)
    [ -n "$source" ] || { echo "Missing $file under $originals" >&2; exit 1; }
    local raw="$out/.$id.raw.wav"
    # From the first sound (-50 dBFS), mono, retuned (a resample: the pitch and the length move together), high passed, shaped (the glass tap's strike softened against its ring, so the most frequent sound never pokes), cut and faded.
    ffmpeg -hide_banner -loglevel error -y -i "$source" -af "\
pan=mono|c0=0.5*c0+0.5*c1,\
silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.001,\
asetrate=$(awk -v r="$retune" -v s="$RATE" 'BEGIN { printf "%d", s * r + 0.5 }'),aresample=$RATE:filter_size=64:cutoff=0.97,\
highpass=f=$highpass:p=2,${shaping/#-/anull},\
atrim=0:$length,\
afade=t=in:d=0.0005,\
afade=t=out:st=$(awk -v l="$length" -v f="$fade" 'BEGIN { printf "%.4f", l - f }'):d=$fade:curve=qsin" \
      -ar "$RATE" -ac 1 -c:a pcm_s24le "$raw"
    local peak
    peak=$(peak_of "$raw")
    ffmpeg -hide_banner -loglevel error -y -i "$raw" -af "volume=$(awk -v p="$peak" 'BEGIN { printf "%.2f", -1 - p }')dB" -c:a pcm_s24le "$out/$id.wav"
    rm "$raw"
    echo "$id.wav from $file"
  done
}

encode() {
  local masters=$1
  mkdir -p "$samples"
  echo "$RECIPES" | while IFS='|' read -r id _rest; do
    [ -n "$id" ] || continue
    ffmpeg -hide_banner -loglevel error -y -i "$masters/$id.wav" -ac 1 -ar "$RATE" -c:a libmp3lame -q:a 5 -map_metadata -1 -id3v2_version 0 -write_xing 1 "$samples/$id.mp3"
  done
  cat "$samples"/*.mp3 | wc -c | awk '{ printf "%d bytes in all\n", $1 }'
}

case "${1:-}" in
  masters) masters "$2" "$3" ;;
  encode) encode "$2" ;;
  *) echo "Usage: $0 masters <originals> <masters> | encode <masters>" >&2; exit 2 ;;
esac
