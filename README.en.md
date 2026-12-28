[Tiếng Việt](README.md) · **English**

# bi-os

**Your own computer on a USB drive: Vietnamese typing from the first boot, and apps ask before they send data out.**

bi-os is an Ubuntu 26.04 remix made for Vietnamese users who care about privacy. Boot from a USB drive and work entirely
in memory without writing anything to the computer's disks. If you like it, install it with full disk encryption.

This repository holds the recipe to **build the ISO yourself**. There is no ready-made ISO to download.

![Typing Vietnamese in Note## and OnlyOffice, then the firewall asking before curl connects out](docs/media/demo.gif)

Filmed in a virtual machine from an ISO built with this recipe: typing Vietnamese, fixing a word typed in the wrong mode, and
the firewall asking before a command connects out. [Watch the video](docs/media/demo.mp4).

## What you get

### Zalo on Linux, with Vietnamese typing
- **The Windows version of Zalo runs through Wine GUI**, preinstalled in bi-os. Vietnamese typing works and it has been stable
  in real use on the author's computer.
- Zalo is not bundled: download its installer from Zalo's official site and double-click it. The first time, install Wine
  from Wine GUI.
- The bi-os firewall asks when Zalo connects out; allow it to use Zalo.
- **Not tested:** voice and video calls (microphone, speaker, camera).
- bi-os is not affiliated with or endorsed by Zalo or VNG.

### Vietnamese typing, nothing to install
- **Ngó Sen (Telex)** is on from the start, without underlining. `Ctrl+Shift` switches English/Vietnamese, per app.
- Typed `vieetj` while in English? Press `Ctrl+Shift`, Ngó Sen offers to fix it, and
  `Enter` makes it `việt`.
- Vietnamese is off in the terminal, menus and system search fields, so commands stay as typed.
- Controlling the computer from a phone, you can type marked letters with the phone's own keyboard.

### Vietnamese documents and software
- **OnlyOffice** with familiar Windows fonts such as Times New Roman and Arial.
- **Wine GUI** for Windows programs: double-click an `.exe` or `.msi`. Vietnamese text displays correctly, including old
  software written for `.VnTime` and `VNI-Times`.
- **Brave** with uBlock Origin and the Vietnamese ad filter.

### Privacy on a computer that is not yours
- **A session in memory leaves nothing** on the computer's disks, swap included.
- An **encrypted vault** (LUKS2) on the same USB drive keeps only what you choose: Wi-Fi, settings, the `Saved` folder…
- The **firewall asks first** when an app connects out, and says where to. Encrypted DNS, WireGuard and NextDNS.
- **Clipboard, camera, microphone**: apps need your permission.

### DNS with your own NextDNS profile

Name lookups are encrypted from the start (Quad9 by default). If you use [NextDNS](https://nextdns.io), open **DNS** in the
menu and paste your **Profile ID**: the block lists and rules of your profile then apply to the whole computer, not just the
browser. No password or API key is needed. [How](docs/en/user-guide.md#network).

### Your computer at home, from your phone
A built-in RDP server: use **Windows App** on iPhone or Android, and the screen resizes to fit the phone. By default it
accepts connections only from your local network and Tailscale.

Two things to know:

- In a session from USB or in memory, remote desktop **stays closed** while the account has no password. Set one first.
- To reach the computer from outside your home, install **Tailscale** (one click) and have a Tailscale account.

The phone fixes are patches to one version of the RDP server. If its maker releases a newer one before the recipe is
updated, your image gets the original server without these fixes.

### Apps on demand
Preinstalled: Brave, OnlyOffice, Soia, Note##, foot, btop, Gwenview (pictures), Wine GUI. Downloaded on click: Chrome, VS Code, Claude Code,
Docker, KVM, Tailscale, Syncthing, FluxDown, OKX Wallet, and a **separate virtual machine for AI**, so that an AI can work
without touching your files.

> The system interface is in **English**, the clock in UTC. The Vietnamese support is in input, fonts, text display and
> the documentation.

### Small things that help

- **Three firewall modes:** ask about every connection, let well-known sites through, or open everything while you
  troubleshoot.
- **Update the USB drive and keep the Vault:** write a new image with `bi-usb update`.
- **Hotel and café Wi-Fi:** open **Wi-Fi sign-in page** to get past the login page.

## Requirements

| Part | Requirement |
|---|---|
| Computer running bi-os | 64-bit Intel or AMD, UEFI boot |
| Memory | 8 GB to run in memory, at least 4 GB to run from USB |
| USB drive | 16 GB or more |
| Computer building the ISO | Ubuntu 24.04 or later, or WSL2, with 30 GB free. Others: [use Docker](docs/en/development.md#building-with-docker) |

## Getting started

### 1. Build the image

```
sudo apt install 7zip cabextract curl dosfstools gcc git golang-go gpg libmnl-dev \
    libnetfilter-queue-dev mmdebstrap mtools patch pkg-config protobuf-compiler \
    python3-websockets rsync squashfs-tools ubuntu-keyring wimtools xdotool xorriso \
    xvfb xz-utils
sudo ./build.sh
```

The result is `out/bi-os.iso`, about 2.6 GB. The first build takes about 50 minutes on 4 cores; later ones are faster.
Under WSL2 put the repository in your Linux home folder (`~`), not under `/mnt/c`.

**On Windows?** You can build on the same computer with WSL2 (Linux running inside Windows).
[Step by step](docs/en/development.md#build-on-windows).

### 2. Write it to a USB drive

Use [balenaEtcher](https://etcher.balena.io), Rufus (**DD** mode) or the command below. Everything on the drive is erased;
check its name with `lsblk` first.

```
sudo dd if=out/bi-os.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

### 3. Boot

| Menu entry | When to use it |
|---|---|
| **Run bi-os in RAM** | The default. Remove the drive when the computer says *You can remove the USB drive* |
| **Run bi-os from USB** | Little memory. Keep the drive in |
| **Install bi-os to disk** | Install to a disk; full disk encryption is preselected |

The first two write nothing to the disks. Data is gone at shutdown, except what the
[vault](docs/en/user-guide.md#vault) keeps.

## Measured in a virtual machine

Medians of 3 runs, next to the live session of Ubuntu 26.04.1.

| | From kernel start to the desktop starting | Memory in use after 150 seconds |
|---|---|---|
| bi-os, **Run bi-os from USB** | 9.1 s | 1.3 GB |
| bi-os, **Run bi-os in RAM** | 10.1 s | 3.7 GB |
| Ubuntu 26.04.1 live | 43.5 s | 1.4 GB |

Method: a QEMU/KVM machine with 4 cores, 8 GB of memory and no network; the USB drive is a disk file. Please note:

- The time leaves out firmware and boot menu. A real computer with a real USB stick is slower.
- Ubuntu's live session had its installer window open, so memory use is **about the same**; do not read it as bi-os being
  lighter.
- Running in memory costs about 2.4 GB more, because the whole system is copied there. In return you can remove the drive.

## Limitations

- The protections **limit** what apps can collect; they do not make the computer invulnerable. See
  [Security](docs/en/security.md) for what each one cannot stop.
- Docker containers and virtual machines bypass the outgoing firewall.
- No NVIDIA driver and no printing system. On a disk installation they can be added with `apt`.
- KDE Plasma, KWin, OpenSnitch and the RDP server are held at their versions, so they get fixes only with a new image.
- OnlyOffice may drop the first "ư" or "ơ" in a newly opened document when you type very fast; see
  [the workaround](docs/en/user-guide.md#typing-vietnamese).

## Documentation

| Document | Contents |
|---|---|
| [User guide](docs/en/user-guide.md) | Vault, updates, network, apps, typing Vietnamese |
| [Security](docs/en/security.md) | Firewall, app permissions, RDP, and the limits of each layer |
| [Development](docs/en/development.md) | Build options, tests, releases |
| [Design](docs/en/design.md) | Goals, structure and the choices made |
| [Decisions](docs/en/decisions.md) | Reasons and trade-offs of each technical decision |

## Support the project

bi-os is free, and the whole recipe is open source. If it is useful to you, you can help:

- **[Sponsor it](https://github.com/sponsors/LongCX)** to help keep the project maintained and tested.
- **Tell how it runs on your computer** in [Issues](https://github.com/LongCX/bi-os/issues). Reports from real machines and a
  star on the repository are both welcome.

Sponsoring is a gift. It buys neither support nor a say in what comes next.

## License

The build recipe and the programs of bi-os are under the [Apache License 2.0](LICENSE), with the exceptions named in
[NOTICE](NOTICE). Software downloaded during the build keeps its own license. Two things to know before you use it:

- **The RDP server (lamco-rdp-server) is not open source.** It is under BUSL 1.1. Production use is free only in certain
  cases, such as running a single server instance, a non-profit organisation, or non-commercial education and research, and
  never for competing with its maker. bi-os applies patches of its own to it. The full terms are in
  [its license](https://github.com/lamco-admin/lamco-rdp-server/blob/main/LICENSE).
- **The firewall's lookup lists** use [DuckDuckGo Tracker Radar](https://github.com/duckduckgo/tracker-radar) data by
  DuckDuckGo, under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): attribution required,
  non-commercial use only. They also use data from Tranco, Université Toulouse Capitole, iptoasn and the Public Suffix List.

### Do not share the ISO you build

The ISO is for your own use. Please do not publish it or hand it on, because:

- it contains Microsoft's core Windows fonts, which may not be redistributed this way;
- it contains a modified lamco-rdp-server;
- Soia comes with `libsoia_utils`, a binary-only library shipped next to GPL code;
- the system still carries Ubuntu branding.

Ubuntu is a trademark of Canonical; bi-os is not affiliated with Canonical.
