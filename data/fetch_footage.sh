#!/usr/bin/env bash
# Downloads the four openly licensed clips this project was evaluated on,
# and transcodes them to the working format the pipeline expects.
#
# All four come from Wikimedia Commons. Licences and attribution are listed
# in the project README and on every clip page of the site — keep them with
# any derivative you publish; two of the four are share-alike.
#
# Requires: curl, ffmpeg
set -euo pipefail
cd "$(dirname "$0")"

UA="SentinelResearch/1.0 (semester project; https://github.com/MankaranSingh21/Sentinel)"

fetch() {  # url, outfile
  [ -f "$2" ] && { echo "  have $2"; return; }
  echo "  fetching $2"
  curl -fsSL --max-time 600 -A "$UA" -o "$2" "$1"
}

prep() {   # infile, outfile, width, seconds
  [ -f "$2" ] && { echo "  have $2"; return; }
  echo "  transcoding $2"
  ffmpeg -v error -i "$1" -t "$4" -vf "scale=$3:-2" -r 25 \
         -c:v libx264 -preset veryfast -crf 24 -an -y "$2"
}

B=https://upload.wikimedia.org/wikipedia/commons

echo "Downloading source footage..."
fetch "$B/d/d2/DiagonalCrosswalkYongeDundas.webm"                        yongedundas_raw.webm
fetch "$B/2/21/A_intersection_with_traffic_in_Chiang_Mai%2C_Thailand.ogv" chiangmai_raw.ogv
fetch "$B/f/f5/Shibuya_Crossing.ogv"                                     shibuya_raw.ogv
fetch "$B/8/85/Traffic_Congestion%2C_6th_Mile%2C_Gangtok.webm"           gangtok_raw.webm

echo "Preparing working clips..."
prep yongedundas_raw.webm yongedundas.mp4 1280 90
prep chiangmai_raw.ogv    chiangmai.mp4   1280 90
prep shibuya_raw.ogv      shibuya.mp4      960 90
prep gangtok_raw.webm     gangtok.mp4      720 90

echo "Done. Run the pipeline with:"
echo "  PYTHONPATH=. python3 -m src.pipeline --source data/yongedundas.mp4"
