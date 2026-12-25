import ipaddress
import random
import re
import socket
import ssl
from typing import Optional

from .config import (
    IS_MAC,
    PROBE_SOCKS_PORT,
    _group_domain_rules_for_singbox,
    domain_to_idna,
    normalize_domain_entry,
)

DOH_CAPABLE_IPS = frozenset(
    {
        "1.1.1.1",
        "1.0.0.1",
        "8.8.8.8",
        "8.8.4.4",
        "9.9.9.9",
        "149.112.112.112",
        "2606:4700:4700::1111",
        "2606:4700:4700::1001",
        "2001:4860:4860::8888",
        "2001:4860:4860::8844",
        "2620:fe::fe",
        "2620:fe::9",
    }
)

_SOCKS5_ERRORS = {
    0x01: "general SOCKS error",
    0x02: "connection not allowed",
    0x03: "network unreachable",
    0x04: "host unreachable",
    0x05: "connection refused",
    0x06: "TTL expired",
    0x07: "command not supported",
    0x08: "address type not supported",
}


def _split_mac_targets(targets: list[str]) -> tuple[list[str], list[str]]:
    """Разделяет цели на имена процессов и regex-пути для .app бандлов macOS."""
    proc_names: list[str] = []
    path_regexes: list[str] = []
    for item in targets:
        clean = item.strip()
        if not clean:
            continue
        if clean.endswith(".app") or ".app/" in clean:
            base = clean.split(".app/", 1)[0]
            if not base.endswith(".app"):
                base += ".app"
            if base.startswith("/"):
                path_regexes.append(f"^{re.escape(base)}/")
            else:
                path_regexes.append(f"^.*/{re.escape(base)}/")
        elif clean.startswith("/"):
            path_regexes.append(f"^{re.escape(clean)}$")
        else:
            proc_names.append(clean)
    return proc_names, path_regexes


def _pick_vpn_dns_ip(wg: dict, has_ipv6: bool) -> str:
    """Выбирает первый совместимый по версии IP адрес DNS из профиля WireGuard."""
    candidates: list[str] = []
    raw_list = wg.get("dns_servers")
    if isinstance(raw_list, list):
        for item in raw_list:
            val = str(item).strip()
            if val and val not in candidates:
                candidates.append(val)
    fallback_single = str(wg.get("dns", "")).strip()
    if fallback_single and fallback_single not in candidates:
        candidates.append(fallback_single)

    if not has_ipv6:
        for ip_str in candidates:
            try:
                if ipaddress.ip_address(ip_str).version == 4:
                    return ip_str
            except ValueError:
                continue
        return "1.1.1.1"

    return candidates[0] if candidates else "1.1.1.1"


def _build_dns_server(
    tag: str, server_ip: str, detour: Optional[str] = None
) -> dict:
    """Для известных публичных IP использует DoH (TCP/443), для частных/прочих — UDP."""
    if server_ip in DOH_CAPABLE_IPS:
        server_cfg: dict = {
            "type": "https",
            "tag": tag,
            "server": server_ip,
            "server_port": 443,
            "path": "/dns-query",
        }
    else:
        server_cfg = {
            "type": "udp",
            "tag": tag,
            "server": server_ip,
        }
    if detour:
        server_cfg["detour"] = detour
    return server_cfg


