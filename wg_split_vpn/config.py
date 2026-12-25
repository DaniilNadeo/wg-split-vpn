import ctypes
import ipaddress
import os
import re
import sys
from pathlib import Path
from typing import Optional

from . import __version__ as APP_VERSION

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_MAC:
    APPDATA_ROOT = Path.home() / "Library" / "Application Support" / "WGSplitVPN"
    CONFIG_DIR_DISPLAY = "~/Library/Application Support/WGSplitVPN"
else:
    APPDATA_ROOT = Path(os.environ.get("APPDATA", str(Path.home()))) / "WGSplitVPN"
    CONFIG_DIR_DISPLAY = "%APPDATA%\\WGSplitVPN"

APPDATA_ROOT.mkdir(parents=True, exist_ok=True)

PROFILES_DIR = APPDATA_ROOT / "profiles"
PROFILES_DIR.mkdir(parents=True, exist_ok=True)

RULESETS_DIR = APPDATA_ROOT / "rulesets"
RULESETS_DIR.mkdir(parents=True, exist_ok=True)

STATE_FILE = APPDATA_ROOT / "state.json"
LEGACY_CONF_FILE = APPDATA_ROOT / "profile.conf"
GENERATED_CONFIG = APPDATA_ROOT / "singbox_runtime.json"
CORE_LOG_FILE = APPDATA_ROOT / "singbox_core.log"
CORE_PID_FILE = APPDATA_ROOT / "singbox.pid"
MAC_CORE_LOG = Path("/tmp/wgsplit_singbox.log")
MAC_PLIST_PATH = (
    Path.home() / "Library" / "LaunchAgents" / "com.daniilnadeo.wgsplitvpn.plist"
)

PROBE_SOCKS_PORT = 10809
IPC_PORT = 48921
AUTOSTART_TASK_NAME = "WGSplitVPN_Autostart"
ELEVATED_TASK_NAME = "WGSplitVPN_Elevated"

WINDOW_WIDTH = 640
WINDOW_HEIGHT = 402
ADMIN_BANNER_EXTRA_H = 42

BG_ROOT = "#0d1017"
BG_CARD = "#151a26"
BORDER_CARD = "#232b3e"
BTN_BG = "#1b2232"
BTN_HOVER = "#26314a"
BTN_BORDER = "#2e3b56"
ACCENT_BG = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
ACCENT_BORDER = "#3b82f6"

UI_FONT_FAMILY = "Segoe UI" if IS_WIN else "Helvetica"
CONNECT_FG = "#16a34a"
CONNECT_FG_BUSY = "#15803d"
CONNECT_HOVER = "#15803d"
CONNECT_BORDER = "#22c55e"
CONNECT_TEXT = "#ffffff"
CONNECT_TEXT_DISABLED = "#ffffff"

if getattr(sys, "frozen", False):
    EXE_PATH = Path(sys.executable).resolve()
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", EXE_PATH.parent))
else:
    EXE_PATH = Path(__file__).resolve().parent.parent / "app.py"
    BUNDLE_DIR = EXE_PATH.parent

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

if IS_MAC:
    QUICK_PRESETS_ROW1 = [
        ("Chrome", "/Applications/Google Chrome.app"),
        ("Safari", "/Applications/Safari.app"),
        ("Firefox", "/Applications/Firefox.app"),
        ("Yandex", "/Applications/Yandex.app"),
    ]
    QUICK_PRESETS_ROW2 = [
        ("Brave", "/Applications/Brave Browser.app"),
        ("Telegram", "/Applications/Telegram.app"),
        ("Discord", "/Applications/Discord.app"),
        ("Steam", "/Applications/Steam.app"),
    ]
else:
    QUICK_PRESETS_ROW1 = [
        ("Chrome", "chrome.exe"),
        ("Edge", "msedge.exe"),
        ("Firefox", "firefox.exe"),
        ("Yandex", "browser.exe"),
    ]
    QUICK_PRESETS_ROW2 = [
        ("Brave", "brave.exe"),
        ("Telegram", "Telegram.exe"),
        ("Discord", "Discord.exe"),
        ("Steam", "steam.exe"),
    ]

