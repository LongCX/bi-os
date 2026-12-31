**Tiếng Việt** · [English](en/decisions.md)

# Quyết định kỹ thuật

Trang này ghi lại vì sao bi-os làm như vậy. Lựa chọn nào cũng có cái giá, nên cột "Đánh đổi" nói rõ bạn mất gì để được gì.
Những lựa chọn lớn nằm ở trang [Thiết kế](design.md).

## Dựng và cập nhật

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Ghim khoá ký của mọi kho ngoài; mỗi kho chỉ được cung cấp gói của nó | Kho bị chiếm không thay được gói hệ thống | Hãng đổi khoá hoặc tên gói thì việc dựng dừng lại |
| Ghim phiên bản KWin và OpenSnitch, kể cả khi dựng lại | Bản vá không mất âm thầm | Không có bản vá bảo mật mới cho tới khi chuyển phiên bản |
| Giữ toàn bộ KDE Plasma trên bản cài ổ cứng, vẫn cập nhật thư viện hệ thống | Giao diện không lệch; phần lớn bản vá bảo mật nằm ở thư viện | Plasma không nhận bản vá cho tới ISO sau |
| Không giữ OnlyOffice và Brave | Hai ứng dụng này cần bản vá nhanh | Cài đặt của OnlyOffice phải đặt lại sau mỗi lần cập nhật (tự động) |
| Bản vá KWin không khớp thì cảnh báo và dựng tiếp; OpenSnitch và phần kiểm soát clipboard thì dừng | Phần đầu là tiện nghi, phần sau là bảo mật | Phải chỉnh bản vá trước khi dựng tiếp |
| Dựng Soia từ mã nguồn, kèm mpv 0.41 riêng | Bản phát hành không có chữ ký và gửi mã cài đặt về máy chủ | mpv chỉ được vá khi dựng ISO mới |
| Ghim Note## ở bản đã kiểm tra mã nguồn | Dự án còn mới | Nâng phiên bản bằng tay |
| Tải Wine GUI từ bản phát hành của nó, ghim mã SHA-256; Wine tải khi cần | Repo không chứa tệp nhị phân; Wine chiếm 1,5 GB | Đổi phiên bản bằng tay; lần đầu dùng phải tải 240 MB |
| `/boot` 2 GB, mã hoá được chọn sẵn khi cài ổ cứng | An toàn theo mặc định | `/boot` có thể đầy sau nhiều bản kernel |

## Vault và phiên sạch

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Argon2id dùng tối đa 512 MB RAM; mật khẩu từ 8 ký tự | Máy ít RAM vẫn mở được | Dò mật khẩu rẻ hơn một chút |
| Phiên sạch không hỏi mật khẩu quản trị | Giống bản chạy thử của Ubuntu | Người ngồi trước máy có quyền quản trị |
| Tài khoản riêng của phiên RAM được đưa vào lúc dựng ISO, dạng băm yescrypt | Có hiệu lực ngay khi khởi động, không cần vault | ISO chứa mật khẩu dạng băm; đổi mật khẩu phải dựng lại |
| Khi có tài khoản riêng, `sudo` hỏi mật khẩu và mật khẩu vault không thay mật khẩu tài khoản | Mật khẩu vault không phải gõ trên máy khác khi dùng RDP | Phải nhớ hai mật khẩu |
| Tắt một mục có hiệu lực từ lần khởi động sau | Ứng dụng đang mở có thể còn ghi | Dùng `--purge` để xoá ngay |
| Khi mở vault, dữ liệu mới được ghi xuống USB sau vài giây thay vì nửa phút | USB dễ bị rút ra hoặc mất điện; đo được từ khoảng 35 giây còn 6 giây | USB bị ghi thường xuyên hơn một chút |
| Không giữ dữ liệu Docker và máy ảo theo mặc định | Dung lượng lớn | Bật trong Vault khi cần |
| USB có vault cần ít nhất 14 GiB (loại 16 GB) | Chỗ cho hệ điều hành và dữ liệu | USB 8 GB không tạo được vault |