def build_singbox_config(
    wg: dict,
    target_processes: list[str],
    routing_mode: str = "include",
    block_quic: bool = True,
    domain_rules: Optional[list[dict]] = None,
    active_rulesets: Optional[list[dict]] = None,
) -> dict:
    has_ipv6 = any(":" in addr for addr in wg["addresses"])
    tun_addresses = (
        ["172.19.0.1/30", "fdfe:dcba:9876::1/126"]
        if has_ipv6
        else ["172.19.0.1/30"]
    )
    # macOS требует имя интерфейса строго по маске utun[0-9]+
    tun_iface_name = (
        f"utun{random.randint(10, 99)}"
        if IS_MAC
        else f"wg-tun-{random.randint(1000, 9999)}"
    )

    peer_obj: dict = {
        "address": wg["server"],
        "port": wg["server_port"],
        "public_key": wg["public_key"],
        "allowed_ips": wg["allowed_ips"],
        "persistent_keepalive_interval": wg["keepalive"],
    }
    if wg["preshared_key"]:
        peer_obj["pre_shared_key"] = wg["preshared_key"]

    route_rules: list[dict] = [
        {"action": "sniff"},
        {"protocol": ["dns"], "action": "hijack-dns"},
        {"port": [53], "action": "hijack-dns"},
        {"inbound": ["probe-in"], "outbound": "wg-out"},
    ]

    # Доменные правила идут ВЫШЕ правил по приложениям и block_quic,
    # отсортированы от длинных (точных) к коротким (общим зонам типа .ru).
    # Вместо FakeIP (который конфликтует с WireGuard endpoint и кэшем DNS)
    # используем reverse_mapping + реальный резолв через dns-vpn + подавление HTTPS/SVCB (ECH/HTTP3).
    domain_chunks = _group_domain_rules_for_singbox(domain_rules or [])
    dns_rules: list[dict] = []

    for action, suffixes in domain_chunks:
        if action == "direct":
            route_rules.append({"domain_suffix": suffixes, "outbound": "direct"})
            dns_rules.append(
                {
                    "domain_suffix": suffixes,
                    "action": "route",
                    "server": "dns-direct",
                }
            )
        else:
            # Убираем HTTPS/SVCB-записи для VPN-доменов: отключает ECH и принудительный HTTP/3 из DNS,
            # чтобы браузеры открывали стандартный TLS с читаемым SNI.
            dns_rules.append(
                {
                    "domain_suffix": suffixes,
                    "query_type": ["HTTPS", "SVCB"],
                    "action": "predefined",
                    "rcode": "NOERROR",
                }
            )
            if not has_ipv6:
                dns_rules.append(
                    {
                        "domain_suffix": suffixes,
                        "query_type": ["AAAA"],
                        "action": "predefined",
                        "rcode": "NOERROR",
                    }
                )
            dns_rules.append(
                {
                    "domain_suffix": suffixes,
                    "action": "route",
                    "server": "dns-vpn",
                }
            )

            if not has_ipv6:
                # В sing-box domain_suffix и ip_cidr в одном обычном правиле объединяются через ИЛИ (OR),
                # поэтому для блокировки только IPv6 у VPN-доменов обязательно нужно logical AND.
                route_rules.append(
                    {
                        "type": "logical",
                        "mode": "and",
                        "rules": [
                            {"domain_suffix": suffixes},
                            {"ip_cidr": ["::/0"]},
                        ],
                        "action": "reject",
                    }
                )
            if block_quic:
                route_rules.append(
                    {
                        "domain_suffix": suffixes,
                        "network": ["udp"],
                        "port": [443],
                        "action": "reject",
                    }
                )
            route_rules.append({"domain_suffix": suffixes, "outbound": "wg-out"})

    # Подключаемые списки правил (rule-set) идут сразу после ручных доменов,
    # но выше правил по приложениям.
    route_rule_sets: list[dict] = []
    if active_rulesets:
        rs_direct_all: list[str] = []
        rs_direct_dom: list[str] = []
        rs_vpn_all: list[str] = []
        rs_vpn_dom: list[str] = []
        for rs in active_rulesets:
            tag = rs["tag"]
            route_rule_sets.append(
                {
                    "tag": tag,
                    "type": "local",
                    "format": rs.get("format", "binary"),
                    "path": rs["path"],
                }
            )
            if rs.get("action") == "direct":
                rs_direct_all.append(tag)
                if rs.get("kind", "domain") != "ip":
                    rs_direct_dom.append(tag)
            else:
                rs_vpn_all.append(tag)
                if rs.get("kind", "domain") != "ip":
                    rs_vpn_dom.append(tag)

        if rs_direct_all:
            route_rules.append({"rule_set": rs_direct_all, "outbound": "direct"})
        if rs_direct_dom:
            dns_rules.append(
                {
                    "rule_set": rs_direct_dom,
                    "action": "route",
                    "server": "dns-direct",
                }
            )
        if rs_vpn_dom:
            dns_rules.append(
                {
                    "rule_set": rs_vpn_dom,
                    "query_type": ["HTTPS", "SVCB"],
                    "action": "predefined",
                    "rcode": "NOERROR",
                }
            )
            if not has_ipv6:
                dns_rules.append(
                    {
                        "rule_set": rs_vpn_dom,
                        "query_type": ["AAAA"],
                        "action": "predefined",
                        "rcode": "NOERROR",
                    }
                )
            dns_rules.append(
                {
                    "rule_set": rs_vpn_dom,
                    "action": "route",
                    "server": "dns-vpn",
                }
            )
        if rs_vpn_all:
            if not has_ipv6:
                route_rules.append(
                    {
                        "type": "logical",
                        "mode": "and",
                        "rules": [
                            {"rule_set": rs_vpn_all},
                            {"ip_cidr": ["::/0"]},
                        ],
                        "action": "reject",
                    }
                )
            if block_quic:
                route_rules.append(
                    {
                        "rule_set": rs_vpn_all,
                        "network": ["udp"],
                        "port": [443],
                        "action": "reject",
                    }
                )
            route_rules.append({"rule_set": rs_vpn_all, "outbound": "wg-out"})

    mac_names, mac_regexes = (
        _split_mac_targets(target_processes) if IS_MAC else (target_processes, [])
    )

    def _append_target_rules(extra_fields: dict):
        if mac_names:
            rule = {"process_name": mac_names}
            rule.update(extra_fields)
            route_rules.append(rule)
        if mac_regexes:
            rule = {"process_path_regex": mac_regexes}
            rule.update(extra_fields)
            route_rules.append(rule)

    if routing_mode == "all":
        if not has_ipv6:
            route_rules.append({"ip_cidr": ["::/0"], "action": "reject"})
        if block_quic:
            route_rules.append({"network": ["udp"], "port": [443], "action": "reject"})
        route_final = "wg-out"
    elif routing_mode == "exclude":
        _append_target_rules({"outbound": "direct"})
        if not has_ipv6:
            route_rules.append({"ip_cidr": ["::/0"], "action": "reject"})
        if block_quic:
            route_rules.append({"network": ["udp"], "port": [443], "action": "reject"})
        route_final = "wg-out"
    else:
        if not has_ipv6:
            _append_target_rules({"ip_cidr": ["::/0"], "action": "reject"})
        if block_quic:
            _append_target_rules({"network": ["udp"], "port": [443], "action": "reject"})
        _append_target_rules({"outbound": "wg-out"})
        route_final = "direct"

    vpn_dns_ip = _pick_vpn_dns_ip(wg, has_ipv6)

    return {
        "log": {
            "level": "info",
            "timestamp": True,
        },
        "dns": {
            "strategy": "ipv4_only" if not has_ipv6 else "prefer_ipv4",
            "reverse_mapping": True,
            "servers": [
                _build_dns_server("dns-vpn", vpn_dns_ip, detour="wg-out"),
                # dns-direct без detour: в sing-box 1.12+ прямой dialer используется по умолчанию.
                _build_dns_server("dns-direct", "1.1.1.1"),
            ],
            "rules": dns_rules,
            "final": "dns-vpn",
        },
        "inbounds": [
            {
                "type": "tun",
                "tag": "tun-in",
                "interface_name": tun_iface_name,
                "address": tun_addresses,
                "mtu": wg["mtu"],
                "auto_route": True,
                "strict_route": (not IS_MAC),
                "stack": "gvisor",
            },
            {
                "type": "socks",
                "tag": "probe-in",
                "listen": "127.0.0.1",
                "listen_port": PROBE_SOCKS_PORT,
            },
        ],
        "outbounds": [
            {
                "type": "direct",
                "tag": "direct",
                # Непустой DialerOptions нужен, чтобы sing-box 1.12+ не отклонял detour="direct" у wg-out.
                "connect_timeout": "10s",
            }
        ],
        "endpoints": [
            {
                "type": "wireguard",
                "tag": "wg-out",
                "detour": "direct",
                "system": False,
                "mtu": wg["mtu"],
                "address": wg["addresses"],
                "private_key": wg["private_key"],
                "peers": [peer_obj],
            }
        ],
        "route": {
            "auto_detect_interface": True,
            "default_domain_resolver": "dns-direct",
            "find_process": True,
            **({"rule_set": route_rule_sets} if route_rule_sets else {}),
            "rules": route_rules,
            "final": route_final,
        },
    }


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise RuntimeError("SOCKS5 connection closed prematurely")
        buf.extend(chunk)
    return bytes(buf)


