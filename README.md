# WG Split VPN
![WG Split VPN](assets/social-preview.png)

Lightweight desktop GUI client for **WireGuard** on Windows and macOS with **per-app, domain-based, and rule-set split tunneling** (Include / Exclude / Domains-only), multi-profile management, and a real-time Route Inspector. Powered by `sing-box`.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Platform](https://img.shields.io/badge/platform-Windows%20%26%20macOS-0078D6.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)

## Features

- **3 Routing Modes:**
  - **Include Apps:** Route only selected applications (e.g., Chrome, Telegram, Discord) through WireGuard while keeping the rest of the system direct — or leave the app list empty for **domain / rule-set only** routing.
  - **Exclude Apps:** Route all system traffic through WireGuard except selected apps (e.g., Steam, local tools).
  - **All Traffic:** Classic full-tunnel WireGuard mode.
- **Rule-Sets (Service & Custom Lists):** Enable ready-to-use `sing-box` `.srs` lists (**YouTube**, **Discord**, **Telegram domains + IP**, **Meta / Instagram**, **X**, **AI services**, **RU sites**), toggle any list between **VPN** and **Direct**, or add custom `.srs` / `.json` URLs. Lists are cached locally with automatic tunnel fallback.
- **Standalone Domain-Based Routing:** Add custom **Via VPN** or **Direct** rules for domains, URLs, and TLDs (e.g., `.ru`, `.рф`, `youtube.com`). Manual domain rules take priority over rule-sets and app rules, and work even with 0 apps selected.
- **Built-in Route Inspector:** Test any domain, URL, IP, or process in real time against your active rules, with an app selector dropdown and hover tooltips for full rule details.
- **Live Rule Reload & DNS Flush:** Updating routing mode, apps, domains, rule-sets, or QUIC settings automatically reloads `sing-box` in the background and flushes the system DNS cache.
- **Multi-Profile Support:** Import multiple `.conf` files and switch between servers in one click.
- **Dual IP Check:** Verify both your direct IP and tunnel IP simultaneously right from the Home tab.
- **QUIC (UDP 443) Blocking:** Optional toggle to prevent HTTP/3 fallback issues and stabilize video streaming.
- **System Tray, Autostart & Low Overhead:** Minimizes to the system tray with a live status indicator (green/red), single-instance IPC focus, silent UAC-free autostart via Windows Task Scheduler, and lazy log rendering to minimize background CPU usage.
- **Bilingual UI:** Built-in **English** and **Russian** interface (switchable in **Settings**).

## Screenshots

| Home & Routing | Per-App Filter |
| :---: | :---: |
| ![Home](assets/home.jpg) | ![Apps](assets/apps.jpg) |

| Domains, Rule-Sets & Route Inspector | Startup & Network |
| :---: | :---: |
| ![Domains](assets/domains.jpg) | ![Settings](assets/settings.jpg) |

## Installation

### Windows
1. Go to the [**Releases**](../../releases) page and download `WG-Split-VPN-Setup.exe` (installer) or `WG-Split-VPN-windows-x64-portable.zip` (portable).
2. Run the installer and launch **WG Split VPN**.
3. Click **`+ .conf`** to import your WireGuard configuration file.
4. Select your routing mode and click **Connect VPN**.

> **Windows SmartScreen & Antivirus:**
> Because the app is not signed with a commercial EV certificate, Windows SmartScreen or antivirus software may warn about `WG-Split-VPN.exe` or `_internal\sing-box.exe`. You can verify the SHA-256 checksum on the Releases page, add the folder to exclusions, or build from source.

### macOS
1. Go to the [**Releases**](../../releases) page and download the `.dmg` for your Mac:
   - **`WG-Split-VPN-macOS-AppleSilicon.dmg`** — for M1 / M2 / M3 / M4 Macs.
   - **`WG-Split-VPN-macOS-Intel.dmg`** — for older Intel-based Macs.
   *(Not sure? Click the Apple logo in the top-left corner → **About This Mac**.)*
2. Open the `.dmg` and drag **WG Split VPN** into the **Applications** folder.
3. **First launch (Bypass macOS Gatekeeper):**
   Because the app is open-source and not notarized with a paid Apple Developer ID, macOS will block the first launch with *"app is damaged"* or *"cannot be verified"*. Open **Terminal** and run:
   ```bash
   xattr -cr "/Applications/WG Split VPN.app"
   ```
4. Launch **WG Split VPN** from **Applications**, click **`+ .conf`** to import your WireGuard config, and click **Connect VPN** (macOS will ask for your administrator password to create the TUN interface).

## Building from Source

### Prerequisites
- Windows 10/11 (x64) or macOS (Apple Silicon / Intel)
- Python 3.11+
- [Inno Setup 6](https://jrsoftware.org/isinfo.php) (optional, for building the Windows setup wizard)
- `sing-box` binary from [SagerNet/sing-box releases](https://github.com/SagerNet/sing-box/releases)

### Windows
```powershell
git clone https://github.com/DaniilNadeo/wg-split-vpn.git
cd wg-split-vpn
pip install -r requirements.txt

# Run unit tests (optional)
python -m unittest discover -s tests -v

# Place sing-box.exe in the project root, then run:
python -m PyInstaller --noconfirm --clean --onedir --windowed --icon "app.ico" --name "WG-Split-VPN" --collect-all customtkinter --collect-all wg_split_vpn --add-binary "sing-box.exe;." --add-data "app.ico;." app.py
```

The standalone build will be created in `dist\WG-Split-VPN\`.

### macOS
```bash
git clone https://github.com/DaniilNadeo/wg-split-vpn.git
cd wg-split-vpn
pip install -r requirements.txt pyobjc-framework-Cocoa

# Run unit tests (optional)
python3 -m unittest discover -s tests -v

# Place the darwin sing-box binary in the project root, then run:
python3 -m PyInstaller --noconfirm --clean --onedir --windowed --name "WG Split VPN" --osx-bundle-identifier "com.daniilnadeo.wgsplitvpn" --collect-all customtkinter --collect-all wg_split_vpn --add-binary "sing-box:." app.py
codesign --force --deep --sign - "dist/WG Split VPN.app"
```

## Credits & License

- Tunneling and process-based routing engine: [SagerNet/sing-box](https://github.com/SagerNet/sing-box) (GPL-3.0).
- Built-in rule-sets: [SagerNet/sing-geosite](https://github.com/SagerNet/sing-geosite) & [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat).
- GUI framework: [TomSchimansky/CustomTkinter](https://github.com/TomSchimansky/CustomTkinter).

This project is licensed under the **GNU General Public License v3.0** — see the [LICENSE](LICENSE) file for details.
