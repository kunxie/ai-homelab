#!/bin/bash
# Lock Open WebUI and every package it needs for the Mini, with checksums.
# Change the version in requirements.in first. Needs uv.
set -euo pipefail
cd "$(dirname "$0")/../ansible/roles/chat_page/files"
MACOSX_DEPLOYMENT_TARGET=14.0 uv pip compile --quiet --upgrade --no-annotate --generate-hashes \
  --python-version 3.12 --python-platform aarch64-apple-darwin \
  --custom-compile-command scripts/update-chat-page.sh --output-file requirements.txt requirements.in
