"""Buttons as pictures, shown with the Kitty graphics protocol.

A terminal can only draw its own font in its own size. A picture can have smooth corners
and larger text. The menu draws its text buttons first and puts each picture on top, so
an app that can't show pictures still shows buttons that work.
"""
import base64, fcntl, os, shutil, struct, subprocess, sys, termios, tomllib, unicodedata
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

THEME = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "omarchy/current/theme/colors.toml"
COLORS = ("red", "green", "yellow", "blue", "magenta", "cyan")
# For a computer without Omarchy's theme file.
PLAIN = {"background": "#1e1e2e", "foreground": "#cdd6f4", "red": "#f38ba8", "green": "#a6e3a1", "yellow": "#f9e2af",
         "blue": "#89b4fa", "magenta": "#f5c2e7", "cyan": "#94e2d5"}
FONT = "Adwaita Sans, Inter, Noto Sans, sans-serif"
ICON_FONT = "JetBrainsMono Nerd Font, JetBrainsMono NF, Symbols Nerd Font"
ICONS = {"robot": 0xF06A9, "history": 0xF02DA, "palette": 0xF03D8, "coffee": 0xF0176, "lock": 0xF033E, "bell": 0xF009A,
         "folder": 0xF024B, "back": 0xF0141, "next": 0xF0142, "more": 0xF01D8, "power": 0xF0425, "volume": 0xF057E,
         "music": 0xF075A, "camera": 0xF0100, "home": 0xF02DC, "star": 0xF04CE, "rocket": 0xF0463, "code": 0xF0169,
         "terminal": 0xF018D, "web": 0xF059F, "moon": 0xF0594, "sun": 0xF0599, "play": 0xF040A, "refresh": 0xF0450,
         "activity": 0xF0430, "git": 0xF062C, "neovim": 0xE6AE, "check": 0xF012C, "warning": 0xF0026}


def mix(a, b, t):
    pair = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(*pair))


def theme():
    """Colors of the current Omarchy theme."""
    colors = dict(PLAIN)
    try:
        found = tomllib.loads(THEME.read_text())
        colors |= {k: v for k, v in found.items() if k in PLAIN and isinstance(v, str) and len(v) == 7
                   and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])}
    except (OSError, ValueError):
        pass
    back, front = colors["background"], colors["foreground"]
    return colors | {"card": mix(back, front, .09), "dim": mix(back, front, .62), "line": mix(back, front, .2)}


def cell_size():
    """Pixels in one character cell. Small ones are doubled, so that a sharp screen gets a sharp picture."""
    try:
        rows, cols, x, y = struct.unpack("4H", fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\0" * 8))
        w, h = x // cols, y // rows
    except (OSError, ZeroDivisionError):
        w = h = 0
    if not (4 <= w <= 100 and 8 <= h <= 200):
        w, h = 16, 32
    return (w, h) if w >= 14 else (w * 2, h * 2)


def widths(text, size, bold=False):
    """How wide each character is. An estimate, because nothing here can measure it."""
    return [(1.0 if unicodedata.east_asian_width(c) in "WF" else .3 if c in " iljtfr.,:;'|!()[]" else .85 if c in "mwMW@%"
             else .68 if c.isupper() else .57) * size * (1.05 if bold else 1) for c in text]


def fit(text, size, room, bold=False):
    """Cut text that is too wide."""
    each = widths(text, size, bold)
    if sum(each) <= room:
        return text
    used, kept = size * .8, ""
    for c, wide in zip(text, each):
        used += wide
        if used > room:
            break
        kept += c
    return kept.rstrip() + "…"


def text(x, y, size, color, words, weight=400, family=FONT, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size:.1f}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}">{escape(words)}</text>')


def glyph(x, y, size, color, name):
    """An icon with its middle at x, y. The font's icons are wider than the room it gives them."""
    return text(x - .15 * size, y + .345 * size, size, color, chr(ICONS[name]) if name in ICONS else name[:1],
                family=ICON_FONT, anchor="middle")


def svg(w, h, back, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"><rect width="{w}" height="{h}" fill="{back}"/>'
            f'{body}</svg>')