DOMAIN_QUICK_ROW1 = [
    ("RU (.ru, .рф)", [".ru", ".рф"]),
    ("CN (.cn)", [".cn"]),
    ("IR (.ir)", [".ir"]),
    ("TR (.tr)", [".tr"]),
]
DOMAIN_QUICK_ROW2 = [
    ("BR (.br)", [".br"]),
    ("EU (.de, .eu)", [".de", ".eu"]),
    ("IN (.in)", [".in"]),
    ("Local (.local)", [".local"]),
]


GEOSITE_BASE = "https://raw.githubusercontent.com/SagerNet/sing-geosite/rule-set"
GEOIP_BASE = "https://raw.githubusercontent.com/SagerNet/sing-geoip/rule-set"

BUILTIN_RULESETS = [
    {
        "id": "youtube",
        "name_en": "YouTube",
        "name_ru": "YouTube",
        "default_action": "vpn",
        "sources": [
            {"tag": "geosite-youtube", "url": f"{GEOSITE_BASE}/geosite-youtube.srs", "format": "binary", "kind": "domain"},
        ],
    },
    {
        "id": "discord",
        "name_en": "Discord",
        "name_ru": "Discord",
        "default_action": "vpn",
        "sources": [
            {"tag": "geosite-discord", "url": f"{GEOSITE_BASE}/geosite-discord.srs", "format": "binary", "kind": "domain"},
        ],
    },
    {
        "id": "telegram",
        "name_en": "Telegram (domains + IP)",
        "name_ru": "Telegram (домены + IP)",
        "default_action": "vpn",
        "sources": [
            {"tag": "geosite-telegram", "url": f"{GEOSITE_BASE}/geosite-telegram.srs", "format": "binary", "kind": "domain"},
            {"tag": "geoip-telegram", "url": "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo/geoip/telegram.srs", "format": "binary", "kind": "ip"},
        ],
    },
    {
        "id": "meta",
        "name_en": "Meta / Instagram",
        "name_ru": "Meta / Instagram",
        "default_action": "vpn",
        "sources": [
            {"tag": "geosite-meta", "url": f"{GEOSITE_BASE}/geosite-meta.srs", "format": "binary", "kind": "domain"},
        ],
    },
    {
        "id": "twitter",
        "name_en": "X (Twitter)",
        "name_ru": "X (Twitter)",
        "default_action": "vpn",
        "sources": [
            {"tag": "geosite-twitter", "url": f"{GEOSITE_BASE}/geosite-twitter.srs", "format": "binary", "kind": "domain"},
        ],
    },
    {
        "id": "ai",
        "name_en": "AI (OpenAI, Claude, Gemini)",
        "name_ru": "AI (OpenAI, Claude, Gemini)",
        "default_action": "vpn",
        "sources": [
            {"tag": "geosite-openai", "url": f"{GEOSITE_BASE}/geosite-openai.srs", "format": "binary", "kind": "domain"},
            {"tag": "geosite-anthropic", "url": f"{GEOSITE_BASE}/geosite-anthropic.srs", "format": "binary", "kind": "domain"},
            {"tag": "geosite-google-gemini", "url": f"{GEOSITE_BASE}/geosite-google-gemini.srs", "format": "binary", "kind": "domain"},
        ],
    },
    {
        "id": "ru",
        "name_en": "RU sites",
        "name_ru": "RU-сайты",
        "default_action": "direct",
        "sources": [
            {"tag": "geosite-category-ru", "url": f"{GEOSITE_BASE}/geosite-category-ru.srs", "format": "binary", "kind": "domain"},
        ],
    },
]