## Tường lửa và mạng

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Không hỏi về kết nối của chính hệ thống | Nếu hỏi, máy không kết nối mạng được | Các kết nối này không hiện câu hỏi |
| Trang tin cậy là 100.000 trang phổ biến nhất, trừ trang độc hại, dịch vụ chứa chúng, tracker, người lớn, cờ bạc, chia sẻ tệp | Dữ liệu mở, tự cập nhật; tin một tên miền là tin mọi trang con của nó | Trang phổ biến bị chiếm quyền vẫn được cho qua ở chế độ Normal. `yandex.com`, `sharepoint.com` cũng bị hỏi |
| Chế độ Normal chỉ áp dụng cho ứng dụng do hệ thống cài, không gồm script, công cụ tải và Wine | Các chương trình đó làm theo lệnh của chương trình khác | Phải trả lời thêm câu hỏi cho công cụ dòng lệnh |
| Không trả lời trong 45 giây thì chặn một phút | Ứng dụng không bị treo | Trả lời muộn phải đợi câu hỏi sau |
| Phân biệt ứng dụng Windows theo `WINEPREFIX` | Wine mở kết nối TCP trong `wineserver`, tiến trình không biết tên `.exe` | Chương trình cùng môi trường dùng chung câu trả lời; biến môi trường có thể bị giả |
| Container và máy ảo không bị hỏi | OpenSnitch chỉ thấy tiến trình của máy chính | Kết nối của chúng không được kiểm soát |
| Docker chỉ mở cổng cho máy này | Docker đi vòng qua `ufw` | Muốn mở ra mạng phải ghi rõ địa chỉ |
| Hàng rào quanh máy ảo cho AI là một bảng nftables riêng, không nằm trong `ufw` | Tailscale và Docker đặt luật cho phép của chúng lên trước `ufw`; lệnh từ chối ở bảng riêng luôn có hiệu lực | Không thấy được trong `ufw status` |
| Máy ảo cho AI ra internet mà không bị hỏi | AI làm một mình thì không có ai để trả lời | Dữ liệu trong máy ảo có thể bị gửi đi |
| Claude Code trong máy ảo lấy từ kho có chữ ký, không dùng `install.sh` | Kiểm tra được bằng khoá ghim sẵn, và tự cập nhật hằng ngày | Bản mới tới chậm hơn khoảng một ngày |
| Không cập nhật kernel của máy ảo cho AI | Tải 200 MB sau mỗi lần quay lại trạng thái sạch; kernel đó không phải thứ giữ AI lại | Muốn mới thì chạy `sudo apt full-upgrade` trong máy ảo |
| DNS không tự chuyển sang máy chủ khác | Không gửi tên trang cho bên bạn không chọn | Mất tra tên khi máy chủ đã chọn hỏng |
| Khoá dịch vụ `avahi-daemon` | Wine kéo theo dịch vụ này, và nó tự phát tín hiệu ra mạng nội bộ | Không tự dò máy in mạng. Mở lại: `sudo systemctl unmask avahi-daemon.service avahi-daemon.socket` |
| Tắt dịch vụ vị trí | Riêng tư | Ứng dụng bản đồ không biết vị trí |

