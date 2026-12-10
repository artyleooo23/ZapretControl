"""Ядро ZapretControl.

Здесь нет ни одной строчки интерфейса: только работа с каталогом zapret,
списками доменов/IP, поиском поддоменов, профилями приложений,
стратегиями запуска (winws) и системной службой.

Поддерживаются две платформы:
  * Windows  — Flowseal/zapret-discord-youtube (bin\\winws.exe, lists\\*.txt);
  * Linux    — bol-van/zapret (/opt/zapret, nfqws, ipset\\zapret-hosts-user.txt).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence

APP_NAME = "ZapretControl"
VERSION = "1.1.0"
IS_WINDOWS = os.name == "nt"

#: Порты, которые открывает winws в обычном режиме.
DEFAULT_TCP = "80,443"
DEFAULT_UDP = "443"
#: Расширенный фильтр (аналог Game Filter): под него попадают любые приложения.
WIDE_TCP = "80,443,1024-65535"
WIDE_UDP = "443,1024-65535"

CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
CREATE_NEW_PROCESS_GROUP = 0x00000200 if IS_WINDOWS else 0


# --------------------------------------------------------------------------
# Конфигурация
# --------------------------------------------------------------------------

DEFAULT_CONFIG: dict = {
    "zapret_dir": "",
    "service_name": "zapret",
    "strategy": "",
    "wide_ports": True,
    "stop_zapret_on_app_exit": False,
    "auto_backup": True,
    "apps": [],
    #: Пути программ, отмеченных галочками на вкладке «Приложения».
    "apps_needed": [],
    "include_file": "",
    "exclude_file": "",
    "ipset_file": "",
    "ipset_exclude_file": "",
    # --- расширенные настройки (вкладка «Настройки») ---
    #: Сколько секунд ждать ответа при проверке домена.
    "check_timeout": 8.0,
    #: Перезапускать службу сразу после правки списков.
    "auto_restart": True,
    #: Проверять обновления zapret при запуске.
    "auto_check_updates": False,
    #: light | dark
    "theme": "light",
    #: Запускать программу вместе с Windows.
    "autostart": False,
    #: ИИ-ассистент и локальная модель Qwen (Ollama / LM Studio).
    "assistant_enabled": True,
    "qwen_enabled": False,
    "qwen_endpoint": "http://127.0.0.1:11434",
    "qwen_model": "qwen2.5:3b-instruct",
    #: VPN-запасной вариант: предлагать, когда zapret не справился.
    "vpn_auto_suggest": True,
    "vpn_last_client": "",
    #: Простой режим: искать поддомены и IP, проверять результат.
    "simple_subdomains": True,
    "simple_ips": False,
    "simple_verify": True,
    "simple_max_subdomains": 300,
    #: Сайты, добавленные простым режимом (последние сверху).
    "simple_sites": [],
}

_BOOL_KEYS = (
    "wide_ports",
    "stop_zapret_on_app_exit",
    "auto_backup",
    "auto_restart",
    "auto_check_updates",
    "autostart",
    "assistant_enabled",
    "qwen_enabled",
    "vpn_auto_suggest",
    "simple_subdomains",
    "simple_ips",
    "simple_verify",
)
_STR_KEYS = (
    "zapret_dir",
    "service_name",
    "strategy",
    "theme",
    "qwen_endpoint",
    "qwen_model",
    "vpn_last_client",
    "include_file",
    "exclude_file",
    "ipset_file",
    "ipset_exclude_file",
)


def sanitize_config(cfg: dict) -> dict:
    """Приводит загруженные настройки к ожидаемым типам.

    config.json может быть правлен вручную или остаться от старой версии;
    интерфейс не должен падать из-за строки вместо числа.
    """
    for key in _BOOL_KEYS:
        cfg[key] = bool(cfg.get(key, DEFAULT_CONFIG[key]))
    for key in _STR_KEYS:
        value = cfg.get(key, DEFAULT_CONFIG[key])
        cfg[key] = value.strip() if isinstance(value, str) else str(value or "")
    if cfg["theme"] not in {"light", "dark"}:
        cfg["theme"] = "light"
    try:
        cfg["check_timeout"] = min(60.0, max(1.0, float(cfg.get("check_timeout", 8.0))))
    except (TypeError, ValueError):
        cfg["check_timeout"] = 8.0
    try:
        cfg["simple_max_subdomains"] = min(2000, max(10, int(cfg.get("simple_max_subdomains", 300))))
    except (TypeError, ValueError):
        cfg["simple_max_subdomains"] = 300
    sites = cfg.get("simple_sites")
    cfg["simple_sites"] = [s for s in sites if isinstance(s, str)] if isinstance(sites, list) else []
    return cfg

CONFIG_FILENAME = "config.json"


def config_dir() -> Path:
    """Каталог, где лежат настройки, бэкапы и журнал."""
    if IS_WINDOWS:
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "zapretcontrol"


def config_path() -> Path:
    return config_dir() / CONFIG_FILENAME


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    path = config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key, value in raw.items():
                if key in cfg:
                    cfg[key] = value
    except (OSError, ValueError):
        pass
    cfg["apps"] = [a for a in cfg.get("apps", []) if isinstance(a, dict)]
    needed = cfg.get("apps_needed")
    cfg["apps_needed"] = [p for p in needed if isinstance(p, str)] if isinstance(needed, list) else []
    return sanitize_config(cfg)


def save_config(cfg: dict) -> None:
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = config_path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------
# Домены и IP
# --------------------------------------------------------------------------

_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")


def normalize_domain(raw: str) -> str | None:
    """Приводит ввод пользователя к «чистому» домену или возвращает None.

    Понимает ссылки, порты, пути, `*.домен`, префикс строгого совпадения `^`,
    кириллицу (переводит в punycode) и лишние точки.
    """
    if not raw:
        return None
    value = raw.strip().strip('"').strip("'").lower()
    if not value or value.startswith("#") or value.startswith(";"):
        return None
    value = re.sub(r"^[a-z][a-z0-9+.-]*://", "", value)  # scheme://
    value = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    value = value.rsplit("@", 1)[-1]  # user@host
    value = value.lstrip("^").lstrip("*").lstrip(".")
    value = value.rstrip(".")
    if value.startswith("["):  # [::1]:443
        return None
    if re.fullmatch(r".*:\d{1,5}", value):
        value = value.rsplit(":", 1)[0]
    value = value.strip(".")
    if not value or "." not in value:
        return None
    if _is_ip(value):
        return None
    try:
        value = ".".join(
            label.encode("idna").decode("ascii") if not label.isascii() else label
            for label in value.split(".")
        )
    except UnicodeError:
        return None
    if not _DOMAIN_RE.match(value):
        return None
    if re.search(r"[^a-z0-9.\-]", value):
        return None
    return value


def is_subdomain(child: str, parent: str) -> bool:
    child, parent = child.lower(), parent.lower()
    return child != parent and child.endswith("." + parent)


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def normalize_cidr(raw: str) -> str | None:
    """Принимает IP или CIDR, возвращает каноническую запись сети."""
    value = (raw or "").strip().strip('"')
    if not value or value.startswith(("#", ";")):
        return None
    if "/" not in value:
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            return None
        return f"{ip}/{ip.max_prefixlen}" if ip.version == 4 else str(ip)
    try:
        return str(ipaddress.ip_network(value, strict=False))
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Файлы списков zapret
# --------------------------------------------------------------------------

_COMMENT_PREFIXES = ("#", ";", "/")


def iter_host_lines(text: str) -> Iterable[str]:
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        value = line.strip()
        if not value or value.startswith(_COMMENT_PREFIXES):
            continue
        yield value


def parse_host_entry(line: str) -> str | None:
    """Достаёт домен из строки списка (учитывает `^` и `*.`)."""
    value = line.strip().lower()
    if not value or value.startswith(_COMMENT_PREFIXES):
        return None
    value = value.lstrip("^").lstrip("*").lstrip(".").rstrip(".")
    return value or None


class ZapretLists:
    """Списки доменов и IP конкретной установки zapret."""

    def __init__(
        self,
        zapret_dir: Path | str,
        cfg: dict | None = None,
        *,
        create: bool = False,
        paths_override: dict[str, Path | None] | None = None,
    ):
        self.zapret_dir = Path(zapret_dir)
        self.cfg = cfg or {}
        self.paths = resolve_list_paths(self.zapret_dir, self.cfg)
        for key, value in (paths_override or {}).items():
            if value is not None and key in self.paths:
                self.paths[key] = Path(value)
        if create:
            for key in ("include", "exclude"):
                path = self.paths[key]
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    path.write_text("# ZapretControl: пользовательский список\n", encoding="utf-8")

    # -- пути ------------------------------------------------------------
    @property
    def include(self) -> Path:
        return self.paths["include"]

    @property
    def exclude(self) -> Path:
        return self.paths["exclude"]

    @property
    def ipset(self) -> Path:
        return self.paths["ipset"]

    @property
    def ipset_exclude(self) -> Path:
        return self.paths["ipset_exclude"]

    # -- чтение ----------------------------------------------------------
    def _read(self, path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return ""

    def _write(self, path: Path, text: str) -> None:
        write_text_preserving(path, text)

    def hosts(self, path: Path) -> list[str]:
        result = []
        for line in iter_host_lines(self._read(path)):
            host = parse_host_entry(line)
            if host:
                result.append(host)
        return result

    def existing_hosts(self, path: Path) -> set[str]:
        return set(self.hosts(path))

    # -- запись ----------------------------------------------------------
    def backup(self, path: Path) -> Path | None:
        if not path.exists() or not self.cfg.get("auto_backup", True):
            return None
        directory = config_dir() / "backups"
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = directory / f"{path.stem}.{stamp}{path.suffix}.bak"
        try:
            shutil.copy2(path, target)
        except OSError:
            return None
        self._trim_backups(directory, path.stem)
        return target

    @staticmethod
    def _trim_backups(directory: Path, stem: str, keep: int = 15) -> None:
        files = sorted(directory.glob(f"{stem}.*.bak"), key=lambda p: p.name)
        for old in files[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass

    def add_hosts(self, path: Path, domains: Sequence[str], note: str = "") -> list[str]:
        """Добавляет домены, которых ещё нет в файле. Возвращает добавленные."""
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.existing_hosts(path)
        fresh: list[str] = []
        for domain in domains:
            norm = normalize_domain(domain) or (domain.strip().lower() or None)
            if norm and norm not in existing and norm not in fresh:
                fresh.append(norm)
        if not fresh:
            return []
        self.backup(path)
        text = self._read(path)
        if text and not text.endswith("\n"):
            text += "\n"
        if not text:
            text = "# ZapretControl: пользовательский список\n"
        if note:
            text += f"# {note} ({datetime.now():%Y-%m-%d %H:%M})\n"
        text += "\n".join(fresh) + "\n"
        self._write(path, text)
        return fresh

    def remove_hosts(self, path: Path, domains: Iterable[str]) -> int:
        targets = {d.strip().lower() for d in domains if d.strip()}
        if not targets or not path.exists():
            return 0
        removed = 0
        keep: list[str] = []
        for raw in self._read(path).replace("\r\n", "\n").split("\n"):
            host = parse_host_entry(raw)
            if host and host in targets:
                removed += 1
                continue
            keep.append(raw)
        if removed:
            self.backup(path)
            self._write(path, "\n".join(keep).rstrip("\n") + "\n")
        return removed

    def add_ips(self, path: Path, values: Sequence[str], note: str = "") -> list[str]:
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = {ln.strip().lower() for ln in self._read(path).split("\n")}
        fresh: list[str] = []
        for value in values:
            norm = normalize_cidr(value)
            if norm and norm not in existing and norm not in fresh:
                fresh.append(norm)
        if not fresh:
            return []
        self.backup(path)
        text = self._read(path)
        if text and not text.endswith("\n"):
            text += "\n"
        if note:
            text += f"# {note} ({datetime.now():%Y-%m-%d %H:%M})\n"
        text += "\n".join(fresh) + "\n"
        self._write(path, text)
        return fresh


def resolve_list_paths(zapret_dir: Path | str, cfg: dict | None = None) -> dict[str, Path]:
    """Определяет, какие файлы списков использовать для этой установки."""
    root = Path(zapret_dir)
    cfg = cfg or {}
    lists = root / "lists"
    ipset = root / "ipset"

    def pick(key: str, candidates: Sequence[Path], fallback: Path) -> Path:
        custom = str(cfg.get(key) or "").strip()
        if custom:
            path = Path(custom)
            return path if path.is_absolute() else root / path
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return fallback

    return {
        "include": pick(
            "include_file",
            [
                lists / "list-general-user.txt",
                lists / "list-general.txt",
                ipset / "zapret-hosts-user.txt",
            ],
            lists / "list-general-user.txt" if (lists.exists() or IS_WINDOWS) else ipset / "zapret-hosts-user.txt",
        ),
        "exclude": pick(
            "exclude_file",
            [
                lists / "list-exclude-user.txt",
                ipset / "zapret-hosts-user-exclude.txt",
            ],
            lists / "list-exclude-user.txt" if (lists.exists() or IS_WINDOWS) else ipset / "zapret-hosts-user-exclude.txt",
        ),
        "ipset": pick(
            "ipset_file",
            [
                lists / "ipset-all.txt",
                ipset / "zapret-ip-user.txt",
            ],
            lists / "ipset-all.txt" if (lists.exists() or IS_WINDOWS) else ipset / "zapret-ip-user.txt",
        ),
        "ipset_exclude": pick(
            "ipset_exclude_file",
            [
                lists / "ipset-exclude-user.txt",
                ipset / "zapret-ip-exclude.txt",
            ],
            lists / "ipset-exclude-user.txt" if (lists.exists() or IS_WINDOWS) else ipset / "zapret-ip-exclude.txt",
        ),
    }


# --------------------------------------------------------------------------
# Поиск установки zapret
# --------------------------------------------------------------------------

def is_zapret_dir(path: Path | str) -> bool:
    """Строгая проверка: папка действительно похожа на zapret, а не на что-то с `config/`."""
    root = Path(path)
    if not root.is_dir():
        return False
    if (root / "bin" / "winws.exe").is_file() or (root / "winws.exe").is_file():
        return True
    if (root / "bin" / "WinDivert.dll").is_file() or (root / "WinDivert.dll").is_file():
        return True
    lists = root / "lists"
    if lists.is_dir() and any(lists.glob("list-*.txt")):
        return True
    if (root / "nfqws").is_file() or (root / "nfqws2").is_file():
        return True
    if (root / "init.d").is_dir() and (root / "config").is_file():
        return True
    ipset = root / "ipset"
    if ipset.is_dir() and any(ipset.glob("zapret-*.txt")):
        return True
    return False


def default_zapret_base() -> Path:
    """Папка, куда по умолчанию «ставится» zapret (у неё спрашивает установщик)."""
    return Path("C:/zapret") if IS_WINDOWS else Path("/opt/zapret")


def _portable_path_file() -> Path | None:
    """`zapret-path.ini` рядом с exe — запасной вариант для портативной сборки."""
    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
    else:
        executable_dir = Path(__file__).resolve().parent.parent
    for folder in (executable_dir, Path.cwd()):
        ini = folder / "zapret-path.ini"
        try:
            text = ini.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip().lower() == "dir" and value.strip():
                return Path(value.strip().strip('"'))
    return None


def installer_zapret_path() -> Path | None:
    """Путь, который запомнил установщик: реестр Windows / /etc/zapretcontrol."""
    if IS_WINDOWS:
        try:
            import winreg
        except ImportError:
            return None
        for hive, key in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ZapretControl"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\ZapretControl"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    value, _ = winreg.QueryValueEx(handle, "ZapretDir")
            except OSError:
                continue
            text = str(value or "").strip()
            if text:
                return Path(text)
        return _portable_path_file()
    try:
        text = Path("/etc/zapretcontrol/zapret.path").read_text(encoding="utf-8").strip()
    except OSError:
        text = ""
    return Path(text) if text else _portable_path_file()


def resolve_zapret_root(path: Path | str) -> Path | None:
    """Принимает и сам каталог zapret, и базовую папку с несколькими сборками.

    Пример: `C:\\zapret` содержит `z\\` (Windows), `zapret-linux\\` и архив —
    вернётся сборка, подходящая текущей ОС.
    """
    base = Path(path).expanduser()
    if not base.is_dir():
        return None
    if is_zapret_dir(base):
        return base.resolve()
    try:
        children = sorted((child for child in base.iterdir() if child.is_dir()), key=lambda p: p.name.lower())
    except OSError:
        return None
    builds = [child for child in children if is_zapret_dir(child)]

    def score(candidate: Path) -> int:
        if IS_WINDOWS:
            return 0 if (candidate / "bin" / "winws.exe").is_file() else 1
        linux = (candidate / "nfqws").is_file() or (candidate / "init.d").is_dir()
        return 0 if linux else 1

    builds.sort(key=score)
    return builds[0].resolve() if builds else None


def configured_zapret_base(cfg: dict | None = None) -> Path | None:
    """Базовый путь от пользователя или установщика (ещё без проверки)."""
    cfg = cfg or {}
    stored = str(cfg.get("zapret_dir") or "").strip()
    if stored:
        return Path(stored)
    return installer_zapret_path()


def find_zapret_dir(cfg: dict | None = None, use_configured: bool = True) -> Path | None:
    """Ищет каталог zapret: настройки/установщик, рядом с программой, типовые места."""
    cfg = cfg or {}
    candidates: list[Path] = []

    base = configured_zapret_base(cfg) if use_configured else None
    if base:
        candidates.append(base)

    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
    else:
        exe_dir = Path(__file__).resolve().parent.parent
    candidates += [
        exe_dir / "zapret",
        exe_dir / "zapret-discord-youtube",
        exe_dir.parent / "zapret-discord-youtube",
        Path.cwd() / "zapret-discord-youtube",
    ]

    if IS_WINDOWS:
        candidates += [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "ZapretControl" / "zapret",
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "zapret-discord-youtube",
            Path("C:/zapret-discord-youtube"),
            Path("C:/zapret"),
            Path.home() / "Downloads" / "zapret-discord-youtube",
            Path.home() / "Desktop" / "zapret-discord-youtube",
            Path.home() / "Desktop" / "zapret",
        ]
        search_bases = [
            Path.home() / "Downloads",
            Path.home() / "Desktop",
            Path.home(),
            Path("C:/zapret"),
        ]
    else:
        candidates += [
            Path("/opt/zapret"),
            Path("/usr/local/zapret"),
            Path.home() / "zapret",
            Path.home() / "Downloads" / "zapret",
        ]
        search_bases = [Path.home(), Path.home() / "Downloads", Path.home() / "Desktop"]

    for candidate in candidates:
        resolved = resolve_zapret_root(candidate)
        if resolved:
            return resolved

    # проверяем типовые папки и одну вложенность внутри них
    for search_base in search_bases:
        resolved = resolve_zapret_root(search_base)
        if resolved:
            return resolved
    return None


def write_text_preserving(path: Path, text: str) -> None:
    """Пишет файл, сохраняя исходные BOM и переводы строк (важно для живого zapret)."""
    raw = b""
    try:
        raw = path.read_bytes()
    except OSError:
        pass
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    crlf = b"\r\n" in raw
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if crlf:
        normalized = normalized.replace("\n", "\r\n")
    data = normalized.encode("utf-8")
    if has_bom:
        data = b"\xef\xbb\xbf" + data
    path.write_bytes(data)


# --------------------------------------------------------------------------
# Обновления zapret-discord-youtube (GitHub)
# --------------------------------------------------------------------------

ZAPRET_REPO = "Flowseal/zapret-discord-youtube"
GITHUB_API = "https://api.github.com"
GITHUB_RAW = "https://raw.githubusercontent.com"

#: Доменные списки апстрима, которые можно дополнять. Пользовательские файлы
#: (`*user*.txt`) и списки исключений не трогаются: удаление оттуда сделано осознанно.
UPSTREAM_LIST_FILES = (
    ("lists/list-general.txt", "list-general.txt"),
    ("lists/list-google.txt", "list-google.txt"),
)
#: Полный IP-набор Flowseal лежит в служебном файле, а не в lists/.
UPSTREAM_IPSET_PATH = ".service/ipset-service.txt"
#: Служебные значения Flowseal: ipset выключен (режим «none»).
IPSET_NONE_MARKER = "203.0.113.113/32"


def _http_get_text(url: str, timeout: float = 25.0) -> str:
    import urllib.request

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8-sig", "replace")


def latest_zapret_release(timeout: float = 20.0) -> dict:
    """Последний релиз zapret-discord-youtube по данным GitHub.

    Сначала Releases API (даёт тег, дату, ссылку и заметки), при недоступности —
    служебный `version.txt` из ветки main, как это делает сам service.bat.
    """
    info: dict = {
        "latest": "",
        "published": "",
        "release_url": "",
        "notes": "",
        "assets": [],
        "source": "api",
    }
    api_error = ""
    try:
        payload = json.loads(_http_get_text(f"{GITHUB_API}/repos/{ZAPRET_REPO}/releases/latest", timeout))
        if not isinstance(payload, dict):
            raise ValueError("неожиданный ответ GitHub")
        info.update(
            latest=str(payload.get("tag_name") or payload.get("name") or "").strip(),
            published=str(payload.get("published_at") or ""),
            release_url=str(payload.get("html_url") or ""),
            notes=str(payload.get("body") or ""),
            assets=[a.get("name", "") for a in payload.get("assets", []) if isinstance(a, dict)],
        )
    except Exception as exc:  # noqa: BLE001 - сеть бывает разной
        api_error = str(exc)

    if not info["latest"]:
        try:
            text = _http_get_text(f"{GITHUB_RAW}/{ZAPRET_REPO}/main/.service/version.txt", timeout=min(timeout, 10.0))
            tag = next((line.strip() for line in text.splitlines() if line.strip()), "")
            if not tag:
                raise ValueError("пустой version.txt")
            info.update(
                latest=tag,
                release_url=f"https://github.com/{ZAPRET_REPO}/releases/tag/{tag}",
                source="version.txt",
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Не удалось проверить обновления на GitHub: {api_error or exc}") from exc

    info["release_url"] = info["release_url"] or f"https://github.com/{ZAPRET_REPO}/releases"
    return info


def local_zapret_version(zapret_dir: Path | str) -> str:
    """Версия установленной сборки: version.txt или `LOCAL_VERSION` из service.bat."""
    root = Path(zapret_dir)
    for name in ("version.txt", ".service/version.txt"):
        try:
            text = (root / name).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        if line:
            return line
    try:
        text = (root / "service.bat").read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""
    match = re.search(r'(?im)^\s*set\s+"?LOCAL_VERSION\s*=\s*([0-9][0-9A-Za-z.\-_]*)"?\s*$', text)
    return match.group(1) if match else ""


def version_key(value: str) -> tuple:
    """Ключ сравнения версий вида `1.10.4`, `v2.0.0-rc3`."""
    text = (value or "").strip().lower().lstrip("v")
    match = re.match(r"(\d+(?:\.\d+)*)(.*)", text)
    if not match:
        return ((), 0, text)
    numbers = tuple(int(part) for part in match.group(1).split("."))
    numbers = (numbers + (0, 0, 0, 0))[:4]
    suffix = match.group(2).strip(" -_.+")
    return (numbers, 0 if suffix else 1, suffix)


def is_newer_version(candidate: str, current: str) -> bool:
    if not candidate:
        return False
    if not current:
        return True
    return version_key(candidate) > version_key(current)


def check_zapret_update(zapret_dir: Path | str | None = None, timeout: float = 20.0) -> dict:
    """Сверяет версию установленной сборки с последним релизом на GitHub."""
    release = latest_zapret_release(timeout=timeout)
    installed = local_zapret_version(zapret_dir) if zapret_dir else ""
    release["installed"] = installed
    release["update_available"] = is_newer_version(release["latest"], installed) if installed else None
    return release


def upstream_raw_url(relpath: str, ref: str = "") -> str:
    branch = (ref or "main").strip()
    return f"{GITHUB_RAW}/{ZAPRET_REPO}/{branch}/{relpath}"


def _list_entry_key(line: str) -> str:
    value = line.strip().lower()
    if not value or value.startswith(_COMMENT_PREFIXES):
        return ""
    return value


def merge_list_text(local_text: str, upstream_text: str, marker: str) -> tuple[str, list[str]]:
    """Дополняет локальный список недостающими записями апстрима.

    Существующие строки (включая правки пользователя) остаются на месте,
    ничего не удаляется и не перезаписывается. Уникальные записи апстрима
    дописываются в конец под комментарием-маркером.
    """
    existing: set[str] = set()
    for raw in (local_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        key = _list_entry_key(raw)
        if key:
            existing.add(key)
    fresh: list[str] = []
    for raw in (upstream_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        key = _list_entry_key(raw)
        if not key or key in existing:
            continue
        existing.add(key)
        fresh.append(raw.strip())
    if not fresh:
        return local_text, []
    text = local_text or ""
    if text and not text.endswith(("\n", "\r")):
        text += "\n"
    return f"{text}# {marker}\n" + "\n".join(fresh) + "\n", fresh


def update_zapret_lists(
    zapret_dir: Path | str,
    cfg: dict | None = None,
    ref: str = "",
    fetch=None,
    timeout: float = 30.0,
) -> dict:
    """Обновляет списки из GitHub, не перезаписывая пользовательские файлы.

    Возвращает отчёт: какие файлы дополнены и на сколько записей, что пропущено
    (например, отключённый ipset) и какие файлы остались нетронутыми.
    `fetch(relpath, ref)` можно подменить в тестах.
    """
    root = Path(zapret_dir)
    lists_dir = root / "lists"
    if not lists_dir.is_dir():
        raise RuntimeError(
            "В этой сборке нет папки lists — обновление списков рассчитано на zapret-discord-youtube"
        )

    if not ref:
        try:
            ref = latest_zapret_release(timeout=timeout)["latest"]
        except Exception:  # noqa: BLE001 - обновим из main, если релизы недоступны
            ref = ""

    getter = fetch or (lambda relpath, branch: _http_get_text(upstream_raw_url(relpath, branch), timeout=timeout))
    lists = ZapretLists(root, cfg or {})
    marker = f"ZapretControl: обновление из {ZAPRET_REPO} {ref or 'main'} ({datetime.now():%Y-%m-%d})"
    report: dict = {
        "ref": ref or "main",
        "updated": [],
        "skipped": [],
        "untouched": sorted(p.name for p in lists_dir.glob("*user*.txt")),
    }

    def merge_file(path: Path, upstream: str) -> int:
        local = path.read_text(encoding="utf-8-sig", errors="replace")
        text, fresh = merge_list_text(local, upstream, marker)
        if fresh:
            lists.backup(path)
            write_text_preserving(path, text)
        return len(fresh)

    for relpath, name in UPSTREAM_LIST_FILES:
        path = lists_dir / name
        if not path.exists():
            report["skipped"].append((name, "файла нет в этой сборке"))
            continue
        try:
            upstream = getter(relpath, ref)
        except Exception as exc:  # noqa: BLE001
            report["skipped"].append((name, f"не скачался: {exc}"))
            continue
        report["updated"].append((name, merge_file(path, upstream)))

    ipset_path = lists_dir / "ipset-all.txt"
    if not ipset_path.exists():
        report["skipped"].append(("ipset-all.txt", "файла нет в этой сборке"))
    else:
        live = list(iter_host_lines(ipset_path.read_text(encoding="utf-8-sig", errors="replace")))
        if not live:
            report["skipped"].append(("ipset-all.txt", "ipset отключён (режим any) — не трогаю"))
        elif set(live) == {IPSET_NONE_MARKER}:
            report["skipped"].append(("ipset-all.txt", "ipset отключён (режим none) — не трогаю"))
        else:
            try:
                upstream_ips = getter(UPSTREAM_IPSET_PATH, ref)
            except Exception as exc:  # noqa: BLE001
                report["skipped"].append(("ipset-all.txt", f"не скачался: {exc}"))
            else:
                targets = [ipset_path]
                backup_path = lists_dir / "ipset-all.txt.backup"
                if backup_path.exists():
                    backup_entries = list(iter_host_lines(backup_path.read_text(encoding="utf-8-sig", errors="replace")))
                    if backup_entries and set(backup_entries) != {IPSET_NONE_MARKER}:
                        targets.append(backup_path)
                for target in targets:
                    report["updated"].append((target.name, merge_file(target, upstream_ips)))

    return report


# --------------------------------------------------------------------------
# Обнаружение установленных программ (вкладка «Приложения»)
# --------------------------------------------------------------------------

def _first_existing(paths: Sequence[Path]) -> Path | None:
    for path in paths:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def detect_installed_apps() -> list[dict]:
    """Ищет знакомые программы в типовых местах. Возвращает готовые профили."""
    found: list[dict] = []
    if IS_WINDOWS:
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        roaming = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        program_files_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        discord_builds = sorted(local.glob("Discord/app-*/Discord.exe"), reverse=True)
        candidates = (
            ("Telegram", [local / "Telegram Desktop" / "Telegram.exe", roaming / "Telegram Desktop" / "Telegram.exe"]),
            ("Discord", discord_builds[:1]),
            ("Spotify", [roaming / "Spotify" / "Spotify.exe", local / "Microsoft" / "WindowsApps" / "Spotify.exe"]),
            ("Claude", [local / "AnthropicClaude" / "claude.exe", program_files / "Claude" / "claude.exe"]),
            ("Steam", [program_files_x86 / "Steam" / "steam.exe", program_files / "Steam" / "steam.exe"]),
            (
                "Google Chrome",
                [
                    program_files / "Google" / "Chrome" / "Application" / "chrome.exe",
                    program_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe",
                ],
            ),
            (
                "Microsoft Edge",
                [
                    program_files_x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                    program_files / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                ],
            ),
            (
                "Mozilla Firefox",
                [program_files / "Mozilla Firefox" / "firefox.exe", program_files_x86 / "Mozilla Firefox" / "firefox.exe"],
            ),
        )
    else:
        candidates = tuple(
            (label, [Path(found_path)] if (found_path := shutil.which(binary)) else [])
            for label, binary in (
                ("Telegram", "telegram-desktop"),
                ("Discord", "discord"),
                ("Spotify", "spotify"),
                ("Steam", "steam"),
                ("Google Chrome", "google-chrome"),
                ("Chromium", "chromium"),
                ("Mozilla Firefox", "firefox"),
            )
        )

    seen: set[str] = set()
    for label, paths in candidates:
        path = _first_existing(list(paths))
        if path is None:
            continue
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(app_profile(label, str(path)))
    return found


# --------------------------------------------------------------------------
# Починка: домены сервисов + ipset + проверка (вкладка «Ремонт»)
# --------------------------------------------------------------------------

#: Что проверяем и починяем на вкладке «Ремонт»: семейство FAMILIES + домены для проверки.
#: `page` — домен, который обязан отдать страницу (у CDN-хостов 404 — норма).
REPAIR_SERVICES = (
    {
        "key": "youtube",
        "title": "YouTube",
        "page": "www.youtube.com",
        "hosts": ("www.youtube.com", "redirector.googlevideo.com"),
    },
    {"key": "discord", "title": "Discord", "page": "discord.com", "hosts": ("discord.com", "gateway.discord.gg")},
    {"key": "telegram", "title": "Telegram", "page": "telegram.org", "hosts": ("telegram.org", "t.me")},
    {
        "key": "soundcloud",
        "title": "SoundCloud",
        "page": "soundcloud.com",
        "hosts": ("soundcloud.com", "playback.media-streaming.soundcloud.cloud"),
    },
    {
        "key": "spotify",
        "title": "Spotify",
        "page": "open.spotify.com",
        "hosts": ("open.spotify.com", "spclient.wg.spotify.com"),
    },
    {"key": "anthropic", "title": "Claude", "page": "claude.ai", "hosts": ("claude.ai",)},
    {"key": "openai", "title": "ChatGPT", "page": "chatgpt.com", "hosts": ("chatgpt.com", "api.openai.com")},
    {
        "key": "instagram",
        "title": "Instagram",
        "page": "www.instagram.com",
        "hosts": ("www.instagram.com", "i.instagram.com"),
    },
    {
        "key": "rutracker",
        "title": "RuTracker",
        "page": "rutracker.org",
        "hosts": ("rutracker.org", "static.rutracker.cc"),
    },
)
REPAIR_FAMILIES = tuple(item["key"] for item in REPAIR_SERVICES)
REPAIR_CHECK_HOSTS = tuple(host for item in REPAIR_SERVICES for host in item["hosts"])

_STATUS_TITLES = {
    "ok": "доступен",
    "partial": "частично (TLS блокируется)",
    "stalled": "TLS есть, страница не загружается",
    "refused": "сервер отказывает (гео-блок)",
    "down": "не отвечает",
}


def _service_results(timeout: float = 8.0) -> dict[str, dict]:
    """Проверяет домены всех сервисов ремонта: свой статус на каждый сервис."""
    hosts = list(REPAIR_CHECK_HOSTS)
    pages = [item["page"] for item in REPAIR_SERVICES]
    with ThreadPoolExecutor(max_workers=min(8, len(hosts))) as pool:
        found = dict(zip(hosts, pool.map(lambda host: check_host(host, timeout=timeout), hosts)))
    with ThreadPoolExecutor(max_workers=min(8, len(pages))) as pool:
        codes = dict(
            zip(pages, pool.map(lambda host: http_probe(host, timeout=timeout) if found[host]["tls"] else None, pages))
        )
    results: dict[str, dict] = {}
    for item in REPAIR_SERVICES:
        entries: dict[str, dict] = {}
        for host in item["hosts"]:
            entry = dict(found[host])
            if host == item["page"]:
                entry["http"] = codes[host]
            entries[host] = entry
        page = entries[item["page"]]
        if all(entry["tls"] for entry in entries.values()) and _http_ok(page.get("http")):
            status = "ok"
        elif page["tls"] and page.get("http") is not None and page["http"] >= 400:
            status = "refused"
        elif page["tls"]:
            status = "stalled"
        elif any(entry["tcp"] for entry in entries.values()):
            status = "partial"
        else:
            status = "down"
        results[item["key"]] = {"title": item["title"], "hosts": entries, "status": status}
    return results


def _emit_service_hosts(service: dict, emit) -> None:
    for host, entry in service["hosts"].items():
        code = entry.get("http")
        if entry["tls"] and _http_ok(code):
            verdict = f"доступен ({code})"
        elif entry["tls"] and code is not None:
            verdict = f"сервер отказывает — HTTP {code}"
        elif entry["tls"] and "http" in entry:
            verdict = "TLS есть, страница не загружается (провайдер режет)"
        elif entry["tls"]:
            verdict = "доступен"
        elif entry.get("mitm"):
            verdict = "TLS подменяется (блок-страница)"
        elif entry["tcp"]:
            verdict = "TCP есть, TLS блокируется"
        elif not entry["ips"]:
            verdict = "не резолвится"
        else:
            verdict = "не отвечает"
        emit(f"    {host}: {verdict}")


def check_zapret_access(
    zapret_dir: Path | str,
    cfg: dict | None = None,
    log=None,
    timeout: float = 8.0,
) -> dict:
    """Проверка без изменений: домены в списках + доступность YouTube/Discord и остальных."""
    emit = log or (lambda _text: None)
    root = Path(zapret_dir)
    if not is_zapret_dir(root):
        raise RuntimeError(f"{root} не похож на каталог zapret")
    from .presets import FAMILIES

    cfg = cfg or {}
    lists = ZapretLists(root, cfg)
    emit(f"Каталог zapret: {root}")
    strategies = list_strategies(root)
    if strategies:
        preferred = str(cfg.get("strategy") or "").strip()
        chosen = next((p for p in strategies if preferred and p.name == preferred), None)
        if chosen is None:
            chosen = next((p for p in strategies if p.name.lower() == "general.bat"), strategies[0])
        emit(f"Стратегия: {chosen.name}")
    else:
        emit("В папке нет .bat-стратегий")

    services: dict[str, dict] = {}
    emit("Шаг 1. Домены в списках zapret")
    for item in REPAIR_SERVICES:
        family = FAMILIES[item["key"]]
        target = lists.include if family["target"] == "include" else lists.exclude
        missing = _missing_domains(lists, target, family["domains"])
        services[item["key"]] = {"title": item["title"], "missing": missing, "hosts": {}, "status": "unknown"}
        if missing:
            shown = ", ".join(missing[:3]) + ("…" if len(missing) > 3 else "")
            emit(f"  {item['title']}: нет {len(missing)} доменов ({shown})")
        else:
            emit(f"  {item['title']}: все домены на месте")

    emit("Шаг 2. Доступность доменов")
    checks = _service_results(timeout=timeout)
    for key, data in checks.items():
        services[key]["hosts"] = data["hosts"]
        services[key]["status"] = data["status"]
        emit(f"  {data['title']}: {_STATUS_TITLES[data['status']]}")
        _emit_service_hosts(data, emit)

    failed = [item["title"] for item in REPAIR_SERVICES if services[item["key"]]["status"] != "ok"]
    if failed:
        emit("")
        emit("Проблемы: " + ", ".join(failed) + ". Нажмите «ПОЧИНИТЬ».")
    else:
        emit("")
        emit("Все проверенные сервисы доступны")
    return {"services": services, "success": not failed}


def _missing_domains(lists: ZapretLists, path: Path, domains: Sequence[str]) -> list[str]:
    """Какие домены добавить: поддомены уже покрытого корня не трогаем."""
    present = lists.existing_hosts(path)
    fresh: list[str] = []
    for raw in domains:
        domain = normalize_domain(raw)
        if not domain or domain in present:
            continue
        if any(domain == parent or domain.endswith("." + parent) for parent in present):
            continue
        if domain not in fresh:
            fresh.append(domain)
    return fresh


def repair_zapret(
    zapret_dir: Path | str,
    cfg: dict | None = None,
    log=None,
    restart: bool = True,
    verify: bool = True,
) -> dict:
    """Починка доступа: домены YouTube/Discord/Telegram/SoundCloud/Spotify/Claude, ipset, проверка.

    `log` получает строки по мере работы (GUI показывает их в консоли).
    Возвращает отчёт; `success` — True, если ключевые сервисы открываются.
    """
    emit = log or (lambda _text: None)
    root = Path(zapret_dir)
    if not is_zapret_dir(root):
        raise RuntimeError(f"{root} не похож на каталог zapret")
    from .presets import FAMILIES

    cfg = cfg or {}
    lists = ZapretLists(root, cfg)
    report: dict = {"actions": [], "problems": [], "checks": {}, "success": False}

    emit(f"Каталог zapret: {root}")
    emit(f"Версия сборки: {local_zapret_version(root) or 'неизвестна'}")

    strategies = list_strategies(root)
    if not strategies:
        raise RuntimeError("В папке нет .bat-стратегий zapret")
    preferred = str(cfg.get("strategy") or "").strip()
    chosen = next((p for p in strategies if preferred and p.name == preferred), None)
    if chosen is None:
        chosen = next((p for p in strategies if p.name.lower() == "general.bat"), strategies[0])
    names = {p.name for group in strategy_list_files(root, chosen).values() for p in group}
    if lists.include.name not in names:
        general = next((p for p in strategies if p.name.lower() == "general.bat"), None)
        if general is not None:
            chosen = general
            names = {p.name for group in strategy_list_files(root, chosen).values() for p in group}
    emit(f"Стратегия: {chosen.name}")
    if lists.include.name not in names:
        emit(f"Внимание: стратегия не читает {lists.include.name} — выберите general.bat.")
        report["problems"].append(f"стратегия не читает {lists.include.name}")

    emit("Шаг 1. Домены сервисов")
    lists_changed = False
    for key in REPAIR_FAMILIES:
        item = FAMILIES[key]
        target = lists.include if item["target"] == "include" else lists.exclude
        fresh = _missing_domains(lists, target, item["domains"])
        added = lists.add_hosts(target, fresh, note=f"ремонт: {item['title']}") if fresh else []
        if added:
            emit(f"  + {item['title']}: {len(added)}")
            report["actions"].append(f"{item['title']}: +{len(added)}")
            lists_changed = True
        else:
            emit(f"  {item['title']}: уже в списке")

    emit("Шаг 2. ipset (нужен Telegram и играм)")
    ipset_changed = False
    try:
        strategy_text = chosen.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        strategy_text = ""
    service_name = str(cfg.get("service_name") or "zapret")
    service_cmd = service_command(service_name)
    targets: list[Path] = []
    for source in (service_cmd, strategy_text):
        for path in referenced_ipset_files(source, root):
            if path not in targets:
                targets.append(path)
    if not targets:
        emit("  ни служба, ни стратегия не используют ipset — Telegram Desktop может не работать")
        report["problems"].append("ipset не используется")
    else:
        telegram_nets = FAMILIES["telegram"].get("ipset", [])
        for path in targets:
            if not path.is_file():
                continue
            entries = list(iter_host_lines(lists._read(path)))
            added_ips = lists.add_ips(path, telegram_nets, note="ремонт: IP Telegram")
            if added_ips:
                emit(f"  + {path.name}: {len(added_ips)} подсетей Telegram")
                ipset_changed = True
                report["actions"].append(f"{path.name}: +{len(added_ips)}")
            else:
                emit(f"  {path.name}: подсети Telegram уже есть")
            if not entries:
                emit("    файл был пуст — теперь в нём только IP Telegram")
            break  # один ipset-файл покрывает все правила winws
    status = service_status(service_name)
    # winws читает hostlist и ipset при старте, поэтому перезапуск нужен при любой правке.
    if restart and (lists_changed or ipset_changed) and status["running"]:
        if is_admin():
            emit("Шаг 3. Перезапускаю службу, чтобы применить новые списки…")
            emit("  " + service_action("restart", service_name).replace("\n", " ").strip())
            time.sleep(3.0)
        else:
            emit("Шаг 3. Нужны права администратора для перезапуска службы.")
            report["problems"].append("служба не перезапущена (нет прав)")
    elif status["running"]:
        emit("Шаг 3. Служба уже работает — перезапуск не нужен.")
    else:
        emit("Шаг 3. Служба остановлена — изменения применятся при запуске.")

    if not verify:
        emit("")
        emit("Готово успешно")
        report["success"] = not report["problems"]
        return report

    emit("Шаг 4. Проверяю доступность")
    results = _service_results()
    checks = {host: entry for data in results.values() for host, entry in data["hosts"].items()}
    report["checks"] = checks
    report["services"] = results
    for item in REPAIR_SERVICES:
        data = results[item["key"]]
        emit(f"  {data['title']}: {_STATUS_TITLES[data['status']]}")
        _emit_service_hosts(data, emit)

    failed = [(data["title"], data["status"]) for data in results.values() if data["status"] != "ok"]
    if failed:
        emit("")
        emit("Готово, но не всё работает: " + ", ".join(title for title, _status in failed))
        no_tcp = [host for host, entry in checks.items() if not entry["tcp"]]
        if no_tcp:
            emit(
                "TCP вообще не устанавливается: "
                + ", ".join(no_tcp)
                + " — это блокировка IP провайдером, а не DPI. zapret её не обходит: нужен VPN или прокси."
            )
        if any(host in no_tcp for host in ("telegram.org", "t.me")):
            emit("Telegram проще всего пустить через MTProxy — он работает там, где блокировка IP.")
        mitm = [host for host, entry in checks.items() if entry.get("mitm")]
        if mitm:
            emit(
                "TLS подменяется: "
                + ", ".join(mitm)
                + " — провайдер подсунул свой сертификат. Обход не сработал: поможет другая стратегия или VPN."
            )
        if any(entry["tcp"] and not entry["tls"] and not entry.get("mitm") for entry in checks.values()):
            emit("Где TCP есть, а TLS нет — это DPI: домены уже в списке, значит текущая стратегия не подходит.")
        if any(status != "down" for _title, status in failed):
            emit("Попробуйте другую стратегию во вкладке «Стратегии и служба».")
        report["problems"].extend(title for title, _status in failed)
    else:
        emit("")
        emit("Готово успешно")
        report["success"] = True
    return report


# --------------------------------------------------------------------------
# Поддомены: crt.sh и DNS
# --------------------------------------------------------------------------

USER_AGENT = f"{APP_NAME}/{VERSION} (+https://github.com/)"
BRUTE_WORDS = (
    "www api cdn static media img video gw edge rt r1 r2 r3 r4 r5 r6 r7 r8 m "
    "app apps auth login account admin mail smtp imap pop ns ns1 ns2 dns "
    "test dev stage beta alpha origin files file upload uploads assets "
    "stream streams live play player music audio s3 s3-1 bucket storage "
    "download downloads secure vpn proxy gate gate1 relay turn stun "
    "chat gateway game games lobby match matches session sessions "
    "push notify notify1 mobile m2 mm web mobile-api graphiql graphql "
    "cdn1 cdn2 cdn3 cs co c1 c2 c3 ec ech hls dash ads ad tracker "
    "support help docs status blog news shop store pay payment"
).split()


def crt_sh_subdomains(domain: str, timeout: float = 25.0) -> list[str]:
    """Поддомены из журналов Certificate Transparency (crt.sh)."""
    import urllib.parse
    import urllib.request

    domain = (normalize_domain(domain) or domain.strip().lower()).lstrip(".")
    if not domain:
        return []
    url = "https://crt.sh/?" + urllib.parse.urlencode(
        {"q": f"%.{domain}", "output": "json", "exclude": "expired"}
    )
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8", "replace"))

    found: set[str] = set()
    for row in payload if isinstance(payload, list) else []:
        for key in ("name_value", "common_name"):
            for name in str(row.get(key, "")).splitlines():
                clean = normalize_domain(name.replace("*.", ""))
                if clean and is_subdomain(clean, domain):
                    found.add(clean)
    return sorted(found)


def resolve_host(host: str, port: int = 443, timeout: float = 4.0) -> list[str]:
    """IP-адреса хоста (IPv4 и IPv6), без исключений наружу."""
    old = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return []
    finally:
        socket.setdefaulttimeout(old)
    result: list[str] = []
    for info in infos:
        ip = info[4][0]
        if ip not in result:
            result.append(ip)
    return result


def dns_subdomains(domain: str, words: Sequence[str] = BRUTE_WORDS, workers: int = 24) -> list[str]:
    """Перебор типовых имён: возвращает только те, что реально резолвятся."""
    host = (normalize_domain(domain) or domain.strip().lower()).lstrip(".")
    if not host:
        return []

    def probe(word: str) -> str | None:
        name = f"{word}.{host}"
        return name if resolve_host(name, timeout=2.5) else None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        found = [name for name in pool.map(probe, words) if name]
    return sorted(set(found))


def check_host(host: str, port: int = 443, timeout: float = 5.0) -> dict:
    """Проверка: DNS -> TCP -> TLS с SNI. Полезно, чтобы понять, режется ли домен."""
    result = {
        "host": host,
        "ips": [],
        "tcp": False,
        "tls": False,
        "mitm": False,
        "ms": None,
        "error": "",
        "verdict": "",
    }
    started = time.perf_counter()
    ips = resolve_host(host, port, timeout=timeout)
    if not ips:
        result["error"] = "DNS не отвечает"
        result["verdict"] = "не резолвится"
        result["ms"] = int((time.perf_counter() - started) * 1000)
        return result
    result["ips"] = ips

    # У домена обычно несколько адресов, и блокируется не каждый.
    # Пробуем первые несколько — иначе выходит ложное «TLS блокируется».
    last: dict = {}
    for ip in ips[:3]:
        attempt = _probe_ip(host, ip, port, timeout)
        if attempt["tls"]:
            result.update(attempt)
            result["ms"] = int((time.perf_counter() - started) * 1000)
            return result
        if not last or (attempt["tcp"] and not last.get("tcp")):
            last = attempt
    result.update(last)
    result["ms"] = int((time.perf_counter() - started) * 1000)
    return result


def _probe_ip(host: str, ip: str, port: int, timeout: float) -> dict:
    """TCP + TLS с проверкой сертификата к конкретному адресу."""
    attempt = {"tcp": False, "tls": False, "mitm": False, "error": "", "verdict": ""}
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((ip, port))
        attempt["tcp"] = True
    except OSError as exc:
        attempt["error"] = f"TCP: {exc.__class__.__name__}"
        attempt["verdict"] = "соединение блокируется"
        sock.close()
        return attempt

    # Сертификат проверяем: через DPI часто отдаётся подменённый, и без проверки
    # такая блок-страница выглядит как «доступен».
    context = ssl.create_default_context()
    try:
        with context.wrap_socket(sock, server_hostname=host) as tls_sock:
            tls_sock.do_handshake()
            attempt["tls"] = True
            attempt["verdict"] = "доступен"
    except ssl.SSLCertVerificationError:
        attempt["mitm"] = True
        attempt["error"] = "TLS: сертификат не тот"
        attempt["verdict"] = "TLS подменяется"
    except Exception as exc:  # noqa: BLE001 - причин много, все интересны пользователю
        attempt["error"] = f"TLS: {exc.__class__.__name__}"
        attempt["verdict"] = "TLS/SNI блокируется"
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return attempt


# --------------------------------------------------------------------------
# Стратегии (.bat) и запуск winws
# --------------------------------------------------------------------------

def list_strategies(zapret_dir: Path | str) -> list[Path]:
    """Все .bat-стратегии в каталоге zapret, кроме служебных."""
    root = Path(zapret_dir)
    if not root.is_dir():
        return []
    skip = {"service.bat", "install.bat", "uninstall.bat"}
    result = []
    for path in sorted(root.glob("*.bat")):
        if path.name.lower() in skip:
            continue
        result.append(path)
    return result


def bat_variables(script_text: str, base_dir: Path) -> dict[str, str]:
    """Переменные из `set "VAR=..."` плюс `%~dp0`."""
    variables = {"~dp0": str(base_dir) + os.sep}
    for line in script_text.replace("\r\n", "\n").split("\n"):
        match = re.match(r'\s*set\s+"?([A-Za-z_][\w]*)=([^"]*?)"?\s*$', line, re.I)
        if match:
            variables[match.group(1).lower()] = match.group(2)
    return variables


#: Переменные Game Filter Flowseal задаёт в service.bat. Если их нет в самом .bat,
#: подставляем диапазон портов, чтобы winws не получил литерал `%GameFilterTCP%`.
GAME_FILTER_DEFAULTS = {"gamefiltertcp": "1024-65535", "gamefilterudp": "1024-65535"}


def _expand_vars(value: str, variables: dict[str, str], passes: int = 6) -> str:
    merged = {**GAME_FILTER_DEFAULTS, **variables}
    pattern = re.compile(r"%([\w~]+)%")
    for _ in range(passes):
        replaced = pattern.sub(lambda m: merged.get(m.group(1).lower(), m.group(0)), value)
        # запись вида %~dp0 не имеет закрывающего % — обрабатываем отдельно
        replaced = re.sub(r"%~dp0", lambda _m: merged.get("~dp0", ""), replaced, flags=re.I)
        if replaced == value:
            break
        value = replaced
    return value


def extract_winws_command(script_text: str, base_dir: Path | str) -> str | None:
    """Возвращает строку аргументов winws из текста .bat (с раскрытыми переменными)."""
    base = Path(base_dir)
    text = script_text.replace("\r\n", "\n").replace("\r", "\n")
    joined: list[str] = []
    buffer = ""
    for line in text.split("\n"):
        stripped = line.rstrip()
        if not stripped.strip() and buffer:
            continue  # пустая строка внутри продолжения не прерывает команду
        if stripped.endswith("^"):
            buffer += stripped[:-1] + " "
            continue
        joined.append(buffer + stripped)
        buffer = ""
    if buffer:
        joined.append(buffer)

    variables = bat_variables(text, base)
    for line in joined:
        if line.lstrip().lower().startswith("rem") or line.lstrip().startswith("::"):
            continue
        match = re.search(r'winws(?:\.exe)?"?\s+(.*)$', line, re.I)
        if match:
            args = _expand_vars(match.group(1), variables).strip()
            unresolved = sorted({m.group(0) for m in re.finditer(r"%[\w~]+%", args)})
            if unresolved:
                raise ValueError("не удалось раскрыть переменные: " + ", ".join(unresolved))
            return args or None
    return None


def widen_ports(args: str) -> str:
    """Расширяет фильтр портов, чтобы под обход попадали любые приложения."""
    tcp = "--wf-tcp-out" if "--wf-tcp-out=" in args else "--wf-tcp"
    udp = "--wf-udp-out" if "--wf-udp-out=" in args else "--wf-udp"
    result = re.sub(re.escape(tcp) + r"=\S+", f"{tcp}={WIDE_TCP}", args)
    result = re.sub(re.escape(udp) + r"=\S+", f"{udp}={WIDE_UDP}", result)
    if f"{tcp}=" not in result:
        result = f"{tcp}={WIDE_TCP} {result}"
    if f"{udp}=" not in result:
        result = f"{udp}={WIDE_UDP} {result}"
    return result


_LIST_FLAGS = {
    "include": "--hostlist=",
    "exclude": "--hostlist-exclude=",
    "ipset": "--ipset=",
    "ipset_exclude": "--ipset-exclude=",
}


def strategy_list_files(zapret_dir: Path | str, preset: Path | str) -> dict[str, list[Path]]:
    """Файлы списков, которые действительно читает стратегия."""
    root = Path(zapret_dir)
    result: dict[str, list[Path]] = {key: [] for key in _LIST_FLAGS}
    try:
        text = Path(preset).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    args = extract_winws_command(text, root) or ""
    for key, flag in _LIST_FLAGS.items():
        for match in re.finditer(re.escape(flag) + r'"?([^\s"]+)', args):
            raw = match.group(1).strip().strip('"')
            if not raw:
                continue
            path = Path(raw)
            if not path.is_absolute():
                path = root / raw.strip("\\/")
            if path not in result[key]:
                result[key].append(path)
    return result


def detect_strategy_lists(zapret_dir: Path | str, preset: Path | str) -> dict[str, Path | None]:
    """Выбирает для записи пользовательские файлы именно этой стратегии.

    Приоритет у файлов со словом `user` в имени: их не перезаписывает обновление
    zapret. Если такого нет — берётся первый ipset стратегии, иначе значения
    остаются по умолчанию.
    """
    files = strategy_list_files(zapret_dir, preset)
    chosen: dict[str, Path | None] = {}
    for key in ("include", "exclude"):
        user = [path for path in files[key] if "user" in path.stem.lower()]
        chosen[key] = user[0] if user else None
    for key in ("ipset", "ipset_exclude"):
        user = [path for path in files[key] if "user" in path.stem.lower()]
        if user:
            chosen[key] = user[0]
        elif files[key]:
            chosen[key] = files[key][0]
        else:
            chosen[key] = None
    return chosen


def winws_executable(zapret_dir: Path | str) -> Path:
    root = Path(zapret_dir)
    for relative in ("bin/winws2.exe", "winws2.exe", "bin/winws.exe", "winws.exe", "bin/nfqws", "nfqws"):
        candidate = root / relative
        if candidate.exists():
            return candidate
    return root / ("bin/winws.exe" if IS_WINDOWS else "nfqws")


def build_overlay_script(zapret_dir: Path | str, preset: Path, wide: bool) -> tuple[Path, str]:
    """Создаёт собственный .cmd на основе выбранной стратегии.

    Возвращает (путь к скрипту, аргументы winws). Нужен, чтобы запускать
    winws с расширенным фильтром портов, не переписывая чужие .bat.
    """
    root = Path(zapret_dir)
    try:
        text = preset.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise RuntimeError(f"не читается {preset.name}: {exc}") from exc
    resolved = resolve_strategy_command(preset, root)
    if resolved:
        args = re.sub(r'^"[^"]+"\s*', "", resolved)
    else:
        try:
            args = extract_winws_command(text, root)
        except ValueError as exc:
            raise RuntimeError(f"{preset.name}: {exc}") from exc
    if not args:
        raise RuntimeError(f"в {preset.name} не найден вызов winws.exe")
    if wide:
        args = widen_ports(args)
    if "--wf-raw=" in args:
        raise RuntimeError(
            f"{preset.name} задаёт собственный windivert-фильтр (--wf-raw), "
            "расширить порты нельзя — запустите стратегию как есть"
        )

    directory = root / "zapretcontrol"
    directory.mkdir(parents=True, exist_ok=True)
    exe = winws_executable(root)
    script = directory / f"strategy-{preset.stem.replace(' ', '-')}.cmd"
    body = [
        "@echo off",
        "setlocal",
        f'cd /d "{root}"',
        "rem Сгенерировано ZapretControl. Правки здесь не сохраняются.",
        f'"{exe}" {args}',
    ]
    script.write_text("\r\n".join(body) + "\r\n", encoding="utf-8", newline="\n")

    runner = directory / f"run-{preset.stem.replace(' ', '-')}.vbs"
    runner.write_text(
        "Set sh = CreateObject(\"WScript.Shell\")\r\n"
        f'sh.CurrentDirectory = "{root}"\r\n'
        f'sh.Run "cmd /c ""{script}""", 0, False\r\n',
        encoding="utf-8",
        newline="\n",
    )
    return runner, args


