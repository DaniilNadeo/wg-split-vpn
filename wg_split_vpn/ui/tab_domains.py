import copy
import threading
import tkinter as tk
import customtkinter as ctk

from .. import config as cfg
from ..rulesets import create_custom_ruleset, download_rulesets, is_entry_cached


class RuleSetsModal(ctk.CTkToplevel):
    """Окно выбора и обновления списков правил (sing-box rule-sets)."""

    def __init__(self, master, lang: str, rulesets: list[dict], vpn_active: bool, on_confirm):
        super().__init__(master)
        self.withdraw()
        self.lang = lang
        self.tr = cfg.TRANSLATIONS[lang]
        self.vpn_active = vpn_active
        self.on_confirm = on_confirm
        self.items: list[dict] = copy.deepcopy(rulesets)
        self.vars: dict[str, ctk.BooleanVar] = {}
        self._busy = False

        self.title(self.tr["rs_modal_title"])
        self.geometry("470x475")
        self.resizable(False, False)
        self.configure(fg_color=cfg.BG_ROOT)
        self.transient(master)
        self.grab_set()

        ctk.CTkLabel(
            self,
            text=self.tr["rs_modal_hdr"],
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=13, weight="bold"),
            text_color="#f1f5f9",
        ).pack(padx=16, pady=(14, 8), anchor="w")

        self.scroll = ctk.CTkScrollableFrame(
            self,
            height=275,
            fg_color=cfg.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=cfg.BORDER_CARD,
        )
        self.scroll.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        custom_row = tk.Frame(self, bg=cfg.BG_ROOT)
        custom_row.pack(fill="x", padx=16, pady=(0, 8))

        self.custom_entry = ctk.CTkEntry(
            custom_row,
            height=30,
            corner_radius=10,
            placeholder_text=self.tr["rs_custom_ph"],
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
            fg_color=cfg.BG_CARD,
            border_color=cfg.BTN_BORDER,
        )
        self.custom_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.custom_entry.bind("<Return>", lambda _: self._add_custom())

        ctk.CTkButton(
            custom_row,
            text="+",
            width=36,
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=14, weight="bold"),
            fg_color=cfg.ACCENT_BG,
            hover_color=cfg.ACCENT_HOVER,
            border_width=1,
            border_color=cfg.ACCENT_BORDER,
            text_color="#ffffff",
            command=self._add_custom,
        ).pack(side="right")

        self.status_lbl = ctk.CTkLabel(
            self,
            text="",
            height=18,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11),
            text_color="#94a3b8",
            anchor="w",
        )
        self.status_lbl.pack(fill="x", padx=18, pady=(0, 6))

        btn_row = tk.Frame(self, bg=cfg.BG_ROOT)
        btn_row.pack(fill="x", padx=16, pady=(0, 14))

        self.update_btn = ctk.CTkButton(
            btn_row,
            text=self.tr["rs_update_btn"],
            width=124,
            height=32,
            corner_radius=16,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
            fg_color=cfg.BTN_BG,
            hover_color=cfg.BTN_HOVER,
            border_width=1,
            border_color=cfg.BTN_BORDER,
            text_color="#e2e8f0",
            command=lambda: self._run_download(force=True, apply_after=False),
        )
        self.update_btn.pack(side="left")

        self.cancel_btn = ctk.CTkButton(
            btn_row,
            text=self.tr["modal_cancel"],
            width=96,
            height=32,
            corner_radius=16,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
            fg_color=cfg.BTN_BG,
            hover_color=cfg.BTN_HOVER,
            border_width=1,
            border_color=cfg.BTN_BORDER,
            text_color="#e2e8f0",
            command=self.destroy,
        )
        self.cancel_btn.pack(side="right", padx=(6, 0))

        self.apply_btn = ctk.CTkButton(
            btn_row,
            text=self.tr["modal_apply"],
            width=110,
            height=32,
            corner_radius=16,
            font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
            fg_color=cfg.ACCENT_BG,
            hover_color=cfg.ACCENT_HOVER,
            border_width=1,
            border_color=cfg.ACCENT_BORDER,
            text_color="#ffffff",
            command=self._apply,
        )
        self.apply_btn.pack(side="right")

        self._render_list()

        self.update_idletasks()
        try:
            px = master.winfo_x() + (master.winfo_width() - self.winfo_width()) // 2
            py = master.winfo_y() + (master.winfo_height() - self.winfo_height()) // 2
            self.geometry(f"+{max(0, px)}+{max(0, py)}")
        except Exception:
            pass
        self.deiconify()

    def _sync_vars_to_items(self):
        for item in self.items:
            var = self.vars.get(item["id"])
            if var is not None:
                item["enabled"] = bool(var.get())

    def _render_list(self):
        self._sync_vars_to_items()
        for w in self.scroll.winfo_children():
            w.destroy()

        for item in self.items:
            rid = item["id"]
            if rid not in self.vars:
                self.vars[rid] = ctk.BooleanVar(value=bool(item.get("enabled", False)))
            else:
                self.vars[rid].set(bool(item.get("enabled", False)))

            row = ctk.CTkFrame(
                self.scroll,
                fg_color="#1d2434",
                corner_radius=10,
                border_width=1,
                border_color="#283248",
            )
            row.pack(fill="x", pady=3, padx=4)

            label = item["name_ru"] if self.lang == "ru" else item["name_en"]
            cb = ctk.CTkCheckBox(
                row,
                text=label,
                variable=self.vars[rid],
                height=22,
                checkbox_height=18,
                checkbox_width=18,
                corner_radius=6,
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12),
                text_color="#e2e8f0",
            )
            cb.pack(side="left", padx=(8, 4), pady=5)

            if not item.get("builtin", True):
                ctk.CTkButton(
                    row,
                    text="✕",
                    width=24,
                    height=22,
                    corner_radius=11,
                    font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11, weight="bold"),
                    fg_color="transparent",
                    hover_color="#7f1d1d",
                    text_color="#94a3b8",
                    command=lambda i=rid: self._remove_custom(i),
                ).pack(side="right", padx=(2, 6), pady=4)

            is_direct = item.get("action") == "direct"
            ctk.CTkButton(
                row,
                text=self.tr["badge_direct"] if is_direct else self.tr["badge_vpn"],
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=10, weight="bold"),
                fg_color="#451a03" if is_direct else "#064e3b",
                hover_color="#78350f" if is_direct else "#047857",
                text_color="#fbbf24" if is_direct else "#34d399",
                corner_radius=8,
                width=62,
                height=22,
                command=lambda i=rid: self._toggle_action(i),
            ).pack(side="right", padx=(4, 6), pady=4)

            cached = is_entry_cached(item)
            ctk.CTkLabel(
                row,
                text="✓" if cached else "○",
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
                text_color="#34d399" if cached else "#64748b",
                width=18,
            ).pack(side="right", padx=(2, 2))

    def _toggle_action(self, rid: str):
        self._sync_vars_to_items()
        for item in self.items:
            if item["id"] == rid:
                item["action"] = "direct" if item["action"] == "vpn" else "vpn"
                break
        self._render_list()

    def _add_custom(self):
        raw = self.custom_entry.get().strip()
        if not raw:
            return
        entry = create_custom_ruleset(raw, action="vpn")
        if entry is None:
            self.status_lbl.configure(text=self.tr["rs_bad_url"], text_color="#f87171")
            return
        if not any(it["id"] == entry["id"] for it in self.items):
            self.items.append(entry)
        self.custom_entry.delete(0, "end")
        self.status_lbl.configure(text="", text_color="#94a3b8")
        self._render_list()

    def _remove_custom(self, rid: str):
        self._sync_vars_to_items()
        self.items = [it for it in self.items if it["id"] != rid]
        self.vars.pop(rid, None)
        self._render_list()

    def _set_busy(self, busy: bool):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.update_btn.configure(state=state)
        self.apply_btn.configure(state=state)
        self.cancel_btn.configure(state=state)

    def _run_download(self, force: bool, apply_after: bool):
        if self._busy:
            return
        self._sync_vars_to_items()
        snapshot = copy.deepcopy(self.items)
        self._set_busy(True)
        self.status_lbl.configure(text=self.tr["rs_updating"], text_color="#fbbf24")

        def worker():
            ok, total, errs = download_rulesets(
                snapshot,
                use_socks_fallback=self.vpn_active,
                force=force,
                only_enabled=True,
            )

            def finish():
                if not self.winfo_exists():
                    return
                self._set_busy(False)
                self._render_list()
                if errs:
                    self.status_lbl.configure(
                        text=f"{self.tr['rs_updated_ok'].format(ok=ok, total=total)} • {self.tr['rs_updated_err'].format(err=len(errs))}",
                        text_color="#f87171",
                    )
                else:
                    self.status_lbl.configure(
                        text=self.tr["rs_updated_ok"].format(ok=ok, total=total),
                        text_color="#34d399",
                    )
                if apply_after:
                    self.on_confirm(self.items, errs)
                    self.destroy()

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self):
        self._sync_vars_to_items()
        need_dl = any(it.get("enabled") and not is_entry_cached(it) for it in self.items)
        if need_dl:
            self._run_download(force=False, apply_after=True)
        else:
            self.on_confirm(self.items, [])
            self.destroy()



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
        width=86,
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

    app.rulesets_btn = ctk.CTkButton(
        dom_filter_row,
        text="",
        width=92,
        height=28,
        corner_radius=14,
        font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
        fg_color=cfg.BTN_BG,
        hover_color=cfg.BTN_HOVER,
        border_width=1,
        border_color=cfg.BTN_BORDER,
        text_color="#93c5fd",
        command=app._open_rulesets_modal,
    )
    app.rulesets_btn.pack(side="right", padx=(0, 6))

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
