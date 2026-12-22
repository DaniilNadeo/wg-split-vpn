# WG Split VPN
![WG Split VPN](assets/social-preview.png)

Lightweight desktop GUI client for **WireGuard** on Windows with **per-app and domain-based split tunneling** (Include / Exclude modes), multi-profile management, and a real-time Route Inspector. Powered by `sing-box`.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)

## Features

- **3 Routing Modes:**
  - **Include Apps:** Route only selected applications (e.g., Chrome, Telegram, Discord) through WireGuard while keeping the rest of the system direct.
  - **Exclude Apps:** Route all system traffic through WireGuard except selected apps (e.g., Steam, local tools).
  - **All Traffic:** Classic full-tunnel WireGuard mode.
- **Domain-Based Routing:** Add custom **Via VPN** or **Direct** rules for domains, URLs, and TLDs (e.g., `.ru`, `.рф`, `youtube.com`). Domain rules take priority over app rules.
- **Built-in Route Inspector:** Test any domain or URL in real time against your active rules, with an app selector dropdown to verify per-browser routing and a hover tooltip for full rule details.
- **Multi-Profile Support:** Import multiple `.conf` files and switch between servers in one click.
- **Dual IP Check:** Verify both your direct IP and tunnel IP simultaneously right from the Home tab.
- **QUIC (UDP 443) Blocking:** Optional toggle to prevent HTTP/3 fallback issues and stabilize video streaming.
- **System Tray & Autostart:** Minimizes to the system tray with a live status indicator (green/red), single-instance IPC focus, and silent UAC-free autostart via Windows Task Scheduler.
- **Bilingual UI:** Built-in **English** and **Russian** interface (`EN / RU` toggle).

## Screenshots

| Home & Routing | Per-App Filter |
| :---: | :---: |
| ![Home](assets/home.jpg) | ![Apps](assets/apps.jpg) |

| Domains & Route Inspector | Startup & Network |
| :---: | :---: |
| ![Domains](assets/domains.jpg) | ![Settings](assets/settings.jpg) |

## Installation

1. Go to the [**Releases**](../../releases) page and download `WG-Split-VPN-Setup.exe` (or the portable `.zip` archive).
2. Run the installer and launch **WG Split VPN**.
3. Click **`+ .conf`** to import one or more standard WireGuard configuration files.
4. Select your preferred routing mode and click **Connect VPN**.

> **Note on Windows SmartScreen & Antivirus:**
> Because the installer is not signed with a commercial EV code-signing certificate, Windows SmartScreen or third-party antivirus software (such as Kaspersky) may flag `WG-Split-VPN.exe` or `_internal\sing-box.exe` as an unknown network tool. You can verify the SHA-256 checksum on the Releases page, add `C:\Program Files\WG Split VPN` to your antivirus exclusions, or build the executable yourself from source.

## Building from Source

### Prerequisites
- Windows 10/11 (x64)
- Python 3.11+
- [Inno Setup 6](https://jrsoftware.org/isinfo.php) (optional, for building the setup wizard)
- `sing-box.exe` (Windows amd64 binary from [SagerNet/sing-box releases](https://github.com/SagerNet/sing-box/releases))

### Steps
```powershell
git clone [https://github.com/DaniilNadeo/wg-split-vpn.git](https://github.com/DaniilNadeo/wg-split-vpn.git)
cd wg-split-vpn
pip install -r requirements.txt

# Place sing-box.exe in the project root, then run:
python -m PyInstaller --noconfirm --clean --onedir --windowed --icon "app.ico" --name "WG-Split-VPN" --collect-all customtkinter --collect-all wg_split_vpn --add-binary "sing-box.exe;." --add-data "app.ico;." app.py
