import tkinter as tk
import customtkinter as ctk

from .. import config as cfg


def build_home_tab(app, parent: tk.Frame) -> None:
    hero_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    hero_card.pack(fill="x", pady=(0, 8))

    top_row = tk.Frame(hero_card, bg=cfg.BG_CARD)
    top_row.pack(fill="x", padx=16, pady=(10, 6))

    app.status_pill = ctk.CTkFrame(
        top_row,
        fg_color="#1e2433",
        corner_radius=12,
        border_width=1,
        border_color="#2a344a",
    )
    app.status_pill.pack(side="left")

    app.status_badge = ctk.CTkLabel(
        app.status_pill,
        text="",
        height=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        text_color="#94a3b8",
    )
    app.status_badge.pack(padx=10, pady=4)

    app.server_label = ctk.CTkLabel(
        top_row,
        text="",
        height=18,
        font=ctk.CTkFont(family="Consolas", size=12),
        text_color="#64748b",
    )
    app.server_label.pack(side="right")

    prof_row = tk.Frame(hero_card, bg=cfg.BG_CARD)
    prof_row.pack(fill="x", padx=16, pady=(0, 10))

    app.profile_selector = ctk.CTkOptionMenu(
        prof_row,
        values=[app._tr("no_profiles")],
        height=34,
        corner_radius=12,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        button_color=cfg.BTN_BORDER,
        button_hover_color="#3b4d70",
        dropdown_fg_color=cfg.BG_CARD,
        dropdown_hover_color=cfg.ACCENT_BG,
        dropdown_text_color="#e2e8f0",
        text_color="#e2e8f0",
        text_color_disabled="#64748b",
        command=app._on_profile_selected,
    )
    app.profile_selector.pack(side="left", fill="x", expand=True, padx=(0, 8))

    app.del_prof_btn = ctk.CTkButton(
        prof_row,
        text="✕",
        width=34,
        height=34,
        corner_radius=17,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color="#7f1d1d",
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#cbd5e1",
        text_color_disabled="#475569",
        command=app._delete_current_profile,
    )
    app.del_prof_btn.pack(side="right", padx=(6, 0))

    app.import_btn = ctk.CTkButton(
        prof_row,
        text="",
        width=92,
        height=34,
        corner_radius=17,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        command=app._choose_conf,
    )
    app.import_btn.pack(side="right")

    ip_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    ip_card.pack(side="bottom", fill="x", pady=(0, 0))

    ip_row = tk.Frame(ip_card, bg=cfg.BG_CARD)
    ip_row.pack(fill="x", padx=16, pady=10)

    app.ip_check_btn = ctk.CTkButton(
        ip_row,
        text="",
        width=118,
        height=30,
        corner_radius=15,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.ACCENT_BG,
        hover_color=cfg.ACCENT_HOVER,
        border_width=1,
        border_color=cfg.ACCENT_BORDER,
        text_color="#ffffff",
        text_color_disabled="#cbd5e1",
        command=app._check_both_ips,
    )
    app.ip_check_btn.pack(side="left")

    app.ip_result_label = ctk.CTkLabel(
        ip_row,
        text="",
        height=20,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#94a3b8",
        anchor="w",
    )
    app.ip_result_label.pack(side="left", fill="x", expand=True, padx=(12, 0))

    mode_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    mode_card.pack(side="bottom", fill="x", pady=(0, 8))

    app.routing_title_lbl = ctk.CTkLabel(
        mode_card,
        text="",
        height=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        text_color="#94a3b8",
    )
    app.routing_title_lbl.pack(anchor="w", padx=16, pady=(10, 6))

    app.mode_selector = ctk.CTkSegmentedButton(
        mode_card,
        values=[
            app._tr("mode_include"),
            app._tr("mode_exclude"),
            app._tr("mode_all"),
        ],
        height=34,
        corner_radius=12,
        dynamic_resizing=False,
        fg_color="#0f131d",
        unselected_color=cfg.BTN_BG,
        unselected_hover_color=cfg.BTN_HOVER,
        selected_color=cfg.ACCENT_BG,
        selected_hover_color=cfg.ACCENT_HOVER,
        text_color="#e2e8f0",
        text_color_disabled="#64748b",
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        command=app._on_home_mode_change,
    )
    app.mode_selector.pack(fill="x", padx=16, pady=(0, 8))
    app._equalize_segmented_button(app.mode_selector, "home_mode")

    summary_row = tk.Frame(mode_card, bg=cfg.BG_CARD)
    summary_row.pack(fill="x", padx=16, pady=(0, 10))

    app.apps_summary_label = ctk.CTkLabel(
        summary_row,
        text="",
        height=20,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#cbd5e1",
        anchor="w",
    )
    app.apps_summary_label.pack(side="left", fill="x", expand=True, padx=(0, 8))

    app.edit_apps_btn = ctk.CTkButton(
        summary_row,
        text="",
        width=116,
        height=30,
        corner_radius=15,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        text_color_disabled="#64748b",
        command=lambda: app._switch_tab("apps"),
    )
    app.edit_apps_btn.pack(side="right")

    app.toggle_btn = ctk.CTkButton(
        parent,
        text="",
        height=46,
        corner_radius=14,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=15, weight="bold"),
        fg_color=cfg.CONNECT_FG,
        hover_color=cfg.CONNECT_HOVER,
        text_color=cfg.CONNECT_TEXT,
        text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
        border_width=1,
        border_color=cfg.CONNECT_BORDER,
        command=app.toggle_vpn,
    )
    app.toggle_btn.pack(side="top", fill="both", expand=True, pady=(0, 8))
