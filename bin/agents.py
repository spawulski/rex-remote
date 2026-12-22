"""Coding agents: how to start each one so that it asks first, and what to go back to.

Omarchy's own launcher starts agents in modes that approve their own actions. That
suits a person at the keyboard more than a tap on a phone, so this has its own
commands. Omarchy still decides which agent is the default and what is installed.
"""
import json, os, re, subprocess
from pathlib import Path

# tab:    A shorter name for the tab, where there is little room.
# asks:   True when `start` makes the agent ask before it changes files or runs
#         commands. The menu warns before it starts one that doesn't.
# An agent runs as the tab's own program, without a wrapper: Rex brings Claude Code back
# after a restart by itself, but not when another program runs it. omp_rule, below, is
# what lets it do the same for OMP.
AGENTS = {
    "claude": {"name": "Claude Code", "tab": "Claude", "asks": True, "start": ["claude", "--permission-mode", "manual"]},
    # OMP approves everything unless it is told otherwise.
    "omp": {"name": "Oh My Pi", "tab": "OMP", "asks": True, "start": ["omp", "--approval-mode", "always-ask"]},
    # Read-only means that Codex has to ask before it edits a file.
    "codex": {"name": "Codex", "asks": True,
              "start": ["codex", "--sandbox", "read-only", "--ask-for-approval", "on-request"]},
    "pi": {"name": "Pi", "start": ["pi"]},
    "opencode": {"name": "OpenCode", "start": ["opencode"]},
    "agy": {"name": "Antigravity", "start": ["agy"]},
    "kilo": {"name": "Kilo", "start": ["kilo"]},
    "local": {"name": "Local model", "start": ["omarchy-agent", "--inline", "--agent", "local"]},
    "ori": {"name": "Ori", "start": ["ori", "code"]},
    "grok": {"name": "Grok", "start": ["grok"]},
    "copilot": {"name": "GitHub Copilot", "start": ["copilot"]},
    "crush": {"name": "Crush", "start": ["crush"]},
    "hermes": {"name": "Hermes", "start": ["hermes"]},
    "openclaw": {"name": "OpenClaw", "start": ["omarchy-launch-openclaw", "--tui"]},
    "cursor-agent": {"name": "Cursor CLI", "start": ["cursor-agent"]},
    "muse": {"name": "Muse Code", "start": ["muse"]},
    "kimi": {"name": "Kimi", "start": ["kimi"]},
    "qwen": {"name": "Qwen Code", "start": ["qwen"]},
    "mcode": {"name": "MiniMax Code", "start": ["mcode"]},
    "freebuff": {"name": "Freebuff", "start": ["freebuff"]},
    "devin": {"name": "Devin CLI", "start": ["devin"]},
    "amp": {"name": "Amp", "start": ["amp"]},
}
# The agents that `rex skill setup --agent` accepts.
REX_SETUP = ("claude", "codex", "opencode", "pi")


def quiet(*cmd):
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(cmd, 1, "", "")


def default():
    agent = quiet("omarchy-default-agent").stdout.strip()
    return agent if agent in AGENTS else ""


def installed(agent):
    if agent == "local":  # Omarchy always answers yes; list it only when chosen.
        return default() == "local"
    return quiet("omarchy-default-agent", "--installed", agent).returncode == 0


def found():
    """Installed agents, the default one first."""
    first = default()
    ids = [a for a in AGENTS if installed(a)]
    ids.sort(key=lambda a: a != first)
    return [{"id": a, "name": AGENTS[a]["name"], "default": a == first, "asks": AGENTS[a].get("asks", False)} for a in ids]


# --- Conversations to go back to ----------------------------------------------------

def clean(text, limit=80):
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:limit]


def lines(path, start=0, size=512 * 1024):
    """JSON lines from a part of a file. Conversations can be large, so never all of it."""
    with open(path, "rb") as f:
        f.seek(max(0, start))
        for line in f.read(size).split(b"\n"):
            try:
                value = json.loads(line)
            except ValueError:
                continue  # The part starts or ends in the middle of a line.
            if isinstance(value, dict):
                yield value


def newest(paths, count):
    dated = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size:
            dated.append((stat.st_mtime, stat.st_size, path))
    return sorted(dated, key=lambda d: d[0], reverse=True)[:count]