TRANSLATIONS = {
    "en": {
        "nav_home": "Home",
        "nav_apps": "Apps",
        "nav_domains": "Domains",
        "nav_settings": "Settings",
        "nav_log": "Log",
        "admin_warn": "Administrator privileges are required",
        "admin_restart": "Restart",
        "status_off": "● DISCONNECTED",
        "status_starting": "● CONNECTING...",
        "status_on": "● CONNECTED",
        "no_profiles": "No profiles imported",
        "import_btn": "+ .conf",
        "import_dialog": "Select WireGuard .conf file(s)",
        "del_prof_t": "Remove profile",
        "del_prof_q": "Delete profile «{name}»?",
        "btn_connect": "▶  Connect VPN",
        "btn_connecting": "⏳  Connecting...",
        "btn_disconnect": "■  Disconnect",
        "routing_title": "Routing mode",
        "mode_include": "Include Apps",
        "mode_exclude": "Exclude Apps",
        "mode_all": "All Traffic",
        "sum_all": "All traffic via VPN{dom}",
        "sum_inc_empty": "0 apps selected{dom}",
        "sum_inc_dom_only": "Domains only{dom}",
        "sum_inc": "Via VPN ({count}): {list}{dom}",
        "sum_exc_empty": "0 apps excluded{dom}",
        "sum_exc": "Excluded ({count}): {list}{dom}",
        "sum_dom_suffix": "  •  Domains: {vpn} VPN / {direct} dir.",
        "configure_btn": "Configure →",
        "check_ip_btn": "Check IP",
        "ip_hint": "Click to verify tunnel and direct IP",
        "ip_checking": "Checking IP addresses...",
        "ip_res_on": "VPN: {vpn}   |   Direct: {direct}",
        "ip_res_err": "VPN: error ({err})   |   Direct: {direct}",
        "ip_res_off": "VPN is off   |   Direct IP: {direct}",
        "apps_hint_inc": "Selected apps use VPN (domain rules also work with 0 apps):",
        "apps_hint_exc": "Selected apps bypass VPN directly (domain rules take priority):",
        "apps_hint_all": "All Traffic mode is active (switch to Include/Exclude to filter apps):",
        "apps_placeholder": "App or process (e.g. Safari.app, Telegram)..."
        if IS_MAC
        else "Process name (e.g. chrome.exe, steam.exe)...",
        "add_btn": "Add",
        "pick_proc_btn": "Running processes...",
        "pick_exe_btn": "Browse .app..." if IS_MAC else "Browse .exe...",
        "apps_empty": "List is empty — add an app above.",
        "dom_target_vpn": "Via VPN",
        "dom_target_direct": "Direct",
        "dom_hint_vpn": "Add domains routed through VPN (takes priority over app rules):",
        "dom_hint_direct": "Add domains bypassing VPN directly (takes priority over app rules):",
        "dom_placeholder": "Domain or URL (e.g. youtube.com, .ru, https://example.com)...",
        "dom_filter_all": "All ({n})",
        "dom_filter_vpn": "VPN ({n})",
        "dom_filter_direct": "Direct ({n})",
        "dom_clear_btn": "Clear all",
        "dom_lists_btn": "Lists",
        "dom_lists_btn_n": "Lists ({n})",
        "rs_modal_title": "Rule-sets (Lists)",
        "rs_modal_hdr": "Built-in & custom sing-box lists (.srs / .json):",
        "rs_custom_ph": "Custom .srs or .json URL...",
        "rs_update_btn": "Update cache",
        "rs_updating": "Downloading...",
        "rs_status_ok": "Cached",
        "rs_status_none": "Not cached",
        "rs_updated_ok": "Updated: {ok}/{total}",
        "rs_updated_err": "Errors: {err}",
        "rs_bad_url": "Enter a valid http(s):// URL to .srs or .json",
        "dom_clear_t": "Clear domain rules",
        "dom_clear_q": "Remove all {count} domain rules?",
        "dom_empty": "No domain rules yet — add a domain or pick a zone above.",
        "dom_empty_filter": "No domains in this filter.",
        "dom_tip": "Click VPN / DIRECT badge to toggle",
        "insp_lbl": "Test:",
        "insp_dom_ph": "Domain or URL (vk.com, .ru)",
        "insp_any_app": "Any app",
        "badge_depends": "BY APP",
        "insp_r_dep_inc": "VPN: {apps}",
        "insp_r_dep_exc": "Direct: {apps}",
        "insp_tip_dep_inc": "Via VPN in: {apps} (direct in others)",
        "insp_tip_dep_exc": "Direct in: {apps} (via VPN in others)",
        "insp_apps_n": "{n} apps",
        "insp_idle": "Enter domain or process to test",
        "insp_r_dom": "domain: {rule}",
        "insp_r_app": "app: {rule}",
        "insp_r_all": "all traffic mode",
        "insp_r_def_vpn": "default (via VPN)",
        "insp_r_def_dir": "default (direct)",
        "insp_r_ip": "IP (by app / default)",
        "insp_quic_off": "QUIC off",
        "badge_vpn": "VPN",
        "badge_direct": "DIRECT",
        "set_startup_hdr": "Startup & Window Behavior",
        "lang_lbl": "Language:",
        "chk_autostart": "Launch at macOS login (minimized to menu bar)"
        if IS_MAC
        else "Launch at Windows startup (minimized to tray)",
        "chk_autoconnect": "Auto-connect when app starts",
        "close_lbl": "Close button (✕) action:",
        "close_tray": "Minimize to menu bar" if IS_MAC else "Minimize to tray",
        "close_exit": "Exit app",
        "set_net_hdr": "Network & Routing",
        "chk_quic": "Block QUIC (UDP 443) for reliable YouTube & video",
        "open_domains_btn": "Manage domain rules →",
        "open_dir_btn": f"Open profiles & config folder ({CONFIG_DIR_DISPLAY})",
        "about_line": f"WG Split VPN v{APP_VERSION}  •  Powered by sing-box  •  GPL-3.0",
        "log_hdr": "sing-box core diagnostic log",
        "copy_log_btn": "Copy log",
        "clear_log_btn": "Clear",
        "tray_open": "Open window",
        "tray_start": "▶ Connect VPN",
        "tray_stop": "■ Disconnect VPN",
        "tray_exit": "Exit",
        "tray_title_on": "WG Split VPN — Connected",
        "tray_title_off": "WG Split VPN — Disconnected",
        "tray_notify": "Minimized to system tray. Right-click the tray icon → Exit to quit.",
        "modal_title": "Running Processes",
        "modal_hdr": "Select applications:",
        "modal_search": "Search (chrome, steam, Telegram)...",
        "modal_cancel": "Cancel",
        "modal_apply": "Apply",
        "err_no_conf_t": "No profile",
        "err_no_conf": "Please import a WireGuard .conf file first.",
        "err_no_targets_t": "No apps or domains",
        "err_no_targets": "Add at least one app or VPN domain, or switch to All Traffic mode.",
        "err_sb_t": "sing-box missing",
        "err_sb": "sing-box binary was not found in the application bundle.",
        "ctx_undo": "Undo",
        "ctx_redo": "Redo",
        "ctx_cut": "Cut",
        "ctx_copy": "Copy",
        "ctx_paste": "Paste",
        "ctx_select_all": "Select All",
    },
    "ru": {
        "nav_home": "Главная",
        "nav_apps": "Приложения",
        "nav_domains": "Домены",
        "nav_settings": "Настройки",
        "nav_log": "Лог",
        "admin_warn": "Для работы туннеля нужны права Администратора",
        "admin_restart": "Перезапустить",
        "status_off": "● ОТКЛЮЧЕНО",
        "status_starting": "● ПОДКЛЮЧЕНИЕ...",
        "status_on": "● ПОДКЛЮЧЕНО",
        "no_profiles": "Нет загруженных профилей",
        "import_btn": "+ .conf",
        "import_dialog": "Выберите WireGuard .conf файл(ы)",
        "del_prof_t": "Удаление профиля",
        "del_prof_q": "Удалить профиль «{name}»?",
        "btn_connect": "▶  Подключить VPN",
        "btn_connecting": "⏳  Подключение...",
        "btn_disconnect": "■  Отключить VPN",
        "routing_title": "Режим маршрутизации",
        "mode_include": "Только выбранные",
        "mode_exclude": "Кроме выбранных",
        "mode_all": "Весь трафик",
        "sum_all": "Весь трафик через VPN{dom}",
        "sum_inc_empty": "Приложений: 0{dom}",
        "sum_inc_dom_only": "Только домены{dom}",
        "sum_inc": "VPN ({count}): {list}{dom}",
        "sum_exc_empty": "Исключений: 0{dom}",
        "sum_exc": "Мимо ({count}): {list}{dom}",
        "sum_dom_suffix": "  •  Домены: {vpn} VPN / {direct} прям.",
        "configure_btn": "Настроить →",
        "check_ip_btn": "Проверить IP",
        "ip_hint": "Нажмите для проверки IP туннеля и сети",
        "ip_checking": "Проверяю IP-адреса...",
        "ip_res_on": "VPN: {vpn}   |   Прямой: {direct}",
        "ip_res_err": "VPN: ошибка ({err})   |   Прямой: {direct}",
        "ip_res_off": "VPN отключён   |   Прямой IP: {direct}",
        "apps_hint_inc": "Выбранные приложения через VPN (домены работают и без приложений):",
        "apps_hint_exc": "Выбранные приложения напрямую (домены имеют приоритет):",
        "apps_hint_all": "Включён режим «Весь трафик» (выберите фильтр на Главной):",
        "apps_placeholder": "Программа или процесс (например, Safari.app, Telegram)..."
        if IS_MAC
        else "Имя процесса (например, chrome.exe, steam.exe)...",
        "add_btn": "Добавить",
        "pick_proc_btn": "Из процессов...",
        "pick_exe_btn": "Выбрать .app..." if IS_MAC else "Выбрать .exe...",
        "apps_empty": "Список пуст — добавьте приложение выше.",
        "dom_target_vpn": "Через VPN",
        "dom_target_direct": "Напрямую",
        "dom_hint_vpn": "Добавление доменов через VPN (приоритет выше правил приложений):",
        "dom_hint_direct": "Добавление доменов напрямую мимо VPN (приоритет выше приложений):",
        "dom_placeholder": "Домен или ссылка (например, youtube.com, .ru, https://site.com)...",
        "dom_filter_all": "Все ({n})",
        "dom_filter_vpn": "VPN ({n})",
        "dom_filter_direct": "Напрямую ({n})",
        "dom_clear_btn": "Очистить",
        "dom_lists_btn": "Списки",
        "dom_lists_btn_n": "Списки ({n})",
        "rs_modal_title": "Списки правил (Rule-sets)",
        "rs_modal_hdr": "Готовые и свои списки sing-box (.srs / .json):",
        "rs_custom_ph": "Ссылка на свой .srs или .json...",
        "rs_update_btn": "Обновить кэш",
        "rs_updating": "Загрузка...",
        "rs_status_ok": "В кэше",
        "rs_status_none": "Не скачан",
        "rs_updated_ok": "Обновлено: {ok}/{total}",
        "rs_updated_err": "Ошибок: {err}",
        "rs_bad_url": "Укажите корректную http(s):// ссылку на .srs или .json",
        "dom_clear_t": "Очистка правил доменов",
        "dom_clear_q": "Удалить все правила доменов ({count})?",
        "dom_empty": "Список пуст — добавьте домен или выберите зону выше.",
        "dom_empty_filter": "В этом фильтре доменов нет.",
        "dom_tip": "Клик по метке VPN / ПРЯМОЙ меняет режим",
        "insp_lbl": "Тест:",
        "insp_dom_ph": "Домен или URL (vk.com, .ru)",
        "insp_any_app": "Любое прил.",
        "badge_depends": "ОТ ПРИЛ.",
        "insp_r_dep_inc": "VPN: {apps}",
        "insp_r_dep_exc": "Прям.: {apps}",
        "insp_tip_dep_inc": "Через VPN в: {apps} (остальные напрямую)",
        "insp_tip_dep_exc": "Напрямую в: {apps} (остальные через VPN)",
        "insp_apps_n": "{n} прил.",
        "insp_idle": "Введите домен или процесс",
        "insp_r_dom": "домен: {rule}",
        "insp_r_app": "прил.: {rule}",
        "insp_r_all": "весь трафик",
        "insp_r_def_vpn": "по умолч. (VPN)",
        "insp_r_def_dir": "по умолч. (прямой)",
        "insp_r_ip": "IP (по прил./умолч.)",
        "insp_quic_off": "QUIC ✕",
        "badge_vpn": "VPN",
        "badge_direct": "ПРЯМОЙ",
        "set_startup_hdr": "Запуск и поведение окна",
        "lang_lbl": "Язык:",
        "chk_autostart": "Запускать при входе в macOS (свёрнутым в меню-бар)"
        if IS_MAC
        else "Запускать вместе с Windows (свёрнутым в трей)",
        "chk_autoconnect": "Автоматически подключаться при запуске",
        "close_lbl": "При нажатии на крестик (✕):",
        "close_tray": "Сворачивать в меню-бар" if IS_MAC else "Сворачивать в трей",
        "close_exit": "Закрывать программу",
        "set_net_hdr": "Сеть и маршрутизация",
        "chk_quic": "Блокировать QUIC (UDP 443) для стабильного YouTube",
        "open_domains_btn": "Правила доменов →",
        "open_dir_btn": f"Открыть папку профилей и настроек ({CONFIG_DIR_DISPLAY})",
        "about_line": f"WG Split VPN v{APP_VERSION}  •  Ядро sing-box  •  Лицензия GPL-3.0",
        "log_hdr": "Технический лог ядра sing-box",
        "copy_log_btn": "Копировать лог",
        "clear_log_btn": "Очистить",
        "tray_open": "Открыть окно",
        "tray_start": "▶ Подключить VPN",
        "tray_stop": "■ Отключить VPN",
        "tray_exit": "Выход",
        "tray_title_on": "WG Split VPN — Подключено",
        "tray_title_off": "WG Split VPN — Отключено",
        "tray_notify": "Клиент свернут в скрытые значки. Для полного выхода нажмите правой кнопкой → Выход.",
        "modal_title": "Запущенные процессы",
        "modal_hdr": "Отметьте приложения:",
        "modal_search": "Поиск (chrome, steam, Telegram)...",
        "modal_cancel": "Отмена",
        "modal_apply": "Применить",
        "err_no_conf_t": "Нет профиля",
        "err_no_conf": "Сначала импортируйте WireGuard .conf файл.",
        "err_no_targets_t": "Нет правил",
        "err_no_targets": "Добавьте хотя бы одно приложение или домен для VPN, либо выберите «Весь трафик».",
        "err_sb_t": "sing-box не найден",
        "err_sb": "Не найден бинарник sing-box.",
        "ctx_undo": "Отменить",
        "ctx_redo": "Повторить",
        "ctx_cut": "Вырезать",
        "ctx_copy": "Копировать",
        "ctx_paste": "Вставить",
        "ctx_select_all": "Выделить всё",
    },
}