def _socks5_connect(
    proxy_port: int, target: str, port: int, timeout: float, is_ipv4: bool = False
) -> socket.socket:
    sock = socket.create_connection(("127.0.0.1", proxy_port), timeout=timeout)
    try:
        sock.settimeout(timeout)
        sock.sendall(b"\x05\x01\x00")
        if _recv_exact(sock, 2) != b"\x05\x00":
            raise RuntimeError("SOCKS5 probe handshake error")
        if is_ipv4:
            req = (
                b"\x05\x01\x00\x01"
                + socket.inet_aton(target)
                + port.to_bytes(2, "big")
            )
        else:
            host_bytes = target.encode("ascii")
            req = (
                b"\x05\x01\x00\x03"
                + bytes([len(host_bytes)])
                + host_bytes
                + port.to_bytes(2, "big")
            )
        sock.sendall(req)
        hdr = _recv_exact(sock, 4)
        if hdr[0] != 0x05:
            raise RuntimeError("Invalid SOCKS5 reply version")
        if hdr[1] != 0x00:
            detail = _SOCKS5_ERRORS.get(hdr[1], f"code {hdr[1]}")
            raise RuntimeError(f"SOCKS5 connect failed: {detail}")
        atyp = hdr[3]
        if atyp == 0x01:
            _recv_exact(sock, 6)
        elif atyp == 0x04:
            _recv_exact(sock, 18)
        elif atyp == 0x03:
            dlen = _recv_exact(sock, 1)[0]
            _recv_exact(sock, dlen + 2)
        else:
            raise RuntimeError(f"Unknown SOCKS5 address type: {atyp}")
        return sock
    except Exception:
        sock.close()
        raise


