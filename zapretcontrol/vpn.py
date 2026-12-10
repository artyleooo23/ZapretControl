"""VPN-клиенты: поиск установленных, запуск и переключение «zapret ↔ VPN».

Зачем это в ZapretControl: zapret обходит DPI на уровне пакетов, но не спасает,
когда провайдер блокирует IP-адрес или сервис недоступен по гео-причине.
В этом случае нужен VPN. Здесь — список популярных клиентов (Happ, MantaRay,
2rayTun, Amnezia VPN, AdGuard VPN и другие), их поиск на компьютере и
аккуратное переключение: VPN и winws одновременно не работают.

Веса моделей и подписки не входят: клиент нужно установить и настроить самому.
"""

from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import core

#: Популярные клиенты. `paths` — типовые места установки с переменными среды,
#: `exes` — имена процессов (для поиска в PATH и остановки перед возвратом на zapret).
VPN_CLIENTS: tuple[dict, ...] = (
    {
        "key": "happ",
        "title": "Happ",
        "url": "https://happ.su",
        "hint": "Xray-клиент: нужен ключ или подписка от провайдера",
        "exes": ("Happ.exe", "happ.exe"),
        "paths": (
            "%LOCALAPPDATA%/Programs/Happ/Happ.exe",
            "%LOCALAPPDATA%/Happ/Happ.exe",
            "%APPDATA%/Happ/Happ.exe",
            "%PROGRAMFILES%/Happ/Happ.exe",
            "%PROGRAMFILES%/FlyFrogLLC/Happ/Happ.exe",
        ),
        "tokens": ("happ",),
    },
    {
        "key": "mantaray",
        "title": "MantaRay",
        "url": "https://mantatech.ltd/en/install/windows",
        "hint": "VLESS/REALITY/Hysteria2: нужен свой сервер или подписка",
        "exes": ("MantaRay.exe", "mantaray.exe"),
        "paths": (
            "%LOCALAPPDATA%/Programs/MantaRay/MantaRay.exe",
            "%LOCALAPPDATA%/MantaRay/MantaRay.exe",
            "%PROGRAMFILES%/MantaRay/MantaRay.exe",
            "%PROGRAMFILES%/MantaRay VPN/MantaRay.exe",
        ),
        "tokens": ("mantaray", "мантарей"),
    },
    {
        "key": "2raytun",
        "title": "2rayTun",
        "url": "https://2raytun.com",
        "hint": "клиент с подпиской; на ПК может быть только через эмулятор",
        "exes": ("2RayTun.exe", "2rayTun.exe", "2raytun.exe"),
        "paths": (
            "%LOCALAPPDATA%/Programs/2rayTun/2rayTun.exe",
            "%LOCALAPPDATA%/2rayTun/2rayTun.exe",
            "%PROGRAMFILES%/2rayTun/2rayTun.exe",
        ),
        "tokens": ("2raytun", "2ray tun"),
    },
    {
        "key": "amnezia",
        "title": "Amnezia VPN",
        "url": "https://amnezia.org/ru/downloads",
        "hint": "свой сервер Amnezia (VLESS/WireGuard/OpenVPN)",
        "exes": ("AmneziaVPN.exe", "amneziavpn.exe"),
        "paths": (
            "%PROGRAMFILES%/AmneziaVPN/AmneziaVPN.exe",
            "%PROGRAMFILES%/Amnezia VPN/AmneziaVPN.exe",
            "%PROGRAMFILES(x86)%/AmneziaVPN/AmneziaVPN.exe",
            "%LOCALAPPDATA%/Programs/AmneziaVPN/AmneziaVPN.exe",
        ),
        "tokens": ("amnezia",),
    },
    {
        "key": "adguard",
        "title": "AdGuard VPN",
        "url": "https://adguard-vpn.com/ru/welcome.html",
        "hint": "подписка AdGuard; умеет работать в режиме прокси",
        "exes": ("AdGuardVPN.exe", "AdGuardVpn.exe"),
        "paths": (
            "%PROGRAMFILES%/AdGuard/AdGuard VPN/AdGuardVPN.exe",
            "%PROGRAMFILES(x86)%/AdGuard/AdGuard VPN/AdGuardVPN.exe",
            "%PROGRAMFILES%/AdGuardVPN/AdGuardVPN.exe",
        ),
        "tokens": ("adguard vpn",),
    },
    {
        "key": "hiddify",
        "title": "Hiddify",
        "url": "https://github.com/hiddify/hiddify-app/releases",
        "hint": "бесплатный клиент с подписками и собственными конфигами",
        "exes": ("Hiddify.exe", "hiddify.exe"),
        "paths": (
            "%LOCALAPPDATA%/Programs/Hiddify/Hiddify.exe",
            "%LOCALAPPDATA%/Programs/Hiddify Next/Hiddify.exe",
            "%PROGRAMFILES%/Hiddify/Hiddify.exe",
        ),
        "tokens": ("hiddify",),
    },
    {
        "key": "v2rayn",
        "title": "v2rayN",
        "url": "https://github.com/2dust/v2rayN/releases",
        "hint": "классический клиент Xray (обычно портативный)",
        "exes": ("v2rayN.exe",),
        "paths": (
            "%LOCALAPPDATA%/Programs/v2rayN/v2rayN.exe",
            "%PROGRAMFILES%/v2rayN/v2rayN.exe",
            "%USERPROFILE%/Desktop/v2rayN/v2rayN.exe",
            "%USERPROFILE%/Downloads/v2rayN/v2rayN.exe",
        ),
        "tokens": ("v2rayn",),
    },
    {
        "key": "nekoray",
        "title": "NekoRay / Throne",
        "url": "https://github.com/throneproj/Throne/releases",
        "hint": "портативный клиент sing-box/Xray",
        "exes": ("nekoray.exe", "Throne.exe", "throne.exe"),
        "paths": (
            "%LOCALAPPDATA%/Programs/nekoray/nekoray.exe",
            "%LOCALAPPDATA%/Programs/Throne/Throne.exe",
            "%USERPROFILE%/Desktop/nekoray/nekoray.exe",
        ),
        "tokens": ("nekoray", "throne"),
    },
    {
        "key": "wireguard",
        "title": "WireGuard",
        "url": "https://www.wireguard.com/install/",
        "hint": "свой конфиг .conf от VPN-провайдера",
        "exes": ("wireguard.exe",),
        "paths": ("%PROGRAMFILES%/WireGuard/wireguard.exe", "%PROGRAMFILES%/WireGuard/wireguard.exe"),
        "tokens": ("wireguard",),
    },
    {
        "key": "openvpn",
        "title": "OpenVPN GUI",
        "url": "https://openvpn.net/community-downloads/",
        "hint": "свой .ovpn-конфиг",
        "exes": ("openvpn-gui.exe", "openvpn.exe"),
        "paths": (
            "%PROGRAMFILES%/OpenVPN/bin/openvpn-gui.exe",
            "%PROGRAMFILES(x86)%/OpenVPN/bin/openvpn-gui.exe",
            "%PROGRAMFILES%/OpenVPN Connect/OpenVPNConnect.exe",
        ),
        "tokens": ("openvpn",),
    },
    {
        "key": "clash",
        "title": "Clash Verge",
        "url": "https://github.com/clash-verge-rev/clash-verge-rev/releases",
        "hint": "sing-box/mihomo, подписка или конфиг",
        "exes": ("Clash Verge.exe", "clash-verge.exe", "mihomo.exe"),
        "paths": (
            "%LOCALAPPDATA%/Programs/Clash Verge/Clash Verge.exe",
            "%PROGRAMFILES%/Clash Verge/Clash Verge.exe",
        ),
        "tokens": ("clash verge", "clash-verge"),
    },
    {
        "key": "outline",
        "title": "Outline",
        "url": "https://getoutline.org/",
        "hint": "ключ доступа Outline от вашего сервера",
        "exes": ("Outline.exe", "outline.exe"),
        "paths": ("%LOCALAPPDATA%/Programs/Outline/Outline.exe", "%PROGRAMFILES%/Outline/Outline.exe"),
        "tokens": ("outline",),
    },
    {
        "key": "proton",
        "title": "Proton VPN",
        "url": "https://protonvpn.com/download",
        "hint": "бесплатный тариф без логов",
        "exes": ("ProtonVPN.exe", "ProtonVPN.Launcher.exe"),
        "paths": (
            "%PROGRAMFILES%/Proton/Proton VPN/ProtonVPN.exe",
            "%PROGRAMFILES%/ProtonVPN/ProtonVPN.exe",
            "%LOCALAPPDATA%/Programs/ProtonVPN/ProtonVPN.exe",
        ),
        "tokens": ("proton vpn", "protonvpn"),
    },
    {
        "key": "windscribe",
        "title": "Windscribe",
        "url": "https://windscribe.com/download",
        "hint": "есть бесплатный лимит трафика",
        "exes": ("Windscribe.exe",),
        "paths": ("%PROGRAMFILES%/Windscribe/Windscribe.exe", "%PROGRAMFILES(x86)%/Windscribe/Windscribe.exe"),
        "tokens": ("windscribe",),
    },
    {
        "key": "nordvpn",
        "title": "NordVPN",
        "url": "https://nordvpn.com/download/",
        "hint": "платная подписка",
        "exes": ("NordVPN.exe",),
        "paths": ("%PROGRAMFILES%/NordVPN/NordVPN.exe", "%PROGRAMFILES(x86)%/NordVPN/NordVPN.exe"),
        "tokens": ("nordvpn",),
    },
)

