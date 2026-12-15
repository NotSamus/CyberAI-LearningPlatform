#!/usr/bin/env bash
# Rebuilds the three PDFs into the project folder: "How the platform works.pdf", "Teacher guide.pdf"
# and "Server guide.pdf". Needs latexmk and lualatex (MacTeX, or texlive-full on Ubuntu).
# ./build.sh             all three
# ./build.sh teacher     only the ones whose .tex name contains "teacher"
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build

build() {  # $1 the .tex file, without .tex; $2 the PDF's name in the project folder
  [[ "$1" == *"${ONLY:-}"* ]] || return 0
  latexmk -lualatex -interaction=nonstopmode -halt-on-error -outdir=build "$1.tex" > "build/$1-build.log" 2>&1 \
    || { tail -30 "build/$1-build.log"; exit 1; }
  # LuaLaTeX drops a character its font lacks without stopping: say so
  grep -h "Missing character" "build/$1.log" | sort -u || true
  cp "build/$1.pdf" "../$2.pdf"
  echo "wrote $(cd .. && pwd)/$2.pdf"
}

ONLY="${1:-}"
build platform "How the platform works"
build teacher_guide "Teacher guide"
build server_guide "Server guide"
