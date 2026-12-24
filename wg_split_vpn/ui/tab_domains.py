import tkinter as tk
import customtkinter as ctk

from .. import config as cfg


def build_domains_tab(app, parent: tk.Frame) -> None:
    dom_mode_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    dom_mode_card.pack(fill="x", pady=(0, 8))

    app.domain_target_selector = ctk.CTkSegmentedButton(
        dom_mode_card,
        values=[app._tr("dom_target_vpn"), app._tr("dom_target_direct")],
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
        command=app._on_domain_target_change,
    )
    app.domain_target_selector.pack(fill="x", padx=12, pady=(8, 4))
    app._equalize_segmented_button(app.domain_target_selector, "dom_target")

    app.domains_hint_lbl = ctk.CTkLabel(
        dom_mode_card,
        text="",
        height=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#94a3b8",
        anchor="w",
    )
    app.domains_hint_lbl.pack(fill="x", padx=14, pady=(0, 8))

    dom_manual_row = tk.Frame(parent, bg=cfg.BG_ROOT)
    dom_manual_row.pack(fill="x", pady=(0, 6))

    app.domain_entry = ctk.CTkEntry(
        dom_manual_row,
        height=32,
        corner_radius=12,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        fg_color=cfg.BG_CARD,
        border_color=cfg.BTN_BORDER,
    )
    app.domain_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    app.domain_entry.bind("<Return>", lambda _: app._add_manual_domain())

    app.add_domain_btn = ctk.CTkButton(
        dom_manual_row,
        text="",
        width=100,
        height=32,
        corner_radius=16,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.ACCENT_BG,
        hover_color=cfg.ACCENT_HOVER,
        border_width=1,
        border_color=cfg.ACCENT_BORDER,
        text_color="#ffffff",
        command=app._add_manual_domain,
    )
    app.add_domain_btn.pack(side="right")

    dom_filter_row = tk.Frame(parent, bg=cfg.BG_ROOT)
    dom_filter_row.pack(fill="x", pady=(0, 8))

    app.domain_filter_selector = ctk.CTkSegmentedButton(
        dom_filter_row,
        values=["All (0)", "VPN (0)", "Direct (0)"],
        height=28,
        corner_radius=14,
        dynamic_resizing=False,
        fg_color="#0f131d",
        unselected_color=cfg.BTN_BG,
        unselected_hover_color=cfg.BTN_HOVER,
        selected_color="#334155",
        selected_hover_color="#475569",
        text_color="#e2e8f0",
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        command=app._on_domain_filter_change,
    )
    app.domain_filter_selector.pack(side="left", fill="x", expand=True, padx=(0, 6))
    app._equalize_segmented_button(app.domain_filter_selector, "dom_filter")

    app.clear_domains_btn = ctk.CTkButton(
        dom_filter_row,
        text="",
        width=100,
        height=28,
        corner_radius=14,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color="#7f1d1d",
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        text_color_disabled="#64748b",
        command=app._clear_all_domains,
    )
    app.clear_domains_btn.pack(side="right")

    # Компактный инспектор маршрута с одним полем ввода
    inspector_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=12,
        border_width=1,
        border_color=cfg.BORDER_CARD,
        height=38,
    )
    inspector_card.pack(side="bottom", fill="x", pady=(6, 0))
    inspector_card.pack_propagate(False)

    app.inspect_title_lbl = ctk.CTkLabel(
        inspector_card,
        text="Тест:",
        height=20,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11, weight="bold"),
        text_color="#94a3b8",
    )
    app.inspect_title_lbl.pack(side="left", padx=(8, 4), pady=8)

    app.inspect_domain_entry = ctk.CTkEntry(
        inspector_card,
        textvariable=app.inspect_domain_var,
        height=26,
        corner_radius=9,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11),
        fg_color="#0f131d",
        border_color=cfg.BTN_BORDER,
    )
    app.inspect_domain_entry.pack(side="left", fill="x", expand=True, padx=(2, 5), pady=5)

    app.inspect_app_selector = ctk.CTkOptionMenu(
        inspector_card,
        values=[app._tr("insp_any_app")],
        width=108,
        height=26,
        corner_radius=9,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11),
        fg_color="#0f131d",
        button_color=cfg.BTN_BORDER,
        button_hover_color="#3b4d70",
        dropdown_fg_color=cfg.BG_CARD,
        dropdown_hover_color=cfg.ACCENT_BG,
        dropdown_text_color="#e2e8f0",
        text_color="#cbd5e1",
        command=lambda _val: app._update_route_inspector(),
    )
    app.inspect_app_selector.pack(side="left", padx=(0, 6), pady=5)

    app.inspect_badge = ctk.CTkLabel(
        inspector_card,
        text="—",
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=10, weight="bold"),
        fg_color="#1e2433",
        text_color="#94a3b8",
        corner_radius=8,
        width=62,
        height=22,
    )
    app.inspect_badge.pack(side="left", padx=(0, 7), pady=7)

    app.inspect_reason_lbl = ctk.CTkLabel(
        inspector_card,
        text="",
        width=185,
        height=20,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11),
        text_color="#94a3b8",
        anchor="w",
    )
    app.inspect_reason_lbl.pack(side="right", padx=(0, 8), pady=8)
    app.inspect_reason_lbl.bind("<Enter>", app._show_inspector_tooltip)
    app.inspect_reason_lbl.bind("<Leave>", app._hide_inspector_tooltip)

    app.inspect_domain_var.trace_add("write", lambda *_: app._update_route_inspector())

    app.domains_scroll = ctk.CTkScrollableFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    app.domains_scroll.pack(fill="both", expand=True)
