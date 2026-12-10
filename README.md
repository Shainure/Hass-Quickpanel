# HASS Quickpanel

A small desktop companion for [Home Assistant](https://www.home-assistant.io/), built with PySide6. It runs on **Linux (KDE Plasma on Wayland)** and **Windows 11**.

It is a cut-down take on [HASS.Agent](https://github.com/LAB02-Research/HASS.Agent), a Windows client for Home Assistant. HASS.Agent was the inspiration for the feature set; this project is not affiliated with it.

> **Upgrading from HASS Companion?** See [Upgrading from HASS Companion](#upgrading-from-hass-companion). Your settings and login move automatically.
>
> **Status.** The Linux version is the tested one (CachyOS, Plasma 6.8, Qt 6.12). The Windows version is a proof of concept that has not been tested on real hardware yet. Both come from the same code: the parts that differ between the systems live in `src/backends/`.

## Purpose

- Open your Home Assistant dashboard as a panel that appears under the tray icon, centred on the icon, and stays out of the way.
- Control entities from anywhere on the desktop with global keyboard shortcuts, including while a game or browser has focus.

## Features

- **Tray panel.** Left-click the tray icon to show or hide the Home Assistant panel. The panel appears just inside the taskbar, centred on the icon. The taskbar can be on any screen edge. On Windows the app finds the taskbar by itself; on Linux you set its edge and thickness in Settings.
- **Tray menu.** Right-click for: Open Home Assistant, Restore Default Size, Shortcuts and settings, Reload, and Quit. Reload restarts the app, so changes to the config file and to startup settings take effect. It is not a live reload: the panel closes and the shortcuts are registered again.
- **Resizable panel.** Drag an edge to resize; the size is remembered. The tray panel cannot be resized from the taskbar's side, and a shortcut panel cannot be resized from the sides it is anchored to. Settings can also set the size exactly, restore the default size (900 × 650 px), or turn mouse resizing off.
- **Persistent login.** The web session is kept between restarts.
- **Version.** Settings shows the version and build under the window, for example `v1.1.0 (7daca74.b3)`. The tray tooltip shows the same. A source checkout shows `dev`.
- **Export and restore settings.** Settings → Export settings writes one small JSON file, named with the date and time (for example `hass-quickpanel-settings-20261210-143005.json`), with your shortcuts and options. Settings → Restore from file reads it back. The file works on Linux and Windows. You choose which parts to restore, and each part is restored on its own. Each entity shortcut can be ticked or left out. Shortcuts can be appended (the default: your existing shortcuts are kept, and duplicates are skipped) or overridden (all entity shortcuts are replaced by the ticked ones in the file). Before a restore changes anything, your saved settings are copied to a backup file in the `backups` folder of the settings folder (the newest 10 are kept). The access token is never included in exports or backups. If a restore would change the Home Assistant address while a token is set, the restore dialog warns first, shows the new address, and keeps Restore disabled for 3 seconds. You can tick "Clear my access token" to remove the token before the restore. A restore fills the Settings form, and nothing is saved until you press Save.
- **Global shortcuts.** Bind a key combination to an action on an entity. They work while any other application has focus.
  - Linux: shortcuts are registered by a small KWin script. `Ctrl+Alt+F1` to `F12` and `Ctrl+Alt+Backspace` are reserved by Linux and cannot be used.
  - Windows: shortcuts are registered with Windows (`RegisterHotKey`). `Ctrl+Alt+Del` and `Win+L` are reserved by Windows and cannot be used.
- **Redirects and plain http.** A redirect from Home Assistant is refused by default, because it would send your access token to wherever the redirect points. Settings has a checkbox to follow redirects (off by default, with a warning). Entering an `http://` address that is not on a private network warns you, because the token would travel unencrypted.
- **Shortcut settings.** Choose a category, entity, and action, then press the key combination. The list of entities loads automatically when Settings opens. Categories are listed alphabetically.
- **Failed shortcuts.** If a shortcut cannot reach Home Assistant, or Home Assistant answers with an error, or does not answer within 10 seconds, the app shows a notification naming the shortcut. A successful press shows nothing, because Home Assistant confirms the request was accepted, not that the device changed.
- **Missing entities.** When the app starts, every 5 minutes, and when Settings loads the entity list, it checks each shortcut's entity. A shortcut whose entity Home Assistant does not have stays saved (also when imported) and is marked with a warning in Settings, but it is not registered until the entity exists again.
- **Duplicate keys.** Settings warns before you add a key combination that another program already uses, and asks whether to add it anyway. A key used by another HASS Quickpanel shortcut is refused. Disabled panel shortcuts are not checked. Windows does not say which program owns a key.
- **Cleanup (Linux).** Each time shortcuts are applied, the app removes shortcuts left behind by earlier versions and by bindings you deleted. KDE keeps every shortcut it has seen, so a leftover could otherwise block a key without any message.
- **KWin restarts (Linux).** If KWin is restarted while the app runs, the app reloads its shortcuts (retrying while KWin starts) and stops the panel, so the next click opens a fresh one. Not yet checked on a real compositor restart.
- **Supported categories and actions:**

  | Category | Actions |
  |---|---|
  | Lights, Switches, Input booleans, Fans, Climate | Toggle, Turn on, Turn off |
  | Scripts | Run |
  | Scenes | Activate |
  | Automations | Trigger, Toggle, Turn on, Turn off |
  | Buttons, Input buttons | Press |

- **First run.** The app asks for your Home Assistant address. You can change it later in Settings.
- **Panel shortcut.** Bind a key combination to show or hide the panel at one of nine screen positions (corners, edges and centre), chosen on a 3×3 picker in Settings. The panel opens on the pinned screen, or on the screen the mouse pointer is on when the shortcut is pressed. Choose which in Settings → Behaviour. Panels opened from the tray icon always open on the icon's screen.
- **Hidden panel uses no CPU.** A hidden panel is frozen, and wakes by itself when it is shown again.
- **Behaviour (optional).** Stop the panel process after it is hidden, with a delay (default 5 s, 0 = immediately). This frees about 150 MB while hidden, and reopening takes a few seconds. Close the panel on an outside click, separately for panels opened from the tray icon and from a shortcut. All of these are off by default.
- **Browser memory limit.** The Home Assistant page can use a lot of memory because the browser delays cleaning up. This Settings option caps how much memory the page's scripts may use, so the browser cleans up earlier and the panel uses less memory while open. It is on by default on Windows (512 MB) and off on Linux, and the value is adjustable, because the right limit depends on your dashboards: too low a limit makes the page use much more CPU or run out of memory. If the page runs out of memory, the panel reloads it, at most three times a minute. It takes effect when the panel next starts. Flags you set yourself in the `QTWEBENGINE_CHROMIUM_FLAGS` environment variable are kept, and a `--js-flags` there takes priority.
- **Icon.** The tray and window icon are your own instance's Home Assistant favicon, fetched at runtime and cached in the cache folder (see Configuration). The Home Assistant logo is not part of this repository.

## Requirements

Both systems need a Home Assistant instance. For normal use, signing in to Home Assistant in the panel is enough. A long-lived access token is **only needed for shortcuts**: the Settings window uses it to list your entities and to run actions. Create one in your Home Assistant profile under Security → Long-lived access tokens. The app does not need it to show the dashboard.

**Linux**
- KDE Plasma 6 on Wayland. Only tested on CachyOS (Arch-based). Other distributions are untested.
- System packages (Arch names): `pyside6`, `shiboken6`, `layer-shell-qt`, `qt6-webengine`, `python`, `gcc`, `pkgconf`. Use the distribution's PySide6, not pip wheels, so its Qt version matches the system Qt.

**Windows**
- Windows 11 with Python 3.10 or newer (`winget install Python.Python.3.12`).
- The Visual C++ runtime, which Qt needs (`winget install Microsoft.VCRedist.2015+.x64`). Most PCs have it already.
- PySide6 from pip (includes Qt and QtWebEngine) and `truststore`, which makes HTTPS checks use the Windows certificate store. `install.cmd` installs both.

## Install and run

**Windows installers.** Two setup programs are published with each release:
- `HASS-Quickpanel-Online-Setup-<version>.exe` is small. Setup downloads Python 3.12 and PySide6 while it installs (about 700 MB, several minutes, needs internet). Setup asks whether to download them, or to use a Python 3.12 already on this computer. If you choose your own Python, it must stay installed, because the program uses it.
- `HASS-Quickpanel-Setup-<version>.exe` (about 180 MB) includes Python and PySide6, so it works without internet.

Both install per user, without administrator rights, and both update an existing install in place. Settings and the login are kept. An update keeps the Python runtime that is already in place. If HASS Quickpanel is running, setup asks before closing it; a silent update closes it without asking.

Silent install for the online setup: `/RUNTIME=download` (default) or `/RUNTIME=existing /PYTHON="C:\path\to\python.exe"`.


**Linux.** Run this from the repository folder. It checks the requirements, creates the Python environment, builds the layer-shell bridge and adds the application menu entry:

```sh
./install.sh
```

Then start **HASS Quickpanel** from the application menu, or run `./hass-quickpanel`. To rebuild after changing `src/backends/linux/layershell_bridge.cpp`, run `./install.sh` again.

**Windows.** Run this from the repository folder. It finds Python, checks for the Visual C++ runtime, creates the Python environment, installs the dependencies and adds a Start Menu entry:

```bat
install.cmd
```

Then start **HASS Quickpanel** from the Start menu, or run `hass-quickpanel.cmd` (no console window). Use `hass-quickpanel-debug.cmd` to see the app's output in a console. The app lives in the tray; the icon may be hidden behind the `^` arrow until you drag it onto the taskbar. To move it to another PC, copy the repository folder and run `install.cmd` there. Do not copy `.venv` between PCs.

## Upgrading from HASS Companion

The app was called HASS Companion before. The first start of HASS Quickpanel moves what it needs once:

- The settings file (shortcuts, Home Assistant address, options) moves to the new settings folder.
- The window sizes move with it.
- The browser's login data moves, so you stay signed in to the panel.
- The autostart entry (Linux) or the Run entry (Windows) is renamed and keeps its enabled state.
- The old menu and Start Menu entries are removed, and the old caches are deleted (they are rebuilt).

A token saved in KWallet or Windows Credential Manager stays there under its old name, and the app keeps reading it from there. A token saved in the config file moves with that file. Nothing is deleted before it has been copied.

If the old app is still running, the new one stops with a message. Quit HASS Companion from its tray menu, then start HASS Quickpanel again.

## Uninstall

**Linux**
1. Turn off "Start HASS Quickpanel when I log in" in Settings, then quit the app from the tray menu.
2. Delete the repository folder and `~/.local/share/applications/hass_quickpanel.desktop`.
3. Optional leftovers: `~/.config/hass-quickpanel` (settings), `~/.cache/hass-quickpanel` (cache and log), `~/.local/share/hass-quickpanel` (browser login data), the HASS entry in KWallet (KWalletManager, folder "HASS Companion", the token), and the `hcbind_*` entries in the `[kwin]` section of `~/.config/kglobalshortcutsrc`.

**Windows (installed with the setup program)**
1. Open Settings → Apps → Installed apps, choose HASS Quickpanel, and select Uninstall (or run `unins000.exe` in the install folder, `%LOCALAPPDATA%\Programs\HASS Quickpanel`).
2. The uninstaller closes the app, removes the program files, the Start Menu entry and the autostart entry. It then asks whether to also delete your settings, shortcuts, Home Assistant login and cache. The default is No, which keeps them for a later install.
3. A token saved in Credential Manager is kept unless you remove it: `cmdkey /delete:HASSCompanion/HomeAssistantToken`.

**Windows (installed from the repository with `install.cmd`)**
1. Turn off "Start HASS Quickpanel when I log in" in Settings, then quit the app from the tray menu.
2. Delete the repository folder and the Start Menu shortcut `HASS Quickpanel` (in `%APPDATA%\Microsoft\Windows\Start Menu\Programs`).
3. Remove the value `HASS Quickpanel` from `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`, if it is still there.
4. Remove the saved token: `cmdkey /delete:HASSCompanion/HomeAssistantToken`.
5. Optional leftovers: `%APPDATA%\hass-quickpanel` (settings), `%LOCALAPPDATA%\hass-quickpanel` (cache, log, and browser data in `data`).

## Troubleshooting

**The panel opens on the wrong screen.** With no screen pinned, the app uses the system's primary screen. On Wayland that screen can change after sleep, or when a monitor is switched off. Pin the panel to one screen in Settings → Behaviour → Pinned screen. If that screen is not connected, the app uses the primary screen instead. Settings also has "Shortcut panels open on", which can follow the mouse pointer instead of the pinned screen.

For troubleshooting, turn on **Write a debug log file** in Settings → Behaviour. The app then writes its output to `app.log` in the cache folder (see Configuration), including every shortcut press it receives. The option is off by default, and with it off the app writes no log file. The log stays on your machine and is never sent anywhere. Turn it on, reproduce the problem, then check the log.

## Configuration and security

| | Linux | Windows |
|---|---|---|
| Settings and shortcuts | `~/.config/hass-quickpanel/config.json` (mode 600) | `%APPDATA%\hass-quickpanel\config.json` (your user profile) |
| Window sizes | `~/.config/hass-quickpanel/state.ini` | `%APPDATA%\hass-quickpanel\state.ini` |
| Cache and log | `~/.cache/hass-quickpanel` | `%LOCALAPPDATA%\hass-quickpanel` |
| Browser login data | `~/.local/share/hass-quickpanel/webengine` | `%LOCALAPPDATA%\hass-quickpanel\data\webengine` |
| Token, by default | KWallet | Windows Credential Manager |

The settings file is outside the repository and is never committed.

Settings → Behaviour sets the screens: `behaviour.target_screen` is the pinned screen (empty means the primary screen), and `behaviour.shortcut_screen` is `pinned` or `mouse`, for panels opened by a shortcut.

The Home Assistant access token is stored in the system's secret store by default for new setups. You can choose "Config file" instead in Settings → Home Assistant → Token stored in. In that case the token is in plain text in the config file, and any program running as your user can read it.

The Home Assistant login cookies for the panel are kept by the web engine in the browser login data folder. They are not encrypted.

## How it is built

The tray process (`src/main.py`) owns the tray icon, the menu, Settings, the shortcuts and the config. The Home Assistant panel runs in a separate process (`src/panel.py`), started on the first click or shortcut. The two talk over stdin and stdout.

Everything that differs between the systems is in `src/backends/linux/` and `src/backends/windows/`: global shortcuts, the tray icon, window placement, the secret store, autostart and paths. The rest is shared. `src/backends/__init__.py` lists the names every backend provides.

## Tests

The tests cover the logic that does not need a desktop: window placement, the Home Assistant client, config migration, key handling and the backend interface. They run on either system:

```sh
.venv/bin/python -m unittest discover -s tests          # Linux
.venv\Scripts\python.exe -m unittest discover -s tests  # Windows
```

## Project status

This is a personal prototype. It is not packaged or tested beyond the author's own setup.

## AI-generated code disclaimer

This project was written with AI assistance (Claude Code). The author is lazy and has not reviewed all of the code. Read it before relying on it, especially the D-Bus, ctypes and layer-shell parts, the Windows hotkey and Credential Manager code, and the handling of the access token. Use at your own risk.

## License

Copyright (C) 2026 Shainure.

HASS Quickpanel is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. See [LICENSE](LICENSE).

It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.
