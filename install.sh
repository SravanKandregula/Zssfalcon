#!/usr/bin/env bash
set -euo pipefail

VENV_DIR="${ZSSFALCON_VENV_DIR:-$HOME/.zssfalcon-venv}"
BIN_DIR="${ZSSFALCON_BIN_DIR:-$HOME/.local/bin}"
PKG_URL="${ZSSFALCON_PACKAGE_URL:-https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip}"

echo "Installing ZSSFALCON..."

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (Python 3.9+) is required. Install Python from https://www.python.org/downloads/ and retry." >&2
  exit 1
fi

if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)"; then
  echo "Error: Python 3.9 or newer is required." >&2
  exit 1
fi

if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "Creating virtual environment at $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
fi

echo "Installing ZSSFALCON package..."
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV_DIR/bin/python" -m pip install --upgrade "$PKG_URL"

mkdir -p "$BIN_DIR"
ln -sf "$VENV_DIR/bin/zssfalcon" "$BIN_DIR/zssfalcon"

add_path_line() {
  local rc_file="$1"
  local line='export PATH="$HOME/.local/bin:$PATH"'
  if [ -f "$rc_file" ] && grep -Fq "$BIN_DIR" "$rc_file"; then
    return 0
  fi
  if [ -f "$rc_file" ] && grep -Fq '.local/bin' "$rc_file"; then
    return 0
  fi
  printf '\n# Added by ZSSFALCON installer\n%s\n' "$line" >> "$rc_file"
  echo "Added $BIN_DIR to $rc_file"
}

PATH_UPDATED=0
if [ "${ZSSFALCON_NO_RC:-0}" != "1" ]; then
  case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *)
      if [ "$(uname -s)" = "Darwin" ] || [ -f "$HOME/.zshrc" ]; then
        add_path_line "$HOME/.zshrc"
        PATH_UPDATED=1
      elif [ -f "$HOME/.bashrc" ]; then
        add_path_line "$HOME/.bashrc"
        PATH_UPDATED=1
      elif [ -f "$HOME/.profile" ]; then
        add_path_line "$HOME/.profile"
        PATH_UPDATED=1
      else
        add_path_line "$HOME/.zshrc"
        PATH_UPDATED=1
      fi
      ;;
  esac
fi

echo ""
echo "ZSSFALCON installed successfully! ($("$BIN_DIR/zssfalcon" --version))"
if [ "$PATH_UPDATED" -eq 1 ]; then
  echo "Open a new terminal (or run: source ~/.zshrc) and then run:"
else
  echo "Run from any terminal:"
fi
echo "  zssfalcon setup"
echo "  zssfalcon"
