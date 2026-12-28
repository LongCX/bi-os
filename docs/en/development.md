[Tiếng Việt](../development.md) · **English**

# Development

## Layout

| Folder | Contents |
|---|---|
| `build.sh`, `build/` | Build stages, package lists, software repositories, patches |
| `overlay/` | Configuration files copied into the system as they are |
| `src/` | The programs of bi-os (`bi-vault`, `bi-outbound`, `bi-get`…) |
| `packages/`, `fonts/` | A `.deb` package of your own and fonts that you add to the image |
| `tests/` | Tests |

## Building the image

The packages to install and the basic commands are in the [README](../../README.en.md#1-build-the-image).

| Command | Result |
|---|---|
| `sudo ./build.sh` | A full build with the latest updates |
| `sudo BI_REUSE_BASE=1 ./build.sh` | Reuses the packages of the last build; for development |
| `sudo ./build.sh rootfs` | Builds only the system in `out/rootfs` |
| `sudo ./build.sh iso` | Only packs `out/rootfs` into the ISO |

| `BI_KERNEL` | Kernel |
|---|---|
| `hwe73` (default) | Signed 7.3, from Ubuntu 26.10 |
| `lts` | The kernel Ubuntu 26.04 shipped with |
| `mainline` | The newest one from kernel.org; Secure Boot must be off |

WSL2 gives Linux only half of the computer's memory by default. With 16 GB or less you may need to raise `memory` in
`.wslconfig`.

### Building with Docker

```
docker build -t bi-os-build build/
docker run --rm --privileged -v "$PWD":/src -v bi-os-out:/out \
    -e BI_OUT=/out -e BI_ISO=/src/bi-os.iso bi-os-build
```

The result is `bi-os.iso` in the repository folder.

## Build on Windows

Build with WSL2, which is Linux running inside Windows 10 or 11. You need a 64-bit Intel or AMD processor and about 30 GB
of free disk.

> The author has not tried this on Windows. If it fails, please send the log through
> [Issues](https://github.com/LongCX/bi-os/issues).

1. Open **PowerShell** as administrator, run `wsl --install -d Ubuntu-24.04`, restart if asked, then create a user name
   and password for Ubuntu.
2. In the Ubuntu window, run:

```
sudo apt update
sudo apt install 7zip cabextract curl dosfstools gcc git golang-go gpg libmnl-dev \
    libnetfilter-queue-dev mmdebstrap mtools patch pkg-config protobuf-compiler \
    python3-websockets rsync squashfs-tools ubuntu-keyring wimtools xdotool xorriso \
    xvfb xz-utils
git clone https://github.com/LongCX/bi-os ~/bi-os
cd ~/bi-os
sudo ./build.sh
```

3. Copy the image to your Windows Downloads folder (replace `NAME` with your Windows user name):

```
cp out/bi-os.iso /mnt/c/Users/NAME/Downloads/
```

4. On Windows, write it to the USB drive with [Rufus](https://rufus.ie) (choose **DD** mode) or
   [balenaEtcher](https://etcher.balena.io).

Keep the repository in Ubuntu's home folder (`~`), not under `/mnt/c`: file permissions are not kept there and it is slow.

## Changing things

| To change | Edit |
|---|---|
| Preinstalled packages | `build/packages/*.list` |
| Install-on-click apps | `overlay/usr/share/bi-os/apps.toml` |
| What the vault keeps | `overlay/usr/share/bi-os/vault-items.toml` |
| Sites the firewall trusts or does not | `trusted`, `not_trusted` in `build/firewall-own.json` |
| The account of the session in memory | `./account.sh`, see the [user guide](user-guide.md#account-for-the-session-in-memory). `BI_ACCOUNT=0` builds without it |
| Windows fonts | [fonts/README.md](../../fonts/README.md) |
| Wine GUI release | [packages/README.md](../../packages/README.md) |
| Note## version | `build/stages/34-notesharp.sh` |

A few environment variables for the build, for example `sudo BI_MSFONTS=0 ./build.sh`:

| Variable | Effect |
|---|---|
| `BI_MSFONTS=0` | Do not download Microsoft's core fonts |
| `BI_BRAVE_PROFILE=0` | Do not prepare a Brave profile |
| `BI_OFFLINE=1` | Use the Microsoft fonts already downloaded, fetch no more of them |
| `BI_EXTRA_CA=file.crt` | Add a certificate when building behind a proxy with its own |

### Packages held at their version

`build/repos/held` lists the packages that an installation on a disk does not upgrade. `build/repos/patched` pins the
versions of KWin and OpenSnitch that bi-os patches; when Ubuntu already has a newer one, `build.sh` still takes exactly
that version from [snapshot.ubuntu.com](https://snapshot.ubuntu.com) and says so at the end.

To move to a new version: edit `build/repos/patched`, change `DATED` in `build/lib.sh`, and adapt the patches in
`build/patches/`.

The remote desktop server is rebuilt from the source of exactly version 1.4.6 (`build/stages/38-lamco.sh`). Its maker's
repository keeps only the newest release, so when there is another one the image gets the unpatched release and
`build.sh` says so at the end. `build/patches/lamco.patch` then needs to be adapted.

## Tests

| Command | What it covers |
|---|---|
| `python3 -m pytest` | Unit tests; no root needed |
| `sudo python3 -m pytest tests/image` | Contents of the system and ISO just built |
| `sudo python3 -m pytest tests/vm` | Boots the ISO in QEMU |
| `sudo tests/run-all.sh` | Installs what is needed, builds the ISO and runs everything except the two groups below |
| `sudo tests/run-all.sh install` | Installs to a virtual disk; takes longest |
| `sudo tests/run-all.sh windows` | Windows apps at the firewall; fetches Wine |

The virtual machine tests need 16 GB of memory and should have KVM (`/dev/kvm`; under WSL2 this needs Windows 11).
`run-all.sh` writes to `out/test-results/`: `summary.txt` is the overview, `reasons.txt` says why tests failed.

## Releases

1. Change the version in the file `VERSION`.
2. Merge into `main`.

GitHub Actions sets the tag, such as `v1.0.0`, and publishes no ISO file. If the version did not change there is no new
tag; an existing tag is never moved.