#: Слова в описании сетевого адаптера, по которым видно активный VPN-туннель.
TUNNEL_KEYWORDS = (
    "wintun",
    "wireguard",
    "tap-windows",
    "tap adapter",
    "openvpn",
    "amnezia",
    "hiddify",
    "sing-box",
    "singbox",
    "clash",
    "mihomo",
    "outline",
    "proton",
    "adguard",
    "windscribe",
    "nordvpn",
    "v2ray",
    "xray",
    "vpn",
    "flyfrog",
    "mantaray",
)
#: Это тоже VPN-адаптеры, но не для выхода в интернет, а для локальных сетей игр:
#: их нельзя считать «VPN включён» — иначе отчёт будет врать.
TUNNEL_EXCLUDED = ("radmin", "hamachi", "zerotier", "tailscale", "teredo", "isatap", "pseudo-interface")


def _looks_like_tunnel(text: str) -> bool:
    low = text.lower()
    if any(word in low for word in TUNNEL_EXCLUDED):
        return False
    return any(word in low for word in TUNNEL_KEYWORDS)


_WIN_VAR = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")


def _expand(path_template: str) -> Path:
    """Раскрыть переменные вида %LOCALAPPDATA% и ~ в пути.

    Шаблоны берутся из реестра Windows и содержат %VAR%, но os.path.expandvars
    раскрывает такой синтаксис только на Windows — на Linux раскрываем сами.
    Неизвестная переменная остаётся как есть.
    """
    text = os.path.expandvars(path_template)
    text = _WIN_VAR.sub(lambda m: os.environ.get(m.group(1), m.group(0)), text)
    return Path(text.replace("/", os.sep))