def card(cols, rows, cell, colors, item, pressed=False, first=True, last=True):
    """One button. Buttons in a list touch, so only the first and the last have round corners."""
    cw, ch = cell
    w, h, r = cols * cw, rows * ch, min(1.15 * ch, rows * ch * .3)
    tint = colors[item.color]
    fill, ink, dim, accent = ((tint, colors["background"], colors["background"], colors["background"]) if pressed
                              else (colors["card"], colors["foreground"], colors["dim"], tint))
    top, end = (0 if first else -2 * r), (h if last else h + 2 * r)
    body = f'<rect y="{top:.1f}" width="{w}" height="{end - top:.1f}" rx="{r:.1f}" fill="{fill}"/>'
    side = min(h * .62, 3.4 * ch)
    pad = min((h - side) / 2 + .2 * ch, 1.3 * ch)
    x = pad
    if item.icon:
        body += (f'<rect x="{x:.1f}" y="{(h - side) / 2:.1f}" width="{side:.1f}" height="{side:.1f}" rx="{side * .27:.1f}" '
                 f'fill="{accent}" fill-opacity=".2"/>'
                 + glyph(x + side / 2, h / 2, side * .58, accent, item.icon))
        x += side + .9 * ch
    else:
        x += .4 * ch
    right = w - pad
    if item.end in ("on", "off"):
        tall = min(h * .42, 2.2 * ch)
        wide, on = tall * 1.7, item.end == "on"
        right -= wide
        knob = right + (wide - tall / 2 if on else tall / 2)
        body += (f'<rect x="{right:.1f}" y="{(h - tall) / 2:.1f}" width="{wide:.1f}" height="{tall:.1f}" rx="{tall / 2:.1f}" '
                 f'fill="{(ink if pressed else colors["green"]) if on else colors["line"]}"/>'
                 f'<circle cx="{knob:.1f}" cy="{h / 2:.1f}" r="{tall * .41:.1f}" fill="{fill if pressed else "#ffffff"}"/>')
    elif item.end:
        right -= ch
        body += glyph(right + ch / 2, h / 2, 1.3 * ch, dim, item.end)
    size = min(1.5 * ch, h * .36)
    small, room = size * .7, right - x - .4 * ch
    base = h / 2 + (-.08 * size if item.detail else .36 * size)
    body += text(x, base, size, ink, fit(item.title, size, room, True), 700)
    if item.detail:
        body += text(x, base + small * 1.35, small, dim, fit(item.detail, small, room))
    if not last and not pressed:
        body += f'<rect x="{x:.1f}" y="{h - 1.5}" width="{w - x:.1f}" height="1.5" fill="{colors["line"]}"/>'
    return svg(w, h, colors["background"], body)


def words(cols, rows, cell, colors, title, note="", size=1.0, dim=False):
    """The top of the page, or the name of a group."""
    cw, ch = cell
    w, h, size = cols * cw, rows * ch, size * ch
    y = h / 2 + size * .36
    small, room, body = min(size * .7, ch), w - .8 * ch, ""
    if note:
        note = fit(note, small, w * .6)
        room -= sum(widths(note, small)) + ch
        body = text(w - .4 * ch, y, small, colors["dim"], note, anchor="end")
    size = max(size * .6, min(size, size * room / max(1, sum(widths(title, size, not dim)))))
    body += text(.4 * ch, y, size, colors["dim" if dim else "foreground"], fit(title, size, room, not dim), 400 if dim else 700)
    return svg(w, h, colors["background"], body)


class Pictures:
    """What the terminal has been sent, so that each picture is made and sent once."""

    def __init__(self):
        self.works = bool(shutil.which("rsvg-convert"))
        self.sent = {}
        self.next = 1
        self.pool = ThreadPoolExecutor(8)

    @staticmethod
    def make(source):
        try:
            r = subprocess.run(["rsvg-convert"], input=source.encode(), capture_output=True, timeout=5)
            return r.stdout if r.returncode == 0 else b""
        except (OSError, subprocess.TimeoutExpired):
            return b""

    def forget(self):
        """Send everything again: after a resize, another device may be showing the menu."""
        self.sent = {}
        return "\x1b_Ga=d,d=A,q=2\x1b\\"

    def show(self, placed):
        """Escape codes that replace the pictures on the screen by [(x, y, columns, rows, svg)]."""
        if not self.works:
            return ""
        out = []
        if len(self.sent) > 150:
            out.append(self.forget())
        new = list(dict.fromkeys(p[4] for p in placed if p[4] not in self.sent))
        for source, png in zip(new, self.pool.map(self.make, new)):
            if not png:
                continue
            number, self.next = self.next, self.next + 1
            self.sent[source] = number
            data = base64.b64encode(png).decode()
            parts = [data[i:i + 4096] for i in range(0, len(data), 4096)]
            for i, part in enumerate(parts):
                head = f"a=t,f=100,t=d,i={number},q=2," if i == 0 else ""
                out.append(f"\x1b_G{head}m={int(i < len(parts) - 1)};{part}\x1b\\")
        out.append("\x1b_Ga=d,d=a,q=2\x1b\\")
        for x, y, cols, rows, source in placed:
            if source in self.sent:
                out.append(f"\x1b[{y};{x}H\x1b_Ga=p,i={self.sent[source]},p=1,c={cols},r={rows},z=1,C=1,q=2\x1b\\")
        return "".join(out)
