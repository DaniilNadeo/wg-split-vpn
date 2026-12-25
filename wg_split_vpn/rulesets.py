import copy
import hashlib
import http.client
import ssl
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

from . import config as cfg
from .core_singbox import _socks5_connect


def get_source_cache_path(tag: str, fmt: str) -> Path:
    ext = ".json" if fmt == "source" else ".srs"
    safe_tag = "".join(c if (c.isalnum() or c in "-_") else "_" for c in tag)
    return cfg.RULESETS_DIR / f"{safe_tag}{ext}"


def is_source_cached(src: dict) -> bool:
    p = get_source_cache_path(src["tag"], src.get("format", "binary"))
    try:
        return p.is_file() and p.stat().st_size > 0
    except OSError:
        return False


def is_entry_cached(entry: dict) -> bool:
    sources = entry.get("sources") or []
    return bool(sources) and all(is_source_cached(s) for s in sources)


def build_default_rulesets_state() -> list[dict]:
    result: list[dict] = []
    for preset in cfg.BUILTIN_RULESETS:
        result.append(
            {
                "id": preset["id"],
                "builtin": True,
                "name_en": preset["name_en"],
                "name_ru": preset["name_ru"],
                "enabled": False,
                "action": preset["default_action"],
                "sources": copy.deepcopy(preset["sources"]),
            }
        )
    return result


def merge_saved_rulesets(saved: Optional[list]) -> list[dict]:
    defaults = build_default_rulesets_state()
    if not isinstance(saved, list):
        return defaults

    saved_by_id: dict[str, dict] = {}
    custom_items: list[dict] = []
    for item in saved:
        if not isinstance(item, dict):
            continue
        rid = str(item.get("id", "")).strip()
        if not rid:
            continue
        if item.get("builtin", False):
            saved_by_id[rid] = item
        else:
            sources = item.get("sources")
            if isinstance(sources, list) and sources:
                act = item.get("action", "vpn")
                if act not in ("vpn", "direct"):
                    act = "vpn"
                custom_items.append(
                    {
                        "id": rid,
                        "builtin": False,
                        "name_en": str(item.get("name_en") or rid),
                        "name_ru": str(item.get("name_ru") or rid),
                        "enabled": bool(item.get("enabled", True)),
                        "action": act,
                        "sources": sources,
                    }
                )

    for entry in defaults:
        prev = saved_by_id.get(entry["id"])
        if prev:
            entry["enabled"] = bool(prev.get("enabled", False))
            act = prev.get("action", entry["action"])
            if act in ("vpn", "direct"):
                entry["action"] = act

    return defaults + custom_items


def create_custom_ruleset(raw_url: str, action: str = "vpn") -> Optional[dict]:
    url = raw_url.strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    path_name = Path(parsed.path).name or parsed.netloc
    fmt = "source" if path_name.lower().endswith(".json") else "binary"
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
    tag = f"custom-{digest}"
    kind = "ip" if "geoip" in path_name.lower() else "domain"
    act = action if action in ("vpn", "direct") else "vpn"
    return {
        "id": tag,
        "builtin": False,
        "name_en": path_name,
        "name_ru": path_name,
        "enabled": True,
        "action": act,
        "sources": [
            {"tag": tag, "url": url, "format": fmt, "kind": kind},
        ],
    }


def _download_via_socks5(url: str, timeout: float = 12.0, redirects: int = 3) -> bytes:
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname
    if not host:
        raise ValueError("Invalid URL host")
    is_https = parsed.scheme == "https"
    port = parsed.port or (443 if is_https else 80)
    target_path = parsed.path or "/"
    if parsed.query:
        target_path += "?" + parsed.query

    sock = _socks5_connect(cfg.PROBE_SOCKS_PORT, host, port, timeout=timeout, is_ipv4=False)
    try:
        if is_https:
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(sock, server_hostname=host)
        req = (
            f"GET {target_path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            f"User-Agent: WGSplitVPN/{cfg.APP_VERSION}\r\n"
            f"Connection: close\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))
        resp = http.client.HTTPResponse(sock)
        resp.begin()
        status = resp.status
        if status in (301, 302, 303, 307, 308) and redirects > 0:
            loc = resp.getheader("Location")
            resp.close()
            if loc:
                next_url = urllib.parse.urljoin(url, loc)
                return _download_via_socks5(next_url, timeout=timeout, redirects=redirects - 1)
        if status != 200:
            raise RuntimeError(f"HTTP {status}")
        data = resp.read()
        resp.close()
        return data
    finally:
        try:
            sock.close()
        except Exception:
            pass


def download_url_bytes(url: str, use_socks_fallback: bool = False, timeout: float = 12.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"WGSplitVPN/{cfg.APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            if not data:
                raise RuntimeError("Empty response")
            return data
    except Exception as direct_err:
        if not use_socks_fallback:
            raise direct_err
        return _download_via_socks5(url, timeout=timeout)


def download_rulesets(
    entries: list[dict],
    use_socks_fallback: bool = False,
    force: bool = False,
    only_enabled: bool = True,
) -> tuple[int, int, list[str]]:
    cfg.RULESETS_DIR.mkdir(parents=True, exist_ok=True)
    ok = 0
    total = 0
    errors: list[str] = []
    seen_tags: set[str] = set()

    for entry in entries:
        if only_enabled and not entry.get("enabled"):
            continue
        for src in entry.get("sources") or []:
            tag = src["tag"]
            if tag in seen_tags:
                continue
            seen_tags.add(tag)
            cache_path = get_source_cache_path(tag, src.get("format", "binary"))
            if not force and cache_path.is_file() and cache_path.stat().st_size > 0:
                ok += 1
                total += 1
                continue
            total += 1
            try:
                data = download_url_bytes(src["url"], use_socks_fallback=use_socks_fallback)
                tmp = cache_path.with_suffix(cache_path.suffix + ".tmp")
                tmp.write_bytes(data)
                tmp.replace(cache_path)
                ok += 1
            except Exception as exc:
                errors.append(f"{tag}: {exc}")

    return ok, total, errors


def collect_active_cached_rulesets(entries: list[dict]) -> list[dict]:
    resolved: list[dict] = []
    seen_tags: set[str] = set()
    for entry in entries:
        if not entry.get("enabled"):
            continue
        action = entry.get("action", "vpn")
        if action not in ("vpn", "direct"):
            continue
        for src in entry.get("sources") or []:
            tag = src["tag"]
            if tag in seen_tags:
                continue
            fmt = src.get("format", "binary")
            cache_path = get_source_cache_path(tag, fmt)
            if cache_path.is_file() and cache_path.stat().st_size > 0:
                seen_tags.add(tag)
                resolved.append(
                    {
                        "tag": tag,
                        "format": fmt,
                        "kind": src.get("kind", "domain"),
                        "action": action,
                        "path": str(cache_path),
                    }
                )
    return resolved