def run_command(cmd: Sequence[str], timeout: float = 20.0, cwd: Path | None = None) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            list(cmd),
            capture_output=True,
            timeout=timeout,
            cwd=str(cwd) if cwd else None,
            creationflags=CREATE_NO_WINDOW,
        )
        output = (completed.stdout or b"") + (completed.stderr or b"")
        return completed.returncode, output.decode("utf-8", "replace").strip()
    except FileNotFoundError:
        return 127, "команда не найдена"
    except subprocess.TimeoutExpired:
        return 124, "тайм-аут команды"
    except OSError as exc:
        return 1, str(exc)


def start_strategy(preset: Path, zapret_dir: Path | str, wide: bool = False) -> subprocess.Popen | None:
    """Запускает стратегию. На Windows — через скрытый .cmd, иначе — через init.d."""
    if IS_WINDOWS:
        if wide:
            runner, _args = build_overlay_script(zapret_dir, preset, wide=True)
            return subprocess.Popen(
                ["wscript.exe", "//nologo", str(runner)],
                cwd=str(zapret_dir),
                creationflags=CREATE_NO_WINDOW,
            )
        return subprocess.Popen(
            ["cmd.exe", "/c", "start", "", "/min", str(preset)],
            cwd=str(zapret_dir),
            creationflags=CREATE_NO_WINDOW,
        )
    # Linux: стратегия задаётся в /opt/zapret/config, запускаем службу
    return subprocess.Popen(
        ["systemctl", "start", "zapret"] if os.geteuid() == 0 else ["pkexec", "systemctl", "start", "zapret"]
    )


