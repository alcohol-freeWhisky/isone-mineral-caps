#!/bin/bash
# Build the 24 x 32 in poster. Needs: python (env above), node with pptxgenjs (npm install pptxgenjs),
# and optionally LibreOffice (soffice) for a PDF preview. Run after the analysis scripts.
set -e
cd "$(dirname "$0")"
F=poster_minerals_isone_24x32.pptx
${PYTHON:-python} make_poster_figs.py
node build_poster.js
${PYTHON:-python} strip_dirs.py $F
if command -v soffice >/dev/null 2>&1; then
  soffice --headless --convert-to pdf $F >/dev/null 2>&1 && echo "preview: ${F%.pptx}.pdf"
fi
