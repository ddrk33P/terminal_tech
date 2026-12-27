#!/usr/bin/env bash
set -euo pipefail
src="$(cd -- "$(dirname -- "$0")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
lib="$HOME/.local/lib/terminal-tech"
bin="$HOME/.local/bin"
mkdir -p "$lib" "$bin" "$data/applications"
install -m 644 "$src/terminal.py" "$lib/terminal.py"
cat > "$bin/terminal_tech" <<'SCRIPT'
#!/usr/bin/env bash
exec /usr/bin/python3 "$HOME/.local/lib/terminal-tech/terminal.py" "$@"
SCRIPT
chmod +x "$bin/terminal_tech"
cat > "$data/applications/terminal_tech.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=terminal_tech
Comment=Terminal com abas e fundo personalizável
Exec="$bin/terminal_tech"
Icon=utilities-terminal
Terminal=false
Categories=System;TerminalEmulator;
DESKTOP
echo "terminal_tech instalado em $bin/terminal_tech"
