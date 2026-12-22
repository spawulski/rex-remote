# Rex Remote

**Leave your desk. Keep shipping.**

Your coding agents and your Omarchy desktop, from your phone or tablet. Rex Remote is an Omarchy plugin for [Rex](https://www.superlogical.com/rex).

![Rex Remote](preview.png)

- **Setup in one step.** Starts Rex with the computer, and connects your coding agents.
- **Pair from the bar.** iPhone and iPad with the Rex app, Android with Chompy over Tailscale. Remove a lost device in the same place.
- **A button menu.** Large touch buttons in the Rex session `🎛️ Omarchy`: start an agent, pick up a conversation, change the theme. You decide what is on them.

This is a community plugin. It is not made or endorsed by the makers of Omarchy, Rex, Tailscale or Chompy.

> [!WARNING]
> **A paired device has your whole account.** It can open a terminal, read your files and run any command as you. Pair only devices that you own and that have a screen lock. Read [Security](#security) first.

## Install

1. Install Rex, as [its makers explain](https://www.superlogical.com/rex/docs/linux/installation#install).
2. Add this plugin:

       omarchy plugin add https://github.com/spawulski/rex-remote

3. Click the dinosaur in the bar and then **Set up**, or run:

       ~/.config/omarchy/plugins/io.github.spawulski.rex-remote/bin/omarchy-rex setup

Setup lists what it will do and asks first. It is safe to run again.

### What it uses

| | |
|---|---|
| Omarchy 4.6 | Tested on 4.6.1. |
| [Rex](https://www.superlogical.com/rex) | Proprietary, and installed separately. If it is missing, setup shows you where to get it. |
| qrencode | Draws the pairing code. Setup installs it if it is missing. |
| librsvg | Draws the buttons. It comes with Omarchy. Without it, the menu uses text buttons. |
| Rex app, or Chompy | On your device. Chompy is made by an independent developer. |
| Tailscale | Only for Android. You need an account. |
| Coding agents | Optional. The menu shows the ones you have. |

The plugin itself sends nothing anywhere. It has no analytics.

### What it changes

- Turns on `rex.service` for your account, which also starts when nobody is logged in.
- Adds `omarchy-rex-menu.service` to `~/.config/systemd/user`, and `rex.service.d/tailscale.conf` if you use Android.
- Adds Rex's skill and hooks to Claude Code, Codex, OpenCode and Pi, if you have them. `rex skill remove` undoes this.
- Adds a marked rule to Rex's config file, `~/.config/rex/init.lua`, if you have Oh My Pi. It lets Rex reopen those conversations after a restart. `omarchy-rex uninstall` takes it out again.
- Writes `~/.config/omarchy-rex/menu.toml` and `~/.local/state/omarchy-rex`.

## Change the buttons

Click the dinosaur, then **Edit the button menu**, or edit `~/.config/omarchy-rex/menu.toml`. The file explains itself. Saving it updates the menu on your device.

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

The menu has a **Start** button for each agent installed here. Tap it and pick a project: the ones you used last come first, then the other folders where you keep projects. To skip the question, give a button its own `folder`.

Setup asks where you keep your projects and remembers the answer. Change it later with `projects` in `~/.config/omarchy-rex/menu.toml`.

The agent takes over the tab you tapped, and the menu moves to a new first tab. This way it works on every device: a phone or tablet stays on the tab it shows, even when another one becomes active.

**Resume** lists your recent Claude Code and Oh My Pi conversations, including the ones you started yourself at the workstation, and opens each one in the folder it was started in. If a conversation is already open in Rex, the menu tells you which tab. With Remote Control turned on in the Rex app's settings, the iPad goes there by itself. If it is open in another window, the menu tells you first, because two copies of one conversation get in each other's way.

Omarchy starts agents in modes that approve their own actions. From the menu, Claude Code, Oh My Pi and Codex start in modes that ask before they change anything, and Resume does the same. The menu warns you before it starts any other agent, because it may act without asking. `bin/agents.py` holds the command for each one.

## After a restart

Rex brings back its sessions and tabs, and this plugin starts the button menu again.

Claude Code and Oh My Pi come back in the same tab, folder and conversation. If you hadn't said anything yet, there is no conversation to go back to, and the agent starts fresh in the same folder. Oh My Pi also continues what it was doing when the computer stopped. Any other agent that you started from the menu and that Rex can't reopen starts fresh too; look in that agent's own list for the old conversation.

## Update

    omarchy plugin update io.github.spawulski.rex-remote

The menu restarts by itself. If you never changed your buttons, you also get the new default ones.

## Remove

    ~/.config/omarchy/plugins/io.github.spawulski.rex-remote/bin/omarchy-rex uninstall

Use this and not only `omarchy plugin remove`, which leaves the menu's service behind.

It asks whether to also cut off every device and stop Rex. If you keep Rex, **your paired devices can still connect**.

## Work on it

    python3 tests/test_plugin.py      # uses a Rex server of its own, never yours
    tests/look.sh card.png            # draws every page of the card

## License

[MIT](LICENSE). Rex, Chompy and Tailscale have their own licenses.
