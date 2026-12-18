"""Small hover help for compact dashboard and control labels."""

from __future__ import annotations

import tkinter as tk


def attach_tooltip(widget: tk.Misc, text: str) -> None:
    """Attach a lightweight tooltip without changing the widget layout."""
    popup: tk.Toplevel | None = None

    def show(_event: tk.Event | None = None) -> None:
        nonlocal popup
        if popup is not None or not widget.winfo_exists():
            return
        popup = tk.Toplevel(widget)
        popup.wm_overrideredirect(True)
        popup.wm_geometry(f"+{widget.winfo_rootx() + 8}+{widget.winfo_rooty() + widget.winfo_height() + 4}")
        tk.Label(
            popup,
            text=text,
            background="#202B38",
            foreground="#E8EDF2",
            font=("Segoe UI", 9),
            justify="left",
            wraplength=360,
            padx=8,
            pady=5,
            highlightthickness=1,
            highlightbackground="#536273",
        ).pack()

    def hide(_event: tk.Event | None = None) -> None:
        nonlocal popup
        if popup is not None:
            try:
                popup.destroy()
            except tk.TclError:
                pass
            popup = None

    widget.bind("<Enter>", show, add="+")
    widget.bind("<Leave>", hide, add="+")
    widget.bind("<ButtonPress-1>", hide, add="+")
