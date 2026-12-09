#!/bin/bash
# Build the Windows x64 package on Linux, without macOS or a downloaded model.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(dirname "$HERE")"
CACHE="$HERE/cache"
DIST="$REPO/dist"
WIN="$DIST/windows/DnD Rules Assistant"
VERSION="$(cat "$HERE/VERSION")"
PBS_TAG="20261021"
PBS_PY="3.12.15"
PBS_FILE="cpython-$PBS_PY+$PBS_TAG-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
OLLAMA_VERSION="v0.40.11"
OLLAMA_URL="https://github.com/ollama/ollama/releases/download/$OLLAMA_VERSION"

mkdir -p "$CACHE" "$DIST"
fetch() {
  local url="$1" path="$2"
  if [ ! -f "$path" ]; then
    curl -L --fail -sS --retry 3 -o "$path.tmp" "$url"
    mv "$path.tmp" "$path"
  fi
}

fetch "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/$PBS_FILE" "$CACHE/$PBS_FILE"
rm -rf "$DIST/windows"
mkdir -p "$WIN"
tar -xzf "$CACHE/$PBS_FILE" -C "$WIN"
SITE="$WIN/python/Lib/site-packages"
# Resolve Windows wheels explicitly. proxy_tools is pure Python but is published only as source.
python3 -m pip install -q --no-compile --disable-pip-version-check --target "$SITE" \
  --platform win_amd64 --python-version 3.12 --implementation cp --only-binary=:all: --no-deps \
  pywebview==6.2.1 pypdf==6.19.0 truststore==0.10.4 \
  pythonnet==3.2.1 clr_loader==0.3.1 cffi==2.1.1 pycparser bottle typing_extensions
python3 -m pip install -q --no-compile --disable-pip-version-check --target "$SITE" --no-deps proxy_tools

mkdir -p "$WIN/app/library" "$WIN/app/app/static"
cp "$REPO/core.py" "$REPO/memory.py" "$REPO/web_search.py" "$REPO/campaign.py" "$WIN/app/"
cp "$REPO/library/search.py" "$REPO/library/passages.py" "$REPO/library/myfiles.py" "$WIN/app/library/"
cp "$REPO/app/server.py" "$WIN/app/app/"
cp "$REPO/app/static/"* "$WIN/app/app/static/"
cp "$REPO/LICENSE" "$REPO/README.md" "$REPO/SOURCES.md" "$WIN/app/"
echo "$VERSION" > "$WIN/app/version.txt"

WV2="$CACHE/MicrosoftEdgeWebview2Setup.exe"
fetch "https://go.microsoft.com/fwlink/p/?LinkId=2124703" "$WV2"
[ "$(head -c 2 "$WV2")" = "MZ" ] || { echo "not a Windows program: $WV2" >&2; exit 1; }
cp "$WV2" "$WIN/app/"
fetch "$OLLAMA_URL/sha256sum.txt" "$CACHE/ollama-sha256-$OLLAMA_VERSION.txt"
python3 - "$CACHE/ollama-sha256-$OLLAMA_VERSION.txt" "$OLLAMA_URL/ollama-windows-amd64.zip" \
  "$WIN/app/engine.json" <<'PY'
import json, re, sys, urllib.request
sums, url, out = sys.argv[1:]
name = url.rsplit("/", 1)[1]
with open(sums, encoding="utf-8") as f:
    sha = next(line.split()[0] for line in f if line.split()[1] == "./" + name)
if not re.fullmatch(r"[a-fA-F0-9]{64}", sha):
    raise SystemExit("Invalid Ollama checksum")
with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as response:
    size = int(response.headers["Content-Length"])
if size <= 0:
    raise SystemExit("Invalid Ollama download size")
with open(out, "w", encoding="utf-8") as f:
    json.dump({"url": url, "bytes": size, "sha256": sha, "version": url.split("/")[-2]}, f, indent=1)
PY
printf '%s\r\n' '@echo off' \
  'start "" /D "%USERPROFILE%" "%~dp0python\pythonw.exe" "%~dp0app\app\server.py"' \
  > "$WIN/DnD Rules Assistant.bat"
rm -f "$DIST/DnD-Rules-Assistant-windows.zip"
(cd "$DIST/windows" && zip -qr "$DIST/DnD-Rules-Assistant-windows.zip" "DnD Rules Assistant")
ls -lh "$DIST/DnD-Rules-Assistant-windows.zip"
