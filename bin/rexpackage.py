"""Install Rex from its makers' own package source for Arch, the way their page explains.

It does what the Arch part of https://pkgs.superlogical.com/rex/install.sh does on Omarchy, but
runs no downloaded script. It downloads only the public signing key, and uses that
only if it is the key named here. From then on pacman checks the signature on the list
of packages and on each package, and `omarchy update` keeps Rex up to date.
"""
import re, subprocess, tempfile
from pathlib import Path

SOURCE = "https://pkgs.superlogical.com/rex"
KEY = "E28636AC71905C6DDE40C1EDFAA6B80F641307A7"  # Superlogical Package Signing
ETC = Path("/etc")
INCLUDE = "Include = /etc/pacman.d/rex.conf"
SOURCE_FILE = f"""[rex]
SigLevel = Required DatabaseRequired
Server = {SOURCE}/arch/stable/$arch
"""


class Failed(Exception):
    """A problem to show to the person, in words."""


def included():
    """Does pacman use Rex's package source? Omarchy's pacman refresh takes the line out."""
    return bool(re.search(r"^\s*Include\s*=\s*/etc/pacman\.d/rex\.conf\s*$", (ETC / "pacman.conf").read_text(), re.M))


def dropped():
    try:
        return (ETC / "pacman.d/rex.conf").exists() and not included()
    except OSError:
        return False


def step(what, *cmd, **options):
    print(f"\n→ {what}", flush=True)
    if subprocess.run(cmd, **options).returncode:
        raise Failed(f"This step failed: {what}")


def output(*cmd):
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
    except OSError:
        return ""


def signing_key(folder):
    """Download the key and keep only the one that is expected. Returns the file with it."""
    downloaded, wanted, home = folder / "downloaded.asc", folder / "rex.gpg", folder / "gnupg"
    step("Downloading Rex's signing key", "curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https", "--max-time", "60",
         "--max-filesize", "1000000", "-o", str(downloaded), f"{SOURCE}/keys/rex.asc")
    home.mkdir(mode=0o700)
    (home / "common.conf").touch()  # Without it, gpg starts a service that stays behind.
    gpg = ["gpg", "--homedir", str(home), "--batch", "--quiet"]
    subprocess.run([*gpg, "--import", str(downloaded)], capture_output=True)
    fields = [line.split(":") for line in output(*gpg, "--with-colons", "--list-keys", KEY).splitlines()]
    primary = next((i for i, f in enumerate(fields) if f[0] == "pub"), None)
    if primary is None or fields[primary][1] in ("r", "e", "d", "i") or \
            next((f[9] for f in fields[primary:] if f[0] == "fpr"), "") != KEY:
        raise Failed("The downloaded signing key is not the one this plugin knows, so Rex was not installed")
    if subprocess.run([*gpg, "--output", str(wanted), "--export", KEY], capture_output=True).returncode or not wanted.stat().st_size:
        raise Failed("The signing key could not be read, so Rex was not installed")
    return wanted


def add_source(folder):
    """Make pacman trust the key and use the source. Safe to run again."""
    source, own = folder / "rex.conf", ETC / "pacman.d/rex.conf"
    if not included() and "rex" in output("pacman-conf", "--repo-list").split():
        # A second one with that name would stop pacman from working at all.
        raise Failed("pacman already has a package source called rex, so it was left alone")
    if own.exists():  # Another release channel is the person's own choice, so it stays.
        text = [line.strip() for line in own.read_text().splitlines() if line.strip() and not line.strip().startswith("#")]
        if len(text) != 3 or text[:2] != SOURCE_FILE.splitlines()[:2] or \
                not re.fullmatch(re.escape(f"Server = {SOURCE}/arch/") + r"(stable|preview|snapshot)/\$arch", text[2]):
            raise Failed(f"{own} is not as Rex's installer writes it, so it was left alone")
    key = signing_key(folder)
    step("Letting pacman trust that key", "sudo", "pacman-key", "--init")
    for args in (("--add", str(key)), ("--lsign-key", KEY)):
        if subprocess.run(["sudo", "pacman-key", *args]).returncode:
            raise Failed("pacman did not accept the signing key")
    if not own.exists():
        source.write_text(SOURCE_FILE)
        step("Adding Rex's package source", "sudo", "install", "-m", "0644", str(source), str(own))
    if not included():
        # On a line of its own, also when the file doesn't end with a new line.
        end = "" if (ETC / "pacman.conf").read_text().endswith("\n") else "\n"
        step("Letting pacman use that source", "sudo", "tee", "-a", str(ETC / "pacman.conf"),
             input=f"{end}{INCLUDE}\n", text=True, stdout=subprocess.DEVNULL)
    # Only Rex's own list is refreshed. Refreshing the others without upgrading the
    # system would mix old and new packages, and Omarchy blocks upgrading it this way.
    options, keep = [], False
    for line in output("pacman-conf").splitlines():
        keep = line == "[options]" if line.startswith("[") else keep
        options += [line] if keep else []
    if not options:
        raise Failed("pacman's settings could not be read")
    only_rex = folder / "pacman.conf"
    only_rex.write_text("\n".join([*options, INCLUDE]) + "\n")
    step("Reading the list of Rex packages", "sudo", "pacman", "-Syy", "--config", str(only_rex))


def install():
    with tempfile.TemporaryDirectory(prefix="omarchy-rex-") as folder:
        add_source(Path(folder))
    # The package that keeps the key up to date, once Rex's makers publish it here.
    keyring = ["rex-keyring"] if re.search(r"^rex rex-keyring ", output("pacman", "-Sl", "rex"), re.M) else []
    step("Installing Rex", "sudo", "pacman", "-S", "--needed", "--noconfirm", "rex/rex", *keyring)


def repair():
    """Put the source back. Rex itself stays as it is until the next `omarchy update`."""
    with tempfile.TemporaryDirectory(prefix="omarchy-rex-") as folder:
        add_source(Path(folder))
