#!/bin/zsh
cd "${0:A:h}" || exit 1
if [[ -x .ocr/bin/tesseract ]]; then
  .ocr/bin/tesseract --version
elif command -v tesseract >/dev/null 2>&1; then
  tesseract --version
else
  if ! command -v brew >/dev/null 2>&1; then
    echo 'Homebrew is needed to install Tesseract on this Mac. See deploy/DOCUMENTS.md.'
    read -r '?Press Enter to close.'
    exit 1
  fi
  echo 'Installing Tesseract OCR through Homebrew.'
  brew install tesseract || { read -r '?Installation failed. Press Enter to close.'; exit 1; }
  tesseract --version || exit 1
fi
echo 'OCR is installed. Restart Rosterly, then test a scan before using real documents.'
read -r '?Press Enter to close.'
