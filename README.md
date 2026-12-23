# Rex Remote

**Leave your desk. Keep shipping.**

[Rex](https://www.superlogical.com/rex) keeps your terminals running and lets you pick them up on another device. Rex Remote brings it to Omarchy: it installs and sets up Rex, pairs your phone or tablet from the bar, and gives you a menu made for touch.

![Rex Remote](preview.png)

- **Rex, set up for you.** Installs Rex from its makers' signed package source, starts it with the computer, and keeps it running after a restart.
- **Pair from the bar.** iPhone and iPad with the Rex app, Android with Chompy over Tailscale. Remove a lost device in the same place.
- **Your apps, one tap away.** Open Neovim, the activity monitor, Git, a terminal or music in a Rex tab, in the project you pick.
- **Your desktop too.** Change the theme, keep the screen on, or lock it. You decide which buttons there are.

This is a community plugin. It is not made or endorsed by the makers of Omarchy, Rex, Tailscale or Chompy.

> [!WARNING]
> **A paired device has your whole account.** It can open a terminal, read your files and run any command as you. Pair only devices that you own and that have a screen lock. Read [Security](#security) first.

## Install

1. Add this plugin:

       omarchy plugin add https://github.com/spawulski/rex-remote

2. Click the dinosaur in the bar and then **Set up**, or run:

       ~/.config/omarchy/plugins/io.github.spawulski.rex-remote/bin/omarchy-rex setup

3. Click the dinosaur again to pair a phone or tablet.

Setup lists what it will do and asks first. It is safe to run again.

### What it uses

| | |
|---|---|
| Omarchy 4.6 | Tested on 4.6.1. |
| [Rex](https://www.superlogical.com/rex) | Proprietary software by Superlogical. Setup installs it if it is missing. |
| qrencode | Draws the pairing code. Setup installs it if it is missing. |
| librsvg | Draws the buttons. It comes with Omarchy. Without it, the menu uses text buttons. |
| Rex app, or Chompy | On your device. Chompy is made by an independent developer. |
| Tailscale | Only for Android. You need an account. |
| Apps and coding agents | Optional. The menu shows the ones you have. |

The plugin itself sends nothing anywhere. It has no analytics.

### How it installs Rex

If you don't have Rex, setup does what [Rex's own installer](https://www.superlogical.com/rex/docs/linux/installation#install) does on Omarchy, without running a downloaded script:

1. It downloads Rex's signing key, and stops unless the fingerprint is `E28636AC71905C6DDE40C1EDFAA6B80F641307A7`.
2. It lets pacman trust that key, and adds Rex's package source: `/etc/pacman.d/rex.conf`, and a line in `/etc/pacman.conf`.
3. It installs the `rex` package. pacman checks its signature.

This asks for your password. From then on, `omarchy update` updates Rex. Some Omarchy commands, such as `omarchy refresh pacman`, remove the line from `/etc/pacman.conf`. The card in the bar tells you when that happens, and setup puts it back. The code is in [`bin/rexpackage.py`](bin/rexpackage.py).

If you already have Rex, setup uses that one.

### What it changes

- Adds the `rex` package and its package source, if you don't have Rex.
- Turns on `rex.service` for your account, which also starts when nobody is logged in.
- Adds `omarchy-rex-menu.service` to `~/.config/systemd/user`, and `rex.service.d/tailscale.conf` if you use Android.
- Adds Rex's skill and hooks to Claude Code, Codex, OpenCode and Pi, if you have them. `rex skill remove` undoes this.
- Adds a marked rule to Rex's config file, `~/.config/rex/init.lua`, if you have Oh My Pi. It lets Rex reopen those conversations after a restart. `omarchy-rex uninstall` takes it out again.
- Writes `~/.config/omarchy-rex/menu.toml` and `~/.local/state/omarchy-rex`.

## The buttons

The menu is the first tab of the Rex session `🎛️ Omarchy`.

| | |
|---|---|
| **Apps** | Neovim, Activity (btop), Git (lazygit), Terminal, Music (cliamp) and About. They all come with Omarchy. |
| **Workstation** | Theme, Stay awake, Lock screen, and a test notification |
| **Agents** | The coding agents you have, and Resume for recent conversations |

Neovim, Git and Terminal ask which project to open: the ones you used last come first, then the other folders where you keep projects. Setup asks where that is. Change it later with `projects` in `menu.toml`.

An app takes over the tab you tapped, and the menu moves to a new first tab. This way it works on every device: a phone or tablet stays on the tab it shows, even when another one becomes active. Close the app, and its tab closes too.

### Change them

Click the dinosaur, then **Edit the button menu**, or edit `~/.config/omarchy-rex/menu.toml`. The file explains itself. Saving it updates the menu on your device. This adds a button for any other terminal app:

```toml
[[button]]
label = "Docker"
app = ["lazydocker"]
group = "Apps"
```

The buttons are pictures in the colors of your Omarchy theme, sent with the [Kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/). An app that can't show pictures shows text buttons in the same places. To use only text, set `pictures = false`.

## Security

- **Full access.** A paired device can do anything you can at the keyboard, without your password. It can also type your password into `sudo` if it knows it.
- **Locking the screen doesn't stop it.** Rex keeps running while the computer is locked, and starts before you log in. Remove the device, or stop Rex.
- **iPhone and iPad** are let in one at a time, after you compare a code. Allow a device only if you are holding it and the codes match. Removing one takes effect right away. While one is paired, Rex may ask your router to open a port.
- **Android** comes in through Tailscale, where Rex lets in **every device on your Tailscale account**, and nobody else. Anyone who gets into that account gets into this computer, so protect it with two-step sign-in. Remove one lost phone on Tailscale's website, or turn Tailscale off in Rex to cut them all off.
- **Your computer's Tailscale name becomes public**, because Tailscale's HTTPS certificates are listed in a public log. The log lets nobody in.
- **Agents.** Some agents act without asking first. See below.

**Lost a device?** Click the dinosaur and remove it. If you are away from the computer, lock or erase the device with its own finder service, and for Android also remove it on Tailscale's website.

## Coding agents

The menu also has a button for each coding agent installed here. It asks for a project too, unless you give the button its own `folder`.

**Resume** lists your recent Claude Code and Oh My Pi conversations, including the ones you started yourself at the workstation, and opens each one in the folder it was started in. If a conversation is already open in Rex, the menu tells you which tab. With Remote Control turned on in the Rex app's settings, the iPad goes there by itself. If it is open in another window, the menu tells you first, because two copies of one conversation get in each other's way.

Omarchy starts agents in modes that approve their own actions. From the menu, Claude Code, Oh My Pi and Codex start in modes that ask before they change anything, and Resume does the same. The menu warns you before it starts any other agent, because it may act without asking. `bin/agents.py` holds the command for each one.

## After a restart

Rex brings back its sessions and tabs, and this plugin starts the button menu again. Apps that you opened from the menu start again in the same tab and folder. Save your work first: they start fresh. This plugin does not start an app or agent from a button with `confirm` again, because nobody would confirm it.

**Rex itself can still reopen an agent's conversation, without asking, also if its button has `confirm`.** Rex does this through its [session restore](https://www.superlogical.com/rex/docs/features/session-restore), for agents that report their conversation and that it has a rule for. Today that is Claude Code, and Oh My Pi through the rule that setup adds. To stop it for Claude Code, add `rex.set("resume.trust.claude", false)` to `~/.config/rex/init.lua`. This applies to every Claude Code conversation in Rex, not only to those from the menu.

Claude Code and Oh My Pi come back in the same conversation. If you hadn't said anything yet, the agent starts fresh. Oh My Pi also continues what it was doing when the computer stopped. Other agents start fresh if Rex can't reopen them; look in that agent's own list for the old conversation.

## Update

    omarchy plugin update io.github.spawulski.rex-remote

The menu restarts by itself. If you never changed your buttons, you also get the new default ones.

## Remove

    ~/.config/omarchy/plugins/io.github.spawulski.rex-remote/bin/omarchy-rex uninstall

Use this and not only `omarchy plugin remove`, which leaves the menu's service behind.

It asks whether to also cut off every device and stop Rex. If you keep Rex, **your paired devices can still connect**. The `rex` package, its package source and its signing key stay installed either way.

## Work on it

    python3 tests/test_plugin.py      # uses a Rex server of its own, never yours
    tests/look.sh card.png            # draws every page of the card
    tests/preview.py preview.png      # draws the picture at the top

## License

[MIT](LICENSE). Rex, Chompy and Tailscale have their own licenses.
