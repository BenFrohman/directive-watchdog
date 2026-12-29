#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
pdflatex -interaction=nonstopmode -halt-on-error directive-watchdog.tex > /dev/null
bibtex directive-watchdog > /dev/null
pdflatex -interaction=nonstopmode -halt-on-error directive-watchdog.tex > /dev/null
pdflatex -interaction=nonstopmode -halt-on-error directive-watchdog.tex > /dev/null
if grep -Eq "undefined|There were undefined references|Overfull" directive-watchdog.log; then
  grep -E "undefined|Overfull" directive-watchdog.log
  exit 1
fi
echo "Built paper/directive-watchdog.pdf"
