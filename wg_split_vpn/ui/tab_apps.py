import tkinter as tk
import customtkinter as ctk
import psutil

from .. import config as cfg


class ProcessPickerModal(ctk.CTkToplevel):
    """Окно выбора из запущенных процессов."""

    def __init__(self, master, lang: str, already_selected: set[str], on_confirm):
        super().__init__(master)
        self.withdraw()
        tr = cfg.TRANSLATIONS[lang]
        self.title(tr["modal_title"])
        self.geometry("430x460")
        self.resizable(False, False)
        self.configure(fg_color=cfg.BG_ROOT)
        self.transient(master)
        self.grab_set()

        self.on_confirm = on_confirm
        self.vars: dict[str, ctk.BooleanVar] = {}

        names = set()
        for proc in psutil.process_iter(["name"]):
            try:
                name = proc.info["name"]
                if name:
                    names.add(name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        self.all_processes = sorted(names, key=str.lower)

        ctk.CTkLabel(
            self,
            text=tr["modal_hdr"],
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=13, weight="bold"),
            text_color="#f1f5f9",
        ).pack(padx=16, pady=(14, 8), anchor="w")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._render_list())
        search_entry = ctk.CTkEntry(
            self,
            textvariable=self.search_var,
            placeholder_text=tr["modal_search"],
            corner_radius=12,
            height=34,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
            fg_color=cfg.BG_CARD,
            border_color=cfg.BTN_BORDER,
        )
        search_entry.pack(fill="x", padx=16, pady=(0, 10))

        self.scroll = ctk.CTkScrollableFrame(
            self,
            height=290,
            fg_color=cfg.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=cfg.BORDER_CARD,
        )
        self.scroll.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        for name in self.all_processes:
            self.vars[name] = ctk.BooleanVar(value=(name in already_selected))

        self._render_list()

        btn_row = tk.Frame(self, bg=cfg.BG_ROOT)
        btn_row.pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkButton(
            btn_row,
            text=tr["modal_cancel"],
            width=105,
            height=32,
            corner_radius=16,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
            fg_color=cfg.BTN_BG,
            hover_color=cfg.BTN_HOVER,
            border_width=1,
            border_color=cfg.BTN_BORDER,
            text_color="#e2e8f0",
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            btn_row,
            text=tr["modal_apply"],
            width=115,
            height=32,
            corner_radius=16,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
            fg_color=cfg.ACCENT_BG,
            hover_color=cfg.ACCENT_HOVER,
            border_width=1,
            border_color=cfg.ACCENT_BORDER,
            text_color="#ffffff",
            command=self._apply,
        ).pack(side="right")

        self.update_idletasks()
        try:
            px = master.winfo_x() + (master.winfo_width() - self.winfo_width()) // 2
            py = master.winfo_y() + (master.winfo_height() - self.winfo_height()) // 2
            self.geometry(f"+{max(0, px)}+{max(0, py)}")
        except Exception:
            pass
        self.deiconify()

    def _render_list(self):
        for widget in self.scroll.winfo_children():
            widget.destroy()

        query = self.search_var.get().strip().lower()
        for name in self.all_processes:
            if query and query not in name.lower():
                continue
            cb = ctk.CTkCheckBox(
                self.scroll,
                text=name,
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
                variable=self.vars[name],
                corner_radius=6,
            )
            cb.pack(anchor="w", pady=3, padx=6)

    def _apply(self):
        chosen = [name for name, var in self.vars.items() if var.get()]
        self.on_confirm(chosen)
        self.destroy()


def build_apps_tab(app, parent: tk.Frame) -> None:
    top_mode_card = ctk.CTkFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    top_mode_card.pack(fill="x", pady=(0, 8))

    app.apps_direction_selector = ctk.CTkSegmentedButton(
        top_mode_card,
        values=[app._tr("mode_include"), app._tr("mode_exclude")],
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
        command=app._on_apps_tab_direction_change,
    )
    app.apps_direction_selector.pack(fill="x", padx=12, pady=(8, 4))
    app._equalize_segmented_button(app.apps_direction_selector, "apps_dir")

    app.apps_hint_lbl = ctk.CTkLabel(
        top_mode_card,
        text="",
        height=18,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        text_color="#94a3b8",
        anchor="w",
    )
    app.apps_hint_lbl.pack(fill="x", padx=14, pady=(0, 8))

    manual_row = tk.Frame(parent, bg=cfg.BG_ROOT)
    manual_row.pack(fill="x", pady=(0, 6))

    app.manual_entry = ctk.CTkEntry(
        manual_row,
        height=32,
        corner_radius=12,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
        fg_color=cfg.BG_CARD,
        border_color=cfg.BTN_BORDER,
    )
    app.manual_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    app.manual_entry.bind("<Return>", lambda _: app._add_manual_app())

    app.add_app_btn = ctk.CTkButton(
        manual_row,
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
        command=app._add_manual_app,
    )
    app.add_app_btn.pack(side="right")

    pick_row = tk.Frame(parent, bg=cfg.BG_ROOT)
    pick_row.pack(fill="x", pady=(0, 8))
    pick_row.grid_columnconfigure(0, weight=1, uniform="apps_pick")
    pick_row.grid_columnconfigure(1, weight=1, uniform="apps_pick")

    app.pick_proc_btn = ctk.CTkButton(
        pick_row,
        text="",
        width=1,
        height=28,
        corner_radius=14,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        command=app._open_process_picker,
    )
    app.pick_proc_btn.grid(row=0, column=0, padx=(0, 3), sticky="ew")

    app.pick_exe_btn = ctk.CTkButton(
        pick_row,
        text="",
        width=1,
        height=28,
        corner_radius=14,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#e2e8f0",
        command=app._pick_exe_file,
    )
    app.pick_exe_btn.grid(row=0, column=1, padx=(3, 0), sticky="ew")

    app.apps_scroll = ctk.CTkScrollableFrame(
        parent,
        fg_color=cfg.BG_CARD,
        corner_radius=14,
        border_width=1,
        border_color=cfg.BORDER_CARD,
    )
    app.apps_scroll.pack(fill="both", expand=True)
