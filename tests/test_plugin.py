#!/usr/bin/env python3
"""Tests that never touch the Rex server in use.

Pairing and Tailscale run against a made-up `rex`. The menu runs in a real but
separate Rex server with its own socket and folder.
"""
import json, os, shutil, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "bin"))
sys.dont_write_bytecode = True
import agents, menu, pictures, rexpackage

CID = "0a1b2c3d-0000-4000-8000-000000000001"
ID = "nodekey:" + "a" * 64
FAKE = """#!/usr/bin/env python3
import json, os, sys
a = [x for x in sys.argv[1:]]
home = os.environ["FAKE_HOME"]
open(home + "/calls", "a").write(json.dumps(a) + "\\n")
if "server.pairing.open" in a:
    print(json.dumps({"link": "rex://pair?a=SECRET", "pairing": {"state": "on"}}))
elif "server.status" in a or "ls" in a:
    print(open(home + ("/clients" if "ls" in a else "/status")).read())
elif "config" in a:
    print(json.dumps({"path": home + "/init.lua"}))
else:
    print("{}")
"""


FAKE_SYSTEMCTL = """#!/bin/sh
case "$2" in
  is-enabled) echo enabled ;;
  daemon-reload) [ ! -e "$FAKE_HOME/no-reload" ] ;;
  show) echo "ExecStart={ argv[]=/usr/bin/rex server run $(cat "$FAKE_HOME/loaded" 2>/dev/null) ; }" ;;
esac
"""


class Helper(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("rex", FAKE), ("systemctl", FAKE_SYSTEMCTL),
                           ("omarchy-launch-browser", '#!/bin/sh\necho "$@" >> "$FAKE_HOME/opened"\ncat "${1#file://}" > "$FAKE_HOME/page"; stat -c %a "${1#file://}" > "$FAKE_HOME/mode"\n'),
                           ("sleep", "#!/bin/sh\n"),
                           ("setsid", '#!/bin/sh\necho "$@" >> "$FAKE_HOME/arguments"\nexec "$@"\n'),
                           ("xdg-open", "#!/bin/sh\n")):
            (self.dir / name).write_text(text)
            (self.dir / name).chmod(0o755)
        (self.dir / "clients").write_text('{"clients": []}')
        self.status({})
        self.env = {**os.environ, "PATH": f"{self.dir}:{os.environ['PATH']}", "FAKE_HOME": str(self.dir),
                    "XDG_CONFIG_HOME": str(self.dir / "config"), "XDG_STATE_HOME": str(self.dir / "state"),
                    "XDG_RUNTIME_DIR": str(self.dir / "run"), "OMARCHY_REX_LOCK": str(self.dir / "lock")}
        (self.dir / "run").mkdir()
        self.env.pop("OMARCHY_REX_SERVER", None)
        self.dropin = self.dir / "config/systemd/user/rex.service.d/tailscale.conf"

    def status(self, value):
        (self.dir / "status").write_text(json.dumps(value))

    def call(self, *args):
        r = subprocess.run([str(PLUGIN / "bin/omarchy-rex"), *args], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.stderr, "")
        return json.loads(r.stdout)

    def calls(self):
        path = self.dir / "calls"
        return path.read_text() if path.exists() else ""

    def test_status_cleans_names_and_hides_links(self):
        self.status({"tailscale": {"state": "needs_login", "auth_url": "https://login.example/SECRET"},
                     "pairing": {"open_until": "x", "devices": [{"id": ID, "name": "i\x1b[2JPad\n" + "x" * 99}, {"id": "bad"}],
                                 "request": {"device_id": ID, "code": "123456", "name": "New"}}})
        out = self.call("status")
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertEqual(len(out["devices"]), 1)
        self.assertTrue(out["devices"][0]["name"].isprintable() and len(out["devices"][0]["name"]) <= 64)
        self.assertEqual(out["pairing"]["request"], {"id": ID, "name": "New", "code": "123456"})
        self.assertEqual(out["tailscale"]["step"], "login")

    def test_tailscale_steps(self):
        for ts, step in [({"state": "disabled"}, "off"), ({"state": "needs_machine_approval"}, "approve"),
                         ({"state": "disabled", "error": "HTTPS certificates are off for this tailnet."}, "https"),
                         ({"state": "running", "https": {"state": "pending"}}, "wait"),
                         ({"state": "running", "https": {"state": "available"}}, "ready"),
                         ({"state": "running", "allow_tailnet_members": True}, "members"),
                         ({"state": "disabled", "error": "boom"}, "error")]:
            self.status({"tailscale": ts})
            self.assertEqual(self.call("status")["tailscale"]["step"], step)

    def test_pairing_code_is_a_square_and_link_is_not_printed(self):
        out = self.call("pair-start")
        self.assertNotIn("SECRET", json.dumps(out))
        self.assertGreater(len(out["rows"]), 20)
        self.assertEqual({len(r) for r in out["rows"]}, {len(out["rows"])})

    def test_remove_checks_the_id(self):
        self.assertIn("error", self.call("device-remove", "iPad; rm"))
        self.assertNotIn("server.pairing.remove", self.calls())
        self.assertEqual(self.call("device-remove", ID), {})
        self.assertIn("server.pairing.remove", self.calls())

    def test_tailscale_stays_off_after_a_restart(self):
        self.status({"tailscale": {"state": "disabled"}})
        self.call("tailscale-on")
        self.assertIn("--tailscale-hostname", self.dropin.read_text())
        self.assertNotIn("allow-tailnet-members", self.calls())
        self.call("tailscale-off")
        self.assertFalse(self.dropin.exists())

    def test_tailscale_off_says_so_when_a_restart_would_undo_it(self):
        self.status({"tailscale": {"state": "disabled"}})
        self.call("tailscale-on")
        (self.dir / "no-reload").touch()
        self.assertIn("did not reload", self.call("tailscale-off")["error"])
        self.assertFalse(self.dropin.exists())
        self.assertIn("did not reload", self.call("tailscale-off")["error"])  # The file is gone, the problem is not.
        (self.dir / "no-reload").unlink()
        (self.dir / "loaded").write_text("--tailscale --tailscale-hostname x")
        self.assertIn("--tailscale in", self.call("tailscale-off")["error"])
        (self.dir / "loaded").write_text("--log-format text --tailscale-hostname x")
        self.assertEqual(self.call("tailscale-off"), {})
        (self.dir / "no-reload").touch()
        self.assertIn("did not reload", self.call("tailscale-on")["error"])

    def test_sign_in_link_is_not_an_argument_and_goes_to_tailscale(self):
        link = "https://login.tailscale.com/a/SECRET?a=1&b=2"
        self.status({"tailscale": {"state": "needs_login", "auth_url": link}})
        self.assertEqual(self.call("tailscale-login"), {})
        for _ in range(50):
            if (self.dir / "mode").exists() and not list((self.dir / "run").iterdir()):
                break
            time.sleep(0.1)
        self.assertIn(link.replace("&", "&amp;"), (self.dir / "page").read_text())
        self.assertEqual((self.dir / "mode").read_text().strip(), "600")
        self.assertNotIn("SECRET", (self.dir / "opened").read_text() + (self.dir / "arguments").read_text())
        self.assertEqual(list((self.dir / "run").iterdir()), [])
        (self.dir / "opened").unlink()
        for bad in ("http://login.tailscale.com/a/x", "https://login.tailscale.com.evil.example/a/x", "https://login.tailscale.com@evil.example/",
                    "https://evil.example/login.tailscale.com", "https://login.tailscale.com:444/a/x", "javascript:alert(1)", "https://[bad"):
            self.status({"tailscale": {"state": "needs_login", "auth_url": bad}})
            self.assertIn("login.tailscale.com", self.call("tailscale-login")["error"], bad)
        self.assertFalse((self.dir / "opened").exists())
        self.assertEqual(list((self.dir / "run").iterdir()), [])

    def uninstall(self):
        for name, text in (("gum", '#!/bin/sh\ncase "$*" in *"Cut off"*) exit 1 ;; esac\n'), ("omarchy", "#!/bin/sh\n")):
            (self.dir / name).write_text(text)
            (self.dir / name).chmod(0o755)
        return subprocess.run([str(PLUGIN / "bin/omarchy-rex"), "uninstall"], env=self.env, capture_output=True, text=True)

    def test_uninstall_leaves_files_it_did_not_write(self):
        config, state = self.dir / "config/omarchy-rex", self.dir / "state/omarchy-rex"
        for extra in (False, True):
            for folder in (config, state):
                folder.mkdir(parents=True)
                if extra:
                    (folder / "notes.txt").write_text("mine")
            for path in (config / "menu.toml", state / "menu-default.toml"):
                path.write_text(menu.DEFAULT.read_text())
            (state / "menu.json").write_text("{}")
            result = self.uninstall()
            self.assertEqual((result.returncode, result.stderr), (0, ""), result.stderr[-600:])
            for folder in (config, state):
                self.assertEqual([p.name for p in folder.iterdir()] if folder.exists() else None, ["notes.txt"] if extra else None)
        (self.dir / "no-reload").touch()
        result = self.uninstall()
        self.assertEqual(result.returncode, 1)
        self.assertIn("did not reload", result.stdout)

    def test_a_drop_in_somebody_else_wrote_is_kept(self):
        self.dropin.parent.mkdir(parents=True)
        self.dropin.write_text("[Service]\n# mine\n")
        self.assertIn("remove it yourself", self.call("tailscale-off")["error"])
        self.assertTrue(self.dropin.exists())