def _read_http_body(sock: socket.socket) -> str:
    chunks: list[bytes] = []
    while True:
        data = sock.recv(4096)
        if not data:
            break
        chunks.append(data)
    raw = b"".join(chunks).decode("utf-8", errors="replace")
    return raw.split("\r\n\r\n", 1)[-1].strip()


def _fetch_ip_trace_no_dns(proxy_port: int, timeout: float) -> tuple[str, bool]:
    """Проверяет туннель по IPv4 1.1.1.1:443 без DNS. Возвращает (ip, tcp_ok)."""
    tcp_ok = False
    raw_sock = _socks5_connect(proxy_port, "1.1.1.1", 443, timeout, is_ipv4=True)
    tcp_ok = True
    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(raw_sock, server_hostname="1.1.1.1") as tls_sock:
            tls_sock.settimeout(timeout)
            tls_sock.sendall(
                b"GET /cdn-cgi/trace HTTP/1.0\r\n"
                b"Host: 1.1.1.1\r\n"
                b"Connection: close\r\n\r\n"
            )
            body = _read_http_body(tls_sock)
    except Exception:
        try:
            raw_sock.close()
        except Exception:
            pass
        return "", tcp_ok

    for line in body.splitlines():
        if line.startswith("ip="):
            candidate = line.split("=", 1)[1].strip()
            try:
                return str(ipaddress.ip_address(candidate)), tcp_ok
            except ValueError:
                break
    return "", tcp_ok


