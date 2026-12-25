import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from .. import config as cfg


class InputController:
    """Единая обработка горячих клавиш (Ctrl/Cmd+C/V/X/A/Z/Y), Undo/Redo и контекстного меню."""

    _NON_EDIT_KEYSYMS = frozenset(
        {
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Meta_L", "Meta_R", "Super_L", "Super_R", "Caps_Lock", "Num_Lock",
            "Scroll_Lock", "Escape", "Tab", "Left", "Right", "Up", "Down",
            "Home", "End", "Prior", "Next", "Return", "KP_Enter", "Insert",
            "Pause", "Print",
        }
    )

    def __init__(self, root: tk.Tk, tr: Callable[..., str], on_mac_reopen: Optional[Callable[[], None]] = None):
        self.root = root
        self._tr = tr
        self._on_mac_reopen = on_mac_reopen
        self._ctx_menu: Optional[tk.Menu] = None
        self._history: dict[str, tuple[list[tuple[str, int]], list[tuple[str, int]]]] = {}

    def bind_shortcuts(self) -> None:
        if cfg.IS_MAC and self._on_mac_reopen:
            try:
                self.root.createcommand("tk::mac::ReopenApplication", self._on_mac_reopen)
            except Exception:
                pass
        try:
            self.root.bind_class("WGSplitInput", "<KeyPress>", self._on_keypress)
            if cfg.IS_MAC:
                self.root.bind_class("WGSplitInput", "<Button-2>", self._show_context_menu)
                self.root.bind_class("WGSplitInput", "<Control-Button-1>", self._show_context_menu)
                for seq, act in (
                    ("<Command-a>", "select_all"),
                    ("<Command-c>", "copy"),
                    ("<Command-v>", "paste"),
                    ("<Command-x>", "cut"),
                    ("<Command-z>", "undo"),
                    ("<Command-Z>", "redo"),
                ):
                    self.root.bind_class("WGSplitInput", seq, lambda e, a=act: self._run_action(e.widget, a))
            else:
                self.root.bind_class("WGSplitInput", "<Button-3>", self._show_context_menu)
            self.root.bind_all("<Map>", self._on_widget_map, add="+")
        except Exception:
            pass

    def install_recursive(self, widget: tk.Misc) -> None:
        try:
            self._attach_tag(widget)
            for child in widget.winfo_children():
                self.install_recursive(child)
        except Exception:
            pass

    def _attach_tag(self, widget: tk.Misc) -> None:
        try:
            cls = widget.winfo_class()
            if cls not in ("Entry", "Text"):
                return
            tags = list(widget.bindtags())
            if "WGSplitInput" in tags:
                return
            self._history.pop(str(widget), None)
            if cls in tags:
                tags.insert(tags.index(cls), "WGSplitInput")
            else:
                tags.insert(0, "WGSplitInput")
            widget.bindtags(tuple(tags))
        except Exception:
            pass

    def _on_widget_map(self, event) -> None:
        widget = getattr(event, "widget", None)
        if widget is not None:
            self._attach_tag(widget)

    @staticmethod
    def _is_editable(widget: tk.Misc) -> bool:
        try:
            return str(widget.cget("state")) not in ("disabled", "readonly")
        except Exception:
            return False

    @staticmethod
    def _get_real_entry_value(widget: tk.Entry) -> str:
        parent = getattr(widget, "master", None)
        if isinstance(parent, ctk.CTkEntry):
            try:
                return parent.get()
            except Exception:
                pass
        return widget.get()

    def _ensure_history(self, widget: tk.Entry) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
        key = str(widget)
        pair = self._history.get(key)
        if pair is None:
            pair = ([], [])
            self._history[key] = pair
        return pair

    def _record_undo(self, widget: tk.Entry, clear_redo: bool = True) -> None:
        if widget.winfo_class() != "Entry" or not self._is_editable(widget):
            return
        undo_stack, redo_stack = self._ensure_history(widget)
        val = self._get_real_entry_value(widget)
        try:
            pos = int(widget.index("insert")) if val == widget.get() else len(val)
        except Exception:
            pos = len(val)
        snap = (val, pos)
        if not undo_stack or undo_stack[-1] != snap:
            undo_stack.append(snap)
            if len(undo_stack) > 50:
                del undo_stack[:-50]
        if clear_redo:
            redo_stack.clear()

    @staticmethod
    def _restore_snapshot(widget: tk.Entry, text: str, cursor_pos: int) -> None:
        widget.focus_set()
        widget.update_idletasks()
        widget.delete(0, "end")
        if text:
            widget.insert(0, text)
        widget.icursor(max(0, min(cursor_pos, len(text))))
        widget.selection_clear()

    def _is_edit_key(self, event) -> bool:
        keysym = getattr(event, "keysym", "")
        ch = getattr(event, "char", "")
        if keysym in ("BackSpace", "Delete"):
            return True
        if not ch or ord(ch[0]) < 32 or ord(ch[0]) == 127:
            return False
        if keysym in self._NON_EDIT_KEYSYMS:
            return False
        if keysym.startswith("F") and keysym[1:].isdigit():
            return False
        return True

    def _on_keypress(self, event):
        widget = getattr(event, "widget", None)
        if widget is None:
            return None
        cls = widget.winfo_class()
        if cls not in ("Entry", "Text"):
            return None

        if not cfg.IS_MAC:
            state = int(getattr(event, "state", 0) or 0)
            has_ctrl = bool(state & 0x0004)
            has_shift = bool(state & 0x0001)
            has_alt = bool(state & 0x20000)
            if has_ctrl and not has_alt:
                kc = int(getattr(event, "keycode", -1))
                keymap = {65: "select_all", 67: "copy", 86: "paste", 88: "cut", 89: "redo"}
                if kc == 90:
                    return self._run_action(widget, "redo" if has_shift else "undo")
                if kc in keymap:
                    return self._run_action(widget, keymap[kc])
                return None

            if cls == "Entry" and not has_alt and not has_ctrl and self._is_edit_key(event):
                keysym = getattr(event, "keysym", "")
                if keysym not in ("BackSpace", "Delete") or self._get_real_entry_value(widget):
                    self._record_undo(widget)
            return None

        if cls == "Entry" and self._is_edit_key(event):
            keysym = getattr(event, "keysym", "")
            if keysym not in ("BackSpace", "Delete") or self._get_real_entry_value(widget):
                self._record_undo(widget)
        return None

    def _run_action(self, widget: tk.Misc, action: str) -> str:
        try:
            cls = widget.winfo_class()
            if cls not in ("Entry", "Text"):
                return "break"
            editable = self._is_editable(widget)
            parent = getattr(widget, "master", None)
            is_ctk_entry = cls == "Entry" and isinstance(parent, ctk.CTkEntry)

            if action == "select_all":
                if cls == "Entry":
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        return "break"
                    widget.selection_range(0, "end")
                    widget.icursor("end")
                else:
                    widget.tag_add("sel", "1.0", "end-1c")
                    widget.mark_set("insert", "end-1c")
                return "break"

            if action == "copy":
                selected = ""
                if cls == "Entry":
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        return "break"
                    if widget.selection_present():
                        selected = widget.get()[int(widget.index("sel.first")):int(widget.index("sel.last"))]
                else:
                    try:
                        selected = widget.get("sel.first", "sel.last")
                    except tk.TclError:
                        selected = ""
                if selected:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(selected)
                    self.root.update_idletasks()
                return "break"

            if not editable:
                return "break"

            if action == "cut":
                selected = ""
                if cls == "Entry":
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        return "break"
                    if widget.selection_present():
                        self._record_undo(widget)
                        s_idx, e_idx = int(widget.index("sel.first")), int(widget.index("sel.last"))
                        selected = widget.get()[s_idx:e_idx]
                        self.root.clipboard_clear()
                        self.root.clipboard_append(selected)
                        self.root.update_idletasks()
                        widget.delete(s_idx, e_idx)
                else:
                    try:
                        selected = widget.get("sel.first", "sel.last")
                    except tk.TclError:
                        selected = ""
                    if selected:
                        self.root.clipboard_clear()
                        self.root.clipboard_append(selected)
                        self.root.update_idletasks()
                        widget.delete("sel.first", "sel.last")
                return "break"

            if action == "paste":
                try:
                    clip_text = self.root.clipboard_get()
                except tk.TclError:
                    return "break"
                if not clip_text:
                    return "break"
                if cls == "Entry":
                    clip_text = clip_text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        widget.focus_set()
                        widget.update_idletasks()
                        if widget.get() != self._get_real_entry_value(widget):
                            widget.delete(0, "end")
                    self._record_undo(widget)
                    if widget.selection_present():
                        widget.delete("sel.first", "sel.last")
                    widget.insert("insert", clip_text)
                else:
                    try:
                        widget.delete("sel.first", "sel.last")
                    except tk.TclError:
                        pass
                    widget.insert("insert", clip_text)
                return "break"

            if action in ("undo", "redo"):
                if cls == "Entry":
                    undo_stack, redo_stack = self._ensure_history(widget)
                    src, dst = (undo_stack, redo_stack) if action == "undo" else (redo_stack, undo_stack)
                    if src:
                        cur_val = self._get_real_entry_value(widget)
                        try:
                            cur_pos = int(widget.index("insert")) if cur_val == widget.get() else len(cur_val)
                        except Exception:
                            cur_pos = len(cur_val)
                        dst.append((cur_val, cur_pos))
                        if len(dst) > 50:
                            del dst[:-50]
                        target_text, target_pos = src.pop()
                        self._restore_snapshot(widget, target_text, target_pos)
                else:
                    try:
                        widget.edit_undo() if action == "undo" else widget.edit_redo()
                    except tk.TclError:
                        pass
                return "break"
        except Exception:
            pass
        return "break"

    def _show_context_menu(self, event) -> str:
        widget = getattr(event, "widget", None)
        if widget is None or widget.winfo_class() not in ("Entry", "Text"):
            return "break"
        try:
            widget.focus_set()
            widget.update_idletasks()
        except Exception:
            pass

        cls = widget.winfo_class()
        editable = self._is_editable(widget)
        parent = getattr(widget, "master", None)
        is_ctk_entry = cls == "Entry" and isinstance(parent, ctk.CTkEntry)

        if cls == "Entry":
            real_val = self._get_real_entry_value(widget)
            is_ph = is_ctk_entry and widget.get() != real_val
            has_sel = (not is_ph) and bool(widget.selection_present())
            has_text = bool(real_val)
            undo_stack, redo_stack = self._ensure_history(widget)
            can_undo, can_redo = bool(undo_stack), bool(redo_stack)
        else:
            has_sel = bool(widget.tag_ranges("sel"))
            has_text = bool(widget.get("1.0", "end-1c"))
            can_undo = can_redo = editable

        try:
            has_clip = bool(self.root.clipboard_get())
        except tk.TclError:
            has_clip = False

        if self._ctx_menu is not None:
            try:
                self._ctx_menu.destroy()
            except Exception:
                pass
            self._ctx_menu = None

        menu = tk.Menu(
            self.root, tearoff=0, bg=cfg.BG_CARD, fg="#e2e8f0",
            activebackground=cfg.ACCENT_BG, activeforeground="#ffffff",
            disabledforeground="#475569", borderwidth=1, relief="solid",
        )
        if editable:
            menu.add_command(label=self._tr("ctx_undo"), state="normal" if can_undo else "disabled", command=lambda: self._run_action(widget, "undo"))
            menu.add_command(label=self._tr("ctx_redo"), state="normal" if can_redo else "disabled", command=lambda: self._run_action(widget, "redo"))
            menu.add_separator()
            menu.add_command(label=self._tr("ctx_cut"), state="normal" if has_sel else "disabled", command=lambda: self._run_action(widget, "cut"))
        menu.add_command(label=self._tr("ctx_copy"), state="normal" if has_sel else "disabled", command=lambda: self._run_action(widget, "copy"))
        if editable:
            menu.add_command(label=self._tr("ctx_paste"), state="normal" if has_clip else "disabled", command=lambda: self._run_action(widget, "paste"))
        menu.add_separator()
        menu.add_command(label=self._tr("ctx_select_all"), state="normal" if has_text else "disabled", command=lambda: self._run_action(widget, "select_all"))

        self._ctx_menu = menu
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
        return "break"
