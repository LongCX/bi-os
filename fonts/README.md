# Windows fonts

Arial, Times New Roman, Courier New, Verdana, Georgia, Trebuchet, Impact and Comic Sans are downloaded while the image is
built. To add Calibri, Cambria, Segoe UI and Consolas, use one of the two ways below and run `sudo ./build.sh` again.

**From a Windows computer:** copy the `.ttf`, `.ttc` and `.otf` files of `C:\Windows\Fonts` into this folder.

**From a Windows 11 ISO**, downloaded from [Microsoft's official page](https://www.microsoft.com/software-download/windows11):

```
./windows-fonts.sh ~/Downloads/Win11.iso
```

- The free releases of Georgia and Comic Sans lack Vietnamese letters with marks. If you need them, take the newer files in
  one of the two ways above.
- These fonts are covered by your Windows or Office license. Git ignores them; do not share an ISO that contains them.
