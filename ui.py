"""Light-blue rounded-card theme for AisBackupEditor."""

from __future__ import annotations

import customtkinter as ctk

BG = "#F6F3EC"
CARD = "#FFFFFF"
PRIMARY = "#2F9E8A"
PRIMARY_HOVER = "#248574"
PRIMARY_SOFT = "#E4F5F0"
SOFT_HOVER = "#D0EDE5"
TEXT = "#2F3A36"
MUTED = "#7A8A84"
BORDER = "#E2D9C8"
INPUT = "#FBF8F2"
HEADER_BG = "#FFFBF4"
HEADER_SUB = "#7A8A84"
SUCCESS_BG = "#E5F7EE"
SUCCESS_FG = "#1B7A4A"
DANGER_BG = "#FDECEC"
DANGER_FG = "#B42318"

FONT = "Microsoft YaHei UI"


def init_theme() -> None:
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("green")


def card(parent: ctk.CTkBaseClass, **kwargs) -> ctk.CTkFrame:
    options = {
        "fg_color": CARD,
        "corner_radius": 18,
        "border_width": 1,
        "border_color": BORDER,
    }
    options.update(kwargs)
    return ctk.CTkFrame(parent, **options)


def heading(parent: ctk.CTkBaseClass, title: str, hint: str = "") -> ctk.CTkFrame:
    box = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(box, text=title, text_color=TEXT, font=(FONT, 15, "bold"), anchor="w").pack(fill="x")
    if hint:
        ctk.CTkLabel(box, text=hint, text_color=MUTED, font=(FONT, 12), anchor="w").pack(fill="x", pady=(2, 0))
    return box


def primary_btn(parent: ctk.CTkBaseClass, text: str, command, width: int = 96) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=36,
        corner_radius=12,
        fg_color=PRIMARY,
        hover_color=PRIMARY_HOVER,
        text_color="#FFFFFF",
        font=(FONT, 13, "bold"),
    )


def ghost_btn(parent: ctk.CTkBaseClass, text: str, command, width: int = 88) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=width,
        height=36,
        corner_radius=12,
        fg_color=PRIMARY_SOFT,
        hover_color=SOFT_HOVER,
        text_color=PRIMARY,
        font=(FONT, 13, "bold"),
    )


def field(parent: ctk.CTkBaseClass, variable: ctk.StringVar, width: int = 140) -> ctk.CTkEntry:
    return ctk.CTkEntry(
        parent,
        textvariable=variable,
        width=width,
        height=36,
        corner_radius=12,
        border_width=1,
        border_color=BORDER,
        fg_color=INPUT,
        text_color=TEXT,
        font=(FONT, 13),
    )


def pill(parent: ctk.CTkBaseClass, variable: ctk.StringVar) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        parent,
        textvariable=variable,
        fg_color=PRIMARY_SOFT,
        text_color=PRIMARY,
        corner_radius=12,
        height=32,
        width=160,
        font=(FONT, 12, "bold"),
    )