## Điều khiển từ xa

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Đóng cổng khi tài khoản chưa có mật khẩu | Người cùng mạng có thể vào thẳng | Phiên sạch phải đặt mật khẩu trước |
| Dùng mật khẩu của tài khoản | Dùng được ngay sau khi cài | Đó cũng là mật khẩu vault |
| Không hỏi lại khi RDP chia sẻ màn hình và âm thanh | Không có người tại máy để trả lời | Mật khẩu là lớp bảo vệ duy nhất sau tường lửa |
| Khoá máy và khởi động lại máy chủ RDP khi người dùng rời đi | Đăng nhập từ xa đã mở khoá màn hình tại máy | Cổng đóng vài giây sau mỗi phiên |
| Đổi cỡ màn hình theo thiết bị kết nối, chỉ sau khi đăng nhập đúng | Máy chủ RDP luôn gửi nguyên cỡ màn hình tại máy: điện thoại kéo méo, PC bị mờ hoặc thiếu hình | Dựa vào nhật ký của máy chủ RDP; bản mới đổi cách ghi thì tính năng ngừng, hình lại méo |
| Dựng lại lamco-rdp-server 1.4.6 từ mã nguồn, kèm bản vá | Bản của hãng làm mất mọi chữ có dấu gõ từ điện thoại, đặt sai con trỏ khi mức phóng khác 100%, giữ hình cũ trên điện thoại sau khi cuộn, gửi hình sọc chéo cho PC khi bề ngang không chia hết cho 64, bỏ mất hình cuối của một chuyển động khi mạng chậm | Dựng ISO lâu hơn vài phút; gói được giữ, chuyển phiên bản bằng tay |
| Chỉ nén một hình khi nó không phải chờ trên đường: hỏi nhân Linux còn bao nhiêu byte chưa tới, hỏi điện thoại đã vẽ tới đâu | Giới hạn theo số hình làm hình trễ gần 1 giây trên 4G, và mất tác dụng khi ứng dụng của Microsoft ngừng báo nhận | `max_frames_in_flight` chỉ còn là mức trần |
| Trình duyệt và PC nhận đủ hình dù ở xa: chỉ ngừng gửi khi tin báo nhận tới trễ hơn thường lệ; hình phải chờ thì giảm bitrate | Máy chủ gốc đếm số hình chưa được báo nhận, nên với độ trễ 50–100 ms nó bỏ một nửa: cuộn trang chỉ còn 24–27 hình/giây thay vì 50–55 (đo bằng rdp-web, 5–50 Mbit/s) | Nhiều dữ liệu hơn trong lúc cuộn; `flow_control = "count"` quay về cách cũ |
| PC nhận một hình H.264 cho mỗi thay đổi (AVC420), nén theo kiểu nội dung màn hình, thay đổi nhỏ gửi ngay | Tự chọn thì máy chủ gửi hai hình xen nhau để giữ đủ màu (AVC444): mỗi chữ gõ tốn 46 KB thay vì 5 và để lại vết xám quanh chữ khắp trang (đo ở 832×1388, nén bằng CPU) | Chữ đỏ và xanh đậm hơi xỉn; cần đúng màu thì đổi `codec` sang `progressive` |
| Màn hình dừng thì hình H.264 nét dần trong khoảng một giây, rồi không gửi gì nữa | Máy chủ gốc gửi lại trọn hình mỗi 5 giây: khoảng 90 MB mỗi giờ dù không có gì đổi, mà chữ còn mờ đi sau mỗi lần | Chỉ khi CPU nén; card đồ họa vẫn gửi lại mỗi 5 giây nếu hình có đổi. Trình duyệt mà bộ giải mã hỏng thì phải tự xin hình mới, như rdp-web làm |
| Điện thoại tự dời phần hình chỉ đổi chỗ (cuộn trang, kéo cửa sổ), theo từng dải vì ở 163% các dòng chữ dời lệch nhau một điểm ảnh | Ít dữ liệu hơn 3–36 lần: đủ 60 hình/giây ở 30 Mbit/s | Sau khi cuộn phải gửi lại các ô còn vết mờ; ứng dụng vẽ sai thì tắt bằng `move_parts` |
| Bớt chi tiết sáng tối lúc đang chuyển động khi mạng không kịp, làm nét lại khi dừng | 10 Mbit/s đạt 43 hình/giây thay vì 26 | Chữ hơi mềm trong lúc cuộn |
| Vá nhịp hình của KWin 6.6.7, không nâng lên 6.8 | Bộ giới hạn của KWin làm mất 3–7 hình mỗi giây; KWin 6.8.0–6.8.4 giật vì lỗi khác | Dựng KWin thêm một plugin |
| Khoá ngay khi khách rời đi, nhưng giữ máy chủ RDP và cỡ màn hình thêm một phút | Điện thoại rời kết nối mỗi khi chuyển ứng dụng; dựng lại từ đầu làm lần quay lại mất nhiều giây | Trong phút đó màn hình tại máy vẫn có cỡ của điện thoại |
| Tắt hiệu ứng chuyển động của KDE khi điện thoại kết nối | Mỗi hiệu ứng là hàng chục hình, mà hình cần xem tới sau cùng | Người ngồi tại máy lúc đó cũng không thấy hiệu ứng |
| `tcp_slow_start_after_idle = 0` cho cả máy | Hình lớn đầu tiên sau lúc nghỉ tới sớm hơn hai lượt đi về | Áp dụng cho mọi kết nối |
| Bộ gõ đưa thẳng chữ không có trên bàn phím vào ứng dụng | KWin chỉ cho mượn một phím trong chốc lát nên fcitx5 trả lại phím thì chữ đã mất | Phụ thuộc số phím mượn của KWin (247) |
| Điện thoại ở gần (dưới 15 ms) nhận hình đủ điểm ảnh, ở xa nhận hình nhẹ | Hình đủ điểm ảnh nặng gấp ba | Wi-Fi có độ trễ cao nhận hình nhẹ |
| Cho phép ứng dụng nhận thao tác chạm thật | Cuộn và chụm như trên điện thoại | Giữ ngón tay không phải lúc nào cũng là chuột phải; dùng chế độ *Mouse pointer* |
| Bỏ một kết nối chết sau 12 giây thay vì 30 | Khi điện thoại đổi từ Wi-Fi sang 4G, máy chủ không nhận kết nối mới cho tới lúc đó | Mất mạng hơn 12 giây thì phải kết nối lại |
| Tắt màn hình tại máy khi có người điều khiển từ xa, bằng bản vá KWin | Người ngồi cạnh không nhìn thấy; màn hình cũng không phải nhận cỡ của điện thoại | KWin vẫn vẽ như thường; không dùng DPMS, vì khi đó ứng dụng ngừng vẽ. Người ngồi tại máy phải đợi tới một phút sau khi khách rời đi |
| Không nhận kiểu báo chuột "dịch đi bao nhiêu" | Mũi tên trên điện thoại và con trỏ thật lệch nhau dần | Game điều khiển góc nhìn bằng chuột qua RDP sẽ khó chơi hơn |
| Khai sẵn chiều hình của KDE cho máy chủ RDP | Nếu không, ở lần kết nối đầu nó vẽ thêm một con trỏ vào hình và tự kéo chuột đi để đo | Bản KDE nào gửi hình ngược thì hình sẽ lật; phải xoá tệp trong `~/.local/share/lamco-rdp-server/calibration` |
| Tự vào desktop rồi khoá ngay khi bật máy: có sẵn, mặc định tắt | Máy chủ RDP chỉ chạy trong một phiên đang mở | Ứng dụng tự khởi động chạy sau màn hình khoá khi chưa ai nhập mật khẩu |
| Chỉ quản trị viên điều khiển Tailscale | Ngăn chương trình khác đưa máy vào mạng lạ | Cần `sudo` cho `tailscale up`, `tailscale down` |