def claude_conversations(count):
    """Conversations somebody typed in a terminal. Those of other programs are left out."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    for when, size, path in newest(home.glob("projects/*/*.jsonl"), count * 4):
        folder = kind = first = title = ""
        for entry in lines(path):
            folder = folder or entry.get("cwd", "")
            kind = kind or entry.get("entrypoint", "")
            if not first and entry.get("type") == "user" and not entry.get("isMeta"):
                content = (entry.get("message") or {}).get("content")
                if isinstance(content, str) and not content.lstrip().startswith("<"):
                    first = content
            if folder and kind and first:
                break
        if kind != "cli":
            continue
        for entry in lines(path, size - 512 * 1024):
            if entry.get("type") in ("ai-title", "custom-title"):
                title = entry.get("customTitle") or entry.get("aiTitle") or title
        if title or first:
            yield {"agent": "claude", "id": path.stem, "dir": folder, "title": clean(title or first), "when": when}


def omp_conversations(count):
    home = Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".omp/agent")
    for when, _, path in newest(home.glob("sessions/*/*.jsonl"), count * 2):
        title = first = ""
        head = {}
        for entry in lines(path):
            if entry.get("type") == "title":
                title = entry.get("title", "")
            elif entry.get("type") == "session":
                head = entry
            elif entry.get("type") == "message" and (entry.get("message") or {}).get("role") == "user":
                content = entry["message"].get("content")
                if isinstance(content, list):
                    content = next((c.get("text") for c in content if isinstance(c, dict) and c.get("text")), "")
                first = content
                break
        if head.get("id") and (title or first):
            yield {"agent": "omp", "id": head["id"], "dir": head.get("cwd", ""), "title": clean(title or first), "when": when}


SOURCES = {"claude": claude_conversations, "omp": omp_conversations}
RESUME = {"claude": ["--resume"], "omp": ["--resume"]}
CONVERSATION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def conversations(count=12):
    """The most recent conversations of the agents installed here, newest first."""
    found_ = []
    for agent, source in SOURCES.items():
        if installed(agent):
            found_ += [c for c in source(count) if CONVERSATION_ID.fullmatch(c["id"]) and os.path.isdir(c["dir"])]
    found_.sort(key=lambda c: c["when"], reverse=True)
    return found_[:count]


def projects(roots, used):
    """Folders to start an agent in: the ones used last, then the rest of what is in `roots`.

    `used` maps a folder to when the menu last started an agent there. The agents' own
    conversations add the folders that were used without the menu.
    """
    roots = [os.path.normpath(os.path.expanduser(r)) for r in roots]
    when = {}
    for folder, at in [*used.items(), *((c["dir"], c["when"]) for c in conversations(50))]:
        if os.path.isdir(folder):
            when[folder] = max(at, when.get(folder, 0))
    listed = []
    for root in roots:
        try:
            listed += sorted((e.path for e in os.scandir(root) if e.is_dir() and not e.name.startswith(".")), key=str.lower)[:200]
        except OSError:
            continue
        listed.append(root)
    order = sorted(when, key=when.get, reverse=True)[:20]
    return [{"folder": f, "name": tilde(f) if f in roots else project_name(f), "place": "All projects" if f in roots else tilde(os.path.dirname(f)),
             "used": when.get(f)} for f in dict.fromkeys(order + listed)]


def tilde(path):
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def project_name(folder):
    return "~" if folder == str(Path.home()) else clean(os.path.basename(folder)) or folder


def resume_command(agent, conversation):
    return AGENTS[agent]["start"] + RESUME[agent] + [conversation]


# OMP's flags that come back after a restart, and those that don't. With any other flag,
# such as one for running it in a script, Rex leaves it closed. --auto-approve does not
# come back, because nobody may be watching then.
OMP_KEEP = ("--approval-mode", "--model", "--smol", "--slow", "--plan", "--thinking", "--add-dir")
OMP_DROP = {"--resume": 1, "-r": 1, "--restore": 1, "--session-id": 1, "--continue": 0, "-c": 0, "--auto-approve": 0}


def omp_rule(program, start, end):
    """What lets Rex reopen OMP, which reports `omp --restore FILE` to the terminal."""
    home = Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".omp/agent")
    text = lambda value: json.dumps(str(value), ensure_ascii=False)  # noqa: E731
    flags = [f'    ["{f}"] = {{ "keep", values = 1 }},' for f in OMP_KEEP] + \
        [f'    ["{f}"] = ' + ('{ "drop", values = "optional" },' if values else '"drop",') for f, values in OMP_DROP.items()]
    return "\n".join([start, "-- Rex may reopen Oh My Pi conversations after a restart.",
                      'rex.set("resume.trust.omp", {',
                      f'  command = {{ {text(program)}, "--restore", rex.match.under({text(home / "sessions")}) }},',
                      "  flags = {", *flags, "  },", '  env = { PI_CODING_AGENT_DIR = "keep" },', "})", end, ""])


# --- Is a conversation open right now? ------------------------------------------------

def environment(pid):
    try:
        return dict(v.split("=", 1) for v in Path(f"/proc/{pid}/environ").read_bytes().decode(errors="replace").split("\0")
                    if "=" in v)
    except OSError:
        return {}


def holders(agent, conversation):
    """Processes that have the conversation open."""
    pids = []
    if agent == "claude":
        home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        for path in home.glob("sessions/*.json"):
            try:
                entry = json.loads(path.read_text())
                started = Path(f"/proc/{entry['pid']}/stat").read_text().rsplit(")", 1)[1].split()[19]
                if entry.get("sessionId") == conversation and str(entry.get("procStart", started)) == started:
                    pids.append(entry["pid"])
            except (OSError, ValueError, KeyError, IndexError):
                continue  # That process is gone.
    elif agent == "omp":
        for proc in Path("/proc").glob("[0-9]*"):
            try:
                if (proc / "comm").read_text().strip() != "omp":
                    continue
                if any(conversation in os.readlink(fd) for fd in (proc / "fd").iterdir()):
                    pids.append(int(proc.name))
            except OSError:
                continue
    return pids
