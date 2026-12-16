# WG Split VPN
![WG Split VPN](assets/social-preview.png)

Lightweight desktop GUI client for **WireGuard** on Windows with **per-app split tunneling** (Include / Exclude modes), multi-profile management, and regional domain bypass. Powered by `sing-box`.

![License](https://img.shields.io/badge/license-GPLv3-blue.svg)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)

## Features

- **3 Routing Modes:**
  - **Include Apps:** Route only selected applications (e.g., Chrome, Telegram, Discord) through WireGuard while keeping the rest of the system direct.
  - **Exclude Apps:** Route all system traffic through WireGuard except selected apps (e.g., Steam, local tools).
  - **All Traffic:** Classic full-tunnel WireGuard mode.
- **Multi-Profile Support:** Import multiple `.conf` files and switch between servers in one click.
- **Regional Domain Bypass:** Keep local domains (`.ru`, `.cn`, `.ir`, `.tr`, `.br`, `.de`, `.in`, or custom suffixes) direct to avoid captchas and latency.
- **QUIC (UDP 443) Blocking:** Optional toggle to prevent HTTP/3 fallback issues and stabilize video streaming.
- **System Tray & Autostart:** Minimizes to the system tray with a live connection badge; supports silent UAC-free autostart via Windows Task Scheduler.
- **Bilingual UI:** Built-in **English** and **Russian** interface (`EN / RU` toggle).

## Screenshots

| Home & Routing | Per-App Filter | Startup & Network |
| :---: | :---: | :---: |
| ![Home](assets/screenshot-home.jpg) | ![Apps](assets/screenshot-apps.jpg) | ![Settings](assets/screenshot-settings.jpg) |

## Installation

1. Go to the [**Releases**](../../releases) page and download `WG-Split-VPN-Setup.exe`.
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
- `sing-box` Windows amd64 archive from [SagerNet/sing-box releases](https://github.com/SagerNet/sing-box/releases) (`sing-box.exe` plus any bundled DLLs such as `libcronet.dll`)

### Steps
```powershell
git clone https://github.com/DaniilNadeo/wg-split-vpn.git
cd wg-split-vpn
pip install -r requirements.txt

# Extract the archive so that sing-box.exe and its DLLs are directly inside a
# folder named singbox_bin, then run:
python -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --icon "app.ico" --name "WG-Split-VPN" --collect-all customtkinter --add-binary "singbox_bin;." --add-data "app.ico;." app.py
```

The standalone build will be created in `dist\WG-Split-VPN\`.

### Automated Windows releases
Pushing a tag such as `v3.1.0` (or publishing a GitHub Release) triggers the [Windows build workflow](.github/workflows/build-windows.yml). It downloads the official `sing-box` Windows amd64 archive (including bundled DLLs such as `libcronet.dll`), builds the app with PyInstaller, creates both `WG-Split-VPN-Setup.exe` (Inno Setup installer) and `WG-Split-VPN-windows-x64-portable.zip`, and publishes them with `SHA256SUMS.txt` to the GitHub Release for that tag. The workflow can also be started manually from the Actions tab; manual runs only upload artifacts and do not publish a release.

## Credits & License

- Tunneling and process-based routing engine: [SagerNet/sing-box](https://github.com/SagerNet/sing-box) (GPL-3.0).
- GUI framework: [TomSchimansky/CustomTkinter](https://github.com/TomSchimansky/CustomTkinter).

This project is licensed under the **GNU General Public License v3.0** — see the [LICENSE](LICENSE) file for details.
