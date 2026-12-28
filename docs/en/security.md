[Tiếng Việt](../security.md) · **English**

# Security

| Layer | Default | Does not protect against |
|---|---|---|
| [Incoming firewall](#incoming) | Blocks everything except RDP from the local network and Tailscale | Ports that Docker opens to the network |
| [Outgoing firewall](#outgoing) | Asks about every new connection | Containers, virtual machines |
| [App permissions](#clipboard-camera-microphone) | Asks before an app reads the clipboard or uses camera or microphone | Malware running as your user |
| [Encrypted DNS](#dns) | Quad9 (default) or your NextDNS profile, over DNS-over-TLS | The IP addresses you connect to |
| [Vault](#vault) | LUKS2, AES-256-XTS, Argon2id | A weak password, a tampered USB drive |

These layers limit data collection and unwanted connections by apps. They are no substitute for not running malicious
software: a program running as your user can abuse an app that is already allowed.

## Firewall

### Incoming

Open ports in **System Settings → Firewall**, or with `ufw`:

```
sudo ufw allow from 192.168.1.20 to any port 22000
sudo ufw status numbered
sudo ufw delete NUMBER
```

The vault keeps these rules, but not the default policy (Incoming/Outgoing) if you change it.

### Outgoing

Change the mode in **Outgoing connections** in the menu, from the firewall icon, or with `bi-outbound strict|normal|open`.

| Mode | Behaviour |
|---|---|
| **Strict** (default) | Asks about every new connection |
| **Normal** | Lets apps installed by the system reach popular sites. Asks about the rest, see [details](#what-normal-mode-trusts) |
| **Open** | Allows everything, with a warning repeated every hour |

A question says which app wants to reach which site, which organisation runs it and what kind of site it is. The answer can
apply to one site, to all sites of that organisation, or to the whole app. Without an answer in 45 seconds the connection is
blocked for a minute.

- Your blocking rules win in every mode. See and edit them in **OpenSnitch → Rules**.
- The system's own connections are not asked about: DNS, clock, network setup, software updates, apps you click to install,
  and the lookup lists.
- Rules by domain name work for apps that look names up through the system. Apps that connect to an IP address or use their
  own DNS need rules by address or by app.
- When the firewall stops or is overloaded, connections are blocked, not let through. If the network fails unexpectedly,
  check `systemctl status opensnitch bi-gate`.
- Windows apps are told apart by their Wine environment (`WINEPREFIX`). A program that intends to can still pose as another.

#### What Normal mode trusts

A connection is allowed without asking only if **both** hold:

| Condition | Details |
|---|---|
| **An app installed by the system** | In `/usr` or `/opt`, such as Brave, OnlyOffice, VS Code. Still asked: scripts (Python, bash, Node…), download tools (`curl`, `wget`…), Windows apps, programs run from your folders |
| **A popular site** | About 95,800 domains: the 100,000 most visited ones plus what bi-os needs, minus the groups below |

Not trusted however popular: phishing and malware sites; services that host them (`weebly.com`, `glitch.me`); trackers;
adult, gambling, piracy, proxy and link shortener sites; file sharing and paste sites (`mega.nz`, `pastebin.com`); places
where anyone can publish (`github.io`, `amazonaws.com`).

**Limits:** `google.com` and `zaloapp.com` are trusted although some malicious pages sit under them, because you would be
asked constantly otherwise. An installed app can still send data through trusted sites such as Telegram, Discord, GitHub or
Google Drive. For tighter control use **Strict**.

**The lookup lists** are on your computer, so no one learns which sites you visit. They update weekly; a session in memory
without the vault updates when you press **Update now**. Sources: DuckDuckGo Tracker Radar (non-commercial use only),
Université Toulouse Capitole, Tranco, iptoasn, Public Suffix List.

## Clipboard, camera, microphone

Without an answer in 45 seconds a request is refused; the app is asked about again after a minute. These questions and the
firewall's appear one at a time, and buttons work only after one second to prevent stray clicks.

| Kind | Asked when | After you allow |
|---|---|---|
| **Clipboard** | An app reads it by itself. Not when you paste with `Ctrl+V`, `Shift+Insert` or the middle button | Paste again if nothing appeared |
| **Camera** | An app starts filming | Turn the camera on again in the app |
| **Microphone and system sound** | An app starts recording; while waiting it hears silence | Carries on |

The eye icon in the system tray lets you:

- turn asking on or off for each kind;
- see and withdraw answers under **Your answers…**;
- clear the clipboard at once, or turn off its automatic clearing after 2 minutes.

KDE asks on its own when an app records the screen. The system's location service (GeoClue) is off, and Brave and Chrome are blocked from reading
your location. Websites can still guess your area from your IP address.

**Limits:** Python and bash scripts are allowed per run only. Web pages in Brave are asked about by Brave. Clipboard control
works only with the exact KWin version of the image; if KWin is replaced, the computer says so.

## DNS

All apps use the system's encrypted DNS. You choose one of two:

| Choice | Who answers your lookups | Blocking and logs |
|---|---|---|
| **Quad9** (default) | Quad9's public servers | As Quad9's policy says |
| **NextDNS** | Your profile at NextDNS | As your account is set; NextDNS holds the logs, with the computer name if you set one |

[How to choose NextDNS](user-guide.md#use-your-nextdns-profile). Good to know:

- If Quad9 or NextDNS does not answer, lookups stop rather than go to another server.
- Encrypted DNS hides your lookups on the way, but whoever answers them still sees which sites you ask for.
- **Wi-Fi sign-in page** turns encrypted DNS off for 5 minutes. The Wi-Fi network can then see your lookups.
- With a WireGuard tunnel that has its own DNS, that DNS is used for the tunnel.
- DNS in containers is not encrypted.

## Remote desktop

- The firewall accepts RDP only from local network and Tailscale addresses. The internet, other VPNs, mobile networks,
  containers and virtual machines are blocked.
- **Public Wi-Fi is a local network too.** Others on it can see the RDP port and try passwords. If you take the computer out
  often, choose *Only Tailscale*.
- **Do not forward port 3389 on your router.** Some routers rewrite the caller's address into a local one, which the
  firewall cannot tell apart.
- The RDP password also opens the vault, unless the image has [your own account](user-guide.md#account-for-the-session-in-memory).
  Do not type it on a computer you do not trust.
- With your own account the RDP port is open in **every session in memory**, also when you boot the drive on an unknown
  network.
- With *Also right after the computer has started*, the port opens at power-on, also on unknown networks, and autostart apps
  run before anyone has typed a password. Someone at the computer sees only the lock screen.
- Someone signed in remotely can hear the computer's sound without further questions.
- Devices in your Tailscale network can reach every port of the computer, not only RDP.

## Vault

Contents and file names cannot be read without the password. The vault does not protect against:

- **A weak password.** Use 5–6 random words.
- **Access while the computer is running.** Lock the screen when you leave.
- **A tampered USB drive.** The system part is not encrypted. If the drive was out of your hands, rewrite it with
  `bi-usb update` from another computer before typing the password.
- **Being noticed.** Whoever examines the drive sees that there is an encrypted area.

## AI machine

| From inside the machine | Reachable |
|---|---|
| Internet | Yes, and the firewall **does not ask** |
| Home network, Tailscale, containers, other virtual machines | No |
| bi-os | No, except for getting a network address and looking up names |
| Your files, USB, sound, camera | No |
| Clipboard | Can write, cannot read |

The wall is a rule table of its own (`/usr/share/bi-os/ai-wall.nft`), in place before the network. Tailscale's and Docker's
rules cannot get past it, and the machine does not start without it.

- **The AI can send out anything you put into the machine.** Bring only the project at hand, with a key that opens only that
  project. Do not copy `~/.ssh` or password files.
- **Back to the clean state** also removes the Claude sign-in and keys in the machine. After **Keep it as the clean state**
  they stay, together with whatever the AI left earlier.
- A program running as your user on bi-os can enter the machine over SSH and use that route to the internet without being
  asked by the firewall.
- A flaw in KVM or QEMU could let something escape. Ubuntu fixes both through normal updates.

## The account in the image

With `account.sh`, the image and the USB drive hold a yescrypt hash of the password on the unencrypted part. Whoever gets the
drive can try to guess it. Each try costs 128 MB of memory, so a long password stays safe and a short or common one does not.

## Brave

| Topic | Setting |
|---|---|
| Ads, tracking | Full uBlock Origin with the Vietnamese filter, also in private windows |
| Fingerprinting | Random data per site and per session |
| WebRTC | Does not reveal your IP address |
| HTTPS | Required; asks before opening an unencrypted page |
| Turned off | Wallet, Leo AI, Rewards, VPN, News, Talk, Playlist, Speedreader, measurement, page translation |
| Autofill | All off: no saving or filling of passwords, passkeys, addresses, cards, documents |

Passwords saved earlier in Brave are not deleted; remove them at `brave://password-manager`. To use one of the settings
again, delete its line in `/etc/brave/policies/managed/bi.json` and reopen Brave.

Websites still see your IP address. To hide it use WireGuard or Brave's Tor window. Chrome keeps nearly its default
settings; use it only for sites that do not work in Brave.

## OKX Wallet

| Check | Purpose |
|---|---|
| OKX's signature, Google's signature, hash | Catch fake or altered files |
| Advice to wait 7 days for a new version | Avoid a freshly published malicious update |
| No self-update; a notice when a new version wants more permissions | You approve every change |
| A Brave profile of its own | Apart from other extensions and sites |
| Files compared at every start | Catch changes after installation |

These steps do not rule out faults of OKX's own. For large sums use a hardware wallet; write the recovery phrase on paper,
never photograph it or type it into a website.

## Where software comes from

- External repositories are verified with pinned signing keys, and each may only provide its own packages.
- FluxDown is not signed; only the SHA-256 published by GitHub can be compared. Its extension can read cookies and page
  contents; turn it off in `brave://extensions` if unused.
- Soia is built from source, without the part that reports installations to a server. The library `libsoia_utils` exists as
  a binary only.
- Note## is pinned to the version whose source was reviewed.
- Docker and KVM add your user to the `docker` and `libvirt` groups, both equivalent to administrator rights.
- Virtual machines you create yourself can reach devices on your home network and Tailscale, but not bi-os. Blocking them
  with `ufw` is not enough, because Tailscale puts its allow rules first. For a machine that only reaches the internet, use
  the [AI machine](#ai-machine).
