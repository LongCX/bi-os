[Tiếng Việt](../decisions.md) · **English**

# Technical decisions

Decisions made while building bi-os, with reasons and trade-offs. The larger choices are in [Design](design.md).

## Building and updating

| Decision | Reason | Trade-off |
|---|---|---|
| Pin the signing key of every external repository; each may only provide its own packages | A compromised repository cannot replace system packages | A changed key or package name stops the build |
| Pin the versions of KWin and OpenSnitch, also on rebuilds | A patch never gets lost silently | No new security fixes until the version is moved |
| Hold all of KDE Plasma on disk installations, keep updating system libraries | The interface stays consistent; most fixes are in libraries | Plasma gets no fixes until the next image |
| Do not hold OnlyOffice and Brave | They need fixes quickly | OnlyOffice settings are reapplied after each update (automatic) |
| Warn and continue if the KWin patch does not apply; stop for OpenSnitch and clipboard control | The first is comfort, the others are security | The patch must be adapted before building on |
| Build Soia from source, with its own mpv 0.41 | The published files are unsigned and report installations | mpv is fixed only by a new image |
| Pin Note## to the reviewed version | A young project | Upgraded by hand |
| Download Wine GUI from its release with a pinned SHA-256; Wine is fetched when needed | No binaries in the repository; Wine takes 1.5 GB | Version moved by hand; 240 MB download at first use |
| 2 GB `/boot`, encryption preselected when installing | Safe by default | `/boot` may fill up after many kernels |

## Vault and clean sessions

| Decision | Reason | Trade-off |
|---|---|---|
| Argon2id uses at most 512 MB; passwords of 8 characters or more | Small computers can still open it | Guessing is a little cheaper |
| A clean session asks no administrator password | Like Ubuntu's live session | Whoever sits at the computer is administrator |
| Your account for sessions in memory is added at build time as a yescrypt hash | Works at once, without a vault | The image holds the hash; changing it means rebuilding |
| With your own account, `sudo` asks for its password and the vault password does not replace it | The vault password is not typed on other computers over RDP | Two passwords to remember |
| Turning an item off takes effect at the next start | Running apps may still be writing | Use `--purge` to delete at once |
| With the vault open, new data reaches USB after a few seconds instead of half a minute | Drives get pulled out and power fails; measured drop from about 35 to 6 seconds | Slightly more frequent writes |
| Docker and virtual machine data are not kept by default | They are large | Turn them on in the Vault when needed |
| A drive with a vault needs at least 14 GiB (a 16 GB stick) | Room for system and data | No vault on an 8 GB stick |

## Firewall and network

| Decision | Reason | Trade-off |
|---|---|---|
| No questions about the system's own connections | Otherwise the computer could not get online | Those connections show no question |
| Trusted sites are the 100,000 most popular, minus malicious ones, their hosts, trackers, adult, gambling, file sharing | Open data that updates; trusting a domain trusts all its subdomains | A hijacked popular site passes in Normal mode. `yandex.com` and `sharepoint.com` are asked about too |
| Normal mode applies only to apps installed by the system, not scripts, download tools or Wine | Those do what another program tells them | More questions for command line tools |
| Block for a minute after 45 seconds without an answer | Apps do not hang | A late answer waits for the next question |
| Tell Windows apps apart by `WINEPREFIX` | Wine opens TCP connections in `wineserver`, which does not know the `.exe` | Programs in one environment share answers; the variable can be faked |
| Containers and virtual machines are not asked about | OpenSnitch sees only the host's processes | Their connections are not controlled |
| Docker opens ports to this computer only | Docker goes around `ufw` | Opening to the network needs an explicit address |
| The wall around the AI machine is its own nftables table, not `ufw` | Tailscale and Docker put allow rules before `ufw`; a refusal in a separate table always holds | Not visible in `ufw status` |
| The AI machine reaches the internet without questions | An AI working alone has no one to answer | Data in the machine can be sent out |
| Claude Code in the machine comes from the signed repository, not `install.sh` | Verified with a pinned key, updates daily | New releases arrive about a day later |
| No kernel updates in the AI machine | 200 MB after every reset; that kernel is not what confines the AI | Run `sudo apt full-upgrade` inside for a newer one |
| DNS never falls back to another server | Names are not sent to someone you did not choose | No lookups when the chosen server is down |
| Mask `avahi-daemon` | Wine pulls it in, and it announces itself on the network | No automatic printer discovery. Undo: `sudo systemctl unmask avahi-daemon.service avahi-daemon.socket` |
| Location services off | Privacy | Map apps do not know where you are |

