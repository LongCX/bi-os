**Tiếng Việt** · [English](README.en.md)

# bi-os

**Một chiếc USB là một máy tính của riêng bạn. Mở máy lên là gõ được tiếng Việt, và ứng dụng nào muốn gửi dữ liệu đi đều phải hỏi bạn.**

bi-os là một bản Ubuntu 26.04 được dựng sẵn cho người Việt quan tâm đến quyền riêng tư. Bạn cắm USB, khởi động máy rồi
làm việc hoàn toàn trong RAM (bộ nhớ tạm, tắt máy là xoá sạch). Ổ cứng của máy không bị ghi gì cả. Khi đã ưng, bạn có thể
cài hẳn vào ổ cứng và mã hoá toàn bộ ổ.

Repo này không có sẵn tệp ISO (tệp cài đặt để ghi ra USB) để tải. Nó chứa công thức để bạn **tự dựng** ISO trên máy của mình.

![Gõ tiếng Việt trong Note## và OnlyOffice, rồi tường lửa hỏi trước khi curl kết nối ra ngoài](docs/media/demo.gif)

Quay trong máy ảo từ chính ISO dựng bằng công thức này: gõ tiếng Việt, sửa chữ gõ nhầm, và tường lửa hỏi trước khi một lệnh
kết nối ra ngoài. [Xem bản video](docs/media/demo.mp4).

## Bạn được gì

### Zalo trên Linux, gõ tiếng Việt bình thường

bi-os có sẵn Wine GUI, công cụ chạy phần mềm Windows trên Linux, nên bạn dùng được **Zalo bản Windows**. Trên máy của tác
giả, Zalo gõ được tiếng Việt và chạy ổn định khi dùng hằng ngày.

Vài điều bạn nên biết trước:

- bi-os không đóng kèm Zalo. Bạn tải bộ cài từ trang chính thức của Zalo rồi bấm đúp vào tệp. Lần đầu, bấm **Cài Wine**
  trong Wine GUI.
- Khi Zalo kết nối ra ngoài, tường lửa của bi-os sẽ hỏi. Bạn chọn cho phép là dùng được.
- Gọi thoại và gọi video (micro, loa, camera) **chưa được kiểm thử**.
- bi-os không liên kết với Zalo hay VNG, và cũng không được họ chứng thực.

### Gõ tiếng Việt, không phải cài thêm

Bộ gõ **Ngó Sen (Telex)** bật sẵn và không gạch chân chữ đang gõ. Bạn bấm `Ctrl+Shift` để chuyển giữa Anh và Việt, mỗi
ứng dụng nhớ lựa chọn riêng. Lỡ gõ `vieetj` khi đang để tiếng Anh? Bấm `Ctrl+Shift`, Ngó Sen đề nghị sửa, bạn nhấn
`Enter` là thành `việt`.

Terminal (cửa sổ gõ lệnh), menu và ô tìm kiếm của hệ thống tắt sẵn tiếng Việt, nên lệnh bạn gõ không bị biến chữ. Khi
điều khiển máy từ điện thoại, bạn vẫn gõ có dấu bằng bàn phím của điện thoại.

### Văn bản và phần mềm Việt

- **OnlyOffice** (bộ soạn văn bản, bảng tính) có sẵn các font Windows quen thuộc như Times New Roman, Arial.
- **Wine GUI** chạy phần mềm Windows: bấm đúp tệp `.exe` hoặc `.msi`. Chữ tiếng Việt hiện đúng, kể cả với phần mềm đời cũ
  viết cho `.VnTime`, `VNI-Times`.
- **Brave**, trình duyệt web, có sẵn uBlock Origin với bộ lọc quảng cáo Việt Nam.

### Yên tâm khi dùng máy không phải của mình

Khi chạy trong RAM, bi-os **không để lại gì** trên ổ cứng của máy, kể cả swap (phần ổ cứng hay được dùng làm bộ nhớ phụ).
Tắt máy là mất.

Những gì bạn muốn giữ thì cất vào **Vault**, một ngăn mã hoá (LUKS2) nằm ngay trên USB: Wi-Fi, cài đặt, thư mục `Saved`…
Bạn chọn cái nào thì chỉ cái đó được giữ.

**Tường lửa** hỏi bạn trước khi một ứng dụng kết nối ra ngoài, và nói rõ nó muốn tới đâu. Việc tra địa chỉ trang web (DNS)
được mã hoá, kèm theo WireGuard và NextDNS nếu bạn cần. Ứng dụng muốn đọc clipboard (nội dung bạn vừa chép), dùng camera
hay micro cũng phải được bạn đồng ý.

### DNS theo hồ sơ NextDNS của riêng bạn

DNS là "danh bạ" đổi tên trang web thành địa chỉ máy. bi-os mã hoá sẵn việc tra cứu này (mặc định qua Quad9). Nếu bạn dùng
[NextDNS](https://nextdns.io), hãy mở **DNS** trong menu rồi dán **Profile ID**: danh sách chặn quảng cáo, mã độc hay trang
không phù hợp mà bạn đã cài trong hồ sơ sẽ áp dụng cho cả máy, không riêng trình duyệt. Không cần mật khẩu hay API key.
[Cách làm](docs/user-guide.md#mạng).

### Máy ở nhà, bạn cầm điện thoại đi

bi-os có sẵn máy chủ RDP (điều khiển máy tính từ xa). Trên iPhone hoặc Android, bạn mở **Windows App** là vào được, màn
hình tự đổi cỡ cho vừa điện thoại. Mặc định, máy chỉ nhận kết nối từ mạng trong nhà và Tailscale (mạng riêng giữa các thiết
bị của bạn).

Hai điều cần nhớ:

- Khi chạy từ USB hoặc trong RAM, tài khoản chưa có mật khẩu thì điều khiển từ xa **vẫn đóng**. Hãy đặt mật khẩu trước.
- Muốn vào máy từ ngoài nhà, bạn cần cài **Tailscale** (bấm vào biểu tượng để tải) và có tài khoản Tailscale.

Các bản sửa cho điện thoại được vá vào một phiên bản cụ thể của máy chủ RDP. Nếu hãng ra bản mới trước khi công thức được
cập nhật, ISO bạn dựng sẽ dùng bản gốc và không có các bản sửa này.

### Cần gì thì nhấp nấy

Cài sẵn có Brave, OnlyOffice, Soia, Note##, foot, btop, Gwenview (xem ảnh) và Wine GUI. Còn Chrome, VS Code, Claude Code, Docker, KVM, Tailscale,
Syncthing, FluxDown, OKX Wallet thì bạn nhấp vào mới tải. Có cả một **máy ảo riêng cho AI**, để AI làm việc trong đó mà
không chạm tới tệp của bạn.

> Một lưu ý: giao diện hệ thống là **tiếng Anh**, giờ UTC. Phần hỗ trợ tiếng Việt nằm ở bộ gõ, font, cách hiển thị chữ và
> bộ tài liệu này.

### Vài thứ nhỏ mà tiện

- **Ba chế độ tường lửa:** hỏi mọi kết nối, tự cho qua trang phổ biến, hoặc mở hết trong lúc dò lỗi.
- **Cập nhật USB mà không mất Vault:** ghi ISO mới bằng `bi-usb update`.
- **Wi-Fi khách sạn, quán cà phê:** mở **Wi-Fi sign-in page** để qua được trang đăng nhập.

## Yêu cầu

| Thành phần | Yêu cầu |
|---|---|
| Máy chạy bi-os | Intel hoặc AMD 64-bit, khởi động UEFI |
| RAM | 8 GB để chạy trong RAM, tối thiểu 4 GB để chạy từ USB |
| USB | Từ 16 GB |
| Máy dựng ISO | Ubuntu 24.04 trở lên hoặc WSL2, còn trống 30 GB. Hệ khác: [dùng Docker](docs/development.md#dựng-bằng-docker) |

## Bắt đầu

### 1. Dựng ISO

Mở terminal trong thư mục repo rồi chạy:

```
sudo apt install 7zip cabextract curl dosfstools gcc git golang-go gpg libmnl-dev \
    libnetfilter-queue-dev mmdebstrap mtools patch pkg-config protobuf-compiler \
    python3-websockets rsync squashfs-tools ubuntu-keyring wimtools xdotool xorriso \
    xvfb xz-utils
sudo ./build.sh
```

Xong bạn sẽ có tệp `out/bi-os.iso`, khoảng 2,6 GB. Lần đầu mất khoảng 50 phút trên máy 4 nhân, các lần sau nhanh hơn. Nếu
dùng WSL2, hãy đặt repo trong thư mục nhà của Linux (`~`), đừng đặt trong `/mnt/c`.

**Bạn dùng Windows?** Vẫn dựng được ngay trên máy đó bằng WSL2 (Linux chạy bên trong Windows).
[Làm theo từng bước](docs/development.md#dựng-trên-windows).

### 2. Ghi ra USB

Bạn có thể dùng [balenaEtcher](https://etcher.balena.io), Rufus (chọn chế độ **DD**), hoặc lệnh dưới đây. **Mọi dữ liệu trên
USB sẽ bị xoá**, nên hãy chạy `lsblk` để chắc chắn đúng tên ổ.

```
sudo dd if=out/bi-os.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

### 3. Khởi động

| Mục trong menu | Dùng khi |
|---|---|
| **Run bi-os in RAM** | Mặc định. Rút được USB khi máy báo *You can remove the USB drive* |
| **Run bi-os from USB** | Máy ít RAM. Giữ USB trong suốt phiên |
| **Install bi-os to disk** | Cài vào ổ cứng, mã hoá toàn ổ được chọn sẵn |

Với hai mục đầu, ổ cứng không bị ghi gì. Tắt máy là dữ liệu mất, trừ những mục bạn đã cho vào
[Vault](docs/user-guide.md#vault).

## Đo thử trong máy ảo

Số dưới đây là trung vị của 3 lần chạy, so với bản chạy thử (live) của Ubuntu 26.04.1.

| | Từ lúc nhân Linux chạy tới lúc desktop khởi động | RAM đã dùng sau 150 giây |
|---|---|---|
| bi-os, **Run bi-os from USB** | 9,1 giây | 1,3 GB |
| bi-os, **Run bi-os in RAM** | 10,1 giây | 3,7 GB |
| Ubuntu 26.04.1 live | 43,5 giây | 1,4 GB |

Cách đo: máy ảo QEMU/KVM 4 nhân, 8 GB RAM, không mạng, USB là tệp ảo. Hãy đọc kèm mấy điều này:

- Thời gian không tính phần firmware và menu khởi động. Máy thật, USB thật sẽ chậm hơn.
- Bản live của Ubuntu lúc đo đang mở sẵn cửa sổ cài đặt, nên mức RAM của hai bên **gần như tương đương**, đừng coi là
  bi-os nhẹ hơn.
- Chạy trong RAM tốn thêm khoảng 2,4 GB vì cả hệ thống được chép vào RAM. Đổi lại, bạn rút được USB.

## Giới hạn, nói thẳng

- Các lớp bảo vệ giúp **hạn chế** ứng dụng thu thập dữ liệu, chứ không biến máy thành bất khả xâm phạm.
  Trang [Bảo mật](docs/security.md) nói rõ từng lớp không chặn được gì.
- Container Docker và máy ảo không đi qua tường lửa chiều ra.
- Không kèm driver NVIDIA và hệ thống in. Trên bản cài ổ cứng, bạn cài thêm bằng `apt` được.
- KDE Plasma, KWin, OpenSnitch và máy chủ RDP được giữ nguyên phiên bản, nên chỉ có bản vá mới khi bạn dựng lại ISO.
- Nếu gõ rất nhanh, OnlyOffice có thể rơi chữ "ư", "ơ" đầu tiên trong tài liệu vừa mở. Xem
  [cách tránh](docs/user-guide.md#gõ-tiếng-việt).

## Tài liệu

| Tài liệu | Bạn tìm thấy gì |
|---|---|
| [Hướng dẫn sử dụng](docs/user-guide.md) | Vault, cập nhật, mạng, ứng dụng, gõ tiếng Việt |
| [Bảo mật](docs/security.md) | Tường lửa, quyền của ứng dụng, RDP, và giới hạn của từng lớp bảo vệ |
| [Phát triển](docs/development.md) | Tuỳ chọn khi dựng, kiểm thử, đổi phiên bản |
| [Thiết kế](docs/design.md) | Mục tiêu, cấu trúc và các phương án đã chọn |
| [Quyết định](docs/decisions.md) | Lý do và cái giá của từng quyết định kỹ thuật |

## Ủng hộ dự án

bi-os miễn phí, toàn bộ công thức dựng là mã nguồn mở. Nếu nó có ích cho bạn, bạn có thể góp một tay:

- **[Ủng hộ tiền](https://github.com/sponsors/LongCX)** để góp vào việc duy trì và kiểm thử dự án.
- **Kể lại nó chạy ra sao trên máy của bạn** qua [Issues](https://github.com/LongCX/bi-os/issues). Phản hồi từ máy thật và một
  ngôi sao cho repo đều rất quý.

Đây là khoản ủng hộ tự nguyện, không kèm cam kết hỗ trợ hay quyền quyết định tính năng.

## Giấy phép

Công thức dựng và chương trình của bi-os theo [Apache License 2.0](LICENSE), trừ các phần ghi trong [NOTICE](NOTICE). Phần
mềm được tải về khi dựng vẫn giữ giấy phép riêng. Có hai điều bạn nên biết trước khi dùng:

- **Máy chủ RDP (lamco-rdp-server) không phải mã nguồn mở.** Nó theo giấy phép BUSL 1.1. Bạn chỉ được dùng miễn phí cho
  công việc thật trong một số trường hợp, ví dụ chỉ chạy một máy chủ, tổ chức phi lợi nhuận, hoặc giáo dục và nghiên cứu
  phi thương mại, và không được dùng để cạnh tranh với hãng. bi-os có áp thêm bản vá riêng vào phần mềm này. Điều kiện đầy
  đủ nằm trong [giấy phép của hãng](https://github.com/lamco-admin/lamco-rdp-server/blob/main/LICENSE).
- **Danh sách tra cứu của tường lửa** dùng dữ liệu
  [DuckDuckGo Tracker Radar](https://github.com/duckduckgo/tracker-radar) của DuckDuckGo, theo giấy phép
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): phải ghi nguồn và chỉ dùng phi thương mại. Ngoài ra
  còn có dữ liệu từ Tranco, Université Toulouse Capitole, iptoasn và Public Suffix List.

### Đừng chia sẻ tệp ISO bạn dựng

ISO dựng xong là để bạn dùng cho mình. Xin đừng đăng hay gửi cho người khác, vì:

- bên trong có font Windows cơ bản của Microsoft, loại không được phát lại theo cách này;
- có lamco-rdp-server đã bị sửa;
- Soia đi kèm thư viện `libsoia_utils` chỉ có dạng nhị phân, đóng chung với mã GPL;
- hệ thống vẫn còn nhận diện thương hiệu của Ubuntu.

Ubuntu là nhãn hiệu của Canonical; bi-os không liên kết với Canonical.
