#!/usr/bin/env python3
"""Omarchy controls as large touch buttons, for a Rex session on a tablet or phone.

The buttons are pictures where the app can show them, and text where it can't. They come from ~/.config/omarchy-rex/menu.toml, or from share/menu.toml in
the plugin while that file does not exist. Tap a button, or press its number.
Colors come from the current Omarchy theme.
"""
import fcntl, json, os, re, select, shutil, signal, subprocess, sys, termios, time, tomllib, tty
from pathlib import Path

sys.dont_write_bytecode = True  # Writing in the plugin's folder would reload the bar.
import pictures

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "omarchy-rex/menu.toml"
DEFAULT = Path(__file__).resolve().parent.parent / "share/menu.toml"
KINDS = ("run", "app", "buttons", "list", "state", "agent", "agents", "resume")
HELPER = str(Path(__file__).resolve().parent / "omarchy-rex")

MOUSE = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESCAPE = re.compile(rb"\x1b(\[[0-?]*[ -/]*[@-~]|O.)")
DESKTOP_VARS = ("WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS")


def run(*cmd, read=False):
    """Run a command with the current desktop's variables. Returns (ok, output).

    A Rex server that starts before login lacks them, so they are read each time.
    """
    env = dict(os.environ)
    try:
        shown = subprocess.run(["systemctl", "--user", "show-environment"],
                               capture_output=True, text=True, timeout=5).stdout
        for line in shown.splitlines():
            key, _, value = line.partition("=")
            if key in DESKTOP_VARS:
                env[key] = value
        # Use a pipe only when the output is needed: a program the command leaves
        # running in the background would hold the pipe open and hang the menu.
        r = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE if read else subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, text=True, timeout=30)
        return r.returncode == 0, (r.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        return False, ""


def helper(*args):
    try:
        return json.loads(run(HELPER, *args, read=True)[1])
    except ValueError:
        return {}


def ago(minutes):
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} days ago"


class Item:
    """A button. `end` is what it shows on the right: "on" or "off" for a switch, or an icon."""

    def __init__(self, title, act, color="blue", detail="", icon="", end="", group=""):
        self.title, self.act, self.color, self.detail = clean(title), act, color, clean(detail)
        self.icon, self.end, self.group = icon, end, clean(group)

    @property
    def label(self):
        return f"{self.title}: {self.end.upper()}" if self.end in ("on", "off") else self.title


