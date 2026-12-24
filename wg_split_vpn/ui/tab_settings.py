import tkinter as tk
import customtkinter as ctk

from .. import config as cfg


def build_settings_tab(app, parent: tk.Frame) -> None:
    startup_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    startup_card.pack(fill="x", pady=(0, 8))

    startup_hdr_row = tk.Frame(startup_card, bg=cfg.BG_CARD)
    startup_hdr_row.pack(fill="x", padx=16, pady=(10, 6))

    app.set_startup_hdr = ctk.CTkLabel(
        startup_hdr_row,
        text="",
        height=24,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=13, weight="bold"),
        text_color="#f1f5f9",
        anchor="w",
    )
    app.set_startup_hdr.pack(side="left")

    app.lang_selector = ctk.CTkSegmentedButton(
        startup_hdr_row,
        values=["Русский", "English"],
        width=156,
        height=26,
        corner_radius=11,
        dynamic_resizing=False,
        fg_color="#0f131d",
        unselected_color=cfg.BTN_BG,
        unselected_hover_color=cfg.BTN_HOVER,
        selected_color=cfg.ACCENT_BG,
        selected_hover_color=cfg.ACCENT_HOVER,
        text_color="#e2e8f0",
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11, weight="bold"),
        command=app._on_language_selected,
    )
    app.lang_selector.pack(side="right")
    app._equalize_segmented_button(app.lang_selector, "lang_sel")

    app.lang_lbl = ctk.CTkLabel(
        startup_hdr_row,
        text="",
        height=24,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#94a3b8",
    )
    app.lang_lbl.pack(side="right", padx=(0, 8))

    app.chk_autostart = ctk.CTkCheckBox(
        startup_card,
        text="",
        height=22,
        checkbox_height=18,
        checkbox_width=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#e2e8f0",
        variable=app.autostart_var,
        corner_radius=6,
        command=app._on_autostart_toggle,
    )
    app.chk_autostart.pack(anchor="w", padx=16, pady=(0, 6))

    app.chk_autoconnect = ctk.CTkCheckBox(
        startup_card,
        text="",
        height=22,
        checkbox_height=18,
        checkbox_width=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#e2e8f0",
        variable=app.autoconnect_var,
        corner_radius=6,
        command=app._save_state,
    )
    app.chk_autoconnect.pack(anchor="w", padx=16, pady=(0, 6))

    app.close_lbl = ctk.CTkLabel(
        startup_card,
        text="",
        height=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#94a3b8",
    )
    app.close_lbl.pack(anchor="w", padx=16, pady=(0, 4))

    app.close_selector = ctk.CTkSegmentedButton(
        startup_card,
        values=[app._tr("close_tray"), app._tr("close_exit")],
        height=30,
        corner_radius=12,
        dynamic_resizing=False,
        fg_color="#0f131d",
        unselected_color=cfg.BTN_BG,
        unselected_hover_color=cfg.BTN_HOVER,
        selected_color=cfg.ACCENT_BG,
        selected_hover_color=cfg.ACCENT_HOVER,
        text_color="#e2e8f0",
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        command=app._on_close_mode_change,
    )
    app.close_selector.pack(fill="x", padx=16, pady=(0, 10))
    app._equalize_segmented_button(app.close_selector, "close_mode")

    net_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    net_card.pack(fill="x", pady=(0, 8))

    app.set_net_hdr = ctk.CTkLabel(
        net_card,
        text="",
        height=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=13, weight="bold"),
        text_color="#f1f5f9",
    )
    app.set_net_hdr.pack(anchor="w", padx=16, pady=(10, 6))

    app.chk_quic = ctk.CTkCheckBox(
        net_card,
        text="",
        height=22,
        checkbox_height=18,
        checkbox_width=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#e2e8f0",
        variable=app.block_quic_var,
        corner_radius=6,
        command=lambda: (
            app._save_state(),
            app._update_route_inspector(),
            app._schedule_live_reload(),
        ),
    )
    app.chk_quic.pack(anchor="w", padx=16, pady=(0, 8))

    btn_row = tk.Frame(net_card, bg=cfg.BG_CARD)
    btn_row.pack(fill="x", padx=16, pady=(0, 10))

    app.open_dir_btn = ctk.CTkButton(
        btn_row,
        text="",
        height=30,
        corner_radius=15,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        command=app._open_appdata_folder,
    )
    app.open_dir_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

    app.open_domains_btn = ctk.CTkButton(
        btn_row,
        text="",
        width=164,
        height=30,
        corner_radius=15,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        command=lambda: app._switch_tab("domains"),
    )
    app.open_domains_btn.pack(side="right")

    about_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    about_card.pack(side="bottom", fill="x", pady=(0, 0))

    app.about_lbl = ctk.CTkLabel(
        about_card,
        text="",
        height=20,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11),
        text_color="#64748b",
        anchor="center",
    )
    app.about_lbl.pack(fill="x", padx=16, pady=8)