class Config(unittest.TestCase):
    def read(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".toml") as f:
            f.write(text)
            f.flush()
            return menu.read_config(f.name)

    def test_default_is_valid(self):
        self.assertEqual(len(menu.read_config(menu.DEFAULT)[1]), 12)

    def test_mistakes_are_explained(self):
        for text, reason in [("", "no [[button]]"), ('[[button]]\nrun=["a"]', "no label"),
                             ('[[button]]\nlabel="x"', "exactly one"), ('[[button]]\nlabel="x"\nrun="ls"', "must look like"),
                             ('[[button]]\nlabel="x"\nlist=["ls"]', "pick"), ('[[button]]\nlabel="x"\nrun=["a"]\ncolor="puce"', "color"),
                             ('[[button]]\nlabel="x"\nbuttons=[{label="y"}]', '"y"')]:
            with self.assertRaises(ValueError) as e:
                self.read(text)
            self.assertIn(reason, str(e.exception))

    def test_state(self):
        for text, on in [('{"enabled": true}', True), ('{"enabled": false}', False), ("on", True), ("off", False), ("", False)]:
            self.assertEqual(menu.is_on(text), on)


class Pictures(unittest.TestCase):
    def test_every_button_has_its_place(self):
        for width in (30, 52, 61, 62, 91, 124, 200):
            for height in (8, 10, 13, 24, 33, 83):
                for count in (1, 3, 8, 12, 40):
                    items = [menu.Item(str(i), None, group="ab"[i * 2 // count]) for i in range(count)]
                    items[0].icon = "back"
                    m = menu.Menu.__new__(menu.Menu)
                    m.items, m.page, seen = items, 0, set()
                    for page in range(40):
                        m.page = page
                        used = set()
                        for x, y, w, h, item, *_ in m.visible(width, height)[0]:
                            cells = {(c, r) for c in range(x, x + w) for r in range(y, y + h)}
                            self.assertFalse(used & cells)
                            self.assertTrue(x >= 1 and y >= 3 and x + w - 1 <= width and y + h - 1 <= height, (width, height, count))
                            used |= cells
                            seen.add(item.title)
                    self.assertLessEqual({str(i) for i in range(count)}, seen, (width, height, count))

    def test_text_cannot_become_markup(self):
        item = menu.Item('<image href="file:///etc/passwd"/>&"', None, detail="</text><script>", icon="<")
        source = pictures.card(60, 5, (16, 30), pictures.theme(), item) + pictures.words(60, 3, (16, 30), pictures.theme(), "<b>", "&")
        for bad in ("<image", "<script", "<b>"):
            self.assertNotIn(bad, source)

    @unittest.skipUnless(shutil.which("rsvg-convert"), "needs librsvg")
    def test_a_picture_is_sent_once(self):
        p = pictures.Pictures()
        item = menu.Item("A", None, icon="star", end="on")
        place = (3, 4, 60, 5, pictures.card(60, 5, (16, 30), pictures.theme(), item))
        first, second = p.show([place]), p.show([place])
        self.assertIn("a=t,f=100", first)
        self.assertNotIn("a=t", second)
        self.assertIn("\x1b[4;3H\x1b_Ga=p,i=1,p=1,c=60,r=5", second)
        p.works = False
        self.assertEqual(p.show([place]), "")


class Agents(unittest.TestCase):
    def test_commands_never_skip_approval(self):
        for name, agent in agents.AGENTS.items():
            for flag in ("yolo", "auto-approve", "dangerous", "bypass", "--auto", "allow-all", "never"):
                self.assertNotIn(flag, " ".join(agent["start"]), name)
        self.assertIn("always-ask", agents.resume_command("omp", CID))
        self.assertIn("manual", agents.resume_command("claude", CID))


@unittest.skipUnless(shutil.which("gpg"), "needs gpg")
class RexPackage(unittest.TestCase):
    """Rex's package source, in a made-up /etc, with a made-up pacman and a key of the test's own."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rp"))
        self.addCleanup(shutil.rmtree, self.dir)
        self.etc, tools = self.dir / "etc", self.dir / "tools"
        (self.etc / "pacman.d").mkdir(parents=True)
        (self.etc / "pacman.conf").write_text("[options]\nHoldPkg = pacman\n[core]\nServer = x")  # No new line at the end.
        tools.mkdir()
        log = 'echo "$(basename "$0") $*" >> "$RP/calls"\n'
        for name, text in (("curl", log + 'while [ $# -gt 1 ]; do [ "$1" = -o ] && cp "$RP/key.asc" "$2"; shift; done\n'),
                           ("sudo", 'echo sudo >> "$RP/calls"\nexec "$@"\n'), ("pacman-key", log),
                           ("pacman", log + '[ "$1" != -Syy ] || cat "$3" > "$RP/only"\n[ "$1" != -Sl ] || echo "rex rex 1.0.1-1"\n'),
                           ("pacman-conf", '[ "$1" = --repo-list ] && { cat "$RP/repos" 2>/dev/null; exit 0; }\ncat "$RP/etc/pacman.conf"\n')):
            (tools / name).write_text("#!/bin/sh\n" + text)
            (tools / name).chmod(0o755)
        home = self.dir / "g"
        home.mkdir(mode=0o700)
        (home / "common.conf").touch()
        gpg = ["gpg", "--homedir", str(home), "--batch", "--quiet", "--passphrase", ""]
        for name in ("rex", "other"):
            subprocess.run([*gpg, "--quick-gen-key", name, "ed25519", "cert"], check=True, capture_output=True)
        subprocess.run([*gpg, "--armor", "--output", str(self.dir / "key.asc"), "--export"], check=True)
        listed = subprocess.run([*gpg, "--with-colons", "--list-keys", "rex"], capture_output=True, text=True).stdout
        self.key = next(line.split(":")[9] for line in listed.splitlines() if line.startswith("fpr"))
        subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"])
        for thing, name, value in ((rexpackage, "ETC", self.etc), (rexpackage, "KEY", self.key)):
            self.addCleanup(setattr, thing, name, getattr(thing, name))
            setattr(thing, name, value)
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ.update(RP=str(self.dir), PATH=f"{tools}:{os.environ['PATH']}")

    def calls(self):
        return (self.dir / "calls").read_text()

    def test_install_adds_the_source_once(self):
        for _ in range(2):
            rexpackage.install()
        self.assertEqual((self.etc / "pacman.d/rex.conf").read_text(), rexpackage.SOURCE_FILE)
        self.assertEqual((self.etc / "pacman.conf").read_text(),
                         f"[options]\nHoldPkg = pacman\n[core]\nServer = x\n{rexpackage.INCLUDE}\n")
        self.assertEqual((self.dir / "only").read_text(), f"[options]\nHoldPkg = pacman\n{rexpackage.INCLUDE}\n")
        self.assertIn(f"pacman-key --lsign-key {self.key}\n", self.calls())
        self.assertIn("pacman -S --needed --noconfirm rex/rex\n", self.calls())
        self.assertNotIn("-Syu", self.calls())

    def test_another_key_changes_nothing(self):
        rexpackage.KEY = "0" * 40
        with self.assertRaises(rexpackage.Failed):
            rexpackage.install()
        self.assertNotIn("sudo", self.calls())
        self.assertFalse((self.etc / "pacman.d/rex.conf").exists())

    def test_another_source_called_rex_is_left_alone(self):
        (self.dir / "repos").write_text("core\nrex\n")
        before = (self.etc / "pacman.conf").read_text()
        with self.assertRaises(rexpackage.Failed):
            rexpackage.install()
        self.assertEqual((self.etc / "pacman.conf").read_text(), before)
        self.assertFalse((self.dir / "calls").exists())

    def test_only_the_expected_key_is_used(self):
        folder = self.dir / "w"
        folder.mkdir()
        found = subprocess.run(["gpg", "--homedir", str(self.dir / "g"), "--show-keys", "--with-colons", str(rexpackage.signing_key(folder))],
                               capture_output=True, text=True).stdout
        self.assertEqual([line.split(":")[9] for line in found.splitlines() if line.startswith("fpr")], [self.key])

    def test_repair_puts_the_line_back_and_keeps_the_channel(self):
        own = self.etc / "pacman.d/rex.conf"
        own.write_text(rexpackage.SOURCE_FILE.replace("stable", "preview"))
        self.assertTrue(rexpackage.dropped())
        rexpackage.repair()
        self.assertFalse(rexpackage.dropped())
        self.assertIn("preview", own.read_text())
        self.assertNotIn("pacman -S ", self.calls())
        for bad in ("Optional TrustAll", "Never"):
            own.write_text(rexpackage.SOURCE_FILE.replace("Required DatabaseRequired", bad))
            with self.assertRaises(rexpackage.Failed):
                rexpackage.repair()


FAKE_AGENT = """#!/bin/bash
echo "$(basename "$0") $*" >> "$OMARCHY_REX_TEST/ran"
echo "$PWD" >> "$OMARCHY_REX_TEST/where"
echo "AGENT $*"; read -r line
"""


class Setup(unittest.TestCase):
    """Which project folders setup writes, and when it asks for them."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.config = self.dir / "config/omarchy-rex/menu.toml"
        self.shipped = self.dir / "config/omarchy/plugins/io.github.spawulski.rex-remote/share/menu.toml"
        for path in (self.config, self.shipped):
            path.parent.mkdir(parents=True)
        (self.dir / "gum").write_text('#!/bin/bash\n[[ $1 == input ]] || exit 0\nhead -1 "$GUM"; sed -i 1d "$GUM"\n')
        (self.dir / "gum").chmod(0o755)

    def run_it(self, *answers):
        (self.dir / "answers").write_text("".join(a + "\n" for a in answers))
        code = ("import importlib.machinery as m, importlib.util as u, sys; sys.path.insert(0, sys.argv[1])\n"
                "l = m.SourceFileLoader('r', sys.argv[1] + '/omarchy-rex'); r = u.module_from_spec(u.spec_from_loader('r', l)); l.exec_module(r)\n"
                "r.update_menu_config(r.project_folders() or r.ask_project_folders())")
        env = {**os.environ, "PATH": f"{self.dir}:{os.environ['PATH']}", "GUM": str(self.dir / "answers"),
               "HOME": str(self.dir), "XDG_CONFIG_HOME": str(self.dir / "config"),
               "XDG_STATE_HOME": str(self.dir / ".local/state")}
        r = subprocess.run([sys.executable, "-B", "-c", code, str(PLUGIN / "bin")], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return menu.read_config(self.config)

    def test_asks_once_and_keeps_the_answer_and_new_buttons(self):
        (self.dir / "code").mkdir()
        self.assertEqual(self.run_it("code", "~/code/, ~/new, ~/code")[2], ["~/code", "~/new"])
        self.assertTrue((self.dir / "new").is_dir())
        # The next version has other buttons, and nobody changed the menu.
        self.shipped.write_text(menu.DEFAULT.read_text())
        self.assertEqual(self.run_it()[2], ["~/code", "~/new"])
        (self.dir / ".local/state/omarchy-rex/menu-default.toml").unlink()  # As from before version 0.5.1.
        self.shipped.write_text(menu.DEFAULT.read_text().replace("Say hello", "Say hi"))
        self.config.write_text(self.config.read_text().replace("Say hello", "Say hi"))
        title, buttons, projects, _ = self.run_it()
        self.assertEqual((buttons[9]["label"], projects), ("Say hello", ["~/code", "~/new"]))

    def test_new_buttons_arrive_after_a_git_update(self):
        """Then the installed plugin is the new version already, so setup compares with its own copy."""
        self.assertEqual(self.run_it("")[2], ["~/Work"])
        known = self.dir / ".local/state/omarchy-rex/menu-default.toml"
        for path in (known, self.config):
            path.write_text(path.read_text().replace("Say hello", "Say hi"))
        self.shipped.write_text(menu.DEFAULT.read_text())
        self.assertEqual(self.run_it()[1][9]["label"], "Say hello")

    def test_a_changed_menu_only_gains_the_folders(self):
        self.shipped.write_text(menu.DEFAULT.read_text())
        self.config.write_text('# mine\ntitle = "Mine"\n\n[[button]]\nlabel = "A"\nrun = ["true"]\n')
        self.assertEqual(self.run_it("")[2], ["~/Work"])
        self.assertEqual(self.config.read_text(),
                         '# mine\ntitle = "Mine"\n\nprojects = ["~/Work"]\n\n[[button]]\nlabel = "A"\nrun = ["true"]\n')


@unittest.skipUnless(shutil.which("rex"), "needs rex")
class InRex(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rx"))
        self.server = f"unix://{self.dir}/s.sock"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("REX_")}
        self.env |= {"OMARCHY_REX_SERVER": self.server, "OMARCHY_REX_LOCK": str(self.dir / "lock"),
                     "XDG_STATE_HOME": str(self.dir / "home"), "XDG_CONFIG_HOME": str(self.dir / "config")}
        # Stand-in agents. They go in by name, since a login shell sets its own PATH.
        self.env |= {"OMARCHY_REX_TEST": str(self.dir), "CLAUDE_CONFIG_DIR": str(self.dir / "claude"),
                     "PI_CODING_AGENT_DIR": str(self.dir / "omp")}
        tools = self.dir / "tools"
        tools.mkdir()
        for name in ("claude", "omp", "nvim", "btop", "lazygit", "cliamp"):
            (tools / name).write_text(FAKE_AGENT)
        (tools / "omarchy-default-agent").write_text(
            '#!/bin/bash\n[[ $# == 0 ]] && echo claude && exit\n[[ $2 == claude || $2 == omp ]]\n')
        for tool in tools.iterdir():
            tool.chmod(0o755)
        self.env["PATH"] = f"{tools}:{self.env['PATH']}"
        # After a restart Rex opens a shell of its own, which must find the stand-ins too.
        for name in (".bashrc", ".bash_profile", ".profile", ".zshrc"):
            (self.dir / name).write_text(f'export PATH="{tools}:$PATH"\n')
        (self.dir / "init.lua").touch()
        self.config = self.dir / "config/omarchy-rex/menu.toml"
        self.config.parent.mkdir(parents=True)
        self.touched = self.dir / "touched"
        self.write("Touch it")
        self.start()

    def tearDown(self):
        self.stop()
        shutil.rmtree(self.dir)

    def write(self, label):
        self.config.write_text(f'title="Test"\n[[button]]\nlabel="{label}"\nrun=["touch", "{self.touched}"]\ndone="Touched"\n'
                               f'[[button]]\nlabel="Danger"\nrun=["touch", "{self.touched}2"]\nconfirm="Really?"\n')

    def start(self):
        self.proc = subprocess.Popen(["rex", "server", "run", "--listen", self.server, "--state-dir", str(self.dir / "state"),
                                      "--config", str(self.dir / "init.lua")], env={**self.env, "HOME": str(self.dir)},
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.until(lambda: (self.dir / "s.sock").exists() and self.rex("ls").returncode == 0)

    def stop(self):
        self.proc.send_signal(signal.SIGTERM)
        self.proc.wait(20)

    def rex(self, *args):
        return subprocess.run(["rex", "-S", self.server, "--autostart=false", *args], env=self.env, capture_output=True, text=True)

    def helper(self, *args):
        r = subprocess.run([str(PLUGIN / "bin/omarchy-rex"), *args], env=self.env, capture_output=True, text=True)
        return json.loads(r.stdout)

    def session(self):
        return json.loads((self.dir / "home/omarchy-rex/menu.json").read_text())

    def screen(self):
        try:
            return self.rex("capture", "-b", self.session()["block"], "--trim").stdout
        except OSError:
            return ""

    def tap(self, key):
        self.rex("send", "-b", self.session()["block"], key)

    def sessions(self):
        return json.loads(self.rex("ls", "--json").stdout)["sessions"]

    def tabs(self):
        return json.loads(self.rex("block", "ls", "-s", self.session()["session"], "--json").stdout)["blocks"]

    def ran(self):
        path = self.dir / "ran"
        return path.read_text().splitlines() if path.exists() else []

    def conversation(self, title="Fix the login", kind="cli"):
        folder = self.dir / "claude/projects/x"
        folder.mkdir(parents=True, exist_ok=True)
        rows = [{"type": "user", "cwd": str(self.dir), "entrypoint": kind, "message": {"content": "hello"}},
                {"type": "ai-title", "aiTitle": title}]
        (folder / f"{CID}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def until(self, check):
        for _ in range(60):
            if check():
                return
            time.sleep(0.2)
        self.fail("timed out; the screen shows:\n" + self.screen())

    def test_menu_runs_reloads_and_returns_after_a_restart(self):
        self.helper("menu-ensure")
        self.until(lambda: "Touch it" in self.screen())
        self.tap("1")
        self.until(lambda: self.touched.exists() and "Touched" in self.screen())
        self.tap("2")
        self.until(lambda: "Really?" in self.screen())
        self.assertFalse(Path(f"{self.touched}2").exists())

        self.write("New label")
        self.until(lambda: "New label" in self.screen())
        self.config.write_text("[[button")
        self.until(lambda: "menu.toml:" in self.screen() and "New label" in self.screen())
        self.write("Fixed")
        self.until(lambda: "Fixed" in self.screen())
        process = json.loads(self.rex("block", "call", "-b", self.session()["block"], "process").stdout)["foreground"]
        self.assertNotIn("python", json.dumps(process))
        self.assertEqual(self.sessions()[0]["label"], "🎛️ Omarchy")

        # A tab the person opened in the same session outlives a restart of either one.
        self.rex("window", "new", "-s", self.session()["session"], "mine")
        mine = self.tabs()[-1]["block_id"]
        self.helper("menu-ensure", "--restart")
        self.until(lambda: "Fixed" in self.screen())
        self.assertIn(mine, [b["block_id"] for b in self.tabs()])
        self.stop()
        self.start()
        self.assertNotIn("Fixed", self.screen())  # Rex brings back a plain shell.
        self.helper("menu-ensure")
        self.until(lambda: "Fixed" in self.screen())
        self.helper("menu-ensure")  # Already running: nothing changes.
        self.assertEqual(len(self.tabs()), 2)
        self.assertIn(mine, [b["block_id"] for b in self.tabs()])
        self.assertEqual(len(self.sessions()), 1)
        first = json.loads(self.rex("window", "ls", "-s", self.session()["session"], "--json").stdout)["windows"][0]
        self.assertEqual(first.get("label"), "Omarchy menu")

    def test_an_older_menu_session_is_kept_and_renamed(self):
        self.rex("new", "omarchy")
        self.helper("menu-ensure")
        self.until(lambda: "Touch it" in self.screen())
        self.assertEqual([x["label"] for x in self.sessions()], ["🎛️ Omarchy"])
        self.assertEqual(len(self.tabs()), 2)

    def default_menu(self, agents_first=True):
        """The buttons that ship with the plugin, with two projects of the test's own.

        The tests tap by number, so the ones about agents want those buttons first.
        """
        for name in ("alpha", "Beta", ".hidden"):
            (self.dir / "code" / name).mkdir(parents=True)
        text = menu.DEFAULT.read_text()
        first, start = text.index('[[button]]\nlabel = "Neovim"'), text.index('[[button]]\nlabel = "{agent}"')
        if agents_first:
            text = text[:first] + text[start:] + "\n" + text[first:start]
        self.config.write_text(text.replace('["~/Work"]', f'["{self.dir}/code"]', 1)
                               .replace('projects = ["~/Work"]', f'projects = ["{self.dir}/code"]'))

    def pick(self, key, project):
        """Tap a start button and then a project."""
        self.tap(key)
        self.until(lambda: "Tap a project" in self.screen() and project in self.screen())
        listed = [p["name"] for p in self.helper("project-list", str(self.dir / "code"))["projects"]]
        self.tap(str(listed.index(project) + 2))
        return listed

    def windows(self):
        return json.loads(self.rex("window", "ls", "-s", self.session()["session"], "--json").stdout)["windows"]

    def test_an_agent_takes_over_the_tapped_tab(self):
        """A phone keeps showing the tab that was tapped, so the agent has to appear there."""
        self.default_menu()
        self.assertIn("not installed", self.helper("agent-start", "codex")["error"])
        self.helper("menu-ensure")
        for key, name, command, project, listed in (
                ("1", "Claude", "claude --permission-mode manual", "Beta", ["alpha", "Beta"]),
                ("2", "OMP", "omp --approval-mode always-ask", "alpha", ["Beta", "alpha"])):
            self.until(lambda: "Oh My Pi" in self.screen() and "Tap a button" in self.screen())
            tapped = self.session()["block"]
            self.assertEqual(self.pick(key, project), [*listed, f"{self.dir}/code"])  # The last used comes first.
            self.until(lambda: command in self.ran())
            self.assertEqual((self.dir / "where").read_text().split()[-1], f"{self.dir}/code/{project}")
            self.assertNotEqual(self.session()["block"], tapped)
            front = json.loads(self.rex("block", "call", "-b", tapped, "process").stdout)["foreground"]
            self.assertNotEqual(front.get("argv0"), "omarchy-menu")
            self.assertNotIn("Tap a button", self.rex("capture", "-b", tapped, "--trim").stdout)
            self.assertEqual([w["label"] for w in self.windows()][:2], ["Omarchy menu", f"{name} · {project}"])
        self.until(lambda: "Oh My Pi" in self.screen() and "Tap a button" in self.screen())
        self.assertEqual((len(self.sessions()), len(self.tabs())), (1, 3))
        self.helper("menu-ensure")  # The new menu counts as running.
        self.assertEqual(len(self.tabs()), 3)
        self.helper("menu-ensure", "--restart")  # And a restart leaves the agents alone.
        self.assertIn(tapped, [b["block_id"] for b in self.tabs()])
        time.sleep(3)
        self.rex("send", "-b", tapped, "bye\r")
        self.until(lambda: len(self.tabs()) == 2)

    def test_agents_come_back_after_a_restart(self):
        """The stand-ins have no conversation, as when nothing was said yet, so Rex leaves a shell."""
        self.default_menu()
        self.helper("menu-ensure")
        tabs = []
        for key, project in (("1", "Beta"), ("2", "alpha")):
            self.until(lambda: "Oh My Pi" in self.screen() and "Tap a button" in self.screen())
            tabs.append(self.session()["block"])
            self.pick(key, project)
            self.until(lambda: len(self.ran()) == len(tabs))
        for stop in (signal.SIGTERM, signal.SIGKILL):  # A restart, and a power cut.
            (self.dir / "ran").unlink()
            (self.dir / "where").unlink()
            time.sleep(1)
            self.proc.send_signal(stop)
            self.proc.wait(20)
            self.start()
            self.helper("menu-ensure")
            self.assertEqual(self.helper("agents-ensure"), {"started": 2})
            self.until(lambda: len(self.ran()) == 2)
            self.assertEqual(sorted(self.ran()), ["claude --permission-mode manual", "omp --approval-mode always-ask"])
            self.assertEqual({w.rsplit("/", 1)[1] for w in (self.dir / "where").read_text().split()}, {"alpha", "Beta"})
            self.assertEqual(len(self.tabs()), 3)
        time.sleep(3)
        self.rex("send", "-b", tabs[1], "bye\r")  # Closing one closes its tab, and it stays closed.
        self.until(lambda: len(self.tabs()) == 2)
        self.stop()
        self.start()
        self.assertEqual(self.helper("agents-ensure"), {"started": 1})
        self.assertEqual(list(json.loads((self.dir / "home/omarchy-rex/tabs.json").read_text())), [tabs[0]])

    def test_apps_open_in_the_tapped_tab_and_come_back_after_a_restart(self):
        self.default_menu(agents_first=False)
        self.helper("menu-ensure")
        self.until(lambda: "Neovim" in self.screen() and "Tap a button" in self.screen())
        nvim = self.session()["block"]
        self.assertEqual(self.pick("1", "Beta"), ["alpha", "Beta", f"{self.dir}/code"])
        self.until(lambda: self.ran() == ["nvim ."])
        self.assertEqual((self.dir / "where").read_text().split(), [f"{self.dir}/code/Beta"])
        self.until(lambda: "Activity" in self.screen() and "Tap a button" in self.screen())
        self.assertNotEqual(self.session()["block"], nvim)
        self.tap("2")
        self.until(lambda: len(self.ran()) == 2)
        self.assertEqual((self.dir / "where").read_text().split()[-1], str(self.dir))
        self.assertEqual([w["label"] for w in self.windows()], ["Omarchy menu", "Activity", "Neovim · Beta"])
        projects = self.helper("project-list", str(self.dir / "code"))["projects"]
        self.assertEqual([p["name"] for p in projects if p["minutes"] is not None], ["Beta"])  # Home is not a project.
        (self.dir / "ran").unlink()
        time.sleep(1)
        self.stop()
        self.start()
        self.helper("menu-ensure")
        self.assertEqual(self.helper("agents-ensure"), {"started": 2})
        self.until(lambda: len(self.ran()) == 2)
        self.assertEqual(sorted(x.strip() for x in self.ran()), ["btop", "nvim ."])
        self.assertIn("not installed", self.helper("app-start", "X", "", "no-such-program")["error"])
        self.assertIn("no folder", self.helper("app-start", "X", "/no/such/place", "bash")["error"])

    def test_confirm_asks_before_every_kind_of_button(self):
        self.default_menu()
        self.conversation()
        alpha = f"{self.dir}/code/alpha"
        kinds = {  # The button, and what to tap before it asks.
            "app, fixed": ('app=["btop"]', []),
            "app, folder": (f'app=["btop"]\nfolder="{alpha}"', []),
            "app, picker": ('app=["nvim"]\nfolder="ask"', ["alpha"]),
            "agent, fixed": (f'agent="claude"\nfolder="{alpha}"', []),
            "agent, picker": ('agent="claude"', ["alpha"]),
            "agents": ('agents=true', ["Claude Code", "alpha"]),
            "resume": ("resume=true", ["Fix the login"]),
            "run": (f'run=["touch", "{self.touched}"]', []),
            "list": (f'list=["echo", "one"]\npick=["touch", "{self.touched}"]', ["one"]),
            "state": (f'state=["echo", "off"]\non=["touch", "{self.touched}"]\noff=["true"]', []),
            "buttons": (f'buttons=[{{label="Inside", run=["touch", "{self.touched}"]}}]', []),
        }
        head = f'projects=["{self.dir}/code"]\npictures=false\n'
        started = False
        for name, (button, taps) in kinds.items():
            with self.subTest(name):
                (self.dir / "ran").unlink(missing_ok=True)
                self.touched.unlink(missing_ok=True)
                self.config.write_text(f'{head}title="{name}"\n[[button]]\nlabel="Go"\nconfirm="Really?"\n{button}\n')
                started = started or self.helper("menu-ensure")
                self.until(lambda: name in self.screen() and "Tap a button" in self.screen())
                self.tap("1")
                for label in taps:
                    self.until(lambda: label in self.screen() and "Back" in self.screen() and "Working" not in self.screen())
                    if label == "alpha":
                        at = [p["name"] for p in self.helper("project-list", f"{self.dir}/code")["projects"]].index(label) + 2
                    else:
                        at = 2
                    self.tap(str(at))
                self.until(lambda: "Really?" in self.screen())
                time.sleep(0.5)
                self.assertEqual((self.ran(), self.touched.exists()), ([], False))
                self.assertNotIn("Inside", self.screen())
                self.tap("2")
                self.until(lambda: self.ran() or self.touched.exists() or "Inside" in self.screen())

    def test_confirm_without_a_text_still_asks(self):
        for i, value in enumerate(('""', '"  "', "true")):
            for kind in (f'run=["touch", "{self.touched}"]', 'app=["btop"]'):
                with self.subTest(value + kind):
                    self.config.write_text(f'title="T{i}{kind[:3]}"\n[[button]]\nlabel="Go"\nconfirm={value}\n{kind}\n')
                    self.helper("menu-ensure")
                    self.until(lambda: f"T{i}{kind[:3]}" in self.screen())
                    self.tap("1")
                    self.until(lambda: "Are you sure?" in self.screen())
                    self.assertEqual((self.ran(), self.touched.exists()), ([], False))

    def test_what_needed_a_confirmation_stays_closed_after_a_restart(self):
        for button in ('app=["btop"]', f'agent="claude"\nfolder="{self.dir}"'):
            self.config.write_text(f'[[button]]\nlabel="Go"\nconfirm="Really?"\n{button}\n')
            self.helper("menu-ensure")
            self.until(lambda: "Go" in self.screen() and "Tap a button" in self.screen())
            self.tap("1")
            self.until(lambda: "Really?" in self.screen())
            self.tap("2")
            self.until(lambda: len(self.ran()) == 1)
            time.sleep(1)
            self.stop()
            (self.dir / "ran").unlink()
            self.start()
            self.helper("menu-ensure")
            self.assertEqual(self.helper("agents-ensure"), {"started": 0})
            self.assertEqual(self.ran(), [])

    def test_agents_on_a_page_of_buttons(self):
        self.config.write_text(f'[[button]]\nlabel="Page"\nbuttons=[{{label="{{agent}}", agent="each", folder="{self.dir}"}}]\n')
        self.helper("menu-ensure")
        self.until(lambda: "Page" in self.screen())
        self.tap("1")
        self.until(lambda: "Claude Code" in self.screen() and "Oh My Pi" in self.screen())
        self.tap("3")
        self.until(lambda: self.ran() == ["omp --approval-mode always-ask"])

    def test_apps_that_are_not_installed_have_no_button(self):
        self.config.write_text('[[button]]\nlabel="Gone"\napp=["no-such-program"]\n[[button]]\nlabel="Page"\n'
                               'buttons=[{label="Also gone", app=["no-such-program"]}, {label="Here", app=["bash"]}]\n')
        self.helper("menu-ensure")
        self.until(lambda: "Page" in self.screen())
        self.assertNotIn("Gone", self.screen())
        self.tap("1")
        self.until(lambda: "Here" in self.screen())
        self.assertNotIn("Also gone", self.screen())
        self.config.write_text('[[button]]\nlabel="Gone"\napp=["no-such-program"]\n')
        self.until(lambda: "Nothing to show" in self.screen())

    def test_the_rule_for_omp_leaves_the_config_as_it_was(self):
        config = self.dir / "own.lua"
        for before in ("", '-- mine\nrex.unbind("ctrl+x")\n'):
            config.write_text(before)
            for name, there in (("add_rules", True), ("add_rules", True), ("remove_rules", False)):
                code = ("import importlib.machinery as m, importlib.util as u, sys; sys.path.insert(0, sys.argv[1])\n"
                        "l = m.SourceFileLoader('r', sys.argv[1] + '/omarchy-rex'); r = u.module_from_spec(u.spec_from_loader('r', l)); l.exec_module(r)\n"
                        "getattr(r, sys.argv[2])()")
                r = subprocess.run([sys.executable, "-B", "-c", code, str(PLUGIN / "bin"), name],
                                   env={**self.env, "REX_CONFIG": str(config)}, capture_output=True, text=True, timeout=30)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
                text = config.read_text() if config.exists() else ""
                self.assertEqual(text.count("resume.trust.omp"), int(there))
                self.assertTrue(text.startswith(before.strip()))
            self.assertEqual(text, before)

    def test_projects_used_without_the_menu_come_first(self):
        self.default_menu()
        self.conversation()
        found = self.helper("project-list", str(self.dir / "code"), "/no/such/place")["projects"]
        self.assertEqual([p["folder"] for p in found],
                         [str(self.dir), *(f"{self.dir}/code{x}" for x in ("/alpha", "/Beta", ""))])
        self.assertEqual([p["minutes"] for p in found], [0, None, None, None])
        self.assertIn("no folder", self.helper("agent-start", "claude", "/no/such/place")["error"])

    def test_a_button_can_name_its_project(self):
        self.default_menu()
        self.config.write_text(f'[[button]]\nlabel="Go"\nagent="omp"\nfolder="{self.dir}/code/alpha"\n')
        self.helper("menu-ensure")
        self.until(lambda: "Go" in self.screen())
        self.tap("1")
        self.until(lambda: (self.dir / "where").exists())
        self.assertEqual((self.dir / "where").read_text().split(), [f"{self.dir}/code/alpha"])

    def test_an_agent_that_stops_says_so(self):
        self.default_menu()
        (self.dir / "tools/claude").write_text("#!/bin/bash\necho not signed in\nexit 1\n")
        self.helper("menu-ensure")
        self.until(lambda: "Claude Code" in self.screen())
        tapped = self.session()["block"]
        self.pick("1", "alpha")
        self.until(lambda: "stopped right away" in self.rex("capture", "-b", tapped, "--trim").stdout)
        self.assertIn("not signed in", self.rex("capture", "-b", tapped, "--trim").stdout)

    def test_menu_buttons(self):
        self.default_menu()
        self.conversation()
        self.helper("menu-ensure")
        self.until(lambda: "Claude Code" in self.screen() and "Oh My Pi" in self.screen() and "Tap a button" in self.screen())
        self.tap("3")
        self.until(lambda: "Fix the login" in self.screen() and "Claude Code" in self.screen())
        self.tap("2")
        self.until(lambda: self.ran() == [f"claude --permission-mode manual --resume {CID}"])

    def test_a_conversation_that_is_open_elsewhere(self):
        self.conversation()
        proc = subprocess.Popen(["sleep", "60"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        (self.dir / "claude/sessions").mkdir()
        (self.dir / "claude/sessions/1.json").write_text(json.dumps({"pid": proc.pid, "sessionId": CID}))
        self.assertEqual(self.helper("agent-resume", "claude", CID), {"elsewhere": True})
        self.assertEqual(self.ran(), [])
        self.assertIn("run", self.helper("agent-resume", "claude", CID, "--anyway"))

    def test_a_conversation_that_is_open_in_rex(self):
        """No app is connected here to switch over, so the menu names the tab."""
        self.default_menu()
        self.conversation()
        self.helper("menu-ensure")
        self.rex("window", "new", "-s", self.session()["session"], "--focus=false", "--", "sh", "-c",
                 f"echo $$ > {self.dir}/pid; exec sleep 60")
        self.until(lambda: (self.dir / "pid").exists() and (self.dir / "pid").read_text().strip())
        (self.dir / "claude/sessions").mkdir()
        (self.dir / "claude/sessions/1.json").write_text(
            json.dumps({"pid": int((self.dir / "pid").read_text()), "sessionId": CID}))
        self.until(lambda: "Resume" in self.screen())
        self.tap("3")
        self.until(lambda: "Fix the login" in self.screen())
        self.tap("2")
        self.until(lambda: "Already open. Go to tab 2." in self.screen())
        self.assertEqual(self.ran(), [])

    def test_list_leaves_out_other_programs_and_escapes(self):
        self.conversation(kind="sdk-cli")
        self.assertEqual(self.helper("conversation-list")["conversations"], [])
        self.conversation(title="a\x1b[2Jb\nc")
        title = self.helper("conversation-list")["conversations"][0]["title"]
        self.assertTrue(title.isprintable())
        self.assertIn("not there", self.helper("agent-resume", "claude", "../../etc")["error"])


if __name__ == "__main__":
    unittest.main()
