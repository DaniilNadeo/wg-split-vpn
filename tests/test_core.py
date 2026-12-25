import unittest

from wg_split_vpn import config as cfg
from wg_split_vpn.core_singbox import build_singbox_config, inspect_route
from wg_split_vpn.rulesets import create_custom_ruleset, merge_saved_rulesets


SAMPLE_WG = {
    "private_key": "AAAA",
    "addresses": ["10.0.0.2/32"],
    "dns": "1.1.1.1",
    "dns_servers": ["1.1.1.1"],
    "mtu": 1280,
    "public_key": "BBBB",
    "preshared_key": None,
    "server": "81.26.178.90",
    "server_port": 51820,
    "allowed_ips": ["0.0.0.0/0", "::/0"],
    "keepalive": 25,
}


class TestCoreLogic(unittest.TestCase):
    def test_parse_wg_conf_valid(self):
        raw = """
        [Interface]
        PrivateKey = AAAA=
        Address = 10.0.0.2/32
        DNS = 1.1.1.1, 8.8.8.8
        MTU = 1320

        [Peer]
        PublicKey = BBBB=
        Endpoint = 1.2.3.4:51820
        AllowedIPs = 0.0.0.0/0
        PersistentKeepalive = 25
        """
        parsed = cfg.parse_wg_conf(raw)
        self.assertEqual(parsed["server"], "1.2.3.4")
        self.assertEqual(parsed["server_port"], 51820)
        self.assertEqual(parsed["mtu"], 1280)
        self.assertEqual(parsed["addresses"], ["10.0.0.2/32"])

    def test_domain_normalization(self):
        self.assertEqual(cfg.normalize_domain_entry("https://YouTube.com/watch?v=1"), "youtube.com")
        self.assertEqual(cfg.normalize_domain_entry("*.ru"), ".ru")
        self.assertEqual(cfg.parse_domain_tokens("ya.ru, https://vk.com/feed\n.рф"), ["ya.ru", "vk.com", ".рф"])

    def test_singbox_config_domain_only_logical_and(self):
        sb = build_singbox_config(
            SAMPLE_WG,
            target_processes=[],
            routing_mode="include",
            block_quic=True,
            domain_rules=[{"domain": "ifconfig.me", "action": "vpn"}],
        )
        self.assertNotIn("independent_cache", sb["dns"])
        self.assertTrue(sb["dns"]["reverse_mapping"])
        logical_rules = [r for r in sb["route"]["rules"] if r.get("type") == "logical" and r.get("mode") == "and"]
        self.assertEqual(len(logical_rules), 1)
        self.assertEqual(sb["route"]["final"], "direct")

    def test_singbox_config_with_rulesets(self):
        rs = [
            {"tag": "geosite-youtube", "format": "binary", "kind": "domain", "action": "vpn", "path": "/tmp/yt.srs"},
            {"tag": "geoip-telegram", "format": "binary", "kind": "ip", "action": "vpn", "path": "/tmp/tg-ip.srs"},
            {"tag": "geosite-category-ru", "format": "binary", "kind": "domain", "action": "direct", "path": "/tmp/ru.srs"},
        ]
        sb = build_singbox_config(
            SAMPLE_WG,
            target_processes=[],
            routing_mode="include",
            block_quic=True,
            domain_rules=[{"domain": "example.com", "action": "vpn"}],
            active_rulesets=rs,
        )
        self.assertEqual(len(sb["route"]["rule_set"]), 3)
        dns_tags = [t for r in sb["dns"]["rules"] for t in r.get("rule_set", [])]
        self.assertIn("geosite-youtube", dns_tags)
        self.assertIn("geosite-category-ru", dns_tags)
        self.assertNotIn("geoip-telegram", dns_tags)

    def test_route_inspector_priority(self):
        rules = [{"domain": ".ru", "action": "direct"}, {"domain": "2ip.ru", "action": "vpn"}]
        res = inspect_route("https://2ip.ru/test", "chrome.exe", rules, ["chrome.exe"], routing_mode="include")
        self.assertEqual(res["action"], "vpn")
        self.assertEqual(res["reason_type"], "domain")

        res_ru = inspect_route("ya.ru", "chrome.exe", rules, ["chrome.exe"], routing_mode="include")
        self.assertEqual(res_ru["action"], "direct")

    def test_rulesets_merge_and_custom(self):
        merged = merge_saved_rulesets([{"id": "youtube", "builtin": True, "enabled": True, "action": "direct"}])
        yt = next(x for x in merged if x["id"] == "youtube")
        self.assertTrue(yt["enabled"])
        self.assertEqual(yt["action"], "direct")

        custom = create_custom_ruleset("https://example.com/list.srs")
        self.assertIsNotNone(custom)
        self.assertEqual(custom["sources"][0]["format"], "binary")
        self.assertIsNone(create_custom_ruleset("ftp://bad.url/list.srs"))


if __name__ == "__main__":
    unittest.main()
