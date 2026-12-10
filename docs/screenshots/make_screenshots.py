"""Снимает окно ZapretControl для README (демо-данные, не трогает настройки).

Запуск:  python docs/screenshots/make_screenshots.py
Результат: docs/screenshots/01-main.png … 04-repair.png
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from PIL import ImageGrab  # noqa: E402

from zapretcontrol import core, vpn  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
DEMO = Path(ROOT / "build" / "shot-demo").resolve()

INCLUDE = [
    "youtube.com",
    "googlevideo.com",
    "discord.com",
    "discordapp.net",
    "telegram.org",
    "t.me",
    "soundcloud.com",
    "spotify.com",
    "claude.ai",
    "chatgpt.com",
    "instagram.com",
    "rutracker.org",
]
EXCLUDE = ["gosuslugi.ru", "sberbank.ru", "localhost"]


def make_demo_build() -> Path:
    if DEMO.exists():
        shutil.rmtree(DEMO)
    build = DEMO / "z"
    (build / "bin").mkdir(parents=True)
    (build / "bin" / "winws.exe").write_bytes(b"MZ")
    lists = build / "lists"
    lists.mkdir()
    (lists / "list-general-user.txt").write_text(
        "# ZapretControl: пользовательский список\n" + "\n".join(INCLUDE) + "\n", encoding="utf-8"
    )
    (lists / "list-exclude-user.txt").write_text(
        "# ZapretControl: исключения\n" + "\n".join(EXCLUDE) + "\n", encoding="utf-8"
    )
    (lists / "list-general.txt").write_text("youtube.com\ndiscord.com\n", encoding="utf-8")
    (lists / "list-google.txt").write_text("google.com\n", encoding="utf-8")
    (lists / "ipset-all.txt").write_text(
        "149.154.160.0/20\n91.108.4.0/22\n# ZapretControl\n", encoding="utf-8"
    )
    (build / "service.bat").write_text('set "LOCAL_VERSION=2.0.0"\n', encoding="utf-8")
    (build / "general.bat").write_text(
        "@echo off\n"
        'set "BIN=%~dp0bin\\"\n'
        'start "zapret: %~n0" /min "%BIN%winws.exe" --wf-tcp=80,443 --wf-udp=443 '
        '--filter-udp=443 --hostlist="%~dp0lists\\list-general.txt" '
        "--dpi-desync=fake --dpi-desync-repeats=6\n",
        encoding="utf-8",
    )
    (build / "general (ALT).bat").write_text("@echo off\n", encoding="utf-8")
    return DEMO


CFG = {
    "zapret_dir": str(DEMO / "z"),
    "theme": "dark",
    "service_name": "zapret",
    "strategy": "general.bat",
    "auto_check_updates": False,
    "vpn_auto_suggest": False,
    "simple_sites": ["youtube.com", "discord.com", "rutracker.org"],
}

core.load_config = lambda: dict(CFG)  # noqa: SLF001
core.save_config = lambda cfg: None  # noqa: SLF001
core.is_admin = lambda: True
core.is_engine_running = lambda: False
core.service_status = lambda name="zapret": {"state": "running", "running": True, "detail": ""}
core.check_zapret_update = lambda *a, **k: {
    "latest": "2.0.0",
    "installed": "2.0.0",
    "update_available": False,
    "notes": "",
    "url": "",
}

vpn.detect_vpn_clients = lambda cfg=None: [
    {
        "key": "warp",
        "title": "Cloudflare WARP",
        "path": r"C:\Program Files\Cloudflare\Cloudflare WARP\warp-cli.exe",
        "detected": True,
        "hint": "WireGuard-туннель, работает без логина",
        "url": "https://1.1.1.1/",
    },
    {
        "key": "wireguard",
        "title": "WireGuard",
        "path": r"C:\Program Files\WireGuard\wireguard.exe",
        "detected": True,
        "hint": "свой конфиг, туннели видны в трее",
        "url": "https://www.wireguard.com/install/",
    },
    {
        "key": "openvpn",
        "title": "OpenVPN GUI",
        "path": r"C:\Program Files\OpenVPN\bin\openvpn-gui.exe",
        "detected": True,
        "hint": "классический .ovpn, удобно переключать профили",
        "url": "https://openvpn.net/community-downloads/",
    },
    {
        "key": "nekoray",
        "title": "Nekoray",
        "path": "",
        "detected": False,
        "hint": "sing-box / Xray, VLESS и Shadowsocks",
        "url": "https://github.com/MatsuriDayo/nekoray/releases",
    },
    {
        "key": "v2ray",
        "title": "v2rayN",
        "path": "",
        "detected": False,
        "hint": "подписки и несколько серверов сразу",
        "url": "https://github.com/2dust/v2rayN/releases",
    },
]

vpn.vpn_status = lambda cfg=None: {
    "active": False,
    "tunnels": [],
    "clients": [],
    "zapret": {"state": "running", "running": True},
}


def pump(app, seconds: float = 1.0) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def outer_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = ctypes.wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def top_hwnd(widget) -> int:
    hwnd = widget.winfo_id()
    parent = ctypes.windll.user32.GetParent(hwnd)
    while parent:
        hwnd, parent = parent, ctypes.windll.user32.GetParent(parent)
    return hwnd


def work_area() -> tuple[int, int, int, int]:
    rect = ctypes.wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right, rect.bottom


def shoot(app, name: str) -> None:
    app.lift()
    app.focus_force()
    pump(app, 0.45)
    hwnd = top_hwnd(app)
    left, top, right, bottom = outer_rect(hwnd)
    show_top, show_bottom = work_area()[1], work_area()[3]
    # панель задач не должна попадать в кадр
    top = max(top, show_top)
    bottom = min(bottom, show_bottom)
    img = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True).convert("RGB")
    colors = img.getcolors(maxcolors=1_000_000) or []
    if not colors or max(count for count, _ in colors) > img.width * img.height * 0.99:
        raise SystemExit(f"{name}: снимок пустой/одноцветный — вероятно, нет видимой сессии")
    path = OUT / name
    img.save(path, optimize=True)
    print(f"{path.name}: {img.width}x{img.height}, {path.stat().st_size // 1024} КБ")


REPAIR_LOG = """Проверяю домены (DNS → TCP :443 → TLS)…
  youtube.com          доступен
  googlevideo.com      доступен
  discord.com          доступен
  telegram.org         доступен
  soundcloud.com       доступен
  spotify.com          доступен
  claude.ai            доступен
  chatgpt.com          доступен
  instagram.com        доступен
  rutracker.org        доступен
