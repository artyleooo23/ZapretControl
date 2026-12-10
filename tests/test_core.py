import sys
import unittest
from unittest import mock
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zapretcontrol import core  # noqa: E402
from zapretcontrol.presets import FAMILIES  # noqa: E402

SAMPLE_BAT = r"""
@echo off
chcp 65001 > nul
title zapret: general
set "BIN=%~dp0bin\"
set "LISTS=%~dp0lists\"
call service.bat check_updates

start "zapret: %~n0" /min "%BIN%winws.exe" --wf-tcp=80,443 --wf-udp=443,50000-50100 ^
--filter-udp=443 --hostlist="%LISTS%list-general.txt" --hostlist="%LISTS%list-general-user.txt" ^
--dpi-desync=fake --dpi-desync-repeats=6 --new ^
--filter-tcp=443 --hostlist="%LISTS%list-general.txt" --hostlist-exclude="%LISTS%list-exclude.txt" ^
--dpi-desync=fake,split2 --dpi-desync-fooling=md5sig --new
"""

RAW_BAT = r"""
@echo off
set "BIN=%~dp0bin\"
"%BIN%winws.exe" --wf-raw="tcp.DstPort == 443" --filter-tcp=443 --dpi-desync=fake
"""


class NormalizeDomainTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(core.normalize_domain("Discord.com"), "discord.com")

    def test_url_and_port(self):
        self.assertEqual(core.normalize_domain("https://www.youtube.com/watch?v=1"), "www.youtube.com")
        self.assertEqual(core.normalize_domain("example.com:8443"), "example.com")

    def test_wildcard_and_strict(self):
        self.assertEqual(core.normalize_domain("*.discordapp.net"), "discordapp.net")
        self.assertEqual(core.normalize_domain("^example.org"), "example.org")

    def test_idn(self):
        self.assertEqual(core.normalize_domain("пример.рф"), "xn--e1afmkfd.xn--p1ai")

    def test_invalid(self):
        for value in ["", "localhost", "1.2.3.4", "ht!tp://x", "not a domain", "#comment", "a..b"]:
            self.assertIsNone(core.normalize_domain(value), value)


class CidrTest(unittest.TestCase):
    def test_ip(self):
        self.assertEqual(core.normalize_cidr("1.2.3.4"), "1.2.3.4/32")

    def test_cidr(self):
        self.assertEqual(core.normalize_cidr("10.0.0.5/8"), "10.0.0.0/8")

    def test_invalid(self):
        self.assertIsNone(core.normalize_cidr("hello"))
        self.assertIsNone(core.normalize_cidr("1.2.3.999/24"))


class ListsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "lists").mkdir()
        (root / "bin").mkdir()
        (root / "bin" / "winws.exe").write_bytes(b"")
        (root / "lists" / "list-general-user.txt").write_text("# user\n", encoding="utf-8")
        (root / "lists" / "list-exclude-user.txt").write_text("", encoding="utf-8")
        self.root = root
        self.cfg = {"auto_backup": True}
        self.lists = core.ZapretLists(root, self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_paths_detected(self):
        self.assertEqual(self.lists.include, self.root / "lists" / "list-general-user.txt")
        self.assertEqual(self.lists.exclude, self.root / "lists" / "list-exclude-user.txt")

    def test_add_and_dedupe(self):
        added = self.lists.add_hosts(self.lists.include, ["Discord.com", "https://x.com/", "discord.com"])
        self.assertEqual(added, ["discord.com", "x.com"])
        self.assertEqual(self.lists.add_hosts(self.lists.include, ["discord.com"]), [])
        self.assertEqual(self.lists.existing_hosts(self.lists.include), {"discord.com", "x.com"})
        self.lists.add_hosts(self.lists.include, ["note.com"], note="тест")
        text = self.lists.include.read_text(encoding="utf-8")
        self.assertIn("# тест", text)

    def test_backup_created(self):
        self.lists.add_hosts(self.lists.include, ["example.com"], note="test")
        backups = list((core.config_dir() / "backups").glob("list-general-user.*.bak"))
        self.assertTrue(backups, "резервная копия не создана")

    def test_remove(self):
        self.lists.add_hosts(self.lists.include, ["a.com", "b.com"])
        removed = self.lists.remove_hosts(self.lists.include, ["a.com"])
        self.assertEqual(removed, 1)
        self.assertEqual(self.lists.existing_hosts(self.lists.include), {"b.com"})

    def test_ips(self):
        added = self.lists.add_ips(self.lists.ipset, ["1.2.3.4", "10.0.0.0/8", "1.2.3.4", "bad"])
        self.assertEqual(added, ["1.2.3.4/32", "10.0.0.0/8"])

    def test_is_zapret_dir(self):
        self.assertTrue(core.is_zapret_dir(self.root))
        self.assertFalse(core.is_zapret_dir(self.root / "nope"))

    def test_custom_list_path(self):
        cfg = dict(self.cfg)
        cfg["include_file"] = "lists/custom.txt"
        lists = core.ZapretLists(self.root, cfg)
        self.assertEqual(lists.include, self.root / "lists" / "custom.txt")


class StrategyParsingTest(unittest.TestCase):
    def test_extract_args(self):
        args = core.extract_winws_command(SAMPLE_BAT, Path("C:/zapret"))
        self.assertIsNotNone(args)
        self.assertIn("--wf-tcp=80,443", args)
        self.assertIn("C:\\zapret\\lists\\list-general.txt", args.replace("/", "\\"))
        self.assertNotIn("%BIN%", args)
        self.assertNotIn("^", args)

    def test_game_filter_vars(self):
        bat = SAMPLE_BAT.replace("--wf-udp=443,50000-50100", "--wf-udp=443,%GameFilterUDP%")
        args = core.extract_winws_command(bat, Path("C:/zapret"))
        self.assertNotIn("%GameFilterUDP%", args)
        self.assertIn("1024-65535", args)

    def test_unresolved_var_raises(self):
        with self.assertRaises(ValueError):
            core.extract_winws_command('set "BIN=%~dp0bin\\"\n"%BIN%winws.exe" --hostlist=%MYSTERY%', Path("C:/z"))

    def test_widen_ports(self):
        wide = core.widen_ports("--wf-tcp=80,443 --wf-udp=443 --filter-tcp=443")
        self.assertIn(f"--wf-tcp={core.WIDE_TCP}", wide)
        self.assertIn(f"--wf-udp={core.WIDE_UDP}", wide)

    def test_widen_adds_missing(self):
        wide = core.widen_ports("--filter-tcp=443")
        self.assertIn("--wf-tcp=", wide)
        self.assertIn("--wf-udp=", wide)

    def test_overlay_script(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            (root / "bin" / "winws.exe").write_bytes(b"")
            preset = root / "general.bat"
            preset.write_text(SAMPLE_BAT.replace("%~dp0", str(root) + "\\"), encoding="utf-8")
            runner, args = core.build_overlay_script(root, preset, wide=True)
            self.assertTrue(runner.exists())
            self.assertIn(core.WIDE_TCP, args)
            script = (root / "zapretcontrol" / "strategy-general.cmd").read_text(encoding="utf-8")
            self.assertIn("winws.exe", script)
            self.assertIn("cd /d", script)

    def test_overlay_rejects_raw_filter(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            (root / "bin" / "winws.exe").write_bytes(b"")
            preset = root / "raw.bat"
            preset.write_text(RAW_BAT.replace("%~dp0", str(root) + "\\"), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                core.build_overlay_script(root, preset, wide=True)

    def test_list_strategies_skips_service(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["general.bat", "general (ALT).bat", "service.bat"]:
                (root / name).write_text("", encoding="utf-8")
            names = [p.name for p in core.list_strategies(root)]
            self.assertIn("general.bat", names)
            self.assertIn("general (ALT).bat", names)
            self.assertNotIn("service.bat", names)


class PresetsTest(unittest.TestCase):
    def test_domains_valid(self):
        for key, item in FAMILIES.items():
            self.assertTrue(item["domains"], key)
            self.assertIn(item["target"], {"include", "exclude"}, key)
            for domain in item["domains"]:
                if domain in {"localhost", "local", "lan", "router", "modem", "printer"}:
                    continue
                self.assertEqual(core.normalize_domain(domain), domain, f"{key}: {domain}")

    def test_titles_unique(self):
        titles = [item["title"] for item in FAMILIES.values()]
        self.assertEqual(len(titles), len(set(titles)))


class ZapretRootTest(unittest.TestCase):
    def test_self_build(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            (root / "bin" / "winws.exe").write_bytes(b"")
            self.assertEqual(core.resolve_zapret_root(root), root.resolve())

    def test_base_with_several_builds(self):
        """C:\\zapret с z\\ и zapret-linux\\ — для Windows берётся z."""
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("z", "zapret-linux"):
                (base / name / "bin").mkdir(parents=True)
                (base / name / "bin" / "winws.exe").write_bytes(b"")
            (base / "zapret-1.10.4.zip").write_bytes(b"")
            self.assertEqual(core.resolve_zapret_root(base), (base / "z").resolve())

    def test_base_without_build(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "zapret-1.10.4.zip").write_bytes(b"")
            self.assertIsNone(core.resolve_zapret_root(tmp))
            self.assertIsNone(core.resolve_zapret_root(Path(tmp) / "missing"))

    def test_default_base(self):
        self.assertEqual(core.default_zapret_base().name.lower(), "zapret")

    def test_portable_ini(self):
        import os as _os
       
        with TemporaryDirectory() as tmp:
            ini = Path(tmp) / "zapret-path.ini"
            ini.write_text("[zapret]\ndir=C:\\zapret\n", encoding="utf-8")
            previous = _os.getcwd()
            try:
                _os.chdir(tmp)
                self.assertEqual(core._portable_path_file(), Path(r"C:\zapret"))
            finally:
                _os.chdir(previous)


class UpdateTest(unittest.TestCase):
    def test_version_compare(self):
        self.assertTrue(core.is_newer_version("2.0.0", "1.10.4"))
        self.assertTrue(core.is_newer_version("2.0.0", "2.0.0-rc3"))
        self.assertFalse(core.is_newer_version("1.10.4", "1.10.4"))
        self.assertFalse(core.is_newer_version("1.9.9", "1.10.0"))
        self.assertTrue(core.is_newer_version("1.2.3", ""))

    def test_local_version_from_service_bat(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "service.bat").write_text('@echo off\r\nset "LOCAL_VERSION=1.10.4"\r\n', encoding="utf-8")
            self.assertEqual(core.local_zapret_version(root), "1.10.4")
            (root / "version.txt").write_text("2.0.0\n", encoding="utf-8")
            self.assertEqual(core.local_zapret_version(root), "2.0.0")

    def test_merge_keeps_local_lines(self):
        local = "# мой список\r\nmy-domain.com\r\nexample.org\r\n"
        upstream = "example.org\nnew-one.com\n# comment\nnew-two.com\nnew-one.com\n"
        text, fresh = core.merge_list_text(local, upstream, "marker")
        self.assertEqual(fresh, ["new-one.com", "new-two.com"])
        self.assertIn("my-domain.com", text)
        self.assertIn("example.org", text)
        self.assertIn("# marker", text)
        self.assertEqual(text.count("new-one.com"), 1)

    def test_merge_without_changes(self):
        local = "example.org\n"
        text, fresh = core.merge_list_text(local, "example.org\n", "marker")
        self.assertEqual(fresh, [])
        self.assertEqual(text, local)

    def test_update_lists_preserves_user_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            lists = root / "lists"
            lists.mkdir()
            (root / "service.bat").write_text('set "LOCAL_VERSION=1.10.4"', encoding="utf-8")
            (lists / "list-general.txt").write_bytes(
                b"# upstream\r\nexample.org\r\n"
            )
            (lists / "list-google.txt").write_text("google.com\n", encoding="utf-8")
            (lists / "ipset-all.txt").write_text("1.2.3.0/24\n", encoding="utf-8")
            user_file = lists / "list-general-user.txt"
            user_file.write_text("my-site.com\n", encoding="utf-8")

            upstream = {
                "lists/list-general.txt": "example.org\nnew-site.com\n",
                "lists/list-google.txt": "google.com\n",
                core.UPSTREAM_IPSET_PATH: "1.2.3.0/24\n5.6.7.0/24\n",
            }
            report = core.update_zapret_lists(
                root, {"auto_backup": False}, ref="2.0.0", fetch=lambda rel, ref: upstream[rel]
            )
            self.assertEqual(user_file.read_text(encoding="utf-8"), "my-site.com\n")
            general = (lists / "list-general.txt").read_bytes()
            self.assertIn(b"new-site.com", general)
            self.assertIn(b"\r\n", general, "CRLF должен сохраниться")
            self.assertIn("5.6.7.0/24", (lists / "ipset-all.txt").read_text(encoding="utf-8"))
            self.assertIn("list-general-user.txt", report["untouched"])

    def test_update_skips_disabled_ipset(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            lists = root / "lists"
            lists.mkdir()
            (lists / "ipset-all.txt").write_text(core.IPSET_NONE_MARKER + "\n", encoding="utf-8")
            upstream = {
                "lists/list-general.txt": "x.com\n",
                "lists/list-google.txt": "y.com\n",
                core.UPSTREAM_IPSET_PATH: "5.6.7.0/24\n",
            }
            report = core.update_zapret_lists(
                root, {"auto_backup": False}, ref="2.0.0", fetch=lambda rel, ref: upstream[rel]
            )
            self.assertEqual((lists / "ipset-all.txt").read_text(encoding="utf-8"), core.IPSET_NONE_MARKER + "\n")
            self.assertTrue(any(name == "ipset-all.txt" for name, _ in report["skipped"]))


class RepairHelpersTest(unittest.TestCase):
    def test_referenced_ipsets(self):
        cmd = (
            '"C:/z/bin/winws.exe" --ipset="C:/z/lists/a.txt" --ipset=lists/b.txt '
            '--filter-tcp=443 --ipset="C:/z/lists/a.txt"'
        )
        paths = core.referenced_ipset_files(cmd, Path("C:/z"))
        self.assertEqual(paths, [Path("C:/z/lists/a.txt"), Path("C:/z/lists/b.txt")])

    def test_missing_domains_skips_covered(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lists").mkdir()
            target = root / "lists" / "list-general-user.txt"
            target.write_text("telegram.org\nsoundcloud.com\n", encoding="utf-8")
            lists = core.ZapretLists(root, {"auto_backup": False})
            missing = core._missing_domains(
                lists, target, ["telegram.org", "web.telegram.org", "soundcloud.com", "soundcloud.cloud"]
            )
            self.assertEqual(missing, ["soundcloud.cloud"])

    def test_repair_covers_youtube_and_discord(self):
        from zapretcontrol.presets import FAMILIES

        self.assertIn("youtube", core.REPAIR_FAMILIES)
        self.assertIn("discord", core.REPAIR_FAMILIES)
        for item in core.REPAIR_SERVICES:
            self.assertIn(item["key"], FAMILIES)
            self.assertTrue(item["hosts"])
        self.assertIn("www.youtube.com", core.REPAIR_CHECK_HOSTS)
        self.assertIn("gateway.discord.gg", core.REPAIR_CHECK_HOSTS)

    def test_repair_adds_discord_domains(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lists").mkdir()
            (root / "lists" / "list-general-user.txt").write_text("", encoding="utf-8")
            (root / "general.bat").write_text("winws.exe --hostlist=list-general-user.txt\n", encoding="utf-8")
            report = core.repair_zapret(root, {"auto_backup": False}, restart=False, verify=False)
            added = "".join(report["actions"])
            self.assertIn("YouTube: +", added)
            self.assertIn("Discord: +", added)
            text = (root / "lists" / "list-general-user.txt").read_text(encoding="utf-8")
            self.assertIn("youtubei.googleapis.com", text)
            self.assertIn("discord.gg", text)

    def test_telegram_ipset_valid(self):
        from zapretcontrol.presets import FAMILIES

        for value in FAMILIES["telegram"]["ipset"]:
            self.assertIsNotNone(core.normalize_cidr(value), value)


class StrategyServiceCommandTest(unittest.TestCase):
    def test_bat_to_service_command(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            (root / "lists").mkdir()
            (root / "bin" / "winws.exe").write_text("", encoding="utf-8")
            bat = root / "general (ALT).bat"
            bat.write_text(
                "@echo off\r\n"
                'set "BIN=%~dp0bin\\"\r\n'
                'set "LISTS=%~dp0lists\\"\r\n'
                'start "zapret" /min "%BIN%winws.exe" --wf-tcp=80,443,8443,%GameFilterTCP% ^\r\n'
                '--filter-tcp=80,443 --hostlist="%LISTS%list-general-user.txt" --dpi-desync=multisplit --new ^\r\n'
                "--filter-tcp=%GameFilterTCP% --dpi-desync=fake\r\n",
                encoding="utf-8",
                newline="",
            )
            command = core.strategy_service_command(bat, root)
            self.assertTrue(command.startswith('"'))
            self.assertIn("winws.exe", command)
            self.assertIn("--wf-tcp=80,443,8443", command)
            self.assertIn("list-general-user.txt", command)
            self.assertNotIn("%", command)
            self.assertNotIn("--dpi-desync=fake", command)  # правило Game Filter выброшено


class CheckHostTest(unittest.TestCase):
    def test_unresolvable(self):
        # DNS подменяют провайдеры и VPN-клиенты (fake-ip), поэтому «несуществующий»
        # домен проверяем без реального запроса: ядро должно честно сказать «не резолвится».
        with mock.patch.object(core, "resolve_host", return_value=[]):
            result = core.check_host("no-such-host.invalid", timeout=2.0)
        self.assertFalse(result["tcp"])
        self.assertFalse(result["tls"])
        self.assertEqual(result["verdict"], "не резолвится")





class SimpleModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "lists").mkdir()
        (root / "bin").mkdir()
        (root / "bin" / "winws.exe").write_bytes(b"")
        (root / "lists" / "list-general-user.txt").write_text("# user\n", encoding="utf-8")
        (root / "lists" / "list-exclude-user.txt").write_text("", encoding="utf-8")
        (root / "lists" / "ipset-all.txt").write_text("", encoding="utf-8")
        self.root = root
        self.cfg = {"auto_backup": False, "auto_restart": False, "check_timeout": 2.0}

    def tearDown(self):
        self.tmp.cleanup()

    def test_site_root_prefix_stripped(self):
        self.assertEqual(core.site_root("https://www.example.com/foo"), "example.com")
        self.assertEqual(core.site_root("m.example.com"), "example.com")
        self.assertEqual(core.site_root("cdn.example.com"), "cdn.example.com")
        self.assertIsNone(core.site_root("not a domain"))
        self.assertIsNone(core.site_root(""))

    def test_add_site_with_mocks(self):
        def fetcher(domain):
            return [f"api.{domain}", f"cdn.{domain}", domain]

        def resolver(host):
            return ["1.2.3.4"]

        report = core.add_site(
            self.root, dict(self.cfg), "https://www.example.com/x",
            log=lambda _t: None, fetcher=fetcher, resolver=resolver,
            subdomains=True, ips=True, verify=False,
        )
        self.assertEqual(report["domain"], "example.com")
        self.assertTrue(report["changed"])
        text = (self.root / "lists" / "list-general-user.txt").read_text(encoding="utf-8")
        self.assertIn("example.com", text)
        self.assertIn("api.example.com", text)
        self.assertIn("cdn.example.com", text)
        ipset = (self.root / "lists" / "ipset-all.txt").read_text(encoding="utf-8")
        self.assertIn("1.2.3.4/32", ipset)

    def test_add_site_no_subdomains(self):
        report = core.add_site(
            self.root, dict(self.cfg), "example.org",
            log=lambda _t: None, subdomains=False, ips=False, verify=False,
        )
        self.assertEqual(report["domain"], "example.org")
        self.assertEqual(report["subdomains"], [])

    def test_add_site_verify_unreachable(self):
        report = core.add_site(
            self.root, dict(self.cfg), "no-such.invalid",
            log=lambda _t: None, subdomains=False, ips=False, verify=True,
        )
        self.assertIn(report["status"], {"down", "stalled", "partial", "mitm", "refused", "unknown"})

    def test_fix_site_completely_adds(self):
        report = core.fix_site_completely(
            self.root, dict(self.cfg), "example.com", log=lambda _t: None, try_strategies=False,
        )
        self.assertEqual(report["domain"], "example.com")
        self.assertIn("домен", "".join(report["steps"]))
        text = (self.root / "lists" / "list-general-user.txt").read_text(encoding="utf-8")
        self.assertIn("example.com", text)

    def test_apply_list_changes_no_service(self):
        with mock.patch.object(core, "service_status", return_value={"running": False, "installed": False, "state": "остановлена"}):
            with mock.patch.object(core, "is_engine_running", return_value=False):
                result = core.apply_list_changes({"service_name": "zapret"}, log=lambda _t: None)
        self.assertFalse(result)

    def test_apply_list_changes_engine_only(self):
        with mock.patch.object(core, "service_status", return_value={"running": False, "installed": False, "state": "остановлена"}):
            with mock.patch.object(core, "is_engine_running", return_value=True):
                result = core.apply_list_changes({"service_name": "zapret"}, log=lambda _t: None)
        self.assertFalse(result)

    def test_apply_list_changes_no_admin(self):
        with mock.patch.object(core, "service_status", return_value={"running": True, "installed": True, "state": "работает"}):
            with mock.patch.object(core, "is_admin", return_value=False):
                result = core.apply_list_changes({"service_name": "zapret"}, log=lambda _t: None)
        self.assertFalse(result)

    def test_apply_list_changes_restarts(self):
        with mock.patch.object(core, "service_status", return_value={"running": True, "installed": True, "state": "работает"}):
            with mock.patch.object(core, "is_admin", return_value=True):
                with mock.patch.object(core, "service_action", return_value="restarted"):
                    result = core.apply_list_changes({"service_name": "zapret"}, log=lambda _t: None)
        self.assertTrue(result)


class YoutubeWsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "utils").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_default(self):
        # файла нет → дефолт
        self.assertEqual(core.read_youtube_ws_mode(self.root), core.YOUTUBE_WS_DEFAULT)

    def test_write_and_read(self):
        core.write_youtube_ws_mode(self.root, "ws-fake")
        self.assertEqual(core.read_youtube_ws_mode(self.root), "ws-fake")

    def test_write_invalid_raises(self):
        with self.assertRaises(ValueError):
            core.write_youtube_ws_mode(self.root, "nope-mode")

    def test_unknown_mode_falls_back(self):
        (self.root / "utils" / "youtube_ws.enabled").write_text("mode=garbage\n", encoding="utf-8")
        self.assertEqual(core.read_youtube_ws_mode(self.root), core.YOUTUBE_WS_DEFAULT)

    def test_modes_keys(self):
        for key in ("disabled", "ws-fake", "ws-disorder", "ws-disorder2"):
            self.assertIn(key, core.YOUTUBE_WS_MODES)


class BackupsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "lists").mkdir()
        (self.root / "lists" / "list-general-user.txt").write_text("a.com\n", encoding="utf-8")
        self.cfg = {"auto_backup": True}

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_backups_empty(self):
        # config_dir may have backups from other tests; just ensure returns list
        result = core.list_backups()
        self.assertIsInstance(result, list)

    def test_restore_backup_roundtrip(self):
        src = self.root / "lists" / "list-general-user.txt"
        backup_dir = core.config_dir() / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / "test-restore.bak"
        backup.write_text("restored.com\n", encoding="utf-8")
        snapshot = core.restore_backup(backup, src)
        self.assertEqual(src.read_text(encoding="utf-8"), "restored.com\n")
        if snapshot is not None:
            self.assertTrue(Path(snapshot).exists())
        # cleanup
        try:
            backup.unlink()
        except OSError:
            pass
        if snapshot is not None:
            try:
                Path(snapshot).unlink()
            except OSError:
                pass


class SettingsIO (unittest.TestCase):
    def test_export_import_roundtrip(self):
        import tempfile, os
        cfg = core.load_config()
        cfg["theme"] = "dark"
        cfg["check_timeout"] = 12.0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            core.export_settings(path, cfg)
            imported = core.import_settings(path)
            self.assertEqual(imported["theme"], "dark")
            self.assertEqual(imported["check_timeout"], 12.0)

    def test_import_invalid_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("[1,2,3]", encoding="utf-8")
            with self.assertRaises(ValueError):
                core.import_settings(path)

    def test_sanitize_clamps(self):
        cfg = dict(core.DEFAULT_CONFIG)
        cfg["check_timeout"] = 999
        cfg["simple_max_subdomains"] = 5
        cfg["theme"] = "nope"
        out = core.sanitize_config(cfg)
        self.assertEqual(out["check_timeout"], 60.0)
        self.assertEqual(out["simple_max_subdomains"], 10)
        self.assertEqual(out["theme"], "light")


class AutostartTest(unittest.TestCase):
    def test_autostart_command_nonempty(self):
        cmd = core.autostart_command()
        self.assertTrue(cmd)
        self.assertIn("main.py" if not getattr(sys, "frozen", False) else "ZapretControl", cmd)

    def test_set_autostart_toggle(self):
        # только на Windows; на других пропускаем
        if not core.IS_WINDOWS:
            self.skipTest("Windows only")
        try:
            msg1 = core.set_autostart(False)
            self.assertIn("выключен", msg1)
            self.assertFalse(core.is_autostart_enabled())
        except RuntimeError:
            self.skipTest("winreg unavailable")

    def test_set_autostart_without_run_key(self):
        """Ветки Run может не быть (чистая Windows) — выключение не должно падать."""
        if not core.IS_WINDOWS:
            self.skipTest("Windows only")
        try:
            import winreg
        except ImportError:
            self.skipTest("winreg unavailable")
        with mock.patch.object(winreg, "OpenKey", side_effect=FileNotFoundError(2, "not found")):
            self.assertIn("выключен", core.set_autostart(False))
        self.assertFalse(core.is_autostart_enabled())


class ApplyListChangesTest(unittest.TestCase):
    def test_engine_not_running_branch(self):
        with mock.patch.object(core, "service_status", return_value={"running": False, "installed": False, "state": "остановлена"}):
            with mock.patch.object(core, "is_engine_running", return_value=False):
                res = core.apply_list_changes({"service_name": "zapret"}, log=lambda _t: None)
        self.assertFalse(res)


if __name__ == "__main__":
    unittest.main()