def fetch_ip_via_socks5(
    proxy_port: int = PROBE_SOCKS_PORT, timeout: float = 7.0
) -> str:
    # 1. Прямая проверка по IP (без DNS) сразу показывает живость туннеля WireGuard.
    tunnel_tcp_ok = False
    trace_err: Optional[Exception] = None
    try:
        ip_val, tunnel_tcp_ok = _fetch_ip_trace_no_dns(proxy_port, min(timeout, 5.0))
        if ip_val:
            return ip_val
    except Exception as exc:
        trace_err = exc

    # 2. Резервная проверка по api.ipify.org:80 (если 1.1.1.1:443 недоступен или сбой TLS).
    try:
        with _socks5_connect(
            proxy_port, "api.ipify.org", 80, timeout, is_ipv4=False
        ) as s:
            s.sendall(
                b"GET / HTTP/1.0\r\nHost: api.ipify.org\r\nConnection: close\r\n\r\n"
            )
            body = _read_http_body(s)
        if not body:
            raise RuntimeError("Empty response")
        return str(ipaddress.ip_address(body))
    except Exception as dns_exc:
        if tunnel_tcp_ok:
            raise RuntimeError(f"Tunnel reachable, DNS/IP check failed ({dns_exc})")
        if trace_err is not None:
            raise RuntimeError(f"WG tunnel unreachable ({trace_err})")
        raise RuntimeError(f"WG tunnel unreachable ({dns_exc})")


def _domain_matches_suffix(host_ascii: str, suffix_ascii: str) -> bool:
    """Точное воспроизведение логики domain_suffix в sing-box."""
    if suffix_ascii.startswith("."):
        return host_ascii.endswith(suffix_ascii) or host_ascii == suffix_ascii[1:]
    return host_ascii == suffix_ascii or host_ascii.endswith("." + suffix_ascii)


