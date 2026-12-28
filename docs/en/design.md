[Tiếng Việt](../design.md) · **English**

# Design

## Goals

- Run from a USB drive, entirely in memory, without writing anything to the computer's disks.
- Keep selected data in an encrypted area of the USB drive.
- Install to a disk with full disk encryption.
- A firewall, WireGuard, a tracking-resistant browser, Vietnamese input and an office suite that work out of the box.

**Out of scope:** publishing ready-made ISO files, ARM or 32-bit computers, hiding that the encrypted area exists.

## Rules that must hold

1. A clean session leaves no data on the USB drive or on any disk, swap included.
2. Updating the USB drive keeps the encrypted area.
3. If the encrypted area cannot be opened, the computer says so clearly, so that nobody believes data is being saved.
4. When the firewall is overloaded or stops, connections are blocked rather than let through.
5. The image boots with Secure Boot enabled.

## How it works

```
build.sh ──► rootfs (Ubuntu + overlay + patches) ──► squashfs ──► bi-os.iso
                                                                     │
                              ┌──────────────────────────────────────┤
                              ▼                                      ▼
                  USB drive: the system (read only)        Disk: Calamares,
                           + vault (LUKS2)                 full disk encryption
```

| Part | Role | Source |
|---|---|---|
| Vault | Opens the encrypted area at startup and mounts each item in its place | `src/bi_vault` |
| USB tool | Updates the system on a USB drive and keeps the vault | `src/bi_usb.py` |
| Outgoing firewall | Three modes, the questions and the lookup lists; runs on a patched OpenSnitch | `src/bi_firewall` |
| App permissions | Clipboard through a KWin plugin; camera and microphone through BPF LSM and WirePlumber | `src/bi_clipboard`, `src/bi_privacy` |
| DNS | Quad9 or NextDNS | `src/bi_dns` |
| Remote desktop | Who may connect, a screen that fits the device, marked letters from a phone; runs on a patched lamco-rdp-server | `src/bi_rdp`, `src/bi_letters` |
| AI machine | Creates an Ubuntu virtual machine with Claude Code, walled off from the home network, with a way back to a clean state | `src/bi_ai` |
| Install-on-click apps | Adds a repository with a pinned key, then installs | `src/bi_get`, `src/bi_okx` |

## Choices

| Topic | Chosen | Alternatives and why not |
|---|---|---|
| Base | Ubuntu 26.04 LTS | 26.10: supported for 9 months only |
| Kernel | Signed 7.3, from the 26.10 archive | 7.0 of 26.04: older. Mainline: not signed |
| Desktop | KDE Plasma on Wayland | LXQt on X11: apps can read each other's keys and screen |
| Data when running in memory | Clean by default, vault optional, written straight to USB | Always clean: set up again each time. Keep everything: defeats a session in memory. Copy to memory and save later: costs memory, easy to forget |
| Browser | Brave | Helium: still young. Ubuntu's Chromium: snap only |
| Ad blocking | Full uBlock Origin | Brave's blocker: fetches its filters after opening and misses first-party ads |
| Outgoing firewall | Patched OpenSnitch 1.6.9 | Unpatched: lets connections through when overloaded or crashed |
| Looking up site names | Lists on the computer | An online service: it would learn which sites you visit |
| Clipboard permission | Asks only when an app reads by itself | Asking on every paste too: so annoying that it would be switched off |
| Office fonts | Microsoft's free fonts, plus those you take from your Windows | Font collections on the web: no license, nothing to verify them against |

Reasons and trade-offs of the smaller decisions: [decisions.md](decisions.md).
