#!/bin/zsh
cd "${0:A:h}" || exit 1
umask 077
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3.11 or newer is required. Install it from https://www.python.org/downloads/'
  read -r '?Press Enter to close.'
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv || exit 1
fi
if ! .venv/bin/python -c 'import flask,waitress,pdfplumber,openpyxl,defusedxml,PIL,certifi' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -r requirements.txt || exit 1
fi
.venv/bin/python trial.py
if [[ $? -ne 0 ]]; then
  read -r '?Press Enter to close.'
fi