def inspect_route(
    raw_domain: str,
    raw_process: str,
    domain_rules: list[dict],
    target_processes: list[str],
    routing_mode: str = "include",
    block_quic: bool = True,
    is_mac: bool = IS_MAC,
) -> dict:
    """Симулирует выбор маршрута sing-box по тем же правилам, что и build_singbox_config()."""
    dom_raw = raw_domain.strip()
    proc_raw = raw_process.strip()

    if not dom_raw and not proc_raw:
        return {"action": "none", "reason_type": "idle", "rule": "", "quic_blocked": False}

    # Поддержка единого поля ввода: можно ввести домен, процесс (.exe/.app) или оба через пробел
    if dom_raw and not proc_raw:
        parts = dom_raw.split()
        target_lows = {t.strip().lower() for t in target_processes}
        if len(parts) >= 2:
            d_part, p_part = "", ""
            for p in parts:
                pl = p.lower()
                if pl.endswith((".exe", ".app")) or pl in target_lows:
                    p_part = p
                elif not d_part:
                    d_part = p
            if p_part:
                dom_raw, proc_raw = d_part, p_part
        else:
            low_d = dom_raw.lower()
            if low_d.endswith((".exe", ".app")) or low_d in target_lows:
                proc_raw = dom_raw
                dom_raw = ""

    # Проверка, не введён ли голый IP-адрес
    is_ip = False
    norm_dom: Optional[str] = None
    if dom_raw:
        bare = re.sub(r"^[a-z][a-z0-9+.-]*://", "", dom_raw.lower())
        bare = re.split(r"[/?#]", bare, maxsplit=1)[0]
        if ":" in bare and not bare.startswith("["):
            bare = bare.rsplit(":", 1)[0]
        bare = bare.strip("[]")
        try:
            ipaddress.ip_address(bare)
            is_ip = True
        except ValueError:
            norm_dom = normalize_domain_entry(dom_raw)

    # 1. Доменные правила (наивысший приоритет, от длинных к коротким)
    if norm_dom:
        host_ascii = domain_to_idna(norm_dom).lstrip(".")
        ascii_to_readable: dict[str, str] = {}
        for entry in domain_rules:
            r_dom = str(entry.get("domain", "")).strip()
            a_dom = domain_to_idna(r_dom)
            if a_dom:
                ascii_to_readable[a_dom] = r_dom

        for action, suffixes in _group_domain_rules_for_singbox(domain_rules):
            for sfx in suffixes:
                if _domain_matches_suffix(host_ascii, sfx):
                    return {
                        "action": action,
                        "reason_type": "domain",
                        "rule": ascii_to_readable.get(sfx, sfx),
                        "quic_blocked": bool(action == "vpn" and block_quic),
                    }

    # 2. Режим "Весь трафик"
    if routing_mode == "all":
        return {
            "action": "vpn",
            "reason_type": "ip_all" if is_ip else "all",
            "rule": "",
            "quic_blocked": bool(block_quic),
        }

    # 3. Проверка правил приложений / процессов
    matched_app: Optional[str] = None
    if proc_raw:
        proc_low = proc_raw.lower()
        if is_mac:
            mac_names, mac_regexes = _split_mac_targets(target_processes)
            for name in mac_names:
                if name.lower() == proc_low:
                    matched_app = name
                    break
            if matched_app is None:
                probe_paths = [proc_raw]
                if proc_low.endswith(".app") and not proc_raw.startswith("/"):
                    probe_paths.append(f"/Applications/{proc_raw}/Contents/MacOS/app")
                elif not proc_raw.startswith("/"):
                    probe_paths.append(f"/Applications/{proc_raw}.app/Contents/MacOS/app")
                elif proc_low.endswith(".app"):
                    probe_paths.append(f"{proc_raw}/Contents/MacOS/app")
                for rgx in mac_regexes:
                    for candidate in probe_paths:
                        if re.search(rgx, candidate, flags=re.IGNORECASE):
                            matched_app = rgx.strip("^$")
                            for orig_t in target_processes:
                                _, orig_rgx = _split_mac_targets([orig_t])
                                if orig_rgx and orig_rgx[0] == rgx:
                                    matched_app = orig_t
                                    break
                            break
                    if matched_app is not None:
                        break
        else:
            proc_candidates = {proc_low}
            if "." not in proc_low:
                proc_candidates.add(proc_low + ".exe")
            for target in target_processes:
                if target.strip().lower() in proc_candidates:
                    matched_app = target
                    break

    if matched_app is not None:
        if routing_mode == "exclude":
            return {
                "action": "direct",
                "reason_type": "app",
                "rule": matched_app,
                "quic_blocked": False,
            }
        return {
            "action": "vpn",
            "reason_type": "app",
            "rule": matched_app,
            "quic_blocked": bool(block_quic),
        }

    # 4. Если процесс не указан, но есть правила приложений — маршрут зависит от приложения
    if not proc_raw and target_processes and routing_mode in ("include", "exclude"):
        return {
            "action": "depends",
            "reason_type": "depends_exclude" if routing_mode == "exclude" else "depends_include",
            "rule": "",
            "quic_blocked": False,
        }

    # 5. Правило по умолчанию (final)
    if routing_mode == "exclude":
        return {
            "action": "vpn",
            "reason_type": "ip_def_vpn" if is_ip else "default_vpn",
            "rule": "",
            "quic_blocked": bool(block_quic),
        }
    return {
        "action": "direct",
        "reason_type": "ip_def_dir" if is_ip else "default_direct",
        "rule": "",
        "quic_blocked": False,
    }