## Remote desktop

| Decision | Reason | Trade-off |
|---|---|---|
| Keep the port closed while the account has no password | Anyone on the network could walk in | A clean session needs a password first |
| Use the account password | Works right after installation | It is also the vault password |
| No further question when RDP shares screen and sound | Nobody is at the computer to answer | The password is the only protection behind the firewall |
| Lock the computer and restart the RDP server when the user leaves | Signing in remotely had unlocked the local screen | The port is closed for a few seconds after each session |
| Resize the screen to the connecting device, only after a successful sign-in | The server always sends the local size: stretched on phones, blurry or cropped on PCs | Relies on the server's log; if a new version words it differently the feature stops |
| Rebuild lamco-rdp-server 1.4.6 from source with patches | The published one loses marked letters typed on phones, misplaces the pointer at scales other than 100%, leaves stale pictures on phones after scrolling, sends slanted lines to computers whose width is no multiple of 64, and drops the last picture of a movement on a slow network | A few minutes longer to build; version moved by hand |
| Encode a picture only when it will not wait on the way: ask the Linux kernel how many bytes have not arrived and the phone how far it has drawn | A limit by number of frames lagged almost 1 second on 4G and stopped working when Microsoft's app stopped acknowledging | `max_frames_in_flight` is only a ceiling |
| Browsers and computers get every picture however far away they are: sending stops only while an acknowledgement is later than usual, and pictures that had to wait bring the bitrate down | The server counted the pictures that were not acknowledged, so with a delay of 50–100 ms it left out half of them: 24–27 frames per second while scrolling instead of 50–55 (measured with rdp-web, 5–50 Mbit/s) | More data while scrolling; `flow_control = "count"` brings the old way back |
| Computers get one H.264 picture for each change (AVC420), coded as screen content, and small changes at once | On its own the server sends two pictures in turn for the full colours (AVC444): a typed letter took 46 kB instead of 5 and left grey smudges around the text of the whole page (measured at 832×1388, encoded by the processor) | Red and dark blue text is a little dull; change `codec` to `progressive` for exact colours |
| An H.264 picture that rests gets sharp within about a second, and then nothing more is sent | The server sent the whole picture again every 5 seconds: about 90 MB an hour with nothing going on, and text was blurrier after each | Only when the processor encodes; graphics cards still send it every 5 seconds if something has changed. A browser whose decoder has failed must ask for a new picture, as rdp-web does |
| The phone itself moves the parts of the picture that only changed place (scrolling, dragging), in strips because at 163% text lines move a pixel apart | 3–36 times less data: a full 60 frames per second at 30 Mbit/s | Blurry tiles are resent after scrolling; turn off with `move_parts` if an app draws wrongly |
| Drop brightness detail while moving when the network cannot keep up, sharpen when still | 43 frames per second instead of 26 at 10 Mbit/s | Text is a little soft while scrolling |
| Patch the frame pacing of KWin 6.6.7 instead of moving to 6.8 | KWin's limiter loses 3–7 frames a second; KWin 6.8.0–6.8.4 stutters for another reason | One more plugin to build in KWin |
| Lock at once when the client leaves, but keep server and screen size for a minute | Phones disconnect whenever you switch apps; rebuilding made returning take seconds | For that minute the local screen keeps the phone's size |
| Turn KDE animations off while a phone is connected | Each animation is dozens of frames, and the one that matters arrives last | Someone at the computer sees none either |
| `tcp_slow_start_after_idle = 0` for the whole computer | The first large picture after a pause arrives two round trips earlier | Applies to all connections |
| The input method puts letters that no key has straight into the app | KWin lends a key only briefly, so the letter is lost by the time fcitx5 hands the key back | Depends on KWin's borrowed key number (247) |
| Nearby phones (under 15 ms) get full resolution, distant ones a lighter picture | Full resolution is three times heavier | High latency Wi-Fi gets the lighter picture |
| Let apps receive real touch input | Scroll and pinch as on a phone | A long press is not always a right click; use *Mouse pointer* mode |
| Drop a dead connection after 12 seconds instead of 30 | When a phone moves from Wi-Fi to 4G the server refuses the new connection until then | An outage over 12 seconds needs a reconnect |
| Darken the local screen during remote control, with a KWin patch | Bystanders see nothing, and the screen does not have to take the phone's size | KWin draws as usual; DPMS is not used, because apps would stop drawing. Someone at the computer waits up to a minute after the client leaves |
| Refuse relative mouse movement | The phone's arrow and the real pointer drift apart | Games that steer the view with the mouse play worse over RDP |
| Tell the RDP server which way up KDE's pictures are | Otherwise at the first connection it draws a second pointer into the picture and drags the mouse to measure | A KDE version that sends them upside down would flip the picture; delete the files in `~/.local/share/lamco-rdp-server/calibration` |
| Open the desktop and lock it at power-on: available, off by default | The RDP server runs only in an open session | Autostart apps run behind the lock screen before any password |
| Only administrators control Tailscale | Other programs cannot join the computer to a strange network | `tailscale up` and `down` need `sudo` |

