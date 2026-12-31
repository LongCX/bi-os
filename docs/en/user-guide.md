[Tiếng Việt](../user-guide.md) · **English**

# User guide

- [Account for the session in memory](#account-for-the-session-in-memory)
- [Vault](#vault)
- [Updating](#updating)
- [Network](#network)
- [Remote desktop](#remote-desktop)
- [Typing Vietnamese](#typing-vietnamese)
- [Preinstalled apps](#preinstalled-apps)
- [Install-on-click apps](#install-on-click-apps)
- [Windows apps](#windows-apps)
- [OKX Wallet](#okx-wallet)
- [Terminal](#terminal)
- [Look and screens](#look-and-screens)

The firewall and app permissions are described in [Security](security.md).

## Account for the session in memory

By default a session in memory or from USB uses the account `bi`, without a password. To have your own name and password
at every start, create the account once on the computer that builds the image, then build again:

```
./account.sh
sudo ./build.sh
```

| | Default account `bi` | Your own account |
|---|---|---|
| Desktop at startup | Automatic | Automatic |
| Unlocking the screen, `sudo` | No password asked | Asks for your password |
| Remote desktop | Closed until a password is set | **Open at once** to the local network and Tailscale |
| When the vault opens | The vault password becomes the account password | Two separate passwords |

- The password is stored hashed in the image, on the unencrypted part of the USB drive. Use a long one, **different from the
  vault password**, and do not give this image to others.
- If you already have a vault, changing the account name can make some apps look for the old folder (`/home/bi`). Choose the
  name before creating the vault.
- To drop your account: `./account.sh --remove`, then build again. A disk installation does not use it; the installer asks
  on its own.

## Vault

The vault is an encrypted partition on the USB drive that keeps the items you choose between sessions. Create it from
**Vault** in the menu or with `sudo bi-vault create`. From the next start the computer asks for its password; leave it empty
for a clean session.

| Kept by default | Not kept by default |
|---|---|
| Wi-Fi, WireGuard, DNS choice | Browser profile |
| Firewall rules and mode | Words learned by Ngó Sen |
| Clipboard, camera, microphone permissions | Docker data |
| RDP and Tailscale settings | Virtual machines |
| Syncthing and the `Sync` folder | OKX Wallet |
| The `Saved` folder | |
| Claude Code, VS Code, FluxDown | |
| Installers of apps you added | |

- Keep the drive in for the whole session and shut down before removing it. If it is pulled out, the computer says at once
  that changes are no longer saved; files saved in the previous 10 seconds or so may be lost or empty.
- The vault password also unlocks the screen and `sudo` in that session, unless the image has
  [your own account](#account-for-the-session-in-memory).
- Turn items on or off in the **Vault** window, or with `sudo bi-vault enable browser` and `sudo bi-vault disable browser`.
  An item turned off stops being kept from the next start; add `--purge` to delete the saved copy at once.
- **A forgotten password or a broken drive cannot be recovered from.** Back up what matters. To create an empty vault
  again, choose *I forgot the password* in the Vault window.

## Updating

### USB drive

Updates installed in a session in memory are gone at shutdown. Build a new image every month and update the drive; the
vault is kept:

```
sudo ./build.sh
sudo bi-usb update out/bi-os.iso /dev/sdX
```

- `bi-usb` is part of bi-os and refuses any drive that is not a bi-os drive. On another Linux computer install
  `gdisk fdisk xorriso` and run `sudo python3 src/bi_usb.py update …`.
- To update the drive you are using, start with **Run bi-os in RAM** and leave the password empty.
- If you overwrote the drive with Etcher or `dd`, get the vault back with `sudo bi-usb repair /dev/sdX`.

### Disk installation

Use `sudo apt update && sudo apt upgrade` as on Ubuntu.

| Part | On upgrade |
|---|---|
| Kernel, drivers, system libraries, apps | Updated |
| KDE Plasma, KWin, OpenSnitch | Held, so that the bi-os patches stay |

`apt` reports the held packages as *kept back*; this is intended. They also get no security fixes until you reinstall from
a newer image. To release them and lose the patches: `sudo apt-mark unhold $(apt-mark showhold)`.

## Network

- **WireGuard:** network icon → Configure → **+** → *Import VPN connection*, and pick the `.conf` file.
- **NextDNS:** see [below](#use-your-nextdns-profile).
- **Firewall:** change the mode in the **Outgoing connections** menu, or with `bi-outbound strict|normal|open`. `strict`
  (default) asks about every new connection, `normal` lets well-known sites through, `open` lets everything out. See the
  [details](security.md#outgoing).
- **Wi-Fi with a sign-in page** (hotels, cafés): open **Wi-Fi sign-in page**. Encrypted DNS is off for 5 minutes, then
  turns itself on again.

### Use your NextDNS profile

1. Sign in at [my.nextdns.io](https://my.nextdns.io), open **Setup** and copy the **Profile ID** (a short code such as `abc123`).
2. Open **DNS** in the menu, choose *NextDNS* and paste it. A link to the profile works too.
3. The computer name is optional; if set, it shows in the NextDNS logs.

The computer then asks NextDNS whether the right profile is in use. If not, you can keep it or go back.

- What is blocked and logged follows the settings of your NextDNS account. The logs are held by NextDNS.
- Lookups are always encrypted. If NextDNS does not answer, they stop rather than go to another server.
- To keep the choice after shutdown (when running from USB), create a [Vault](#vault). The item for Wi-Fi and DNS is on by default.
- Commands: `bi-dns nextdns abc123 "Name"`, `bi-dns quad9`, `bi-dns status`.

## Remote desktop

The RDP server is on. From Windows open **Remote Desktop Connection**, enter the computer's address and sign in with your
bi-os account. The address is shown under **Remote desktop** in the menu. The first time, Windows warns about a self-signed
certificate; it is your own computer's.

| Choice | Accepts connections from |
|---|---|
| **My network and Tailscale** (default) | Your local network and your Tailscale |
| **Only Tailscale** | Your Tailscale |
| **Nobody** | No one; the port is closed |

- The port opens only when the account has a password. In a session in memory, open the vault, choose *Set a password*, or
  use [your own account](#account-for-the-session-in-memory).
- **Connecting right after a restart:** by default someone has to sign in at the computer once, because RDP shares the
  running desktop. To do without, tick **Also right after the computer has started** in the *Remote desktop* window, or run
  `bi-rdp startup on`. The computer then opens the desktop and locks the screen at once. Disk installations only.
  - With an encrypted disk the computer still waits for the disk password at every start.
  - If you sign out and in again, the screen is locked once too.
- **The screen fits the device that connects** and returns to normal a minute after it disconnects:

  | Connecting from | The bi-os screen becomes |
  |---|---|
  | iPhone, Android on Wi-Fi | The phone's exact pixels, such as 2552×1178, with everything scaled to match |
  | iPhone, Android on 4G/5G | Same proportions, short side 720, such as 1560×720: about three times lighter |
  | PC | The PC's resolution and text size. Resizing the window resizes the screen |
  | Tablet | Same proportions, no larger than the computer's own screen |

  If the computer's screen does not take that size, a smaller one with the same proportions is used. When a phone connects,
  menus and windows appear at once, without animation. To turn this off: `systemctl --user mask --now bi-rdp-fit`.
- **The computer's own screen is dark** while someone controls it remotely. To keep it lit:
  `touch ~/.config/bi-rdp-keep-lit`; delete that file to go back.
- The computer locks as soon as that person disconnects. The desktop size and the dark screen are kept for another minute;
  come back within it (after switching apps or networks) and the picture is there at once.
- After several wrong passwords the port closes; choose *Start again* to reopen it.
- The computer does not go to sleep by itself, so it stays reachable. Closing a laptop's lid still suspends it.
- [lamco-rdp-server](https://github.com/lamco-admin/lamco-rdp-server) is under the BUSL 1.1 license, which is not open source; see the [README](../../README.en.md#license) for when it is free.

### From a Windows PC

The PC gets H.264, encoded by the bi-os processor, which makes red and dark blue text a little dull. If you need exact
colours, or scrolling stutters, try the phone's way of sending pictures: in the `[egfx]` section of
`~/.config/lamco-rdp-server/config.toml`, change the line `codec` to `codec = "progressive"` (add it if there is none), then
run `systemctl --user restart app-io.lamco.rdp-server`. Text and scrolling get much faster, video takes more bandwidth. Change
it back to `"avc420"` to return.

There may be only one `codec` line in that section. With two, or with a misspelled value, the server does not start, and you can
no longer get in from outside.

### From a phone

Use Microsoft's **Windows App** (iPhone, Android).

| To | Do this |
|---|---|
| Rotate | *Display → Orientation → Auto-Adjust*; the bi-os screen follows |
| Scroll and zoom as on the phone | *Direct touch* mode: swipe with one finger, pinch to zoom |
| Click precisely, right-click | *Mouse pointer* mode: tap with two fingers to right-click, drag two to scroll |
| Type with the phone's Vietnamese keyboard | Turn Ngó Sen off first with `Ctrl+Shift`, so letters are not composed twice |
| Type Telex with Ngó Sen | Keep the phone's keyboard in English |

**If it is not smooth:**

| Symptom | What to do |
|---|---|
| Slow on 4G/5G | Run `tailscale status` on bi-os while connected. `relay` on the phone's line means a detour. To go `direct`, enable IPv6 on your home router or forward UDP port 41641 to the bi-os computer. Do not open port 3389 |
| Occasional stalls on Wi-Fi | Cable the bi-os computer, put the phone on 5 GHz, try router channel 44 then 149 |
| Streaks or wrong patches after scrolling | Add `move_parts = false` under `[egfx]` in `~/.config/lamco-rdp-server/config.toml`, then `systemctl --user restart app-io.lamco.rdp-server`. Scrolling gets heavier |
| In a browser or on a PC, scrolling lags more and more | Change `flow_control` to `"count"` under `[egfx]` in `~/.config/lamco-rdp-server/config.toml` (add the line if there is none), then `systemctl --user restart app-io.lamco.rdp-server`. Fewer frames arrive then |
| Clicks miss the arrow | Click the screen corners a few times, then see how the device reports them: `journalctl --user-unit=app-io.lamco.rdp-server -b \| grep "client clicked"` |

See also the [security notes on RDP](security.md#remote-desktop).

## Typing Vietnamese

Ngó Sen (Telex) is on, without underlining.

| Key | Effect |
|---|---|
| `Ctrl+Shift` | Switch English/Vietnamese; each app remembers its own |
| `` ` `` | Change the input mode for the current app, when it types wrongly |

- Vietnamese is off in the terminal, menus and system search fields.
- Type `vieetj` and only then press `Ctrl+Shift`, and Ngó Sen offers to turn it into `việt`: `Enter` accepts, `Tab` or `Esc` keeps it. Turn this off with *Retype text typed
  before switching on* in Ngó Sen Settings.
- OnlyOffice may drop a letter on the first "ư" or "ơ" in a newly opened document when you type very fast. To avoid it,
  press `` ` `` then `q` to use the underlined mode in OnlyOffice only.
- Spell checking is off. Turn it on in OnlyOffice: *File → Advanced Settings → Spell checking*; in Brave: *Settings →
  Languages*.

## Preinstalled apps

| App | Notes |
|---|---|
| **Brave** | uBlock Origin with the Vietnamese filter; DuckDuckGo search. WebRTC is restricted, so video calls on the web may be poor; change it in *Settings → Privacy → WebRTC* |
| **OnlyOffice** | Free Windows fonts included. For Calibri, Cambria, Segoe UI see [fonts/README.md](../../fonts/README.md). Emoji are black and white only |
| **Gwenview** | View, rotate, crop pictures: JPG, PNG, WebP, GIF, SVG, AVIF, iPhone HEIC, camera RAW |
| **Soia** | Media player. Cannot be controlled from a phone. Network drive passwords are stored in plain text. YouTube links need `sudo apt install yt-dlp` |
| **btop** | Processor, memory, disk, network and process monitor. Open it from the menu or type `btop` |
| **Note##** | A Notepad++ style editor. Keeps drafts of unsaved files |

## Install-on-click apps

These have an icon in the menu but take no space yet. Click to download the latest version, install and open it. Command:
`bi-get docker`; `bi-get` alone lists them.

| App | Download | Source |
|---|---|---|
| Syncthing | 12 MB | Syncthing's signed repository |
| Claude Code | 165 MB | Anthropic's signed repository |
| Google Chrome | 145 MB | Google's signed repository |
| Visual Studio Code | 252 MB | Microsoft's signed repository |
| Docker (Engine, Compose, Buildx) | 80 MB | Docker's signed repository |
| Virtual machines (KVM, libvirt, virt-manager) | 110 MB | Ubuntu |
| [AI machine](#ai-machine) | 750 MB, plus 110 MB without KVM | Ubuntu's signed cloud image, Anthropic's repository |
| Tailscale | 41 MB | Tailscale's signed repository |
| FluxDown and its browser extension | 40 MB | The author's GitHub, **not signed** |

- **Sessions in memory:** apps are gone at shutdown. With the vault open, installers are kept and need no download next time.
- **Docker** starts at your first `docker` command. Container ports are open to this computer only; to open one to the
  network give the address: `-p 0.0.0.0:8080:80`.
- **Docker and virtual machines** use much memory in a session in memory; better on a disk installation.

**Syncthing and the firewall:** bi-os blocks incoming connections and opens no port for Syncthing by itself. For your
computers at home to connect directly, allow your own network (replace `192.168.1.0/24` with yours):

```
sudo ufw allow from 192.168.1.0/24 to any port 22000
sudo ufw allow from 192.168.1.0/24 to any port 21027 proto udp
```

## AI machine

**AI machine** in the menu is a separate Ubuntu computer with Claude Code, where an AI can install and change anything
without touching your files. The first click asks and creates it in a few minutes; later clicks open a terminal in it. Go to
your project folder and run one of:

```
claude                                  # asks you when needed
claude --permission-mode auto           # works alone, a filter stops risky steps
claude --dangerously-skip-permissions   # asks nothing
```

| To | Do this |
|---|---|
| Bring a project in | `git clone` in `~/work`, or right-click **AI machine → Its files** |
| See a website the AI is building | Open `http://ai-machine:3000` in Brave and allow it when the firewall asks |
| Throw away all changes | Right-click → **Back to the clean state** |
| Keep sign-ins and projects across resets | Right-click → **Keep it as the clean state** |
| Turn it off | Right-click → **Shut it down**. Closing the window leaves the AI working |
| Delete it | Right-click → **Remove it** |

- Commands: `bi-ai`, `bi-ai files|reset|keep|stop|remove`. Or `ssh ai-machine`.
- Needs 8 GB of memory and KVM. If bi-os reports no KVM, enable *Intel VT-x* or *SVM* in the BIOS.
- It uses half of the computer's memory, at most 8 GB; its disk grows up to 40 GB.
- In a session in memory it is gone at shutdown, unless the vault keeps **Virtual machines**.
- What the AI can reach: see [Security](security.md#ai-machine).

## Windows apps

Open **Wine GUI**, or double-click an `.exe` or `.msi`. The first time, install Wine from the app (240 MB download, 1.5 GB
on disk).

- Allow it when the firewall asks about Wine GUI. If you miss the question, Wine GUI tries again for about two minutes.
- Each app in Wine GUI is asked about separately when it goes online. Programs of the same app share the answer.
- In a session in memory, Wine and Windows apps are gone at shutdown, even with the vault. Better on a disk installation.

## OKX Wallet

Open **OKX Wallet** in the menu to install it. It runs in a Brave profile of its own and does not update itself. To keep the
wallet between sessions, turn on **OKX Wallet** in the Vault. Remove it with `bi-okx remove`. See
[the checks](security.md#okx-wallet).

## Terminal

foot, opened with `Ctrl+Alt+T`.

| Key | Effect |
|---|---|
| `Ctrl+Shift+N` | New window (foot has no tabs) |
| `Ctrl+Shift+C`, `Ctrl+Shift+V` | Copy, paste |
| `Ctrl+Shift+R` | Search |

If the desktop does not come up, press `Ctrl+Alt+F3` to sign in on a text screen; `Ctrl+Alt+F1` or `F2` returns.

To change colours and font size, copy `/etc/xdg/foot/foot.ini` to `~/.config/foot/` and edit it.

Some familiar commands run newer tools, with the old syntax:

| Command | Tool | Command | Tool |
|---|---|---|---|
| `ls` | eza | `find` | fd |
| `cat` | bat | `man` | tldr |
| `grep` | ripgrep | `cd` | zoxide |

- Only when the output goes to the screen. In scripts, pipes and redirections the original command runs.
- Options the new tool lacks are passed to the original.
- To call the original: `\ls`, `\man tar`. To turn it all off, edit `~/.bash_aliases`.

## Look and screens

- The interface is KDE's, unchanged: light Breeze, one panel at the bottom. Dark theme, wallpaper and layout are in
  *System Settings → Colors & Themes*, or right-click the desktop. bi-os windows follow your colours.
- Icons are the original ones: KDE's Breeze for the system, each publisher's own for apps.
- The screen turns off after 10 minutes without use (5 on battery), or 1 minute after locking. Change it in *System
  Settings → Power Management*.
- If you connect another monitor to the same port while the screen is off, press a key to wake it.