## Quyền riêng tư

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Dán bằng phím hoặc chuột giữa được xem là đồng ý | Hỏi mỗi lần dán sẽ khiến người dùng tắt tính năng | Ứng dụng đọc đúng lúc bạn dán thì không bị hỏi |
| Câu hỏi hiện lần lượt, không nhận cú bấm trong giây đầu | Cú bấm dành cho cửa sổ khác không thành câu trả lời | Câu hỏi sau có thể phải đợi tới 50 giây |
| Phần kiểm soát clipboard gắn vào nội bộ của KWin | KWin không có giao diện chính thức cho việc này | Chỉ chạy với đúng một phiên bản KWin; lỗi có thể làm KWin dừng |
| Camera bị từ chối lần đầu rồi mới hỏi | Kernel không chờ được câu trả lời | Phải bật lại camera sau khi cho phép |
| Mọi phiên sạch dùng cùng một hồ sơ Brave đã xoá mã nhận dạng | Các phiên trông giống nhau | Mã còn sót, nếu có, sẽ giống nhau ở mọi phiên |
| OKX Wallet: khuyến nghị chờ 7 ngày, chữ ký sai thì không cài | Bản độc hại thường bị phát hiện trong vài ngày | Bản vá cũng chậm 7 ngày, trừ khi bạn bỏ qua |

## Giao diện và nhập liệu

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Ngó Sen ở chế độ không gạch chân | Ổn định hơn trên phần lớn ứng dụng | OnlyOffice có thể rơi chữ "ư", "ơ" đầu tiên khi gõ rất nhanh |
| Dùng giao diện gốc của KDE | Giao diện riêng không bao giờ phủ hết mọi ứng dụng, và phải làm lại theo từng bản KDE | bi-os trông như các bản KDE khác |
| Dùng icon gốc, không vẽ lại | Không thể vẽ kịp cho mọi ứng dụng, nên bộ icon riêng luôn thiếu | Icon mỗi ứng dụng một kiểu; thanh trạng thái có cả icon đen trắng lẫn icon màu |
| Lệnh thay thế (`ls`, `cat`…) chỉ áp dụng khi in ra màn hình | Script cần kết quả gốc | `ls \| less` hiện kiểu gốc |
| foot tự nhận là `xterm-256color` | Máy chủ SSH không biết `foot` | Một số tính năng riêng của foot không được nhận ra |

## Vấn đề đã biết

- Bản vá màn hình rời đã thử bằng giả lập, chưa thử trên màn hình thật.
- Chính sách mặc định của `ufw` không được giữ trong vault.
- Tường lửa có lần hỏi về `systemd-timesyncd` ngay khi vào máy, dù đã có luật cho phép. Chưa rõ nguyên nhân; chọn *Allow*. Khi gặp
  lại, dòng `asked about the system` trong `journalctl --user -b` cho biết tường lửa đã thấy gì.
- Màn hình đăng nhập của bản cài ổ cứng không tự tắt khi chưa ai đăng nhập.
- Ở độ phân giải 640×480, cửa sổ cài đặt bị cắt.
- Khoảng tháng 7/2027, khi Ubuntu 26.10 hết hỗ trợ, `apt update` trên bản cài ổ cứng sẽ báo lỗi cho tới khi xoá dòng của nó
  trong `/etc/apt/sources.list`.