def _registry_icons() -> list[tuple[str, Path]]:
    """DisplayName + путь к exe из списка установленных программ Windows."""
    if not core.IS_WINDOWS:
        return []
    try:
        import winreg
    except ImportError:
        return []
    result: list[tuple[str, Path]] = []
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for index in range(count):
                    try:
                        sub_name = winreg.EnumKey(key, index)
                        with winreg.OpenKey(key, sub_name) as sub:
                            display, _ = winreg.QueryValueEx(sub, "DisplayName")
                            icon, _ = winreg.QueryValueEx(sub, "DisplayIcon")
                    except OSError:
                        continue
                    raw = str(icon or "").strip().strip('"')
                    if not raw:
                        continue
                    raw = raw.split(",")[0].strip()
                    candidate = Path(os.path.expandvars(raw))
                    if candidate.suffix.lower() == ".exe":
                        result.append((str(display or "").lower(), candidate))
        except OSError:
            continue
    return result


def _match_registry(client: dict, icons: list[tuple[str, Path]]) -> Path | None:
    for display, path in icons:
        if not path.is_file():
            continue
        name = display.lower()
        if any(token in name for token in client["tokens"]):
            return path
    return None


def detect_vpn_clients() -> list[dict]:
    """Все известные клиенты: у найденных заполнен path, у остальных detected=False."""
    icons = _registry_icons()
    result: list[dict] = []
    for client in VPN_CLIENTS:
        path: Path | None = None
        for template in client["paths"]:
            candidate = _expand(template)
            if candidate.is_file():
                path = candidate
                break
        if path is None:
            for exe in client["exes"]:
                found = shutil.which(exe)
                if found:
                    path = Path(found)
                    break
        if path is None:
            path = _match_registry(client, icons)
        result.append(
            {
                "key": client["key"],
                "title": client["title"],
                "url": client["url"],
                "hint": client["hint"],
                "path": str(path) if path else "",
                "detected": path is not None,
                "exes": list(client["exes"]),
            }
        )
    return result


