**Tiếng Việt** · [English](en/security.md)

# Bảo mật

bi-os đặt nhiều lớp bảo vệ, và trang này nói thật về từng lớp: nó làm gì, và không làm được gì. Bảng dưới đây là bản tóm tắt.

| Lớp bảo vệ | Mặc định | Không bảo vệ được |
|---|---|---|
| [Tường lửa chiều vào](#chiều-vào) | Chặn tất cả, trừ RDP từ mạng nội bộ và Tailscale | Cổng do Docker mở ra mạng |
| [Tường lửa chiều ra](#chiều-ra) | Hỏi mọi kết nối mới | Container, máy ảo |
| [Quyền của ứng dụng](#clipboard-camera-micro) | Hỏi trước khi đọc clipboard, dùng camera, micro | Mã độc chạy bằng tài khoản của bạn |
| [DNS mã hoá](#dns) | Quad9 (mặc định) hoặc hồ sơ NextDNS của bạn, qua DNS-over-TLS | Địa chỉ IP bạn kết nối tới |
| [Vault](#vault) | LUKS2, AES-256-XTS, Argon2id | Mật khẩu yếu, USB bị sửa đổi |

Các lớp này giúp hạn chế ứng dụng gom dữ liệu hay kết nối ngoài ý bạn. Nhưng chúng không thay được sự cẩn thận của chính
bạn: một phần mềm độc hại chạy bằng tài khoản của bạn vẫn có thể mượn tay một ứng dụng đã được cho phép.

## Tường lửa

### Chiều vào

Chiều vào là các kết nối từ bên ngoài tìm đến máy bạn. Muốn mở một cổng, bạn vào **System Settings → Firewall**, hoặc dùng
`ufw`:

```
sudo ufw allow from 192.168.1.20 to any port 22000
sudo ufw status numbered
sudo ufw delete SỐ
```

Vault giữ các luật này, nhưng không giữ chính sách mặc định (Incoming/Outgoing) nếu bạn đổi nó.

### Chiều ra

Chiều ra là khi ứng dụng trên máy bạn muốn kết nối đi đâu đó. Có ba chế độ. Bạn đổi trong menu **Outgoing connections**,
ở biểu tượng tường lửa, hoặc bằng `bi-outbound strict|normal|open`.

| Chế độ | Cách hoạt động |
|---|---|
| **Strict** (mặc định) | Hỏi mọi kết nối mới |
| **Normal** | Tự cho phép ứng dụng do hệ thống cài kết nối tới trang phổ biến. Còn lại vẫn hỏi, xem [chi tiết](#chế-độ-normal-tin-những-gì) |
| **Open** | Cho phép tất cả, có cảnh báo và nhắc lại mỗi giờ |

Mỗi câu hỏi cho bạn biết ứng dụng nào muốn đi tới đâu, trang đó của tổ chức nào và thuộc loại gì. Bạn chọn câu trả lời áp
dụng cho riêng trang đó, cho mọi trang của tổ chức đó, hoặc cho cả ứng dụng. Nếu bạn không trả lời trong 45 giây, kết nối
bị chặn một phút.

- Luật chặn của bạn luôn được ưu tiên ở mọi chế độ. Xem và sửa trong **OpenSnitch → Rules**.
- Kết nối của chính hệ thống không bị hỏi: DNS, đồng hồ, thiết lập mạng, cập nhật phần mềm, ứng dụng bạn bấm cài và danh
  sách tra cứu.
- Luật theo tên miền có tác dụng với ứng dụng tra tên qua hệ thống. Ứng dụng kết nối thẳng tới IP hoặc dùng DNS riêng cần
  luật theo IP hoặc theo ứng dụng.
- Khi tường lửa dừng hoặc quá tải, kết nối bị chặn thay vì được cho qua. Nếu mất mạng bất thường, kiểm tra
  `systemctl status opensnitch bi-gate`.
- Ứng dụng Windows được phân biệt theo môi trường Wine (`WINEPREFIX`). Một chương trình cố ý vẫn có thể tự nhận là ứng dụng
  khác.

#### Chế độ Normal tin những gì

Một kết nối được tự cho phép khi đủ **cả hai** điều kiện:

| Điều kiện | Chi tiết |
|---|---|
| **Ứng dụng do hệ thống cài** | Nằm trong `/usr` hoặc `/opt`, ví dụ Brave, OnlyOffice, VS Code. Vẫn hỏi với script (Python, bash, Node…), công cụ tải (`curl`, `wget`…), ứng dụng Windows, và chương trình chạy từ thư mục của bạn |
| **Trang phổ biến** | Khoảng 95.800 tên miền: 100.000 trang nhiều người dùng nhất, cộng các trang bi-os cần, trừ những nhóm dưới đây |

Không được tin, dù phổ biến: trang lừa đảo và mã độc; dịch vụ có trang độc hại nằm bên dưới (`weebly.com`, `glitch.me`); tracker; trang
người lớn, cờ bạc, web lậu, proxy, rút gọn liên kết; nơi chia sẻ tệp và dán văn bản (`mega.nz`, `pastebin.com`); nơi ai cũng đăng được
nội dung (`github.io`, `amazonaws.com`).

**Giới hạn:** `google.com` và `zaloapp.com` được tin dù có vài trang độc hại nằm bên dưới, vì nếu không sẽ bị hỏi liên tục. Ứng dụng
đã cài vẫn gửi được dữ liệu qua các trang được tin như Telegram, Discord, GitHub, Google Drive. Muốn chặt hơn, dùng **Strict**.

**Danh sách tra cứu** nằm trên máy nên không bên nào biết bạn truy cập trang gì. Danh sách tự cập nhật mỗi tuần; phiên RAM
không mở vault thì bấm **Update now** khi cần. Nguồn: DuckDuckGo Tracker Radar (chỉ dùng phi thương mại), Université Toulouse
Capitole, Tranco, iptoasn, Public Suffix List.

## Clipboard, camera, micro

Ứng dụng muốn đọc những gì bạn vừa chép, bật camera hay thu âm đều phải hỏi. Nếu bạn không trả lời trong 45 giây, yêu cầu
bị chặn, và một phút sau ứng dụng mới được hỏi lại. Câu hỏi của phần này và của tường lửa
hiện lần lượt, và nút bấm chỉ có hiệu lực sau một giây để tránh bấm nhầm.

| Loại | Khi nào hỏi | Sau khi cho phép |
|---|---|---|
| **Clipboard** | Ứng dụng tự đọc. Không hỏi khi bạn dán bằng `Ctrl+V`, `Shift+Insert` hoặc chuột giữa | Dán lại nếu chưa thấy nội dung |
| **Camera** | Ứng dụng bắt đầu quay | Bật lại camera trong ứng dụng |
| **Micro và âm thanh hệ thống** | Ứng dụng bắt đầu thu; trong khi chờ, nó chỉ nhận được im lặng | Tiếp tục bình thường |

Biểu tượng con mắt trên thanh trạng thái cho phép:

- bật hoặc tắt việc hỏi cho từng loại;
- xem và thu hồi câu trả lời trong **Your answers…**;
- xoá clipboard ngay, hoặc tắt việc tự xoá sau 2 phút.

KDE hỏi riêng khi ứng dụng quay màn hình. Dịch vụ vị trí của hệ thống (GeoClue) bị tắt, và Brave, Chrome bị chặn đọc vị trí.
Trang web vẫn có thể đoán khu vực của bạn qua địa chỉ IP.

**Giới hạn:** script Python, bash chỉ được cho phép theo từng lần chạy. Trang web trong Brave do Brave hỏi riêng. Phần kiểm
soát clipboard chỉ chạy với đúng phiên bản KWin trong ISO; nếu KWin bị thay, máy sẽ báo.

## DNS

DNS là "danh bạ" đổi tên trang web thành địa chỉ máy. Mọi ứng dụng đều dùng DNS đã mã hoá của hệ thống. Bạn chọn một trong
hai:

| Lựa chọn | Ai tra tên cho bạn | Chặn và nhật ký |
|---|---|---|
| **Quad9** (mặc định) | Máy chủ công cộng của Quad9 | Theo chính sách của Quad9 |
| **NextDNS** | Hồ sơ của bạn tại NextDNS | Theo cài đặt trong tài khoản; NextDNS giữ nhật ký, có thể kèm tên máy bạn đặt |

[Cách chọn NextDNS](user-guide.md#dùng-hồ-sơ-nextdns-của-bạn). Những điều cần biết:

- Khi Quad9 hoặc NextDNS không phản hồi, việc tra tên dừng lại thay vì chuyển sang máy chủ khác.
- DNS mã hoá che nội dung câu hỏi trên đường đi, nhưng bên trả lời vẫn thấy bạn hỏi trang nào.
- **Wi-Fi sign-in page** tắt DNS mã hoá trong 5 phút. Lúc đó mạng Wi-Fi thấy được các trang bạn tra.
- Khi bật WireGuard có DNS riêng, DNS đó được dùng cho đường hầm.
- DNS của container không mã hoá.

## Điều khiển từ xa

- Tường lửa chỉ nhận RDP từ địa chỉ mạng nội bộ và Tailscale. Internet, VPN khác, mạng di động, container và máy ảo bị chặn.
- **Wi-Fi công cộng cũng là mạng nội bộ.** Người cùng mạng thấy được cổng RDP và có thể đoán mật khẩu. Nếu hay mang máy ra
  ngoài, chọn *Only Tailscale*.
- **Không mở cổng 3389 trên router.** Một số router đổi địa chỉ người gọi thành địa chỉ nội bộ, khiến tường lửa không phân
  biệt được.
- Mật khẩu RDP cũng là mật khẩu mở vault, trừ khi ISO có [tài khoản riêng](user-guide.md#tài-khoản-cho-phiên-ram). Không nhập trên
  máy bạn không tin cậy.
- ISO có tài khoản riêng thì cổng RDP mở ở **mọi phiên RAM**, kể cả khi bạn cắm USB vào máy ở mạng lạ.
- Khi bật *Also right after the computer has started*, cổng RDP mở ngay từ lúc bật máy, kể cả ở mạng lạ, và ứng dụng tự khởi động
  chạy khi chưa ai nhập mật khẩu. Người ngồi trước máy chỉ thấy màn hình khoá.
- Người đã đăng nhập từ xa nghe được âm thanh của máy mà không cần hỏi thêm.
- Thiết bị trong mạng Tailscale của bạn truy cập được mọi cổng của máy, không chỉ RDP.

## Vault

Không có mật khẩu thì không ai đọc được nội dung, kể cả tên tệp. Nhưng Vault không đỡ được mấy chuyện sau:

- **Mật khẩu yếu.** Nên dùng 5–6 từ ngẫu nhiên.
- **Truy cập khi máy đang mở.** Khoá màn hình khi rời máy.
- **USB bị sửa đổi.** Phần hệ điều hành trên USB không mã hoá. Nếu USB từng rời khỏi tay bạn, ghi lại bằng `bi-usb update` từ
  máy khác trước khi nhập mật khẩu.
- **Việc bị phát hiện.** Người xem USB biết có vùng mã hoá.

## Máy ảo cho AI

| Từ trong máy ảo | Vào được không |
|---|---|
| Internet | Được, và tường lửa **không hỏi** |
| Mạng nhà, Tailscale, container, máy ảo khác | Không |
| bi-os | Không, trừ việc xin địa chỉ mạng và tra tên miền |
| Tệp, USB, âm thanh, camera của bạn | Không |
| Clipboard | Ghi được, không đọc được |

Hàng rào là một bảng luật riêng (`/usr/share/bi-os/ai-wall.nft`), có hiệu lực trước khi có mạng. Luật của Tailscale và Docker không vượt
qua được nó, và máy ảo không khởi động được khi thiếu nó.

- **AI gửi ra ngoài được mọi thứ bạn đưa vào máy ảo.** Chỉ đưa vào dự án cần làm, và dùng khoá chỉ mở được đúng dự án đó. Không chép `~/.ssh`
  hay tệp mật khẩu sang.
- **Back to the clean state** xoá cả đăng nhập Claude và khoá trong máy ảo. Sau khi dùng **Keep it as the clean state**, chúng được
  giữ lại, cùng với mọi thứ AI đã để lại trước đó.
- Chương trình chạy bằng tài khoản của bạn trên bi-os có thể vào máy ảo bằng SSH và mượn đường đó để ra internet mà tường lửa không hỏi.
- Lỗ hổng trong KVM hoặc QEMU có thể để lọt ra ngoài. Hai phần này được Ubuntu vá qua cập nhật thường.

## Tài khoản trong ISO

Phần này chỉ liên quan khi bạn tạo tài khoản riêng. Nếu bạn dùng `account.sh`, ISO và USB chứa dạng băm (yescrypt) của mật khẩu trên phần không mã hoá. Người lấy được USB có thể dò mật
khẩu này. Mỗi lần thử tốn 128 MB bộ nhớ nên mật khẩu dài vẫn an toàn, còn mật khẩu ngắn hoặc phổ biến thì không.

## Brave

| Hạng mục | Cấu hình |
|---|---|
| Quảng cáo, theo dõi | uBlock Origin bản đầy đủ, có bộ lọc Việt Nam, chạy cả trong cửa sổ riêng tư |
| Dấu vân tay | Trả dữ liệu ngẫu nhiên theo từng trang và từng phiên |
| WebRTC | Không để lộ địa chỉ IP |
| HTTPS | Bắt buộc; hỏi trước khi mở trang không mã hoá |
| Đã tắt | Wallet, Leo AI, Rewards, VPN, News, Talk, Playlist, Speedreader, đo lường, dịch trang |
| Tự động điền | Tắt hết: không lưu và không điền mật khẩu, passkey, địa chỉ, thẻ, giấy tờ |

Mật khẩu đã lưu trong Brave từ trước không bị xoá; xoá ở `brave://password-manager`. Muốn dùng lại một mục, xoá dòng tương ứng trong
`/etc/brave/policies/managed/bi.json` rồi mở lại Brave.

Dù vậy, trang web vẫn thấy địa chỉ IP của bạn. Để ẩn, dùng WireGuard hoặc cửa sổ Tor của Brave. Chrome giữ gần như cài đặt gốc, chỉ
nên dùng cho trang không chạy trong Brave.

## OKX Wallet

| Kiểm tra | Mục đích |
|---|---|
| Chữ ký của OKX, chữ ký của Google, mã băm | Phát hiện tệp giả hoặc bị sửa |
| Khuyến nghị chờ 7 ngày với phiên bản mới | Tránh bản cập nhật độc hại mới phát hành |
| Không tự cập nhật; báo khi bản mới đòi thêm quyền | Bạn duyệt mọi thay đổi |
| Hồ sơ Brave riêng | Cách ly khỏi tiện ích và trang web khác |
| Đối chiếu tệp mỗi lần mở | Phát hiện tệp bị thay đổi sau khi cài |

Những bước này không loại được lỗi của chính OKX. Với số tiền lớn, dùng ví cứng; ghi cụm từ khôi phục ra giấy, không chụp
ảnh hay nhập vào trang web nào.

## Nguồn phần mềm

- Kho phần mềm bên ngoài được kiểm tra bằng khoá ký ghim sẵn, và mỗi kho chỉ được cung cấp gói của chính nó.
- FluxDown không có chữ ký; chỉ đối chiếu được mã SHA-256 do GitHub công bố. Tiện ích của nó đọc được cookie và nội dung
  trang web; tắt trong `brave://extensions` nếu không dùng.
- Soia được dựng từ mã nguồn, đã bỏ phần gửi mã cài đặt về máy chủ. Thư viện `libsoia_utils` chỉ có dạng nhị phân.
- Note## được ghim ở phiên bản đã kiểm tra mã nguồn.
- Docker và KVM thêm tài khoản của bạn vào nhóm `docker` và `libvirt`, đều tương đương quyền quản trị.
- Máy ảo bạn tự tạo vào được thiết bị trong mạng nhà và Tailscale của bạn, nhưng không vào được bi-os. Chặn bằng `ufw` không đủ, vì
  Tailscale đặt luật cho phép của nó lên trước. Khi cần một máy chỉ ra được internet, dùng [máy ảo cho AI](#máy-ảo-cho-ai).
