#!/bin/zsh
cd "${0:A:h}" || exit 1
umask 077
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Install Python 3.11 or newer from python.org first.'
  read -r '?Press Enter to close.'
  exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv || exit 1
fi
if ! .venv/bin/python -c 'import flask,certifi' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -r requirements.txt || exit 1
fi
.venv/bin/python manage.py configure-google-mail || { read -r '?Press Enter to close.'; exit 1; }
.venv/bin/python manage.py check-mail
read -r '?Press Enter to close.'