def find_client(key: str) -> dict | None:
    return next((client for client in detect_vpn_clients() if client["key"] == key), None)


def _run(cmd: list[str], timeout: float = 8.0) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            cmd, capture_output=True, timeout=timeout, creationflags=core.CREATE_NO_WINDOW
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    output = (completed.stdout or b"") + (completed.stderr or b"")
    return completed.returncode, output.decode("utf-8", "replace")


def process_running(exe: str) -> bool:
    if not core.IS_WINDOWS:
        code, _ = _run(["pgrep", "-f", exe], timeout=5)
        return code == 0
    code, out = _run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"], timeout=8)
    return code == 0 and exe.lower() in out.lower()


def detected_running() -> list[dict]:
    """Найденные клиенты, которые сейчас запущены."""
    return [item for item in detect_vpn_clients() if item["detected"] and any(process_running(exe) for exe in item["exes"])]


def active_tunnels() -> list[str]:
    """Имена сетевых адаптеров, похожих на активный VPN-туннель."""
    if core.IS_WINDOWS:
        code, out = _run(["getmac", "/v", "/fo", "csv", "/nh"], timeout=10)
        if code == 0 and out.strip():
            names: list[str] = []
            for row in csv.reader(out.splitlines()):
                if len(row) < 4:
                    continue
                connection, adapter, transport = row[0], row[1], row[3]
                haystack = f"{connection} {adapter} {transport}".lower()
                if "disconnected" in haystack or "не подключен" in haystack:
                    continue
                if _looks_like_tunnel(haystack):
                    label = connection or adapter
                    if label and label not in names:
                        names.append(label)
            if names:
                return names
        code, out = _run(["ipconfig", "/all"], timeout=10)
        if code == 0:
            found: list[str] = []
            for line in out.splitlines():
                low = line.lower()
                # Название адаптера бывает и «Адаптер Ethernet», и «Unknown adapter»:
                # ищем только строки-заголовки, а не параметры внутри блока.
                if not any(part in low for part in ("adapter", "адаптер")):
                    continue
                if not _looks_like_tunnel(low):
                    continue
                label = line.strip().rstrip(":").strip()
                if label and label not in found:
                    found.append(label)
            return found
        return []
    code, out = _run(["ip", "-o", "link", "show", "up"], timeout=6)
    if code != 0:
        return []
    return [
        line.split(":", 2)[1].strip()
        for line in out.splitlines()
        if _looks_like_tunnel(line)
    ]


def vpn_active() -> bool:
    return bool(active_tunnels() or detected_running())


