"""Командная строка ZapretControl.

GUI — основной режим, но те же действия доступны из консоли
(удобно для скриптов и для проверки на Linux-сервере).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import assistant, core, vpn
from .presets import FAMILIES, family_titles


def _make_lists(cfg: dict, create: bool = False) -> core.ZapretLists:
    zapret_dir = core.find_zapret_dir(cfg)
    if not zapret_dir:
        raise SystemExit("Каталог zapret не найден. Укажите его: zapretcontrol --zapret-dir <путь>")
    return core.ZapretLists(zapret_dir, cfg, create=create)


def _print_rows(title: str, rows: list[tuple[str, ...]], empty: str = "пусто") -> None:
    print(f"== {title} ==")
    if not rows:
        print(f"  {empty}")
        return
    widths = [max(len(str(row[i])) for row in rows) for i in range(len(rows[0]))]
    for row in rows:
        print("  " + "  ".join(str(value).ljust(widths[i]) for i, value in enumerate(row)))


def cmd_status(args, cfg) -> int:
    zapret_dir = core.find_zapret_dir(cfg)
    print(f"{core.APP_NAME} {core.VERSION}")
    print(f"Каталог zapret : {zapret_dir or 'не найден'}")
    if zapret_dir:
        lists = core.ZapretLists(zapret_dir, cfg)
        print(f"Список обхода  : {lists.include}")
        print(f"Домены в обходе: {len(lists.hosts(lists.include))}")
        print(f"Список исключ. : {lists.exclude}")
        print(f"IP-набор       : {lists.ipset}")
    status = core.service_status(cfg.get("service_name", "zapret"))
    print(f"Служба         : {status['state']}")
    print(f"Движок запущен : {'да' if core.is_engine_running() else 'нет'}")
    print(f"Права админа   : {'да' if core.is_admin() else 'нет'}")
    return 0


def cmd_add(args, cfg) -> int:
    lists = _make_lists(cfg, create=True)
    target = lists.exclude if args.exclude else lists.include
    domains = []
    invalid = []
    for raw in args.domains:
        norm = core.normalize_domain(raw)
        (domains if norm else invalid).append(norm or raw)
    added = lists.add_hosts(target, domains, note="ZapretControl CLI")
    for domain in added:
        print(f"+ {domain}")
    if invalid:
        print("Пропущено (не похоже на домен): " + ", ".join(invalid))
    if not added:
        print("Новых доменов нет")
    return 0


def cmd_remove(args, cfg) -> int:
    lists = _make_lists(cfg)
    target = lists.exclude if args.exclude else lists.include
    removed = lists.remove_hosts(target, args.domains)
    print(f"Удалено записей: {removed}")
    return 0


def cmd_list(args, cfg) -> int:
    lists = _make_lists(cfg)
    if not args.exclude:
        _print_rows("обход (пользовательский список)", [(h,) for h in lists.hosts(lists.include)])
    else:
        _print_rows("исключения", [(h,) for h in lists.hosts(lists.exclude)])
    return 0


def cmd_find(args, cfg) -> int:
    domain = core.normalize_domain(args.domain)
    if not domain:
        raise SystemExit(f"Некорректный домен: {args.domain}")
    print(f"Ищу поддомены {domain} ...")
    found: list[str] = []
    if not args.dns_only:
        try:
            found = core.crt_sh_subdomains(domain)
            print(f"crt.sh: {len(found)}")
        except Exception as exc:  # noqa: BLE001
            print(f"crt.sh недоступен: {exc}")
    if args.dns or not found:
        extra = core.dns_subdomains(domain)
        print(f"DNS-перебор: {len(extra)}")
        found = sorted(set(found) | set(extra))
    for name in found:
        print(name)
    if args.add and found:
        lists = _make_lists(cfg, create=True)
        added = lists.add_hosts(lists.include, found, note=f"поддомены {domain}")
        print(f"Добавлено в список обхода: {len(added)}")
    if args.ip and found:
        lists = _make_lists(cfg)
        ips: list[str] = []
        for name in found:
            ips.extend(core.resolve_host(name))
        added = lists.add_ips(lists.ipset, ips, note=f"IP поддоменов {domain}")
        print(f"Добавлено IP в ipset: {len(added)}")
    return 0


def cmd_check(args, cfg) -> int:
    hosts = []
    for raw in args.domains:
        norm = core.normalize_domain(raw) or raw.strip()
        hosts.append(norm)
    rows = []
    for host in hosts:
        result = core.check_host(host)
        rows.append(
            (
                host,
                ",".join(result["ips"][:2]) or "-",
                "ok" if result["tcp"] else "нет",
                "ok" if result["tls"] else "нет",
                f'{result["ms"]} мс',
                result["verdict"],
            )
        )
    _print_rows("домен | IP | TCP | TLS | время | вывод", rows, "нечего проверять")
    return 0


def cmd_start(args, cfg) -> int:
    zapret_dir = core.find_zapret_dir(cfg)
    if not zapret_dir:
        raise SystemExit("Каталог zapret не найден")
    strategies = core.list_strategies(zapret_dir)
    if not strategies:
        raise SystemExit("Стратегии (.bat) не найдены — используйте запуск службы")
    preset = None
    for path in strategies:
        if args.strategy and args.strategy.lower() in path.name.lower():
            preset = path
            break
    if preset is None:
        preset = strategies[0]
    core.start_strategy(preset, zapret_dir, wide=args.wide)
    print(f"Запущена стратегия: {preset.name}" + (" (широкий фильтр портов)" if args.wide else ""))
    return 0


def cmd_stop(args, cfg) -> int:
    print(core.stop_zapret(silent=False))
    return 0


def cmd_service(args, cfg) -> int:
    print(core.service_action(args.action, cfg.get("service_name", "zapret")))
    return 0


def cmd_repair(args, cfg) -> int:
    zapret_dir = core.find_zapret_dir(cfg)
    if not zapret_dir:
        raise SystemExit("Каталог zapret не найден. Укажите его: zapretcontrol --zapret-dir <путь>")
    report = core.repair_zapret(zapret_dir, cfg, log=print)
    return 0 if report["success"] else 1


def cmd_update(args, cfg) -> int:
    zapret_dir = core.find_zapret_dir(cfg)
    if not zapret_dir:
        raise SystemExit("Каталог zapret не найден. Укажите его: zapretcontrol --zapret-dir <путь>")
    print(f"Установлено: {core.local_zapret_version(zapret_dir) or 'версия неизвестна'}")
    try:
        info = core.check_zapret_update(zapret_dir)
    except Exception as exc:  # noqa: BLE001 - сеть может быть недоступна
        print(f"Проверка обновлений не удалась: {exc}")
        info = None
    if info:
        print(f"Последний релиз: {info['latest']}")
        if info["update_available"]:
            print(f"Доступно обновление: {info['release_url']}")
        elif info["update_available"] is False:
            print("Версия актуальна")
        else:
            print(f"Сравните вручную: {info['release_url']}")
    if args.check:
        return 0
    if args.only_lists:
        report = core.update_zapret_lists(zapret_dir, cfg, ref=args.tag)
    else:
        report = core.update_zapret_lists(
            zapret_dir, cfg, ref=args.tag or (info["latest"] if info else "")
        )
    print(f"Списки: источник {report['ref']}")
    for name, count in report["updated"]:
        print(f"  {name}: +{count}" if count else f"  {name}: новых записей нет")
    for name, reason in report["skipped"]:
        print(f"  {name}: пропущено ({reason})")
    if report["untouched"]:
        print("Не тронуты: " + ", ".join(report["untouched"]))
    return 0


def cmd_families(args, cfg) -> int:
    _print_rows("семейство | доменов | назначение", [
        (item["title"], str(len(item["domains"])), "обход" if item["target"] == "include" else "исключение")
        for item in FAMILIES.values()
    ])
    return 0


def cmd_vpn(args, cfg) -> int:
    action = getattr(args, "action", "status") or "status"
    if action in {"list", "status"}:
        status = vpn.vpn_status(cfg)
        print(f"VPN: {'активен' if status['active'] else 'выключен (работает zapret)'}")
        if status["tunnels"]:
            print("Туннели: " + ", ".join(status["tunnels"]))
        if status["clients"]:
            print("Запущенные клиенты: " + ", ".join(item["title"] for item in status["clients"]))
        print("Служба zapret: " + status["zapret"]["state"])
        print("Найденные клиенты:")
        for client in vpn.detect_vpn_clients():
            state = "найден: " + client["path"] if client["detected"] else "не найден"
            print(f"  {client['title']}: {state}")
        return 0
    if action == "on":
        key = args.client or cfg.get("vpn_last_client")
        client = None
        if key:
            client = next((item for item in vpn.detect_vpn_clients() if item["key"] == key and item["detected"]), None)
        if client is None:
            client = next((item for item in vpn.detect_vpn_clients() if item["detected"]), None)
        if client is None:
            raise SystemExit("VPN-клиент не найден. Установите Happ/MantaRay/Amnezia и повторите.")
        cfg["vpn_last_client"] = client["key"]
        core.save_config(cfg)
        report = vpn.activate_vpn(client, cfg, log=print)
        print(f"VPN: запущен {client['title']} (started={report['started']})")
        return 0
    if action == "off":
        report = vpn.deactivate_vpn(cfg, log=print)
        print(f"VPN выключен, zapret: {'запущен' if report['started'] else 'не запущен'}")
        return 0
    raise SystemExit(f"Неизвестное действие VPN: {action}")


def cmd_ask(args, cfg) -> int:
    text = " ".join(args.text).strip()
    if not text:
        raise SystemExit("Введите вопрос или команду")
    context = {
        "zapret_dir": str(core.find_zapret_dir(cfg) or ""),
        "engine": core.is_engine_running(),
        "admin": core.is_admin(),
        "service": core.service_status(cfg.get("service_name", "zapret"))["state"],
    }
    zapret_dir = core.find_zapret_dir(cfg)
    if zapret_dir:
        context["version"] = core.local_zapret_version(zapret_dir)
        context["youtube_ws"] = core.YOUTUBE_WS_MODES.get(core.read_youtube_ws_mode(zapret_dir), "")
    try:
        context["vpn"] = vpn.vpn_active()
    except Exception:  # noqa: BLE001
        context["vpn"] = None
    result = assistant.Assistant(cfg).think(text, context)
    print(f"{('Qwen' if result.get('source') == 'qwen' else 'Помощник')}: {result.get('text', '')}")
    if result.get("note"):
        print(result["note"])
    action = result.get("action")
    if action:
        print(f"Действие: {action.get('name')} {action.get('arg', '')}".strip())
    return 0


def cmd_youtube_ws(args, cfg) -> int:
    zapret_dir = core.find_zapret_dir(cfg)
    if not zapret_dir:
        raise SystemExit("Каталог zapret не найден. Укажите его: zapretcontrol --zapret-dir <путь>")
    mode_arg = getattr(args, "mode", None)
    if not mode_arg:
        current = core.read_youtube_ws_mode(zapret_dir)
        print(f"YouTube WS: {core.YOUTUBE_WS_MODES.get(current, current)} ({current})")
        return 0
    # Принимаем ключ или понятное название.
    mode = None
    for key, title in core.YOUTUBE_WS_MODES.items():
        if mode_arg == key or mode_arg == title or mode_arg.lower() == key:
            mode = key
            break
    if mode is None:
        # короткие алиасы
        aliases = {
            "off": "disabled",
            "выкл": "disabled",
            "disabled": "disabled",
            "fake": "ws-fake",
            "wsfake": "ws-fake",
            "disorder": "ws-disorder",
            "disorder2": "ws-disorder2",
        }
        mode = aliases.get(mode_arg.lower())
    if mode is None:
        raise SystemExit("Неизвестный режим. Доступны: " + ", ".join(core.YOUTUBE_WS_MODES))
    report = core.apply_youtube_ws_mode(zapret_dir, cfg, mode, log=print)
    print(f"YouTube WS: {report['mode']} — {'применён' if report.get('applied') else report.get('message', 'записан')}")
    return 0 if report.get("applied", True) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zapretcontrol",
        description="ZapretControl — управление zapret: домены, поддомены, приложения, стратегии.",
    )
    parser.add_argument("--zapret-dir", help="каталог zapret (сохраняется в настройках)")
    parser.add_argument("--service-name", default=None, help="имя службы (по умолчанию zapret)")
    parser.add_argument("--version", action="version", version=f"{core.APP_NAME} {core.VERSION}")
    parser.add_argument("--smoke", action="store_true", help=argparse.SUPPRESS)

    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="показать состояние").set_defaults(func=cmd_status)

    add = sub.add_parser("add", help="добавить домены в список обхода")
    add.add_argument("domains", nargs="+")
    add.add_argument("--exclude", action="store_true", help="добавить в исключения")
    add.set_defaults(func=cmd_add)

    remove = sub.add_parser("remove", help="удалить домены из пользовательского списка")
    remove.add_argument("domains", nargs="+")
    remove.add_argument("--exclude", action="store_true")
    remove.set_defaults(func=cmd_remove)

    listing = sub.add_parser("list", help="показать пользовательские списки")
    listing.add_argument("--exclude", action="store_true")
    listing.set_defaults(func=cmd_list)

    find = sub.add_parser("find", help="найти поддомены домена")
    find.add_argument("domain")
    find.add_argument("--dns", action="store_true", help="добавить DNS-перебор типовых имён")
    find.add_argument("--dns-only", action="store_true", help="только DNS-перебор")
    find.add_argument("--add", action="store_true", help="добавить найденные в список обхода")
    find.add_argument("--ip", action="store_true", help="добавить IP найденных в ipset")
    find.set_defaults(func=cmd_find)

    check = sub.add_parser("check", help="проверить доступность доменов (DNS/TCP/TLS)")
    check.add_argument("domains", nargs="+")
    check.set_defaults(func=cmd_check)

    start = sub.add_parser("start", help="запустить стратегию")
    start.add_argument("--strategy", help="часть имени .bat, например general")
    start.add_argument("--wide", action="store_true", help="широкий фильтр портов (для приложений)")
    start.set_defaults(func=cmd_start)

    sub.add_parser("stop", help="остановить winws/nfqws").set_defaults(func=cmd_stop)

    service = sub.add_parser("service", help="управление службой")
    service.add_argument("action", choices=["start", "stop", "restart", "status"])
    service.set_defaults(func=cmd_service)

    sub.add_parser("families", help="список готовых наборов доменов").set_defaults(func=cmd_families)

    update = sub.add_parser("update", help="проверить обновления zapret и обновить списки")
    update.add_argument("--check", action="store_true", help="только проверить версию на GitHub")
    update.add_argument("--only-lists", action="store_true", help="не проверять версию, только списки")
    update.add_argument("--tag", default="", help="тег релиза для списков (по умолчанию последний)")
    update.set_defaults(func=cmd_update)

    sub.add_parser("repair", help="починить доступ: домены сервисов, ipset, проверка").set_defaults(
        func=cmd_repair
    )

    vpn_parser = sub.add_parser("vpn", help="управление VPN-клиентами и переключение zapret ↔ VPN")
    vpn_parser.add_argument("action", nargs="?", default="status", choices=["status", "list", "on", "off"])
    vpn_parser.add_argument("--client", help="ключ клиента (happ, mantaray, amnezia, ...)")
    vpn_parser.set_defaults(func=cmd_vpn)

    ask_parser = sub.add_parser("ask", help="спросить ИИ-ассистента (встроенный мозг или Qwen)")
    ask_parser.add_argument("text", nargs="+", help="вопрос или команда")
    ask_parser.set_defaults(func=cmd_ask)

    ws_parser = sub.add_parser("youtube-ws", help="показать или применить режим YouTube WS")
    ws_parser.add_argument("mode", nargs="?", help="disabled | ws-fake | ws-disorder | ws-disorder2")
    ws_parser.set_defaults(func=cmd_youtube_ws)
    # Алиас с подчёркиванием для удобства в скриптах.
    ws_alias = sub.add_parser("youtube_ws", help=argparse.SUPPRESS)
    ws_alias.add_argument("mode", nargs="?")
    ws_alias.set_defaults(func=cmd_youtube_ws)

    return parser


def _configure_console() -> None:
    """Русский вывод в консоли Windows не должен падать на cp1252/cp866."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, OSError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    args = build_parser().parse_args(argv)
    cfg = core.load_config()
    changed = False
    if args.zapret_dir:
        candidate = Path(args.zapret_dir).expanduser()
        if not core.is_zapret_dir(candidate):
            print(f"Предупреждение: {candidate} не похож на каталог zapret", file=sys.stderr)
        cfg["zapret_dir"] = str(candidate)
        changed = True
    if args.service_name:
        cfg["service_name"] = args.service_name
        changed = True
    if changed:
        core.save_config(cfg)

    if not getattr(args, "func", None):
        from .gui import run_gui

        return run_gui(smoke=args.smoke)
    try:
        return args.func(args, cfg)
    except SystemExit as exc:
        print(exc)
        return 2