def detect_default_language() -> str:
    if IS_WIN:
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            if (lang_id & 0x3FF) == 0x19:
                return "ru"
        except Exception:
            pass
    else:
        lang_env = (os.environ.get("LANG") or os.environ.get("LC_ALL") or "").lower()
        if lang_env.startswith("ru"):
            return "ru"
    return "en"


def normalize_domain_entry(raw_token: str) -> Optional[str]:
    """Очищает URL/wildcard и возвращает аккуратный домен или TLD (например, youtube.com или .рф)."""
    token = raw_token.strip().lower()
    if not token:
        return None
    # Срезаем схему (http://, https://), путь, query и фрагмент
    token = re.sub(r"^[a-z][a-z0-9+.-]*://", "", token)
    token = re.split(r"[/?#]", token, maxsplit=1)[0]
    # Убираем userinfo@, если вставили URL с логином
    if "@" in token:
        token = token.rsplit("@", 1)[-1]
    # Убираем порт (:443)
    if ":" in token and not token.startswith("["):
        token = token.rsplit(":", 1)[0]
    token = token.strip().rstrip(".")
    # Убираем wildcard-префикс (*.)
    while token.startswith("*."):
        token = token[2:]
    token = token.lstrip(".")
    if not token or any(ch.isspace() for ch in token):
        return None
    # Пропускаем голые IP-адреса
    try:
        ipaddress.ip_address(token)
        return None
    except ValueError:
        pass
    # Срезаем ведущий www. для многоуровневых доменов (www.youtube.com -> youtube.com)
    if token.startswith("www.") and token.count(".") >= 2:
        token = token[4:]
    # Проверяем кодируемость в punycode (idna)
    try:
        token.encode("idna").decode("ascii")
    except Exception:
        return None
    if "." not in token:
        return f".{token}"
    return token


