#!/usr/bin/env bash
# ZapretControl — установщик для Linux.
#   sudo ./install.sh            установка в /opt/zapretcontrol и /usr/local/bin
#   PREFIX=$HOME/.local ./install.sh   установка без root в домашний каталог
set -euo pipefail

APP_NAME="ZapretControl"
PREFIX="${PREFIX:-/opt/zapretcontrol}"
BIN_DIR="${BIN_DIR:-/usr/local/bin}"
DESKTOP_DIR="${DESKTOP_DIR:-/usr/share/applications}"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ZAPRET_DIR="${ZAPRET_DIR:-}"

while [ $# -gt 0 ]; do
    case "$1" in
        --zapret-dir) ZAPRET_DIR="${2:-}"; shift 2 ;;
        --zapret-dir=*) ZAPRET_DIR="${1#*=}"; shift ;;
        -h|--help)
            echo "Использование: install.sh [--zapret-dir ПУТЬ]"
            exit 0 ;;
        *) echo "Неизвестный аргумент: $1" >&2; exit 2 ;;
    esac
done

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

# «Куда поставить zapret?» — путь запоминается и используется постоянно
if [ -z "${ZAPRET_DIR}" ] && [ -t 0 ] && [ -t 1 ]; then
    printf 'Куда поставить zapret? [/opt/zapret]: '
    read -r ZAPRET_DIR || true
fi
ZAPRET_DIR="${ZAPRET_DIR:-/opt/zapret}"
case "${ZAPRET_DIR}" in
    /*) ;;
    *) ZAPRET_DIR="$(pwd)/${ZAPRET_DIR}" ;;
esac

$SUDO mkdir -p "${ZAPRET_DIR}"
$SUDO mkdir -p /etc/zapretcontrol
printf '%s\n' "${ZAPRET_DIR}" | $SUDO tee /etc/zapretcontrol/zapret.path >/dev/null

echo "== ${APP_NAME}: установка =="
echo "   zapret    : ${ZAPRET_DIR}"
echo "   исходники : ${SRC_DIR}"
echo "   программа : ${PREFIX}"
echo "   запуск    : ${BIN_DIR}/zapretcontrol"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Ошибка: нужен python3." >&2
    exit 1
fi

if ! python3 -c "import tkinter" >/dev/null 2>&1; then
    echo "Ошибка: в python3 нет tkinter (графическая библиотека)." >&2
    echo "  Debian/Ubuntu : sudo apt install python3-tk" >&2
    echo "  Fedora        : sudo dnf install python3-tkinter" >&2
    echo "  Arch          : sudo pacman -S tk" >&2
    exit 1
fi

echo "-- копирую файлы"
$SUDO mkdir -p "${PREFIX}" "${BIN_DIR}"
$SUDO rm -rf "${PREFIX}/zapretcontrol"
$SUDO cp -r "${SRC_DIR}/zapretcontrol" "${PREFIX}/"
$SUDO cp "${SRC_DIR}/main.py" "${PREFIX}/"
for extra in README.md LICENSE.txt; do
    [ -f "${SRC_DIR}/${extra}" ] && $SUDO cp "${SRC_DIR}/${extra}" "${PREFIX}/"
done

echo "-- создаю launcher"
LAUNCHER="$(mktemp)"
cat > "${LAUNCHER}" <<EOF
#!/usr/bin/env bash
# Запуск ${APP_NAME}
export PYTHONPATH="${PREFIX}\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 "${PREFIX}/main.py" "\$@"
EOF
$SUDO install -m 0755 "${LAUNCHER}" "${BIN_DIR}/zapretcontrol"
rm -f "${LAUNCHER}"

if [ -d "${DESKTOP_DIR}" ] || [ -n "${SUDO}" ]; then
    echo "-- ярлык в меню приложений"
    DESKTOP_FILE="$(mktemp)"
    cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=${APP_NAME}
GenericName=Менеджер zapret
Comment=Домены, поддомены, приложения и стратегии zapret
Exec=pkexec ${BIN_DIR}/zapretcontrol
Icon=preferences-system-network
Terminal=false
Categories=Network;Settings;Utility;
Keywords=zapret;dpi;discord;youtube;bypass;
EOF
    $SUDO mkdir -p "${DESKTOP_DIR}"
    $SUDO install -m 0644 "${DESKTOP_FILE}" "${DESKTOP_DIR}/zapretcontrol.desktop"
    rm -f "${DESKTOP_FILE}"
    command -v update-desktop-database >/dev/null 2>&1 && $SUDO update-desktop-database "${DESKTOP_DIR}" || true
fi

echo
echo "Готово. Запуск: zapretcontrol"
echo "Папка zapret запомнена: ${ZAPRET_DIR} (/etc/zapretcontrol/zapret.path)"
echo "Если сборки там ещё нет — распакуйте в неё zapret и запустите программу."
echo "Удаление: sudo bash ${SRC_DIR}/installer/linux/uninstall.sh"
