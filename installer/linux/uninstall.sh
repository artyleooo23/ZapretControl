#!/usr/bin/env bash
# Удаление ZapretControl (Linux).
set -euo pipefail

PREFIX="${PREFIX:-/opt/zapretcontrol}"
BIN_DIR="${BIN_DIR:-/usr/local/bin}"
DESKTOP_DIR="${DESKTOP_DIR:-/usr/share/applications}"

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

echo "== ZapretControl: удаление =="
$SUDO rm -f "${BIN_DIR}/zapretcontrol"
$SUDO rm -f "${DESKTOP_DIR}/zapretcontrol.desktop"
$SUDO rm -rf "${PREFIX}"
$SUDO rm -f /etc/zapretcontrol/zapret.path
$SUDO rmdir /etc/zapretcontrol 2>/dev/null || true
echo "Файлы удалены. Настройки и резервные копии списков остались в ~/.config/zapretcontrol"
echo "Папка с самим zapret не удаляется."
