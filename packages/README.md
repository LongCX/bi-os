# Wine GUI package

`build/stages/34-winegui.sh` downloads the package of the [Wine GUI](https://github.com/LongCX/wine-gui) release named at
the top of that script and checks its SHA-256.

To build with a package of your own, put one `wine-gui_*_amd64.deb` into this folder. It is used instead of the download,
its checksum is not verified, and git ignores it.

To move to another release, change `release` and `sha256` in the script.
