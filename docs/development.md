**Tiếng Việt** · [English](en/development.md)

# Phát triển

## Cấu trúc repo

Trang này dành cho bạn nào muốn tự sửa, tự dựng và kiểm thử bi-os. Trước hết là chỗ để của từng thứ:

| Thư mục | Nội dung |
|---|---|
| `build.sh`, `build/` | Các bước dựng, danh sách gói, kho phần mềm, bản vá |
| `overlay/` | Tệp cấu hình chép thẳng vào hệ thống |
| `src/` | Chương trình của bi-os (`bi-vault`, `bi-outbound`, `bi-get`…) |
| `packages/`, `fonts/` | Gói `.deb` riêng và font bạn thêm vào ISO |
| `tests/` | Kiểm thử |

## Dựng ISO

Các gói cần cài và lệnh cơ bản nằm trong [README](../README.md#1-dựng-iso). Đây là các biến thể hay dùng:

| Lệnh | Kết quả |
|---|---|
| `sudo ./build.sh` | Dựng đầy đủ, lấy bản cập nhật mới nhất |
| `sudo BI_REUSE_BASE=1 ./build.sh` | Dùng lại các gói đã tải ở lần trước; dành cho lúc phát triển |
| `sudo ./build.sh rootfs` | Chỉ dựng hệ thống trong `out/rootfs` |
| `sudo ./build.sh iso` | Chỉ đóng gói `out/rootfs` thành ISO |

| `BI_KERNEL` | Kernel |
|---|---|
| `hwe73` (mặc định) | 7.3 đã ký, từ Ubuntu 26.10 |
| `lts` | Kernel gốc của Ubuntu 26.04 |
| `mainline` | Bản mới nhất từ kernel.org; phải tắt Secure Boot |

Lưu ý cho WSL2: mặc định nó chỉ dùng một nửa RAM. Nếu máy bạn có 16 GB trở xuống, có thể bạn phải tăng `memory` trong
`.wslconfig`.

### Dựng bằng Docker

```
docker build -t bi-os-build build/
docker run --rm --privileged -v "$PWD":/src -v bi-os-out:/out \
    -e BI_OUT=/out -e BI_ISO=/src/bi-os.iso bi-os-build
```

Xong, tệp `bi-os.iso` nằm ngay trong thư mục repo.

## Dựng trên Windows

Bạn dựng bằng WSL2, tức Linux chạy bên trong Windows 10 hoặc 11. Cần CPU Intel hoặc AMD 64-bit và khoảng 30 GB ổ trống.

> Cách này chưa được tác giả chạy thử trên Windows. Nếu gặp lỗi, hãy gửi nhật ký qua
> [Issues](https://github.com/LongCX/bi-os/issues).

1. Mở **PowerShell** bằng quyền quản trị, chạy `wsl --install -d Ubuntu-24.04`, khởi động lại máy nếu được yêu cầu, rồi
   tạo tên người dùng và mật khẩu cho Ubuntu.
2. Trong cửa sổ Ubuntu, chạy:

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

3. Chép ISO ra thư mục Downloads của Windows (thay `TEN` bằng tên người dùng Windows):

```
cp out/bi-os.iso /mnt/c/Users/TEN/Downloads/
```

4. Trên Windows, ghi ISO ra USB bằng [Rufus](https://rufus.ie) (chọn chế độ **DD**) hoặc
   [balenaEtcher](https://etcher.balena.io).

Hãy để repo trong thư mục nhà của Ubuntu (`~`), đừng đặt trong `/mnt/c`: ở đó quyền tệp không giữ được và rất chậm.

## Tuỳ chỉnh

| Muốn đổi | Sửa ở |
|---|---|
| Gói cài sẵn | `build/packages/*.list` |
| Ứng dụng nhấp mới cài | `overlay/usr/share/bi-os/apps.toml` |
| Mục mà vault giữ | `overlay/usr/share/bi-os/vault-items.toml` |
| Trang tường lửa tin hoặc không tin | `trusted`, `not_trusted` trong `build/firewall-own.json` |
| Tài khoản của phiên RAM | `./account.sh`; xem [hướng dẫn](user-guide.md#tài-khoản-cho-phiên-ram). `BI_ACCOUNT=0` để dựng không có nó |
| Font Windows | [fonts/README.md](../fonts/README.md) |
| Phiên bản Wine GUI | [packages/README.md](../packages/README.md) |
| Phiên bản Note## | `build/stages/34-notesharp.sh` |

Vài biến môi trường khi dựng, ví dụ `sudo BI_MSFONTS=0 ./build.sh`:

| Biến | Tác dụng |
|---|---|
| `BI_MSFONTS=0` | Không tải font cơ bản của Microsoft |
| `BI_BRAVE_PROFILE=0` | Không tạo sẵn hồ sơ Brave |
| `BI_OFFLINE=1` | Font Microsoft đã tải thì dùng, không tải thêm |
| `BI_EXTRA_CA=tệp.crt` | Thêm chứng chỉ khi dựng sau proxy có chứng chỉ riêng |

### Gói được giữ phiên bản

`build/repos/held` liệt kê các gói không cập nhật trên bản cài ổ cứng. `build/repos/patched` ghim phiên bản KWin và OpenSnitch
mà bi-os vá; khi Ubuntu đã có bản mới hơn, `build.sh` vẫn lấy đúng bản đó từ [snapshot.ubuntu.com](https://snapshot.ubuntu.com)
và nhắc ở cuối.

Để chuyển sang phiên bản mới: sửa `build/repos/patched`, sửa `DATED` trong `build/lib.sh`, rồi chỉnh bản vá trong
`build/patches/` cho khớp.

Máy chủ RDP được dựng lại từ mã nguồn của đúng bản 1.4.6 (`build/stages/38-lamco.sh`). Kho của hãng chỉ giữ bản mới nhất, nên khi có
bản khác, ISO dùng nguyên bản của hãng và `build.sh` nhắc ở cuối. Khi đó cần chỉnh `build/patches/lamco.patch` cho bản mới.

## Kiểm thử

| Lệnh | Phạm vi |
|---|---|
| `python3 -m pytest` | Test đơn vị; không cần quyền root |
| `sudo python3 -m pytest tests/image` | Nội dung của hệ thống và ISO vừa dựng |
| `sudo python3 -m pytest tests/vm` | Khởi động ISO trong QEMU |
| `sudo tests/run-all.sh` | Cài gói cần thiết, dựng ISO và chạy tất cả, trừ hai nhóm dưới đây |
| `sudo tests/run-all.sh install` | Cài vào ổ cứng ảo; lâu nhất |
| `sudo tests/run-all.sh windows` | Ứng dụng Windows và tường lửa; tải thêm Wine |

Các bài test chạy trên máy ảo cần 16 GB RAM và nên có KVM (`/dev/kvm`; với WSL2 cần Windows 11). Kết quả của `run-all.sh` nằm trong
`out/test-results/`: `summary.txt` là tóm tắt, `reasons.txt` là lý do trượt.

## Phát hành

1. Sửa số phiên bản trong tệp `VERSION`.
2. Gộp vào nhánh `main`.

GitHub Actions tự gắn tag (không phát hành tệp ISO), ví dụ `v1.0.0`. Nếu số phiên bản không đổi, không có tag mới; tag đã có không bị dời.