def parse_domain_tokens(raw_str: str) -> list[str]:
    result: list[str] = []
    for part in re.split(r"[,;\s]+", raw_str.strip()):
        norm = normalize_domain_entry(part)
        if norm and norm not in result:
            result.append(norm)
    return result


def domain_to_idna(domain: str) -> str:
    """Переводит домен/суффикс (включая .рф и кириллицу) в ASCII punycode для sing-box."""
    clean = domain.strip().lower()
    leading_dot = clean.startswith(".")
    body = clean.lstrip(".")
    if not body:
        return ""
    try:
        encoded = body.encode("idna").decode("ascii")
    except Exception:
        encoded = body
    return f".{encoded}" if leading_dot else encoded


def _group_domain_rules_for_singbox(
    domain_rules: list[dict],
) -> list[tuple[str, list[str]]]:
    """Сортирует доменные правила от самых точных (длинных) к общим и группирует подряд идущие."""
    normalized: dict[str, str] = {}
    for entry in domain_rules:
        raw_dom = str(entry.get("domain", "")).strip()
        action = entry.get("action", "direct")
        if action not in ("vpn", "direct") or not raw_dom:
            continue
        ascii_dom = domain_to_idna(raw_dom)
        if ascii_dom:
            normalized[ascii_dom] = action

    if not normalized:
        return []

    sorted_items = sorted(
        normalized.items(),
        key=lambda kv: (len(kv[0].lstrip(".")), kv[0].startswith(".") is False, kv[0]),
        reverse=True,
    )

    chunks: list[tuple[str, list[str]]] = []
    for dom, action in sorted_items:
        if chunks and chunks[-1][0] == action:
            chunks[-1][1].append(dom)
        else:
            chunks.append((action, [dom]))
    return chunks


