#!/usr/bin/env bash
# 配布用の zip を作る（2026-12-04）。outputs/kaimail-kit-YYYYMMDD.zip … plugins/kaimail・cli・skills・README.md・INSTALL.md・LICENSE
# 入れないもの: 自分の設定（plugins/kaimail/config.inc.php）・デモ・試験の道具。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAMP=$(date +%Y%m%d)
WORK=$(mktemp -d); KIT="$WORK/kaimail"
mkdir -p "$KIT/plugins" "$KIT/cli" "$ROOT/outputs"
rsync -a --exclude 'config.inc.php' "$ROOT/plugins/kaimail" "$KIT/plugins/"
rsync -a --exclude 'config.inc.php' "$ROOT/plugins/kaimail_playbook" "$KIT/plugins/"
rsync -a --exclude 'config.inc.php' "$ROOT/plugins/kaimail_chat" "$KIT/plugins/"
cp "$ROOT/cli/kaimail_board.py" "$ROOT/cli/kaimail_mail.py" "$ROOT/cli/kaimail_playbook.py" "$ROOT/cli/kaimail_mcp.py" "$ROOT/cli/kaimail_chat.py" "$ROOT/cli/kaimail_relay.py" "$ROOT/cli/kaimail.example.json" "$ROOT/cli/kaimail.env.example" "$KIT/cli/"
cp -r "$ROOT/skills" "$KIT/"
cp -r "$ROOT/cli/playbooks.example" "$KIT/cli/"
cp "$ROOT/README.md" "$ROOT/INSTALL.md" "$ROOT/LICENSE" "$KIT/"
OUT="$ROOT/outputs/kaimail-kit-$STAMP.zip"
rm -f "$OUT"; (cd "$WORK" && zip -qr "$OUT" kaimail)
rm -rf "$WORK"
ls -la "$OUT"; unzip -l "$OUT" | tail -n +4 | head -45
