#!/usr/bin/env sh
# CogniVM zero-dependency single-binary installer for macOS & Linux
# Usage: curl -fsSL https://raw.githubusercontent.com/maile456/cognivm/main/scripts/install.sh | sh
set -eu

REPO="maile456/cognivm"
INSTALL_DIR="${COGNIVM_INSTALL_DIR:-$HOME/.local/bin}"

OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64|amd64) ARCH="amd64" ;;
  arm64|aarch64) ARCH="arm64" ;;
  *) echo "Unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

case "$OS" in
  darwin|linux) ;;
  *) echo "Unsupported OS: $OS (use install.ps1 on Windows)" >&2; exit 1 ;;
esac

BIN_NAME="cognivm_${OS}_${ARCH}"
BASE_URL="https://github.com/${REPO}/releases/latest/download"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Downloading ${BIN_NAME} from GitHub Releases..."
curl -fsSL "${BASE_URL}/${BIN_NAME}" -o "${TMP_DIR}/cognivm"

if curl -fsSL "${BASE_URL}/checksums.txt" -o "${TMP_DIR}/checksums.txt" 2>/dev/null; then
  EXPECTED="$(grep " ${BIN_NAME}$" "${TMP_DIR}/checksums.txt" | awk '{print $1}')"
  if [ -n "$EXPECTED" ]; then
    if command -v sha256sum >/dev/null 2>&1; then
      ACTUAL="$(sha256sum "${TMP_DIR}/cognivm" | awk '{print $1}')"
    elif command -v shasum >/dev/null 2>&1; then
      ACTUAL="$(shasum -a 256 "${TMP_DIR}/cognivm" | awk '{print $1}')"
    else
      ACTUAL=""
    fi
    if [ -n "$ACTUAL" ] && [ "$ACTUAL" != "$EXPECTED" ]; then
      echo "SHA-256 checksum mismatch! Expected $EXPECTED, got $ACTUAL" >&2
      exit 1
    fi
    echo "SHA-256 verified: ${ACTUAL}"
  fi
fi

mkdir -p "$INSTALL_DIR"
chmod +x "${TMP_DIR}/cognivm"
mv "${TMP_DIR}/cognivm" "${INSTALL_DIR}/cognivm"

echo ""
echo "✅ Installed CogniVM to ${INSTALL_DIR}/cognivm"
case ":${PATH}:" in
  *":${INSTALL_DIR}:"*) ;;
  *) echo "Add to PATH: export PATH=\"${INSTALL_DIR}:\$PATH\"" ;;
esac
echo "Try the 10-second zero-network demo: cognivm demo"
