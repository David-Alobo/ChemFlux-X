#!/usr/bin/env bash
# Export the figure to the formats a journal asks for: vector PDF for the
# manuscript, 300 dpi PNG for previews and slides. system.svg is the source;
# never edit the exports.
#
# Needs Inkscape 1.x on PATH (or set INKSCAPE to its full path).
set -euo pipefail
cd "$(dirname "$0")"

INKSCAPE="${INKSCAPE:-inkscape}"
command -v "$INKSCAPE" >/dev/null 2>&1 || {
  echo "inkscape not found; set INKSCAPE to its full path" >&2; exit 1; }

python check_palette.py            # fails loudly if a colour pair stops being safe

"$INKSCAPE" --export-type=pdf --export-filename=system.pdf system.svg
"$INKSCAPE" --export-type=png --export-dpi=300 --export-filename=system.png system.svg

echo "wrote system.pdf and system.png"
