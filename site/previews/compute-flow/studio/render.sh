#!/bin/bash
set -eu
mkdir -p /tmp/mcflow-3d
out="${OUT:-/tmp/mcflow-3d}"
/Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup --threads 7 --python-exit-code 1 --python studio/start.py -- "$@" >"$out/$1.log" 2>&1 || { tail -26 "$out/$1.log"; exit 1; }
for f in "$@"; do
  cwebp -quiet -q 93 -m 5 -alpha_q 100 "$out/$f.png" -o "art/$f.webp"
done
grep -E 'Saved|Time:|RENDER' "$out/$1.log" | tail -12
