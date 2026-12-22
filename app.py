import sys
import customtkinter as ctk

from wg_split_vpn.config import IS_WIN
from wg_split_vpn.platform_utils import (
    elevate_silently_or_prompt,
    is_admin,
    notify_existing_instance,
    set_windows_app_id,
)
from wg_split_vpn.ui.main_window import WireGuardSplitApp

if __name__ == "__main__":
    set_windows_app_id()
    if notify_existing_instance():
        sys.exit(0)
    if IS_WIN and not is_admin():
        elevate_silently_or_prompt()
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    start_hidden = "--minimized" in sys.argv
    app = WireGuardSplitApp(start_minimized=start_hidden)
    app.mainloop()