def arrange(width, height, items, page_of=0):
    """Place the buttons, as large as fits. Returns (buttons, headings, how many fit), or None for the last if all do.

    Buttons are [(x, y, columns, rows, item, first, last)] and headings [(y, rows, name)].
    One column makes a list whose buttons touch. More columns make separate cards.
    `page_of` is how many buttons there are when these are one page of them.
    """
    cols = 1 if width < 62 else 3 if width >= 92 and max(len(items), page_of) > 10 else 2
    top = 4 if height >= 24 else 3
    side = 1 if cols == 1 else 2
    w = (width - 2 * side - 2 * (cols - 1)) // cols
    gap = 0 if cols == 1 else 1
    groups = [[items[0]]]
    for item in items[1:]:
        if item.group == groups[-1][0].group:
            groups[-1].append(item)
        else:
            groups.append([item])
    named = any(g[0].group for g in groups)
    # From roomy to tight: button height, rows for a heading, and empty rows after a group.
    sizes = [(7, 2, 1), (6, 2, 1), (5, 2, 1), (4, 1, 1), (3, 1, 0), (3, 0, 0)] if cols > 1 else \
            [(4, 2, 1), (4, 1, 0), (3, 1, 0), (3, 0, 0)]
    for h, head, after in sizes:
        buttons, headings, y = [], [], top
        for g in groups if named and head else [items]:
            if g[0].group and head:
                headings.append((y, head, g[0].group))
                y += head
            for i, item in enumerate(g):
                buttons.append((1 + side + i % cols * (w + 2), y + i // cols * (h + gap), w, h, item,
                                cols > 1 or i == 0, cols > 1 or i == len(g) - 1))
            y += -(-len(g) // cols) * (h + gap) + after
        if max(b[1] + b[3] for b in buttons) - 1 <= height:
            return buttons, headings, None
    room = height - top + 1
    fit = (room + gap) // (3 + gap) * cols
    if fit >= 3:  # Room for Back, one button and More.
        return buttons, headings, fit
    # A phone on its side with the keyboard open: thin buttons that touch.
    return [(1 + side + i % cols * (w + 2), top + i // cols * 2, w, 2, item, True, True)
            for i, item in enumerate(items)], [], max(1, room // 2) * cols


def clean(text):
    """Text for the screen: command output must not carry escape codes."""
    return "".join(c for c in str(text) if c.isprintable())


def check(button, where):
    """Raise ValueError with a readable reason when a button can't work."""
    if not isinstance(button, dict) or not isinstance(button.get("label"), str):
        raise ValueError(f"{where} has no label")
    name = f'"{clean(button["label"])}"'
    kinds = [k for k in KINDS if k in button]
    if len(kinds) != 1:
        raise ValueError(f"{name} needs exactly one of: {', '.join(KINDS)}")
    needs = {"run": ["run"], "app": ["app"], "list": ["list", "pick"], "state": ["state", "on", "off"]}
    for key in needs.get(kinds[0], []) + (["current"] if "current" in button else []):
        value = button.get(key)
        if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
            raise ValueError(f'{name}: {key} must look like ["program", "argument"]')
    if "projects" in button:
        raise ValueError("projects must come before the first [[button]]")
    if "folder" in button and (not isinstance(button["folder"], str) or not {"app", "agent", "agents"} & {*button}):
        raise ValueError(f'{name}: folder must look like "~/Work/name" or "ask", on a button that opens an app or an agent')
    for key in ("group", "icon", "detail"):
        if not isinstance(button.get(key, ""), str):
            raise ValueError(f'{name}: {key} must look like "text"')
    if len(button.get("icon", "")) > 1 and button["icon"] not in pictures.ICONS:
        raise ValueError(f"{name}: icon must be one character, or one of: {', '.join(pictures.ICONS)}")
    if "agent" in button and not isinstance(button["agent"], str):
        raise ValueError(f'{name}: agent must be "default", "each" or an agent such as "omp"')
    if button.get("color", "blue") not in pictures.COLORS:
        raise ValueError(f"{name}: color must be one of: {', '.join(pictures.COLORS)}")
    if kinds[0] == "buttons":
        if not isinstance(button["buttons"], list) or not button["buttons"]:
            raise ValueError(f"{name}: buttons must be a list of buttons")
        for i, child in enumerate(button["buttons"]):
            check(child, f"button {i + 1} in {name}")


def read_config(path):
    with open(path, "rb") as f:
        config = tomllib.load(f)
    buttons = config.get("button")
    if not isinstance(buttons, list) or not buttons:
        raise ValueError("there is no [[button]]")
    for i, button in enumerate(buttons):
        check(button, f"button {i + 1}")
    projects = config.get("projects", ["~/Work"])
    if not isinstance(projects, list) or not projects or not all(isinstance(p, str) for p in projects):
        raise ValueError('projects must look like ["~/Work"]')
    if not isinstance(config.get("pictures", True), bool):
        raise ValueError("pictures must be true or false")
    return str(config.get("title", "Omarchy")), buttons, projects, config.get("pictures", True)


def is_on(output):
    try:
        value = json.loads(output)
        if isinstance(value, dict):
            return value.get("enabled") is True
    except ValueError:
        pass
    return output.strip().lower() in ("on", "true", "yes", "1", "enabled")


def has_agent(button):
    return "agent" in button or any(has_agent(b) for b in button.get("buttons", []))


def once(button):
    """This plugin doesn't start again after a restart what needed a confirmation. Rex's own restore still may."""
    return ["--once"] if "confirm" in button else []


class Menu:
    def __init__(self):
        self.note = ""
        self.page = 0
        self.pictures = pictures.Pictures()
        self.colors, self.look = pictures.theme(), None
        self.pressed = None
        self.boxes = []
        self.stamp = None
        self.config = None
        self.lock = hold_lock()  # Held until exit, or until another menu takes over.
        self.handoff = None
        self.reload()
        self.screen = self.home

    def reload(self):
        """Read the config and the theme again if they changed. Returns True when one did."""
        colors = pictures.theme()
        changed, self.colors = colors != self.colors, colors
        path = CONFIG if CONFIG.exists() else DEFAULT
        try:
            stat = path.stat()
            stamp = (str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except OSError:
            stamp = None
        if stamp == self.stamp and self.config:
            return changed
        self.stamp = stamp
        try:
            self.config = read_config(path)
            self.note = ""
        except (OSError, ValueError) as e:  # TOMLDecodeError is a ValueError
            self.note = f"menu.toml: {clean(e)}"
            if not self.config:
                self.config = read_config(DEFAULT)
        self.screen, self.page = self.home, 0
        return True

    # Each screen returns (title, [Item]).
    def home(self):
        title, buttons = self.config[:2]
        self.agents = helper("agent-list").get("agents", []) if any(has_agent(b) for b in buttons) else []
        items = self.usable(buttons, self.home)
        return title, items or [Item("Nothing to show", self.say("None of the apps on these buttons are installed"), icon="warning")]

    def usable(self, buttons, parent):
        """One button for each agent if it says so, and none for an app that is not installed."""
        items = []
        for b in buttons:
            if b.get("agent") == "each":
                items += [self.item({**b, "agent": a["id"]}, parent) for a in self.agents]
            elif "app" not in b or shutil.which(b["app"][0]):
                items.append(self.item(b, parent))
        return items

    def back(self, parent):
        return Item("Back", lambda: self.go(parent), icon="back")

    def item(self, b, parent):
        label = b["label"]

        def make(act, title=label, detail="", icon="", end=""):
            return Item(title, act, b.get("color", "blue"), b.get("detail") or detail, b.get("icon") or icon, end, b.get("group", ""))
        if "resume" in b:
            return make(lambda: self.go(self.conversations(b, parent)), icon="history", end="next")
        if "agent" in b or "agents" in b:
            return self.agent_item(b, parent, make)
        if "app" in b:
            def start(folder="", name="", back=parent):
                return self.confirmed(b, lambda: self.opened(helper("app-start", *once(b), label, folder, *b["app"]), self.home),
                                      back, f"Open {label} in {name}?" if name else f"Open {label}?", "Open it")
            if b.get("folder") == "ask":
                return make(self.ask_project(f"Open {label} in…", parent, start), detail="Open in a project", icon="terminal", end="next")
            return make(start(b.get("folder", "")), icon="terminal", end="next")
        if "buttons" in b:
            def page():
                return label, [self.back(parent)] + self.usable(b["buttons"], page)
            return make(self.confirmed(b, lambda: self.go(page), parent, f"Open {label}?", "Open it"), end="next")
        if "list" in b:
            now = run(*b["current"], read=True)[1] if "current" in b else ""

            def choices():
                now = run(*b["current"], read=True)[1] if "current" in b else ""
                lines = [n for n in run(*b["list"], read=True)[1].splitlines() if n.strip()]
                return label, [self.back(parent)] + [
                    Item(n, self.action([a.replace("{}", n) for a in b["pick"]], b, choices),
                         "green" if n == now else b.get("color", "blue"), end="check" if n == now else "") for n in lines]
            return make(lambda: self.go(choices), detail=now, end="next")
        if "state" in b:
            on = is_on(run(*b["state"], read=True)[1])
            return make(self.action(b["off"] if on else b["on"], b, parent), end="on" if on else "off")
        return make(self.action(b["run"], b, parent))

    def agent_item(self, b, parent, make):
        def others():
            return b["label"], [self.back(parent)] + [
                Item(a["name"], self.start_agent(a, others, b), detail=self.agent_detail(a, b), icon="robot", end="next")
                for a in helper("agent-list").get("agents", [])]
        if "agent" in b:
            one = [a for a in self.agents if a["id"] == b["agent"] or (b["agent"] == "default" and a["default"])]
            if one:
                return make(self.start_agent(one[0], parent, b), b["label"].replace("{agent}", one[0]["name"]),
                            self.agent_detail(one[0], b), "robot", "next")
            if b["agent"] != "default":
                return make(self.say(f"{b['agent']} is not installed"), b["label"].replace("{agent}", b["agent"]), "Not installed", "robot")
            return make(lambda: self.go(others), b["label"].replace("{agent}", "agent"), "", "robot", "next")
        return make(lambda: self.go(others), icon="robot", end="next")

    @staticmethod
    def agent_detail(agent, b):
        if not agent["asks"]:
            return "May act without asking"
        return f"Start in {b['folder']}" if b.get("folder", "ask") != "ask" else "Start in a project"

    def say(self, text):
        def act():
            self.note = text
        return act

    def start_agent(self, agent, parent, b):
        """Ask which project to start in, unless the button already says so."""
        folder = b.get("folder")

        def start(folder, name, back):
            return self.confirmed(b, lambda: self.opened(helper("agent-start", *once(b), agent["id"], folder), self.home), back,
                                  f"Start {agent['name']} in {name}?", "Start it",
                                  "" if agent["asks"] else "It may act without asking you first.")

        return start(folder, folder, parent) if folder and folder != "ask" else \
            self.ask_project(f"Start {agent['name']} in…", parent, start)

    def ask_project(self, title, parent, start):
        """Open a page with projects. `start` gets the folder, its name and this page, and returns what a tap does."""
        def pick():
            return title, [self.back(parent)] + [
                Item(p["name"], start(p["folder"], p["name"], pick), "blue" if p["minutes"] is None else "green",
                     p["place"] if p["minutes"] is None else f"Used {ago(p['minutes'])}", "folder")
                for p in helper("project-list", *self.config[2]).get("projects", [])]

        def show():
            self.go(pick)
            self.note = "Tap a project"
        return show

    def opened(self, result, parent):
        """Hand this tab over to an app or agent, or say where the conversation is open already."""
        if "run" in result:
            self.lock.close()  # The new menu needs it.
            moved = helper("menu-beside", result["name"])
            if "error" not in moved:
                self.handoff = [result["folder"], result["name"], *result["run"]]
                return
            self.lock = hold_lock()
            result = moved
        self.go(parent)
        if result.get("open"):
            self.note = f"Already open. Go to {result['open']}."
        elif "open" not in result:
            self.note = result.get("error", "It did not open")

    def conversations(self, b, parent):
        def page():
            found = helper("conversation-list").get("conversations", [])
            if not found:
                self.note = "No conversations yet"
            return b["label"], [self.back(parent)] + [
                Item(c["title"], self.resume(c, page, b), b.get("color", "blue"), f"{c['name']} · {c['folder']} · {ago(c['minutes'])}", "robot")
                for c in found]
        return page

    def resume(self, c, parent, b):
        def act(*anyway):
            result = helper("agent-resume", *once(b), c["agent"], c["id"], *anyway)
            if result.get("elsewhere"):
                self.go(ask)
                self.note = "It is open in another window. Close it there first."
            else:
                self.opened(result, self.home)

        def ask():
            return c["title"], [self.back(parent), Item("Open it here anyway", lambda: act("--anyway"), "red", icon="warning")]
        return self.confirmed(b, act, parent, c["title"], "Open it")

    def action(self, command, b, parent):
        def act():
            ok, _ = run(*command)
            self.go(parent, keep_page=True)
            self.note = b.get("done", "Done") if ok else f"{b['label']} failed"
        return self.confirmed(b, act, parent, b["label"] + "?", b["label"])

    def confirmed(self, b, act, parent, title, label, warning=""):
        """What a tap does: `act`, or first a page that asks, if the button has `confirm` or there is a warning.

        Everything a button can start goes through here, so that `confirm` works on all of them.
        Having the key is what counts: without a text of its own, the page asks in general words.
        """
        if "confirm" not in b and not warning:
            return act
        text = b.get("confirm")
        text = text if isinstance(text, str) and text.strip() else ""
        note = text or warning or "Are you sure?"

        def ask():
            return title, [self.back(parent), Item(label, act, "red" if warning else b.get("color", "blue"),
                                                     warning if text else "", b.get("icon") or "play")]

        def show():
            self.go(ask)
            self.note = note
        return show

    def go(self, screen, keep_page=False):
        self.screen, self.note = screen, ""
        self.page = self.page if keep_page else 0

    def turn(self, step):
        self.page += step

    def load(self):
        self.title, self.items = self.screen()

    def visible(self, width, height):
        """The buttons on this page, and the headings between them."""
        buttons, headings, fit = arrange(width, height, self.items)
        if fit is None:
            self.page = 0
            return buttons, headings
        # Too many to fit: keep Back on every page and end with More, which wraps.
        back = [i for i in self.items[:1] if i.icon == "back"]
        rest = self.items[len(back):]
        size = max(1, fit - 1 - len(back))
        pages = -(-len(rest) // size)
        self.page %= pages
        shown = back + rest[self.page * size:(self.page + 1) * size]
        for item in shown:  # Without headings, a page always has room for as many as counted.
            item.group = ""
        shown.append(Item("More", lambda: self.turn(1), detail=f"Page {self.page + 1} of {pages}", icon="more"))
        return arrange(width, height, shown, len(self.items))[:2]

    def draw(self):
        width, height = os.get_terminal_size()
        colors, cell = self.colors, pictures.cell_size()
        buttons, headings = self.visible(width, height)
        title, note = clean(self.title), clean(self.note)

        def ink(front, back):
            return "\x1b[0;38;2;{};{};{};48;2;{};{};{}m".format(*(int(c[i:i + 2], 16) for c in (front, back) for i in (1, 3, 5)))
        plain, dim = ink(colors["foreground"], colors["background"]), ink(colors["dim"], colors["background"])
        out = ["\x1b[?2026h", f"\x1b]11;{colors['background']}\x07", plain, "\x1b[2J"]
        if self.look != (width, height, cell):  # A new size is often a new device, which has no pictures yet.
            self.look = (width, height, cell)
            out.append(self.pictures.forget())
        top = 3 if height >= 24 else 2
        out.append(f"\x1b[1;3H{plain}\x1b[1m{title[:width - 4]}\x1b[2;3H{dim}{(note or 'Tap a button')[:width - 4]}")
        side = buttons[0][0]  # Text lines up with the buttons.
        wide = width - 2 * side + 2
        images = [(side, 1, wide, top, pictures.words(wide, top, cell, colors, title, note, 1.7 if top == 3 else 1.2))]
        for y, rows, name in headings:
            out.append(f"\x1b[{y};3H{dim}{name[:width - 4]}")
            images.append((side, y, wide, rows, pictures.words(wide, rows, cell, colors, name, size=min(1.05, .75 * rows), dim=True)))
        self.boxes = []
        for i, (x, y, w, h, item, first, last) in enumerate(buttons):
            self.boxes.append((x, y, w, h, item.act))
            tint = colors[item.color]
            style = ink(tint, colors["background"]) if i == self.pressed else ink(colors["background"], tint)
            # In a list, the text version leaves a row empty, so that the buttons don't run together.
            tall = h if first and last else h - 1
            middle = (tall - 1) // 2
            for r in range(tall):
                line = item.label if r == middle else item.detail if r == middle + 1 else ""
                line = line if len(line) <= w - 6 else line[:w - 7] + "…"
                mark = {"next": "›", "check": "✓"}.get(item.end, "") if r == middle else ""
                out.append(f"\x1b[{y + r};{x}H{style}\x1b[{1 if r == middle else 22}m  {line.ljust(w - 5)}{mark:<3}")
            images.append((x, y, w, h, pictures.card(w, h, cell, colors, item, i == self.pressed, first, last)))
        if self.config[3]:
            out.append(self.pictures.show(images))
        out.append("\x1b[?2026l")
        sys.stdout.write("".join(out))
        sys.stdout.flush()

    def hit(self, x, y):
        for i, (bx, by, w, h, _) in enumerate(self.boxes):
            if bx <= x < bx + w and by <= y < by + h:
                return i
        return None

    def activate(self, i):
        handler = self.boxes[i][4]
        self.note, self.pressed = "Working…", i
        self.draw()
        self.note = ""
        handler()
        self.pressed = None
        if self.handoff:
            return
        self.colors = pictures.theme()  # A button may have changed it.
        self.load()
        termios.tcflush(sys.stdin, termios.TCIFLUSH)  # drop taps made while busy
        self.draw()

    def feed(self, data):
        """Handle one read of input. Returns False to quit."""
        while data:
            m = MOUSE.match(data)
            if m:
                data = data[m.end():]
                button, x, y = (int(v) for v in m.groups()[:3])
                if button != 0:
                    continue
                at = self.hit(x, y)
                if m.group(4) == b"M":
                    self.pressed = at
                    self.draw()
                else:
                    start, self.pressed = self.pressed, None
                    if at is not None and at == start:
                        self.activate(at)
                        return True
                    self.draw()
                continue
            e = ESCAPE.match(data)
            if e:
                data = data[e.end():]
                continue
            c, data = data[:1], data[1:]
            if c == b"\x03":
                return False
            if c.isdigit() and 0 < int(c) <= len(self.boxes):
                self.activate(int(c) - 1)
                return True
        return True


def hold_lock():
    """Mark the menu as running, so that a second one is not started."""
    path = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "omarchy-rex-menu.lock"
    lock = open(os.environ.get("OMARCHY_REX_LOCK") or path, "w")
    for _ in range(20):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:  # The bar is checking it, or another copy holds it.
            time.sleep(0.05)
    os.set_inheritable(lock.fileno(), False)
    return lock


MANIFEST = Path(__file__).resolve().parent.parent / "manifest.json"
UPDATED = 75  # Tells bin/omarchy-menu to start the new version.


def manifest():
    try:
        return MANIFEST.read_bytes()
    except OSError:
        return None  # Removed, or setup is just putting a new version in place.


def main():
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    wake_r, wake_w = os.pipe()
    os.set_blocking(wake_w, False)
    signal.set_wakeup_fd(wake_w)
    signal.signal(signal.SIGWINCH, lambda *_: None)
    menu = Menu()
    version, gone, status = manifest(), 0, 0
    try:
        tty.setraw(fd)
        sys.stdout.write("\x1b]2;Omarchy menu\x07\x1b[?1049h\x1b[?25l\x1b[?1000h\x1b[?1006h")
        menu.load()
        menu.draw()
        while True:
            ready, _, _ = select.select([fd, wake_r], [], [], 2)
            now = manifest()
            gone = 0 if now else gone + 1 if not ready else gone
            if now and now != version:
                status = UPDATED
                break
            if gone > 1:
                break
            if menu.reload():
                menu.load()
                menu.draw()
            if wake_r in ready:
                os.read(wake_r, 64)
                menu.look = None
                menu.draw()
            if fd in ready:
                data = os.read(fd, 1024)
                if not data or not menu.feed(data) or menu.handoff:
                    break
    finally:
        sys.stdout.write(menu.pictures.forget() + "\x1b]111\x07\x1b[0m\x1b[?1006l\x1b[?1000l\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
    if menu.handoff and "OMARCHY_MENU_HANDOFF" in os.environ:
        Path(os.environ["OMARCHY_MENU_HANDOFF"]).write_text("\0".join(menu.handoff) + "\0")
    return status


if __name__ == "__main__":
    sys.exit(main())
