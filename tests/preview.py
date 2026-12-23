#!/usr/bin/env python3
"""Draw preview.png: the default buttons and a page of projects, with made-up names.

Usage: tests/preview.py preview.png
"""
import subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
sys.dont_write_bytecode = True
import menu, pictures
from menu import Item

COLORS = pictures.PLAIN | {"background": "#282828", "foreground": "#d4be98", "red": "#ea6962", "green": "#a9b665",
                           "yellow": "#d8a657", "blue": "#7daea3", "magenta": "#d3869b", "cyan": "#89b482"}
COLORS |= {"card": pictures.mix(COLORS["background"], COLORS["foreground"], .09), "dim": pictures.mix(COLORS["background"], COLORS["foreground"], .62),
           "line": pictures.mix(COLORS["background"], COLORS["foreground"], .2)}
SHOWN = {"Theme": ("Gruvbox", "next"), "Stay awake": (None, "off")}
AGENTS = (("Claude Code", "Start in a project"), ("Codex", "Start in a project"))
PROJECTS = (("website", "Used 4 min ago"), ("photo-app", "Used 2 h ago"), ("dotfiles", "~/Work"), ("garden-sensors", "~/Work"),
            ("notes", "~/Work"), ("~/Work", "All projects"))


def home():
    for b in menu.read_config(menu.DEFAULT)[1]:
        if "agent" in b:
            yield from (Item(name, None, detail=detail, icon="robot", end="next", group=b["group"]) for name, detail in AGENTS)
            continue
        detail, end = SHOWN.get(b["label"], (None, "next" if "app" in b or "resume" in b else ""))
        yield Item(b["label"], None, b.get("color", "blue"), detail or b.get("detail") or "Open in a project",
                   b.get("icon") or "history", end, b["group"])


def screen(x, y, width, height, cell, title, note, items):
    """What a device shows: the same pictures in the same places as the menu puts them."""
    cw, ch = cell
    buttons, headings, _ = menu.arrange(width, height, items)
    side = buttons[0][0]
    wide, top = width - 2 * side + 2, 3 if height >= 24 else 2
    placed = [(side, 1, pictures.words(wide, top, cell, COLORS, title, note, 1.7))]
    placed += [(side, at, pictures.words(wide, rows, cell, COLORS, name, size=min(1.05, .75 * rows), dim=True)) for at, rows, name in headings]
    placed += [(bx, by, pictures.card(w, h, cell, COLORS, item, False, first, last)) for bx, by, w, h, item, first, last in buttons]
    w, h, edge = width * cw, height * ch, 18
    return (f'<rect x="{x - edge}" y="{y - edge}" width="{w + 2 * edge}" height="{h + 2 * edge}" rx="54" fill="#0d0e0f"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="38" fill="{COLORS["background"]}"/>'
            + "".join(p.replace("<svg ", f'<svg x="{x + (c - 1) * cw}" y="{y + (r - 1) * ch + 8}" ', 1) for c, r, p in placed))


tablet = screen(93, 123, 102, 42, (20, 32), "Omarchy", "", list(home()))
phone = screen(2254, 123, 44, 42, (19, 32), "Open Neovim in…", "Tap a project",
               [Item("Back", None, icon="back"), *(Item(n, None, "green" if d.startswith("Used") else "blue", d, "folder") for n, d in PROJECTS)])
drawing = ('<svg xmlns="http://www.w3.org/2000/svg" width="3200" height="1600"><defs><linearGradient id="g" x2="1" y2="1">'
           '<stop stop-color="#1d2021"/><stop offset="1" stop-color="#3c3632"/></linearGradient></defs>'
           f'<rect width="3200" height="1600" fill="url(#g)"/>{tablet}{phone}</svg>')
subprocess.run(["rsvg-convert", "-o", sys.argv[1]], input=drawing.encode(), check=True)
