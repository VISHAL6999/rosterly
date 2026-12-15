#!/bin/zsh
cd "${0:A:h}" || exit 1
if [[ ! -x .venv/bin/python ]]; then
  echo 'Run Start-Rosterly.command once to install the application dependencies.'
else
  .venv/bin/python manage.py doctor
fi
read -r '?Press Enter to close.'
