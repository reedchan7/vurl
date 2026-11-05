#!/bin/sh
# Install or upgrade vurl.
#
#   curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | sh
#
# Environment:
#   VURL_VERSION      release to install, e.g. 1.0.0 (default: latest)
#   VURL_INSTALL_DIR  target directory (default: existing vurl location,
#                     else /usr/local/bin if writable, else ~/.local/bin)
set -eu

REPO="reedchan7/vurl"
VERSION="${VURL_VERSION:-latest}"

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

if [ "$VERSION" = "latest" ]; then
  BASE="https://github.com/$REPO/releases/latest/download"
else
  BASE="https://github.com/$REPO/releases/download/v${VERSION#v}"
fi

fetch() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 2 -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "$2" "$1"
  else
    die "curl or wget is required"
  fi
}

sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | cut -d ' ' -f 1
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d ' ' -f 1
  fi
}

command -v python3 >/dev/null 2>&1 || die "python3 is required (3.8+)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || die "python3 3.8+ is required"

pick_dir() {
  if [ -n "${VURL_INSTALL_DIR:-}" ]; then
    printf '%s\n' "$VURL_INSTALL_DIR"
    return
  fi
  existing="$(command -v vurl 2>/dev/null || true)"
  if [ -n "$existing" ] && [ -f "$existing" ] && [ ! -L "$existing" ] && [ -w "$existing" ]; then
    dirname "$existing"
    return
  fi
  if [ -d /usr/local/bin ] && [ -w /usr/local/bin ]; then
    printf '%s\n' /usr/local/bin
    return
  fi
  printf '%s\n' "$HOME/.local/bin"
}

DIR="$(pick_dir)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT INT TERM

say "Downloading vurl ($VERSION)..."
fetch "$BASE/vurl" "$TMP/vurl" || die "download failed: $BASE/vurl"
fetch "$BASE/vurl.sha256" "$TMP/vurl.sha256" || die "download failed: $BASE/vurl.sha256"

expected="$(cut -d ' ' -f 1 "$TMP/vurl.sha256")"
actual="$(sha256 "$TMP/vurl")"
if [ -z "$actual" ]; then
  say "warning: shasum/sha256sum not found, skipping checksum verification"
elif [ "$expected" != "$actual" ]; then
  die "checksum mismatch (expected $expected, got $actual)"
fi

chmod 755 "$TMP/vurl"
installed="$(python3 "$TMP/vurl" --version)" || die "downloaded file does not run"

mkdir -p "$DIR" || die "cannot create $DIR (set VURL_INSTALL_DIR or rerun with sudo)"
cp "$TMP/vurl" "$DIR/vurl" 2>/dev/null || die "cannot write $DIR/vurl (set VURL_INSTALL_DIR or rerun with sudo)"
chmod 755 "$DIR/vurl"

say "Installed $installed -> $DIR/vurl"
case ":$PATH:" in
  *":$DIR:"*) ;;
  *) say "Add $DIR to your PATH:  export PATH=\"$DIR:\$PATH\"" ;;
esac
