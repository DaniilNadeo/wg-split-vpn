import tkinter as tk
import customtkinter as ctk

from .. import config as cfg


def build_log_tab(app, parent: tk.Frame) -> None:
    log_top = tk.Frame(parent, bg=cfg.BG_ROOT)
    log_top.pack(fill="x", pady=(0, 8))

    app.log_hdr_lbl = ctk.CTkLabel(
        log_top,
        text="",
        height=20,
        font=ctk.CTkFont(size=12, weight="bold"),
        text_color="#94a3b8",
    )
    app.log_hdr_lbl.pack(side="left")

    app.copy_log_btn = ctk.CTkButton(
        log_top,
        text="",
        height=28,
        width=128,
        corner_radius=14,
        font=ctk.CTkFont(size=11, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        command=app._copy_log,
    )
    app.copy_log_btn.pack(side="right", padx=(6, 0))

    app.clear_log_btn = ctk.CTkButton(
        log_top,
        text="",
        height=28,
        width=90,
        corner_radius=14,
        font=ctk.CTkFont(size=11),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        command=app._clear_log,
    )
    app.clear_log_btn.pack(side="right")

    app.log_box = ctk.CTkTextbox(
        parent,
        font=ctk.CTkFont(family="Consolas", size=11),
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
        state="disabled",
    )
    app.log_box.pack(fill="both", expand=True)