## Privacy

| Decision | Reason | Trade-off |
|---|---|---|
| Pasting by key or middle button counts as consent | Asking at every paste would get the feature switched off | An app reading at the very moment you paste is not asked |
| Questions come one at a time and ignore clicks in the first second | A click meant for another window never becomes an answer | A later question may wait up to 50 seconds |
| Clipboard control hooks into KWin's internals | KWin has no official interface for it | Works with exactly one KWin version; a fault could stop KWin |
| Camera is refused once, then asked about | The kernel cannot wait for an answer | Turn the camera on again after allowing |
| Every clean session uses the same Brave profile with identifiers removed | Sessions look alike | Any identifier left over is the same in every session |
| OKX Wallet: advise a 7 day wait, never install with a bad signature | Malicious releases are usually noticed within days | Fixes are 7 days late too, unless you skip the wait |

## Interface and input

| Decision | Reason | Trade-off |
|---|---|---|
| Ngó Sen without underlining | Steadier in most apps | OnlyOffice may drop the first "ư" or "ơ" when typing very fast |
| Keep KDE's own interface | A custom one never covers every app and must be redone for each KDE release | bi-os looks like other KDE systems |
| Keep original icons | Nobody can draw icons for every app, so a custom set is always incomplete | Icons differ in style; the tray mixes monochrome and colour |
| Replacement commands (`ls`, `cat`…) only when printing to the screen | Scripts need the original output | `ls \| less` looks like the original |
| foot announces itself as `xterm-256color` | SSH servers do not know `foot` | Some foot features are not recognised |

## Known issues

- The separate screen patch was tried in an emulator, not on a physical monitor.
- The default `ufw` policy is not kept in the vault.
- The firewall once asked about `systemd-timesyncd` right after startup despite an allow rule. The cause is unknown; choose
  *Allow*. If it happens again, the `asked about the system` line in `journalctl --user -b` shows what the firewall saw.
- The login screen of a disk installation does not turn off while nobody has signed in.
- At 640×480 the installer window is cut off.
- Around July 2027, when Ubuntu 26.10 reaches end of support, `apt update` on a disk installation will report errors until
  its line is removed from `/etc/apt/sources.list`.
