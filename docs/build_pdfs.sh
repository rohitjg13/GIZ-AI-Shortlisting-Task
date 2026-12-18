#!/bin/sh
# Rebuild docs/technical_report.pdf and docs/slides.pdf.
# pandoc is used when installed; otherwise Python-Markdown + headless Chrome. Slides use Marp CLI.
set -e
cd "$(dirname "$0")"
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
PY="${PYTHON:-python3}"

if command -v pandoc >/dev/null 2>&1; then
  pandoc technical_report.md -o technical_report.html --standalone --css report.css --metadata title="TechDoc AI"
else
  "$PY" -c "import markdown" 2>/dev/null || "$PY" -m pip install --quiet markdown
  "$PY" - <<'PYEOF'
import pathlib, markdown
body = markdown.markdown(pathlib.Path("technical_report.md").read_text(), extensions=["tables", "fenced_code"])
pathlib.Path("technical_report.html").write_text(
    '<!doctype html><meta charset="utf-8"><title>TechDoc AI technical report</title>'
    '<link rel="stylesheet" href="report.css">' + body)
PYEOF
fi
"$CHROME" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf=technical_report.pdf technical_report.html 2>/dev/null
rm -f technical_report.html
npx --yes @marp-team/marp-cli@latest slides.md --no-stdin --pdf --allow-local-files -o slides.pdf