def stop_zapret(silent: bool = True) -> str:
    """Останавливает движок (winws2/winws/nfqws) в обход службы."""
    if IS_WINDOWS:
        stopped = False
        last = ""
        for image in ("winws2.exe", "winws.exe"):
            code, out = run_command(["taskkill", "/IM", image, "/F", "/T"])
            if code == 0:
                stopped = True
            else:
                last = out
        if stopped:
            return "движок остановлен"
        return "движок не был запущен" if silent else (last or "движок не запущен")
    code, out = run_command(["pkill", "-f", "nfqws"])
    return "nfqws остановлен" if code == 0 else (out or "nfqws не запущен")


def is_engine_running() -> bool:
    if IS_WINDOWS:
        for image in ("winws2.exe", "winws.exe"):
            code, out = run_command(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"])
            if code == 0 and image in out.lower():
                return True
        return False
    code, _ = run_command(["pgrep", "-f", "nfqws"])
    return code == 0


def _strip_game_filter(text: str) -> str:
    """Убирает Game Filter: у службы его нет, а порты берём только из стратегии."""
    text = re.sub(r",%GameFilter(?:TCP|UDP)%", "", text)
    if "%GameFilterTCP%" not in text and "%GameFilterUDP%" not in text:
        return text
    kept = [
        line
        for line in text.splitlines()
        if "%GameFilterTCP%" not in line and "%GameFilterUDP%" not in line
    ]
    return "\n".join(kept)


_START_LINE = re.compile(r'^([ \t]*)start\s+"[^"]*"\s*/min\s+', re.I)


def _join_continuations(text: str) -> str:
    """Склеивает строки с `^`, выбрасывая пустые (иначе cmd обрывает команду)."""
    merged: list[str] = []
    buffer = ""
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not line.strip() and buffer:
            continue
        if line.rstrip().endswith("^"):
            buffer += line.rstrip()[:-1] + " "
            continue
        merged.append(buffer + line)
        buffer = ""
    if buffer:
        merged.append(buffer)
    return "\n".join(merged)


def resolve_strategy_command(preset: Path, zapret_dir: Path | str) -> str | None:
    """Запускает .bat в режиме «только напечатать команду».

    Нужно для 2.x: там пути, lua-скрипты и режим YouTube WS подставляются
    самим service.bat, статический разбор их не знает.
    """
    root = Path(zapret_dir)
    try:
        text = preset.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    joined = _join_continuations(text)
    hacked = "\n".join(
        _START_LINE.sub(lambda m: m.group(1) + "echo ZAPRETCMD:", line, count=1) for line in joined.split("\n")
    )
    if "ZAPRETCMD:" not in hacked:
        return None
    probe = root / "_zc_probe.cmd"
    try:
        probe.write_text(hacked, encoding="utf-8")
        _code, out = run_command(["cmd.exe", "/c", str(probe)], timeout=90.0, cwd=root)
    except OSError:
        return None
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
    for line in out.splitlines():
        if line.startswith("ZAPRETCMD:"):
            command = line[len("ZAPRETCMD:") :].strip()
            if command:
                return command
    return None


def _tidy_command(command: str, root: Path) -> str:
    """Чистит команду для службы: пустые фильтры, хвостовые запятые, пути lua."""
    cleaned = re.sub(r",(?=\s|$)", "", command)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    rules = []
    for rule in re.split(r"\s+--new\s+", cleaned):
        # Правило, у которого фильтр остался пустым (выключенный Game Filter), не нужно.
        if re.search(r"--filter-(?:tcp|udp)=\s*(?=--|$)", rule):
            continue
        rules.append(rule)
    cleaned = " --new ".join(rules)
    # Служба стартует из System32, поэтому относительные пути lua ломаются.
    cleaned = cleaned.replace('".\\lua\\', f'"{root}\\lua\\').replace('"..\\lua\\', f'"{root}\\lua\\')
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def strategy_service_command(preset: Path, zapret_dir: Path | str) -> str:
    """Готовая команда winws/winws2 для службы (sc config binPath) из .bat стратегии."""
    root = Path(zapret_dir)
    resolved = resolve_strategy_command(preset, root)
    if resolved:
        return _tidy_command(resolved, root)
    try:
        text = Path(preset).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise RuntimeError(f"не читается {preset.name}: {exc}") from exc
    try:
        args = extract_winws_command(_strip_game_filter(text), root)
    except ValueError as exc:
        raise RuntimeError(f"{preset.name}: {exc}") from exc
    if not args:
        raise RuntimeError(f"в {preset.name} не найден вызов winws.exe")
    return _tidy_command(f'"{winws_executable(root)}" {args}', root)


def apply_service_command(service_name: str, command: str, restart: bool = True) -> str:
    """Записывает команду winws в службу и (по желанию) перезапускает её."""
    if not IS_WINDOWS:
        raise RuntimeError("Запись команды службы сделана для Windows")
    code, out = run_command(["sc.exe", "config", service_name, "binPath=", command])
    if code != 0:
        raise RuntimeError(f"sc config: {out or code}")
    if restart:
        service_action("restart", service_name)
    return f"служба {service_name}: команда winws обновлена"


def http_probe(host: str, timeout: float = 8.0) -> int | None:
    """Реальный запрос страницы: код ответа или None, если ответа нет."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        f"https://{host}/",
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except Exception:  # noqa: BLE001 - сеть бывает любой
        return None


def _http_ok(code: int | None) -> bool:
    return code is not None and 200 <= code < 400


def _host_mark(result: dict, code: int | None = None) -> str:
    if result["tls"]:
        if code is None:
            return "TLS, страница не открылась"
        if _http_ok(code):
            return "OK"
        return f"код {code}"
    if result.get("mitm"):
        return "подмена"
    if result["tcp"]:
        return "TCP"
    return "нет"


def fix_with_strategies(
    zapret_dir: Path | str,
    hosts: Sequence[str],
    cfg: dict | None = None,
    log=None,
    wait: float = 3.5,
    timeout: float = 5.0,
) -> dict:
    """Перебирает .bat и закрепляет в службе стратегию, при которой хосты работают.

    Возвращает отчёт: tried (имя, работает ли), best, проверка после применения.
    """
    emit = log or (lambda _text: None)
    if not IS_WINDOWS:
        raise RuntimeError("Подбор стратегии с проверкой доменов реализован для Windows")
    root = Path(zapret_dir)
    if not is_zapret_dir(root):
        raise RuntimeError(f"{root} не похож на каталог zapret")
    if not is_admin():
        raise RuntimeError("Для перебора стратегий нужны права администратора")
    targets = list(dict.fromkeys(hosts))
    if not targets:
        raise RuntimeError("Не указаны домены для проверки")
    strategies = list_strategies(root)
    if not strategies:
        raise RuntimeError("В папке нет .bat-стратегий")

    cfg = cfg or {}
    service_name = str(cfg.get("service_name") or "zapret")
    was_running = service_status(service_name)["running"]
    report: dict = {"tried": [], "best": "", "checks": {}, "success": False}
    emit("Проверяю домены: " + ", ".join(targets))
    if was_running:
        emit("Останавливаю службу на время перебора (обычно 1-2 минуты)…")
        emit(service_action("stop", service_name).replace("\n", " ").strip())
        time.sleep(2.0)
    stop_zapret()

    best: Path | None = None
    try:
        for preset in strategies:
            stop_zapret()
            time.sleep(0.6)
            try:
                start_strategy(preset, root)
            except RuntimeError as exc:
                emit(f"  {preset.name}: пропущена ({exc})")
                continue
            time.sleep(wait)
            results = {host: check_host(host, timeout=timeout) for host in targets}
            codes = {host: http_probe(host, timeout=timeout) for host in targets if results[host]["tls"]}
            ok = all(_http_ok(codes.get(host)) for host in targets)
            report["tried"].append((preset.name, ok))
            marks = ", ".join(
                f"{host}={_host_mark(result, codes.get(host))}" for host, result in results.items()
            )
            emit(f"  {preset.name}: {'РАБОТАЕТ' if ok else 'нет'} ({marks})")
            if ok:
                best = preset
                break
    finally:
        stop_zapret()

    if best is None:
        emit("Ни одна стратегия не пробила эти домены — нужен VPN или другой провайдер.")
        if was_running:
            emit(service_action("start", service_name).replace("\n", " ").strip())
        return report

    report["best"] = best.name
    emit(f"Лучшая стратегия: {best.name}. Закрепляю её в службе {service_name}…")
    command = strategy_service_command(best, root)
    apply_service_command(service_name, command, restart=False)
    emit(service_action("start", service_name).replace("\n", " ").strip())
    time.sleep(3.0)

    emit("Проверяю после применения:")
    checks = {host: check_host(host, timeout=timeout) for host in targets}
    report["checks"] = checks
    for host, result in checks.items():
        emit(f"  {host}: {result['verdict']}")
    codes = {host: http_probe(host, timeout=timeout) for host, result in checks.items() if result["tls"]}
    report["codes"] = codes
    report["success"] = all(_http_ok(codes.get(host)) for host in targets)
    if report["success"]:
        emit("Готово успешно")
    else:
        emit("Часть доменов всё ещё не работает — проверьте результат выше.")
    return report


# --------------------------------------------------------------------------
# Служба
# --------------------------------------------------------------------------

def service_status(service_name: str = "zapret") -> dict:
    """Состояние службы zapret на текущей платформе."""
    result = {"installed": False, "running": False, "state": "неизвестно", "raw": ""}
    if IS_WINDOWS:
        code, out = run_command(["sc.exe", "query", service_name])
        result["raw"] = out
        if code != 0:
            result["state"] = "служба не установлена"
            return result
        result["installed"] = True
        match = re.search(r"STATE\s*:\s*\d+\s+([A-Z_]+)", out)
        state = match.group(1) if match else "UNKNOWN"
        result["state"] = {
            "RUNNING": "работает",
            "STOPPED": "остановлена",
            "START_PENDING": "запускается",
            "STOP_PENDING": "останавливается",
            "PAUSED": "приостановлена",
        }.get(state, state.lower())
        result["running"] = state == "RUNNING"
        return result

    code, out = run_command(["systemctl", "is-active", service_name])
    result["raw"] = out
    result["installed"] = out.strip() in {"active", "inactive", "failed", "activating", "deactivating"}
    result["running"] = out.strip() == "active"
    result["state"] = {
        "active": "работает",
        "inactive": "остановлена",
        "failed": "ошибка запуска",
        "activating": "запускается",
    }.get(out.strip(), out.strip() or "служба не установлена")
    return result


def service_command(service_name: str = "zapret") -> str:
    """Командная строка, с которой запущена служба (какие списки она реально читает)."""
    if IS_WINDOWS:
        code, out = run_command(["sc.exe", "qc", service_name])
        match = re.search(r"BINARY_PATH_NAME\s*:\s*(.+)", out)
        return match.group(1).strip() if code == 0 and match else ""
    code, out = run_command(["systemctl", "show", "-p", "ExecStart", "--value", service_name])
    return out.strip() if code == 0 else ""


def _command_path_is_absolute(raw: str) -> bool:
    """Абсолютный ли путь из командной строки.

    Команда winws.exe — всегда Windows-путь, но разбирать её может и Linux:
    `Path("C:/z/a.txt").is_absolute()` на posix равен False, поэтому букву диска
    и UNC-префикс проверяем отдельно.
    """
    text = raw.strip()
    if not text:
        return False
    if Path(text).is_absolute():
        return True
    if re.match(r"^[A-Za-z]:[\\/]", text):
        return True
    return text.startswith("\\\\")


def referenced_ipset_files(command: str, zapret_dir: Path | str) -> list[Path]:
    """Все файлы из `--ipset=...` в команде winws/nfqws."""
    root = Path(zapret_dir)
    result: list[Path] = []
    for match in re.finditer(r'--ipset=(?:"([^"]+)"|([^\s"]+))', command or ""):
        raw = (match.group(1) or match.group(2) or "").strip()
        if not raw:
            continue
        path = Path(raw) if _command_path_is_absolute(raw) else root / raw
        if path not in result:
            result.append(path)
    return result


def service_action(action: str, service_name: str = "zapret") -> str:
    """action: start | stop | restart | status."""
    if action == "status":
        return service_status(service_name)["state"]
    if IS_WINDOWS:
        verb = {"start": "start", "stop": "stop", "restart": "restart"}[action]
        cmd = ["sc.exe", verb, service_name]
        if action == "restart":
            run_command(["sc.exe", "stop", service_name])
            time.sleep(2)
            cmd = ["sc.exe", "start", service_name]
        code, out = run_command(cmd, timeout=40)
        return out if code != 0 else f"служба {service_name}: {verb} выполнен"
    prefix = [] if os.geteuid() == 0 else ["pkexec"]
    code, out = run_command([*prefix, "systemctl", action, service_name], timeout=40)
    return out if code != 0 else f"служба {service_name}: {action} выполнен"


# --------------------------------------------------------------------------
# Приложения
# --------------------------------------------------------------------------

def app_profile(name: str, path: str, args: str = "", wide: bool = True) -> dict:
    return {"name": name.strip(), "path": path.strip(), "args": args.strip(), "wide": bool(wide)}


def launch_app(profile: dict) -> subprocess.Popen:
    """Запускает приложение из профиля (без ожидания завершения)."""
    target = Path(profile.get("path", ""))
    args = profile.get("args", "").strip()
    command = f'"{target}"' + (f" {args}" if args else "")
    return subprocess.Popen(
        command,
        cwd=str(target.parent) if target.parent.is_dir() else None,
        shell=True,
    )


def elevate_command() -> tuple[bool, str]:
    """Перезапуск программы с правами администратора. Возвращает (запущено, текст)."""
    if IS_WINDOWS:
        import ctypes

        if ctypes.windll.shell32.IsUserAnAdmin():
            return True, "уже администратор"
        if getattr(sys, "frozen", False):
            executable = sys.executable
            params = " ".join(f'"{a}"' for a in sys.argv[1:])
        else:
            executable = sys.executable
            params = " ".join(f'"{a}"' for a in [str(Path(__file__).resolve().parents[1] / "main.py"), *sys.argv[1:]])
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
        return (rc > 32, "запрошен перезапуск от администратора" if rc > 32 else "пользователь отказался")
    if os.geteuid() == 0:
        return True, "уже администратор"
    return False, "запустите программу через sudo или pkexec"


def is_admin() -> bool:
    if IS_WINDOWS:
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:  # noqa: BLE001
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False

# --------------------------------------------------------------------------
# Простой режим: сайт + поддомены + IP + проверка
# --------------------------------------------------------------------------

#: Префиксы, которые пользователь обычно не пишет: `www.youtube.com` — это сайт
#: `youtube.com`, и запись корня покрывает все поддомены.
SITE_PREFIXES = ("www", "m", "mobile", "old", "new", "web")


def site_root(raw: str) -> str | None:
    """Домен, который надо записать в список: ссылка → корень сайта."""
    domain = normalize_domain(raw)
    if not domain:
        return None
    labels = domain.split(".")
    while len(labels) > 2 and labels[0] in SITE_PREFIXES:
        labels.pop(0)
    return ".".join(labels)


def _check_site(domain: str, timeout: float = 8.0) -> dict:
    """Реальная проверка сайта: TLS + HTTP-страница."""
    result = check_host(domain, timeout=timeout)
    code = http_probe(domain, timeout=timeout) if result["tls"] else None
    if result["tls"] and _http_ok(code):
        status = "ok"
    elif result["tls"] and code is not None:
        status = "refused"
    elif result["tls"]:
        status = "stalled"
    elif result.get("mitm"):
        status = "mitm"
    elif result["tcp"]:
        status = "partial"
    else:
        status = "down"
    return {"host": domain, "status": status, "http": code, "check": result}


def apply_list_changes(cfg: dict | None = None, log=None) -> bool:
    """Перезапускает службу, чтобы winws перечитал hostlist/ipset.

    winws читает списки только при старте, поэтому без перезапуска новые
    домены не работают — это самая частая причина «добавил, а не помогло».
    """
    emit = log or (lambda _text: None)
    cfg = cfg or {}
    name = str(cfg.get("service_name") or "zapret")
    if not service_status(name)["running"]:
        if is_engine_running():
            emit("Движок запущен без службы — перезапустите стратегию, чтобы применить списки.")
        else:
            emit("Служба остановлена — изменения применятся при следующем запуске.")
        return False
    if not is_admin():
        emit("Нужны права администратора для перезапуска службы — списки применятся после ручного перезапуска.")
        return False
    emit("Перезапускаю службу, чтобы применить новые записи…")
    emit(service_action("restart", name).replace("\n", " ").strip())
    return True


def add_site(
    zapret_dir: Path | str,
    cfg: dict | None = None,
    raw: str = "",
    log=None,
    *,
    subdomains: bool | None = None,
    ips: bool | None = None,
    verify: bool | None = None,
    fetcher=None,
    resolver=None,
    restart: bool | None = None,
) -> dict:
    """Простой режим: один сайт → домен, поддомены, IP и настоящая проверка.

    `fetcher(domain)` и `resolver(host)` можно подменить в тестах — по умолчанию
    crt.sh и системный DNS. Сеть вызывается только если включены поддомены/IP.
    """
    emit = log or (lambda _text: None)
    root = Path(zapret_dir)
    if not is_zapret_dir(root):
        raise RuntimeError(f"{root} не похож на каталог zapret")
    cfg = cfg or {}
    domain = site_root(raw)
    if not domain:
        raise ValueError(f"Не похоже на домен: {raw!r}")

    want_subs = bool(cfg.get("simple_subdomains", True)) if subdomains is None else bool(subdomains)
    want_ips = bool(cfg.get("simple_ips", False)) if ips is None else bool(ips)
    want_verify = bool(cfg.get("simple_verify", True)) if verify is None else bool(verify)
    want_restart = bool(cfg.get("auto_restart", True)) if restart is None else bool(restart)
    limit = int(cfg.get("simple_max_subdomains", 300) or 300)
    timeout = float(cfg.get("check_timeout", 8.0) or 8.0)

    lists = ZapretLists(root, cfg)
    emit(f"Сайт: {domain}")

    added = lists.add_hosts(lists.include, [domain], note="простой режим")
    if added:
        emit(f"  + домен {domain} в список обхода")
    else:
        emit(f"  домен {domain} уже в списке")

    found_subs: list[str] = []
    added_subs: list[str] = []
    if want_subs:
        fetch = fetcher or crt_sh_subdomains
        emit(f"  ищу поддомены {domain} (crt.sh)…")
        try:
            candidates = fetch(domain) or []
        except Exception as exc:  # noqa: BLE001 - сеть бывает недоступна
            emit(f"  поддомены не получены: {exc}")
            candidates = []
        for name in candidates:
            norm = normalize_domain(name)
            if not norm or norm == domain or not norm.endswith("." + domain):
                continue
            if norm not in found_subs:
                found_subs.append(norm)
            if len(found_subs) >= limit:
                break
        if found_subs:
            added_subs = lists.add_hosts(lists.include, found_subs, note=f"поддомены {domain}")
            emit(f"  поддомены: найдено {len(found_subs)}, добавлено {len(added_subs)}")
        else:
            emit("  поддоменов не найдено — корневой записи достаточно, она покрывает все поддомены")

    added_ips: list[str] = []
    if want_ips:
        resolve = resolver or resolve_host
        hosts = [domain, *found_subs[:20]]
        emit(f"  собираю IP для {len(hosts)} хостов…")
        addresses: list[str] = []
        with ThreadPoolExecutor(max_workers=12) as pool:
            for resolved in pool.map(lambda host: resolve(host) or [], hosts):
                for ip in resolved:
                    if ip not in addresses:
                        addresses.append(ip)
        if addresses:
            added_ips = lists.add_ips(lists.ipset, addresses, note=f"IP сайта {domain}")
            emit(f"  IP: найдено {len(addresses)}, добавлено в ipset {len(added_ips)}")
        else:
            emit("  IP не получены (DNS не отвечает)")

    changed = bool(added or added_subs or added_ips)
    if changed and want_restart:
        apply_list_changes(cfg, emit)

    sites = [s for s in cfg.get("simple_sites", []) if isinstance(s, str) and s != domain]
    cfg["simple_sites"] = [domain, *sites][:50]

    report: dict = {
        "domain": domain,
        "added": added,
        "subdomains": added_subs,
        "ips": added_ips,
        "changed": changed,
        "ok": None,
        "http": None,
        "status": "unknown",
    }
    if want_verify:
        emit("  проверяю, открывается ли сайт…")
        check = _check_site(domain, timeout=timeout)
        report.update(ok=check["status"] == "ok", http=check["http"], status=check["status"])
        if check["status"] == "ok":
            emit(f"  {domain}: работает (HTTP {check['http']})")
        elif check["status"] == "refused":
            emit(f"  {domain}: сервер отказывает (HTTP {check['http']}) — это не DPI, домен в списке не поможет")
        elif check["status"] in {"stalled", "partial", "mitm"}:
            emit(f"  {domain}: TLS есть, страница не открывается — обход не сработал")
        else:
            emit(f"  {domain}: не отвечает — возможно, блокировка на уровне IP, нужен VPN")
    return report


def fix_site_completely(
    zapret_dir: Path | str,
    cfg: dict | None = None,
    raw: str = "",
    log=None,
    try_strategies: bool = True,
) -> dict:
    """«Сделать, чтобы работало»: добавить сайт, починить сервисы, подобрать стратегию.

    Если сайт всё равно не открывается и есть права администратора, перебираются
    .bat-стратегии. Последний вариант — VPN (о нём программа сообщит).
    """
    emit = log or (lambda _text: None)
    cfg = cfg or {}
    domain = site_root(raw)
    if not domain:
        raise ValueError(f"Не похоже на домен: {raw!r}")
    report: dict = {"domain": domain, "success": False, "steps": [], "strategy": "", "status": "unknown"}

    emit(f"=== Сайт {domain}: делаю всё, чтобы открылся ===")
    add = add_site(zapret_dir, cfg, domain, log=emit, verify=False)
    report["steps"].append(f"домен: +{len(add['added'])}")
    report["steps"].append(f"поддомены: +{len(add['subdomains'])}")
    report["steps"].append(f"IP: +{len(add['ips'])}")

    try:
        emit("Шаг 2. Ремонт сервисов и службы…")
        repaired = repair_zapret(zapret_dir, cfg, log=emit)
        report["steps"].append("ремонт сервисов выполнен")
        report["repair_success"] = repaired["success"]
    except Exception as exc:  # noqa: BLE001 - не должны терять результат добавления
        emit(f"Ремонт не удался: {exc}")
        report["steps"].append(f"ремонт: ошибка ({exc})")

    check = _check_site(domain, timeout=float(cfg.get("check_timeout", 8.0) or 8.0))
    report.update(status=check["status"], http=check["http"])
    if check["status"] == "ok":
        emit(f"{domain}: открывается")
        report["success"] = True
        emit("Готово успешно")
        return report

    if try_strategies and IS_WINDOWS and is_admin():
        emit("Шаг 3. Сайт не открылся — перебираю стратегии zapret…")
        try:
            fixed = fix_with_strategies(zapret_dir, [domain], cfg, log=emit)
            report["strategy"] = fixed.get("best", "")
            if fixed.get("best"):
                cfg["strategy"] = fixed["best"]
        except Exception as exc:  # noqa: BLE001
            emit(f"Подбор стратегии не удался: {exc}")
        check = _check_site(domain, timeout=float(cfg.get("check_timeout", 8.0) or 8.0))
        report.update(status=check["status"], http=check["http"])

    report["success"] = check["status"] == "ok"
    if report["success"]:
        emit("Готово успешно")
    else:
        emit(
            "Сайт всё ещё не открывается. Это не DPI или блокировка на уровне IP — "
            "откройте вкладку «VPN»: там найдётся клиент, через который сайт заработает."
        )
    return report

# --------------------------------------------------------------------------
# Режим YouTube WS (zapret 2.x)
# --------------------------------------------------------------------------

#: Режимы из service.bat 2.x: ключ → понятное название.
YOUTUBE_WS_MODES = {
    "disabled": "выключен",
    "ws-fake": "ws-fake (fake + multidisorder)",
    "ws-disorder": "ws-disorder (multidisorder)",
    "ws-disorder2": "ws-disorder2 (multidisorder, вариант 2)",
}
YOUTUBE_WS_DEFAULT = "ws-disorder"


def youtube_ws_file(zapret_dir: Path | str) -> Path:
    return Path(zapret_dir) / "utils" / "youtube_ws.enabled"


def read_youtube_ws_mode(zapret_dir: Path | str) -> str:
    """Текущий режим YouTube WS; если файла нет, service.bat включает ws-disorder."""
    try:
        text = youtube_ws_file(zapret_dir).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return YOUTUBE_WS_DEFAULT
    match = re.search(r"(?im)^\s*mode\s*=\s*([a-z0-9-]+)\s*$", text)
    mode = match.group(1).lower() if match else ""
    return mode if mode in YOUTUBE_WS_MODES else YOUTUBE_WS_DEFAULT


def write_youtube_ws_mode(zapret_dir: Path | str, mode: str) -> str:
    """Записывает utils/youtube_ws.enabled — так это делает меню service.bat."""
    if mode not in YOUTUBE_WS_MODES:
        raise ValueError(f"Неизвестный режим YouTube WS: {mode}")
    path = youtube_ws_file(zapret_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"mode={mode}\r\n", encoding="utf-8", newline="")
    return mode


def apply_youtube_ws_mode(zapret_dir: Path | str, cfg: dict | None = None, mode: str = "", log=None) -> dict:
    """Меняет режим YouTube WS и применяет его к работающей службе.

    В 2.x режим вшивается в команду winws на старте, поэтому одной записи
    файла мало: служба пересобирается из выбранной .bat и перезапускается.
    """
    emit = log or (lambda _text: None)
    cfg = cfg or {}
    root = Path(zapret_dir)
    write_youtube_ws_mode(root, mode)
    title = YOUTUBE_WS_MODES[mode]
    emit(f"YouTube WS: {title}")
    report = {"mode": mode, "applied": False, "message": ""}

    if not IS_WINDOWS:
        emit(service_action("restart", cfg.get("service_name", "zapret")).replace("\n", " "))
        report["applied"] = True
        return report

    strategies = list_strategies(root)
    preferred = str(cfg.get("strategy") or "").strip()
    preset = next((p for p in strategies if preferred and p.name == preferred), None)
    if preset is None:
        preset = next((p for p in strategies if p.name.lower() == "general.bat"), strategies[0] if strategies else None)
    if preset is None:
        report["message"] = "В сборке нет .bat-стратегий — режим записан, применится при установке службы"
        emit(report["message"])
        return report

    name = str(cfg.get("service_name") or "zapret")
    status = service_status(name)
    if not status["installed"]:
        report["message"] = "Служба zapret не установлена: режим применится при её установке"
        emit(report["message"])
        return report
    if not is_admin():
        report["message"] = "Нужны права администратора, чтобы перезапустить службу с новым режимом"
        emit(report["message"])
        return report
    try:
        command = strategy_service_command(preset, root)
        apply_service_command(name, command, restart=status["running"])
    except Exception as exc:  # noqa: BLE001
        report["message"] = f"Не удалось применить режим к службе: {exc}"
        emit(report["message"])
        return report
    report["applied"] = True
    report["message"] = "Режим применён, служба перезапущена"
    emit(report["message"])
    return report


# --------------------------------------------------------------------------
# Резервные копии, экспорт настроек, автозапуск
# --------------------------------------------------------------------------

def list_backups() -> list[Path]:
    """Резервные копии файлов списков, новые сверху."""
    directory = config_dir() / "backups"
    if not directory.is_dir():
        return []
    files = [p for p in directory.glob("*.bak") if p.is_file()]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def restore_backup(backup: Path | str, target: Path | str) -> Path | None:
    """Возвращает файл списка из резервной копии (текущий тоже сохраняется)."""
    source = Path(backup)
    destination = Path(target)
    if not source.is_file():
        raise FileNotFoundError(source)
    snapshot = None
    if destination.exists():
        directory = config_dir() / "backups"
        directory.mkdir(parents=True, exist_ok=True)
        snapshot = directory / f"{destination.stem}.restore-{datetime.now():%Y%m%d-%H%M%S}{destination.suffix}.bak"
        shutil.copy2(destination, snapshot)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return snapshot


def export_settings(path: Path | str, cfg: dict | None = None) -> Path:
    target = Path(path)
    target.write_text(json.dumps(cfg or load_config(), ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def import_settings(path: Path | str) -> dict:
    """Читает настройки из JSON, не давая сломать программу чужим файлом."""
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("В файле настроек ожидался объект JSON")
    cfg = dict(DEFAULT_CONFIG)
    for key, value in raw.items():
        if key in cfg:
            cfg[key] = value
    cfg["apps"] = [a for a in cfg.get("apps", []) if isinstance(a, dict)]
    needed = cfg.get("apps_needed")
    cfg["apps_needed"] = [p for p in needed if isinstance(p, str)] if isinstance(needed, list) else []
    return sanitize_config(cfg)


def autostart_command() -> str:
    """Команда, которая запускает ZapretControl (для автозапуска с Windows)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.is_file() else Path(sys.executable)
    entry = Path(__file__).resolve().parents[1] / "main.py"
    return f'"{interpreter}" "{entry}"'


def is_autostart_enabled() -> bool:
    if IS_WINDOWS:
        try:
            import winreg
        except ImportError:
            return False
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
            ) as key:
                winreg.QueryValueEx(key, APP_NAME)
                return True
        except OSError:
            return False
    desktop_file = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "zapretcontrol.desktop"
    return desktop_file.is_file()


def set_autostart(enabled: bool) -> str:
    """Включает/выключает автозапуск. Возвращает текст для журнала."""
    command = autostart_command()
    if IS_WINDOWS:
        try:
            import winreg
        except ImportError as exc:
            raise RuntimeError("Автозапуск доступен только на Windows") from exc
        run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        if enabled:
            # CreateKeyEx: ветки Run может не быть (чистая установка Windows).
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
            return "Автозапуск включён"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, APP_NAME)
        except OSError:
            # Ветки нет или значения нет — выключать уже нечего.
            pass
        return "Автозапуск выключен"
    desktop_file = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "zapretcontrol.desktop"
    )
    if enabled:
        desktop_file.parent.mkdir(parents=True, exist_ok=True)
        desktop_file.write_text(
            "[Desktop Entry]\nType=Application\nName=ZapretControl\n"
            f"Exec={command}\nX-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )
        return "Автозапуск включён"
    try:
        desktop_file.unlink()
    except OSError:
        pass
    return "Автозапуск выключен"
