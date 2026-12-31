**Tiếng Việt** · [English](en/user-guide.md)

# Hướng dẫn sử dụng

- [Tài khoản cho phiên RAM](#tài-khoản-cho-phiên-ram)
- [Vault](#vault)
- [Cập nhật](#cập-nhật)
- [Mạng](#mạng)
- [Điều khiển từ xa](#điều-khiển-từ-xa)
- [Gõ tiếng Việt](#gõ-tiếng-việt)
- [Ứng dụng cài sẵn](#ứng-dụng-cài-sẵn)
- [Ứng dụng nhấp mới cài](#ứng-dụng-nhấp-mới-cài)
- [Ứng dụng Windows](#ứng-dụng-windows)
- [OKX Wallet](#okx-wallet)
- [Terminal](#terminal)
- [Giao diện và màn hình](#giao-diện-và-màn-hình)

Trang này chỉ bạn cách dùng bi-os hằng ngày. Bạn không cần đọc hết: cần việc gì thì bấm vào mục đó. Chuyện tường lửa và
quyền của ứng dụng nằm ở trang [Bảo mật](security.md).

## Tài khoản cho phiên RAM

Bình thường, khi chạy trong RAM hoặc từ USB, bạn dùng tài khoản `bi` không có mật khẩu. Nếu muốn lần nào mở máy cũng có
sẵn tên và mật khẩu của riêng mình, bạn tạo tài khoản một lần trên máy dựng ISO rồi dựng lại:

```
./account.sh
sudo ./build.sh
```

| | Tài khoản `bi` mặc định | Tài khoản của bạn |
|---|---|---|
| Vào desktop khi khởi động | Tự động | Tự động |
| Mở khoá màn hình, `sudo` | Không hỏi mật khẩu | Hỏi mật khẩu của bạn |
| Điều khiển từ xa | Đóng cho tới khi đặt mật khẩu | **Mở ngay** cho mạng nội bộ và Tailscale |
| Khi mở vault | Mật khẩu vault thành mật khẩu tài khoản | Hai mật khẩu riêng |

- Mật khẩu nằm trong ISO ở dạng băm (đã xáo trộn, không đọc ngược trực tiếp được), trên phần USB không mã hoá. Vì vậy hãy
  dùng mật khẩu dài, **khác mật khẩu vault**, và đừng đưa ISO này cho người khác.
- Nếu đã có vault, đổi tên tài khoản có thể làm một số ứng dụng tìm nhầm thư mục cũ (`/home/bi`). Nên đặt tên trước khi tạo vault.
- Bỏ tài khoản riêng: `./account.sh --remove` rồi dựng lại. Bản cài ổ cứng không dùng tài khoản này; trình cài đặt hỏi riêng.

## Vault

Vault giống một ngăn kéo có khoá trên chiếc USB của bạn: thứ gì cất vào đó thì lần sau mở máy vẫn còn. Bạn tạo Vault
trong menu **Vault**, hoặc bằng lệnh `sudo bi-vault create`. Từ lần khởi động sau, máy sẽ hỏi mật khẩu. Nếu bạn để trống,
máy vào phiên sạch, tức là không mang theo gì cũ.

| Giữ theo mặc định | Không giữ theo mặc định |
|---|---|
| Wi-Fi, WireGuard, lựa chọn DNS | Hồ sơ trình duyệt |
| Luật và chế độ tường lửa | Từ đã học của Ngó Sen |
| Quyền clipboard, camera, micro | Dữ liệu Docker |
| Cài đặt RDP, Tailscale | Máy ảo |
| Syncthing và thư mục `Sync` | OKX Wallet |
| Thư mục `Saved` | |
| Claude Code, VS Code, FluxDown | |
| Bộ cài của ứng dụng đã thêm | |

- Hãy để USB nguyên trong máy suốt phiên, và tắt máy hẳn rồi mới rút. Nếu rút khi máy đang chạy, máy báo ngay rằng thay đổi
  không còn được lưu, và tệp vừa lưu trong khoảng 10 giây trước đó có thể mất hoặc rỗng.
- Mật khẩu vault cũng là mật khẩu mở khoá màn hình và `sudo` của phiên đó, trừ khi ISO có [tài khoản riêng](#tài-khoản-cho-phiên-ram).
- Bật hoặc tắt từng mục trong cửa sổ **Vault**, hoặc dùng `sudo bi-vault enable browser` và `sudo bi-vault disable browser`.
  Mục vừa tắt thôi được giữ từ lần khởi động sau; thêm `--purge` để xoá ngay bản đã lưu.
- **Quên mật khẩu hoặc hỏng USB là không lấy lại được.** Dữ liệu quan trọng, bạn nhớ sao lưu thêm một nơi khác. Để tạo lại vault trống, chọn
  *I forgot the password* trong cửa sổ Vault.

## Cập nhật

### USB

Những bản vá bạn cài trong phiên RAM sẽ mất khi tắt máy. Cách tốt nhất là mỗi tháng dựng một ISO mới rồi cập nhật lên
USB. Vault của bạn vẫn còn nguyên:

```
sudo ./build.sh
sudo bi-usb update out/bi-os.iso /dev/sdX
```

- `bi-usb` có sẵn trong bi-os và từ chối mọi ổ không phải USB bi-os. Trên máy Linux khác: cài `gdisk fdisk xorriso` rồi
  chạy `sudo python3 src/bi_usb.py update …`.
- Để cập nhật chính USB đang dùng, khởi động bằng **Run bi-os in RAM** và để trống mật khẩu.
- Nếu lỡ ghi đè USB bằng Etcher hoặc `dd`, khôi phục vault bằng `sudo bi-usb repair /dev/sdX`.

### Bản cài ổ cứng

Nếu đã cài vào ổ cứng, bạn cập nhật bằng `sudo apt update && sudo apt upgrade` như Ubuntu bình thường.

| Thành phần | Khi nâng cấp |
|---|---|
| Kernel, driver, thư viện hệ thống, ứng dụng | Cập nhật |
| KDE Plasma, KWin, OpenSnitch | Giữ nguyên để không mất bản vá của bi-os |

Bạn sẽ thấy `apt` báo các gói này là *kept back*. Đừng lo, đó là chủ ý. Đổi lại, chúng không nhận bản vá bảo mật cho tới
khi bạn cài lại từ ISO mới. Để bỏ giữ và chấp nhận mất các bản vá đó: `sudo apt-mark unhold $(apt-mark showhold)`.

## Mạng

- **WireGuard:** biểu tượng mạng → Configure → **+** → *Import VPN connection*, chọn tệp `.conf`.
- **NextDNS:** xem [bên dưới](#dùng-hồ-sơ-nextdns-của-bạn).
- **Tường lửa:** đổi chế độ trong menu **Outgoing connections**, hoặc bằng `bi-outbound strict|normal|open`. `strict` (mặc
  định) hỏi mọi kết nối mới, `normal` tự cho qua trang phổ biến, `open` cho qua tất cả. Xem [chi tiết](security.md#chiều-ra).
- **Wi-Fi có trang đăng nhập** (khách sạn, quán cà phê): mở **Wi-Fi sign-in page**. DNS mã hoá tạm tắt trong 5 phút rồi tự
  bật lại.

### Dùng hồ sơ NextDNS của bạn

1. Đăng nhập [my.nextdns.io](https://my.nextdns.io), vào trang **Setup** và chép **Profile ID** (mã ngắn, ví dụ `abc123`).
2. Mở **DNS** trong menu, chọn *NextDNS* rồi dán vào. Dán cả đường dẫn của hồ sơ cũng được.
3. Tên máy là tuỳ chọn, điền thì nó hiện trong nhật ký NextDNS.

Máy sẽ hỏi thử NextDNS xem đã đúng hồ sơ chưa. Nếu chưa, bạn được chọn giữ lại hoặc quay về như cũ.

- Chặn gì, ghi nhật ký gì là do cài đặt trong tài khoản NextDNS của bạn. Nhật ký nằm ở phía NextDNS.
- Việc tra tên luôn được mã hoá. Nếu NextDNS không trả lời thì dừng lại, không lặng lẽ chuyển sang máy chủ khác.
- Muốn lựa chọn này còn sau khi tắt máy (khi chạy từ USB), hãy tạo [Vault](#vault). Mục giữ Wi-Fi và DNS được bật sẵn.
- Dòng lệnh: `bi-dns nextdns abc123 "Tên máy"`, `bi-dns quad9`, `bi-dns status`.

## Điều khiển từ xa

Bạn có thể ngồi ở máy khác mà dùng máy bi-os như đang ngồi trước nó. Máy chủ RDP đã bật sẵn. Trên Windows, mở
**Remote Desktop Connection**, nhập địa chỉ máy rồi đăng nhập bằng tài khoản bi-os. Địa chỉ nằm trong menu
**Remote desktop**. Lần đầu, Windows sẽ cảnh báo về chứng chỉ tự ký. Đó là chứng chỉ của chính máy bạn.

| Lựa chọn | Nhận kết nối từ |
|---|---|
| **My network and Tailscale** (mặc định) | Mạng nội bộ và Tailscale của bạn |
| **Only Tailscale** | Tailscale của bạn |
| **Nobody** | Không ai; cổng đóng |

- Cổng chỉ mở khi tài khoản có mật khẩu. Trong phiên RAM, mở vault, chọn *Set a password*, hoặc dùng
  [tài khoản riêng](#tài-khoản-cho-phiên-ram).
- **Kết nối ngay sau khi khởi động lại:** mặc định phải có người đăng nhập tại máy một lần, vì RDP chia sẻ desktop đang mở. Để
  không cần, đánh dấu **Also right after the computer has started** trong cửa sổ *Remote desktop*, hoặc chạy
  `bi-rdp startup on`. Máy sẽ tự vào desktop và khoá màn hình ngay. Chỉ có trên bản cài ổ cứng.
  - Ổ đĩa có mã hoá thì máy vẫn chờ mật khẩu ổ đĩa ở mỗi lần bật.
  - Nếu tự đăng xuất rồi đăng nhập lại, màn hình cũng khoá một lần.
- **Màn hình tự vừa với thiết bị kết nối** và trở lại như cũ một phút sau khi thiết bị ngắt kết nối:

  | Kết nối từ | Màn hình bi-os đổi thành |
  |---|---|
  | iPhone, Android qua Wi-Fi | Đúng từng điểm ảnh của điện thoại, ví dụ 2552×1178, mọi thứ được phóng tương ứng |
  | iPhone, Android qua 4G/5G | Đúng tỉ lệ, cạnh ngắn 720 điểm, ví dụ 1560×720: nhẹ hơn khoảng ba lần |
  | PC | Đúng độ phân giải và cỡ chữ của PC. Kéo cửa sổ thì màn hình đổi theo |
  | Máy tính bảng | Đúng tỉ lệ, không lớn hơn màn hình tại máy |

  Nếu màn hình tại máy không nhận cỡ đó, bi-os dùng cỡ nhỏ hơn cùng tỉ lệ. Khi điện thoại kết nối, menu và cửa sổ hiện ngay, không chạy hiệu ứng. Tắt tính năng:
  `systemctl --user mask --now bi-rdp-fit`.
- **Màn hình tại máy tắt** trong khi có người điều khiển từ xa, nên người ngồi cạnh không thấy gì. Muốn nó sáng, chạy
  `touch ~/.config/bi-rdp-keep-lit`; xoá tệp đó để trở lại.
- Máy khoá ngay khi người đó ngắt kết nối. Desktop và màn hình tắt được giữ thêm một phút rồi trở lại như cũ. Quay lại trong một phút đó (vừa xem ứng dụng khác, vừa đổi mạng) là thấy hình ngay.
- Nhập sai mật khẩu nhiều lần thì cổng tự đóng; chọn *Start again* để mở lại.
- Máy không tự ngủ nên luôn truy cập được. Gập laptop vẫn làm máy ngủ.
- [lamco-rdp-server](https://github.com/lamco-admin/lamco-rdp-server) dùng giấy phép BUSL 1.1, không phải mã nguồn mở; điều kiện dùng miễn phí ghi trong [README](../README.md#giấy-phép).

### Từ PC Windows

PC nhận hình bằng H.264, do CPU của bi-os nén. Chữ đỏ và xanh đậm vì vậy hơi xỉn. Nếu cần đúng màu, hoặc cuộn trang bị giật, thử
cách truyền hình của điện thoại: ở mục `[egfx]` của `~/.config/lamco-rdp-server/config.toml`, đổi dòng `codec` thành
`codec = "progressive"` (chưa có dòng đó thì thêm), rồi chạy `systemctl --user restart app-io.lamco.rdp-server`. Chữ và cuộn trang
nhanh hơn nhiều, nhưng video tốn nhiều băng thông hơn. Muốn trở lại, đổi về `"avc420"`.

Trong mục đó chỉ được có một dòng `codec`. Có hai dòng, hoặc ghi sai giá trị, thì máy chủ không chạy và bạn không vào được từ xa nữa.

### Từ điện thoại

Dùng ứng dụng **Windows App** của Microsoft (iPhone, Android).

| Muốn | Cách làm |
|---|---|
| Xoay ngang, dọc | *Display → Orientation → Auto-Adjust*. Xoay điện thoại thì màn hình bi-os xoay theo |
| Cuộn, phóng như trên điện thoại | Chế độ *Direct touch*: vuốt một ngón để cuộn, chụm để phóng |
| Bấm chính xác, chuột phải | Chế độ *Mouse pointer*: chạm hai ngón là chuột phải, kéo hai ngón là cuộn |
| Gõ bằng bàn phím tiếng Việt của điện thoại | Tắt Ngó Sen trước bằng `Ctrl+Shift`, để chữ không bị ghép hai lần |
| Gõ Telex bằng Ngó Sen | Để bàn phím điện thoại ở tiếng Anh |

**Khi chưa mượt:**

| Hiện tượng | Cách xử lý |
|---|---|
| Chậm trên 4G/5G | Chạy `tailscale status` trên bi-os lúc đang kết nối. Dòng của điện thoại ghi `relay` nghĩa là dữ liệu đi vòng. Để đi thẳng (`direct`), bật IPv6 trên router ở nhà, hoặc chuyển tiếp cổng UDP 41641 về máy bi-os. Không mở cổng 3389 |
| Khựng từng lúc trên Wi-Fi | Cắm dây cho máy bi-os, cho điện thoại dùng 5 GHz, thử đặt router ở kênh 44 rồi 149 |
| Có vệt hoặc mảng sai sau khi cuộn | Thêm `move_parts = false` vào mục `[egfx]` của `~/.config/lamco-rdp-server/config.toml`, rồi chạy `systemctl --user restart app-io.lamco.rdp-server`. Cuộn sẽ nặng hơn |
| Vào bằng trình duyệt hoặc PC, cuộn trang bị trễ dần | Đổi `flow_control` thành `"count"` ở mục `[egfx]` của `~/.config/lamco-rdp-server/config.toml` (chưa có dòng đó thì thêm), rồi chạy `systemctl --user restart app-io.lamco.rdp-server`. Hình sẽ thưa hơn |
| Bấm không trúng chỗ mũi tên chỉ | Bấm vài lần vào các góc màn hình, rồi xem cách thiết bị báo vị trí: `journalctl --user-unit=app-io.lamco.rdp-server -b \| grep "client clicked"` |

Xem thêm [lưu ý bảo mật khi dùng RDP](security.md#điều-khiển-từ-xa).

## Gõ tiếng Việt

Bạn không phải cài gì cả: bộ gõ Ngó Sen (kiểu Telex) đã bật sẵn và không gạch chân chữ đang gõ.

| Phím | Tác dụng |
|---|---|
| `Ctrl+Shift` | Chuyển Anh/Việt; mỗi ứng dụng nhớ riêng |
| `` ` `` | Đổi chế độ gõ cho ứng dụng đang dùng, khi ứng dụng đó gõ lỗi |

- Tiếng Việt tắt sẵn trong terminal, menu và ô tìm kiếm của hệ thống.
- Gõ `vieetj` rồi mới bấm `Ctrl+Shift`, Ngó Sen đề nghị sửa thành `việt`; nhấn `Enter` để đổi, `Tab` hoặc `Esc` để giữ nguyên. Tắt bằng *Retype text typed before switching on* trong
  Ngó Sen Settings.
- OnlyOffice có thể rơi một chữ ở lần gõ "ư" hoặc "ơ" đầu tiên trong tài liệu vừa mở nếu gõ rất nhanh. Để tránh, bấm `` ` ``
  rồi `q` để dùng chế độ gạch chân cho riêng OnlyOffice.
- Kiểm tra chính tả tắt sẵn. Bật lại trong OnlyOffice: *File → Advanced Settings → Spell checking*; trong Brave: *Settings →
  Languages*.

## Ứng dụng cài sẵn

| Ứng dụng | Ghi chú |
|---|---|
| **Brave** | uBlock Origin với bộ lọc Việt Nam; tìm kiếm bằng DuckDuckGo. WebRTC bị hạn chế nên gọi video trên web có thể kém; đổi ở *Settings → Privacy → WebRTC* |
| **OnlyOffice** | Có sẵn các font Windows miễn phí. Thêm Calibri, Cambria, Segoe UI: xem [fonts/README.md](../fonts/README.md). Emoji chỉ hiện đen trắng |
| **Gwenview** | Xem, xoay, cắt ảnh: JPG, PNG, WebP, GIF, SVG, AVIF, HEIC của iPhone, RAW của máy ảnh |
| **Soia** | Trình phát media. Không điều khiển được bằng điện thoại. Mật khẩu ổ mạng lưu dạng chữ thường. Mở liên kết YouTube cần `sudo apt install yt-dlp` |
| **btop** | Theo dõi CPU, RAM, ổ đĩa, mạng và tiến trình. Mở trong menu hoặc gõ `btop` |
| **Note##** | Trình soạn thảo kiểu Notepad++. Tự giữ bản nháp của tệp chưa lưu |

## Ứng dụng nhấp mới cài

Những ứng dụng này đã có biểu tượng trong menu nhưng chưa chiếm chỗ nào. Bạn nhấp vào, máy sẽ tải bản mới nhất, cài rồi mở
luôn. Thích gõ lệnh thì dùng `bi-get docker`, còn gõ `bi-get` để xem danh sách.

| Ứng dụng | Tải về | Nguồn |
|---|---|---|
| Syncthing | 12 MB | Kho có chữ ký của Syncthing |
| Claude Code | 165 MB | Kho có chữ ký của Anthropic |
| Google Chrome | 145 MB | Kho có chữ ký của Google |
| Visual Studio Code | 252 MB | Kho có chữ ký của Microsoft |
| Docker (Engine, Compose, Buildx) | 80 MB | Kho có chữ ký của Docker |
| Máy ảo (KVM, libvirt, virt-manager) | 110 MB | Ubuntu |
| [Máy ảo cho AI](#máy-ảo-cho-ai) | 750 MB, thêm 110 MB nếu chưa có KVM | Ảnh máy ảo có chữ ký của Ubuntu, kho của Anthropic |
| Tailscale | 41 MB | Kho có chữ ký của Tailscale |
| FluxDown và tiện ích trình duyệt | 40 MB | GitHub của tác giả, **không có chữ ký** |

- **Phiên RAM:** ứng dụng mất khi tắt máy. Nếu vault đang mở, bộ cài được giữ lại để lần sau cài ngay mà không cần tải.
- **Docker:** khởi động khi bạn chạy lệnh `docker` đầu tiên. Cổng của container chỉ mở cho máy này; để mở ra mạng, ghi rõ địa
  chỉ: `-p 0.0.0.0:8080:80`.
- **Docker và máy ảo** tốn nhiều bộ nhớ khi chạy trong RAM; nên dùng trên bản cài ổ cứng.

**Syncthing và tường lửa:** bi-os chặn kết nối từ ngoài vào và không tự mở cổng cho Syncthing. Muốn các máy trong nhà nối
thẳng với nhau, hãy mở cổng cho mạng của bạn (thay `192.168.1.0/24` cho đúng):

```
sudo ufw allow from 192.168.1.0/24 to any port 22000
sudo ufw allow from 192.168.1.0/24 to any port 21027 proto udp
```

## Máy ảo cho AI

Muốn để AI tự do làm việc mà không lo nó đụng vào tệp của mình? Mục **AI machine** trong menu là một máy ảo Ubuntu riêng
(một máy tính chạy bên trong máy bạn), có sẵn Claude Code. Lần đầu nhấp vào, bi-os hỏi bạn rồi tạo máy trong vài phút.
Những lần sau, nhấp là mở ngay terminal của máy đó. Bạn vào thư mục dự án rồi chạy một trong các lệnh:

```
claude                                  # hỏi bạn khi cần
claude --permission-mode auto           # tự làm, có bộ lọc chặn bước rủi ro
claude --dangerously-skip-permissions   # không hỏi gì
```

| Việc cần làm | Cách làm |
|---|---|
| Đưa dự án vào | `git clone` trong `~/work`, hoặc chuột phải vào **AI machine → Its files** |
| Xem trang web AI đang dựng | Mở `http://ai-machine:3000` trong Brave, rồi cho phép khi tường lửa hỏi |
| Bỏ mọi thay đổi | Chuột phải → **Back to the clean state** |
| Giữ đăng nhập và dự án sau mỗi lần quay lại | Chuột phải → **Keep it as the clean state** |
| Tắt máy | Chuột phải → **Shut it down**. Chỉ đóng cửa sổ thì AI vẫn làm tiếp |
| Xoá máy | Chuột phải → **Remove it** |

- Lệnh tương đương: `bi-ai`, `bi-ai files|reset|keep|stop|remove`. Vào thẳng bằng `ssh ai-machine`.
- Cần máy từ 8 GB RAM và KVM. Nếu bi-os báo thiếu KVM, bật *Intel VT-x* hoặc *SVM* trong BIOS.
- Máy ảo dùng nửa bộ nhớ của máy, tối đa 8 GB; ổ đĩa lớn dần tới 40 GB.
- Trong phiên RAM, máy ảo mất khi tắt máy, trừ khi vault giữ mục **Virtual machines**.
- AI trong đó vào được những gì: xem [Bảo mật](security.md#máy-ảo-cho-ai).

## Ứng dụng Windows

Cần một phần mềm chỉ có trên Windows? Mở **Wine GUI**, hoặc bấm đúp tệp `.exe`, `.msi`. Lần đầu, bạn chọn **Xem** rồi
**Cài Wine** (tải 240 MB, chiếm 1,5 GB).

- Cho phép khi tường lửa hỏi về Wine GUI. Nếu bỏ lỡ, Wine GUI tự thử lại trong khoảng hai phút.
- Khi ra mạng, mỗi ứng dụng trong Wine GUI được hỏi riêng. Các chương trình thuộc cùng một ứng dụng dùng chung câu trả lời.
- Trong phiên RAM, Wine và ứng dụng Windows mất khi tắt máy, kể cả khi mở vault. Nên dùng trên bản cài ổ cứng.

## OKX Wallet

Bạn mở **OKX Wallet** trong menu để cài. Ví chạy trong một hồ sơ Brave riêng và không tự cập nhật. Để giữ ví giữa các phiên, bật
mục **OKX Wallet** trong Vault. Gỡ bằng `bi-okx remove`. Xem [các lớp kiểm tra](security.md#okx-wallet).

## Terminal

Terminal của bi-os tên là foot. Bạn mở nó bằng `Ctrl+Alt+T`.

| Phím | Tác dụng |
|---|---|
| `Ctrl+Shift+N` | Cửa sổ mới (foot không có tab) |
| `Ctrl+Shift+C`, `Ctrl+Shift+V` | Chép, dán |
| `Ctrl+Shift+R` | Tìm |

Khi desktop không lên, bấm `Ctrl+Alt+F3` để đăng nhập ở màn hình chữ; `Ctrl+Alt+F1` hoặc `F2` để quay lại desktop.

Đổi màu và cỡ chữ: chép `/etc/xdg/foot/foot.ini` vào `~/.config/foot/` rồi sửa.

Một số lệnh quen thuộc chạy bằng công cụ mới, cú pháp cũ giữ nguyên:

| Lệnh | Công cụ | Lệnh | Công cụ |
|---|---|---|---|
| `ls` | eza | `find` | fd |
| `cat` | bat | `man` | tldr |
| `grep` | ripgrep | `cd` | zoxide |

- Chỉ áp dụng khi kết quả hiện ra màn hình. Trong script, qua ống (`|`) và khi ghi ra tệp vẫn là lệnh gốc.
- Tuỳ chọn mà công cụ mới không hỗ trợ được chuyển cho lệnh gốc.
- Gọi lệnh gốc: `\ls`, `\man tar`. Tắt hẳn: sửa `~/.bash_aliases`.

## Giao diện và màn hình

- Giao diện là của KDE, không chỉnh gì: Breeze sáng, một thanh ở cạnh dưới. Đổi sang nền tối, đổi hình nền hay bố cục trong
  *System Settings → Colors & Themes*, hoặc chuột phải vào desktop. Cửa sổ của bi-os theo màu bạn chọn.
- Icon là icon gốc: bộ Breeze của KDE cho hệ thống, và icon của chính nhà phát hành cho từng ứng dụng.
- Màn hình tắt sau 10 phút không dùng (5 phút khi chạy pin), hoặc 1 phút sau khi khoá. Đổi trong *System Settings → Power
  Management*.
- Nếu đổi sang màn hình khác ở cùng cổng trong khi màn hình đang tắt, bấm một phím để bật.
