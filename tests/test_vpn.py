import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zapretcontrol import core, vpn  # noqa: E402


class TunnelDetectionTest(unittest.TestCase):
    def test_looks_like_tunnel_keywords(self):
        self.assertTrue(vpn._looks_like_tunnel("wintun adapter"))
        self.assertTrue(vpn._looks_like_tunnel("WireGuard Tunnel"))
        self.assertTrue(vpn._looks_like_tunnel("OpenVPN TAP-Windows6"))
        self.assertTrue(vpn._looks_like_tunnel("amnezia vpn adapter"))
        self.assertTrue(vpn._looks_like_tunnel("sing-box tun"))

    def test_excluded_tunnels(self):
        for word in ("radmin", "hamachi", "zerotier", "tailscale", "teredo", "isatap"):
            self.assertFalse(vpn._looks_like_tunnel(word + " adapter"), word)

    def test_no_keyword(self):
        self.assertFalse(vpn._looks_like_tunnel("Ethernet adapter"))
        self.assertFalse(vpn._looks_like_tunnel(""))

    def test_case_insensitive(self):
        self.assertTrue(vpn._looks_like_tunnel("WINTUN"))
        self.assertFalse(vpn._looks_like_tunnel("RADMIN VPN"))


class ExpandPathTest(unittest.TestCase):
    def test_expand_vars(self):
        with TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
            path = vpn._expand("%LOCALAPPDATA%/Programs/X/X.exe")
            self.assertTrue(str(path).endswith(os.sep.join(("Programs", "X", "X.exe"))), str(path))
            self.assertNotIn("%", str(path))
            self.assertEqual(Path(tmp), path.parents[2])

    def test_no_vars(self):
        p = vpn._expand("C:/foo/bar.exe")
        self.assertEqual(str(p), "C:\\foo\\bar.exe" if __import__("os").name == "nt" else "C:/foo/bar.exe")


class VpnClientsStructureTest(unittest.TestCase):
    def test_detect_returns_list(self):
        clients = vpn.detect_vpn_clients()
        self.assertIsInstance(clients, list)
        self.assertGreater(len(clients), 0)

    def test_client_has_required_keys(self):
        clients = vpn.detect_vpn_clients()
        for c in clients:
            for key in ("key", "title", "url", "hint", "path", "detected", "exes"):
                self.assertIn(key, c, c.get("key"))
            self.assertIsInstance(c["detected"], bool)
            self.assertIsInstance(c["exes"], list)

    def test_keys_unique(self):
        clients = vpn.detect_vpn_clients()
        keys = [c["key"] for c in clients]
        self.assertEqual(len(keys), len(set(keys)))

    def test_find_client(self):
        all_clients = vpn.detect_vpn_clients()
        if all_clients:
            first_key = all_clients[0]["key"]
            found = vpn.find_client(first_key)
            self.assertIsNotNone(found)
            self.assertEqual(found["key"], first_key)

    def test_find_missing_client(self):
        self.assertIsNone(vpn.find_client("definitely-not-a-client-xyz"))


class VpnStatusTest(unittest.TestCase):
    def test_vpn_status_shape(self):
        status = vpn.vpn_status({})
        for key in ("active", "tunnels", "clients", "zapret", "engine"):
            self.assertIn(key, status)
        self.assertIsInstance(status["tunnels"], list)
        self.assertIsInstance(status["clients"], list)
        self.assertIsInstance(status["active"], bool)

    def test_vpn_active_bool(self):
        self.assertIsInstance(vpn.vpn_active(), bool)


class VpnHelpTest(unittest.TestCase):
    def test_help_text(self):
        text = vpn.vpn_help_text()
        self.assertTrue(text)
        self.assertIn("zapret", text.lower())


if __name__ == "__main__":
    unittest.main()