Списки: 12 доменов уже есть, добавляю 3 недостающих.
ipset: сети Telegram на месте (149.154.160.0/20, 91.108.4.0/22).
Перезапускаю службу zapret…
Готово успешно: 10 из 10 сервисов открываются."""

SIMPLE_LOG = """Домен: rutracker.org
Добавляю корень в list-general-user.txt — готово.
Ищу поддомены (crt.sh + DNS)…
  rutracker.net, static.rutracker.cc, rutracker.me — добавлены.
Проверяю страницу https://rutracker.org/forum/index.php …
  TLS в порядке, страница получена (HTTP 200) — открывается.
Итог: сайт добавлен, списки применены, служба перезапущена."""


def main() -> int:
    make_demo_build()
    OUT.mkdir(parents=True, exist_ok=True)

    from zapretcontrol.gui import ZapretControlApp

    app = ZapretControlApp()
    width = min(1280, app.winfo_screenwidth() - 40)
    height = min(800, app.winfo_screenheight() - 90)
    app.geometry(f"{width}x{height}+20+10")
    pump(app, 3.0)

    if not app.zapret_dir:
        raise SystemExit("демо-сборка не подключилась")

    # в кадре не должно быть путей этого компьютера
    app.var_zdir.set(r"C:\zapret")
    app.lbl_zdir.configure(text=r"сборка: C:\zapret\z")

    # 01 — домены
    app.nb.select(app.nb.tabs()[5])
    app.refresh_domains()
    pump(app, 0.8)
    shoot(app, "01-main.png")

    # 02 — простой режим
    app.var_simple_site.set("https://rutracker.org/forum/index.php")
    app._clear_simple()
    for line in SIMPLE_LOG.splitlines():
        app._simple_log(line)
    app.refresh_simple_sites()
    app.nb.select(app.tab_simple)
    pump(app, 0.8)
    shoot(app, "02-simple.png")

    # 03 — VPN
    app.nb.select(app.tab_vpn)
    app.refresh_vpn()
    pump(app, 1.2)
    app.lbl_vpn_state.configure(text="VPN выключен · работает zapret")
    app.lbl_vpn_tunnels.configure(
        text="Служба zapret: running · WireGuard найден, туннель не поднят"
    )
    for line in (
        "Ищу VPN-клиенты…",
        "Найдено 3 клиента: Cloudflare WARP, WireGuard, OpenVPN GUI.",
        "Активных туннелей нет — zapret работает.",
    ):
        app._vpn_log(line)
    pump(app, 0.6)
    shoot(app, "03-vpn.png")

    # 04 — ремонт
    app.nb.select(app.tab_repair)
    app.txt_repair.configure(state="normal")
    app.txt_repair.delete("1.0", "end")
    app.txt_repair.insert("end", REPAIR_LOG + "\n")
    app.txt_repair.configure(state="disabled")
    pump(app, 0.8)
    shoot(app, "04-repair.png")

    app._stopping = True
    app.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