def parse_wg_conf(conf_text: str) -> dict:
    section = None
    iface: dict[str, str] = {}
    peer: dict[str, str] = {}

    for raw_line in conf_text.splitlines():
        line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        key, val = [part.strip() for part in line.split("=", 1)]
        key_l = key.lower()
        if section == "interface":
            iface[key_l] = val
        elif section == "peer":
            peer[key_l] = val

    if "privatekey" not in iface or "address" not in iface:
        raise ValueError("Missing PrivateKey or Address in [Interface].")
    if "publickey" not in peer or "endpoint" not in peer:
        raise ValueError("Missing PublicKey or Endpoint in [Peer].")

    addresses = [a.strip() for a in iface["address"].split(",") if a.strip()]
    normalized_addresses = []
    for addr in addresses:
        if "/" not in addr:
            ip_obj = ipaddress.ip_address(addr)
            addr = f"{addr}/32" if ip_obj.version == 4 else f"{addr}/128"
        normalized_addresses.append(addr)

    endpoint_raw = peer["endpoint"].strip()
    if endpoint_raw.startswith("["):
        match = re.match(r"^\[([^\]]+)\]:(\d+)$", endpoint_raw)
        if not match:
            raise ValueError(f"Invalid IPv6 Endpoint: {endpoint_raw}")
        server_host, server_port = match.group(1), int(match.group(2))
    else:
        if ":" not in endpoint_raw:
            raise ValueError(f"Missing port in Endpoint: {endpoint_raw}")
        server_host, port_str = endpoint_raw.rsplit(":", 1)
        server_port = int(port_str)

    dns_servers: list[str] = []
    if "dns" in iface:
        for candidate in iface["dns"].split(","):
            candidate = candidate.strip()
            try:
                ip_obj = ipaddress.ip_address(candidate)
                norm_ip = str(ip_obj)
                if norm_ip not in dns_servers:
                    dns_servers.append(norm_ip)
            except ValueError:
                continue
    if not dns_servers:
        dns_servers = ["1.1.1.1"]

    raw_mtu = int(iface["mtu"]) if iface.get("mtu", "").isdigit() else 1280
    safe_mtu = min(raw_mtu, 1280)

    keepalive = (
        int(peer["persistentkeepalive"])
        if peer.get("persistentkeepalive", "").isdigit()
        else 25
    )

    allowed_ips = [
        ip.strip()
        for ip in peer.get("allowedips", "0.0.0.0/0, ::/0").split(",")
        if ip.strip()
    ]

    return {
        "private_key": iface["privatekey"],
        "addresses": normalized_addresses,
        "dns": dns_servers[0],
        "dns_servers": dns_servers,
        "mtu": safe_mtu,
        "public_key": peer["publickey"],
        "preshared_key": peer.get("presharedkey") or None,
        "server": server_host,
        "server_port": server_port,
        "allowed_ips": allowed_ips,
        "keepalive": keepalive,
    }