def vpn_status(cfg: dict | None = None) -> dict:
    cfg = cfg or {}
    name = str(cfg.get("service_name") or "zapret")
    return {
        "active": vpn_active(),
        "tunnels": active_tunnels(),
        "clients": detected_running(),
        "zapret": core.service_status(name),
        "engine": core.is_engine_running(),
    }


def launch_vpn(profile: dict) -> subprocess.Popen:
    """Запускает VPN-клиент без ожидания (сам клиент подключается отдельно)."""
    path = Path(str(profile.get("path") or ""))
    if not path.is_file():
        raise FileNotFoundError(f"VPN-клиент не найден: {path or 'путь не задан'}")
    return subprocess.Popen(
        [str(path)],
        cwd=str(path.parent),
        creationflags=core.CREATE_NO_WINDOW if hasattr(core, "CREATE_NO_WINDOW") else 0,
    )


def activate_vpn(profile: dict, cfg: dict | None = None, log=None) -> dict:
    """Переключает компьютер с zapret на VPN.

    Останавливает службу и winws (иначе WinDivert и VPN-туннель конфликтуют),
    затем запускает клиент. Подключение внутри клиента делает пользователь.
    """
    emit = log or (lambda _text: None)
    cfg = cfg or {}
    name = str(cfg.get("service_name") or "zapret")
    report = {"client": profile.get("key", ""), "started": False, "zapret_stopped": False, "tunnels": []}

    status = core.service_status(name)
    if status["running"]:
        if core.is_admin():
            emit(f"Останавливаю службу {name}, чтобы она не мешала VPN…")
            emit(core.service_action("stop", name).replace("\n", " ").strip())
            report["zapret_stopped"] = True
        else:
            emit("Служба zapret работает: без прав администратора её не остановить. VPN может не подключиться.")
    else:
        report["zapret_stopped"] = True
    emit(core.stop_zapret(silent=True))

    try:
        launch_vpn(profile)
    except OSError as exc:
        raise RuntimeError(f"Не удалось запустить {profile.get('title')}: {exc}") from exc
    report["started"] = True
    emit(f"Запущен {profile.get('title')}. Включите подключение в окне клиента.")
    time.sleep(2.5)
    report["tunnels"] = active_tunnels()
    if report["tunnels"]:
        emit("VPN-туннель активен: " + ", ".join(report["tunnels"]))
    else:
        emit("Туннель пока не виден — нажмите «Подключиться» в клиенте и проверьте снова.")
    return report


def deactivate_vpn(cfg: dict | None = None, log=None) -> dict:
    """Возвращает с zapret: закрывает VPN-клиенты и запускает службу zapret."""
    emit = log or (lambda _text: None)
    cfg = cfg or {}
    name = str(cfg.get("service_name") or "zapret")
    report = {"closed": [], "started": False}
    running = detected_running()
    if not running:
        emit("Запущенных VPN-клиентов не найдено.")
    for client in running:
        for exe in client["exes"]:
            if not process_running(exe):
                continue
            code, _ = _run(["taskkill", "/IM", exe, "/F", "/T"], timeout=10) if core.IS_WINDOWS else _run(["pkill", "-f", exe], timeout=10)
            if code == 0:
                report["closed"].append(client["title"])
                emit(f"Закрыт {client['title']} ({exe})")
                break
    status = core.service_status(name)
    if status["installed"]:
        emit(core.service_action("start", name).replace("\n", " ").strip())
        report["started"] = True
    else:
        emit("Служба zapret не установлена — запустите стратегию на вкладке «Стратегии».")
    return report


def vpn_help_text() -> str:
    """Короткая памятка, которую показывает вкладка VPN и ИИ-ассистент."""
    return (
        "VPN и zapret одновременно не работают: они перехватывают один и тот же трафик.\n"
        "Порядок: «Включить VPN» останавливает zapret и открывает выбранный клиент;\n"
        "«Вернуться на zapret» закрывает клиент и снова запускает службу.\n\n"
        "Клиенту нужна подписка или свой сервер — программа не продаёт и не настраивает доступ.\n"
        "Ссылки на официальные страницы загрузки — кнопкой «Скачать» рядом с клиентом."
    )
