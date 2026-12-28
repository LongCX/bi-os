**Tiếng Việt** · [English](en/design.md)

# Thiết kế

## Mục tiêu

bi-os được làm ra để bạn mang theo một chiếc USB và yên tâm dùng nó trên máy nào cũng được. Cụ thể:

- Chạy từ USB, hoàn toàn trong RAM, không ghi gì vào ổ cứng của máy.
- Giữ lại có chọn lọc một số dữ liệu trong vùng mã hoá trên USB.
- Cài được vào ổ cứng với mã hoá toàn ổ.
- Tường lửa, WireGuard, trình duyệt chống theo dõi, bộ gõ tiếng Việt và bộ office dùng được ngay.

**Ngoài phạm vi:** phát hành tệp ISO dựng sẵn, máy ARM hoặc 32-bit, che giấu sự tồn tại của vùng mã hoá.

## Nguyên tắc bắt buộc

Dù thay đổi gì, năm điều sau phải luôn đúng:

1. Phiên sạch không để lại dữ liệu trên USB hoặc ổ cứng, kể cả swap.
2. Cập nhật USB không làm mất vùng mã hoá.
3. Nếu không mở được vùng mã hoá, máy phải báo rõ, không để người dùng tưởng dữ liệu đang được lưu.
4. Khi tường lửa quá tải hoặc dừng, kết nối bị chặn thay vì được cho qua.
5. Khởi động được khi Secure Boot đang bật.

## Cách hoạt động

```
build.sh ──► rootfs (Ubuntu + overlay + bản vá) ──► squashfs ──► bi-os.iso
                                                                    │
                              ┌─────────────────────────────────────┤
                              ▼                                     ▼
                       USB: hệ điều hành (chỉ đọc)            Ổ cứng: Calamares,
                            + vault (LUKS2)                   mã hoá toàn ổ
```

| Thành phần | Vai trò | Mã nguồn |
|---|---|---|
| Vault | Mở vùng mã hoá lúc khởi động và gắn từng mục vào đúng chỗ | `src/bi_vault` |
| Công cụ USB | Cập nhật hệ điều hành trên USB, giữ nguyên vault | `src/bi_usb.py` |
| Tường lửa chiều ra | Ba chế độ, câu hỏi và danh sách tra cứu; chạy trên OpenSnitch đã vá | `src/bi_firewall` |
| Quyền của ứng dụng | Clipboard qua plugin KWin; camera và micro qua BPF LSM và WirePlumber | `src/bi_clipboard`, `src/bi_privacy` |
| DNS | Quad9 hoặc NextDNS | `src/bi_dns` |
| Điều khiển từ xa | Phạm vi truy cập, màn hình vừa với thiết bị, chữ có dấu từ điện thoại; chạy trên lamco-rdp-server đã vá | `src/bi_rdp`, `src/bi_letters` |
| Máy ảo cho AI | Tạo máy ảo Ubuntu có Claude Code, chặn mạng nhà, quay lại trạng thái sạch | `src/bi_ai` |
| Ứng dụng nhấp mới cài | Thêm kho đã ghim khoá rồi cài | `src/bi_get`, `src/bi_okx` |

## Phương án đã chọn

Mỗi lựa chọn đều có phương án bị bỏ lại, kèm lý do:

| Hạng mục | Chọn | Phương án khác và lý do loại |
|---|---|---|
| Nền | Ubuntu 26.04 LTS | 26.10: chỉ hỗ trợ 9 tháng |
| Kernel | 7.3 đã ký, từ kho 26.10 | 7.0 của 26.04: cũ hơn. Mainline: không có chữ ký |
| Desktop | KDE Plasma trên Wayland | LXQt trên X11: ứng dụng đọc được phím và màn hình của nhau |
| Dữ liệu khi chạy trong RAM | Mặc định sạch, vault tuỳ chọn, ghi thẳng vào USB | Luôn sạch: phải thiết lập lại mỗi lần. Lưu tất cả: mất ý nghĩa của phiên RAM. Chép vào RAM rồi lưu: tốn RAM, dễ quên |
| Trình duyệt | Brave | Helium: còn mới. Chromium của Ubuntu: chỉ có bản snap |
| Chặn quảng cáo | uBlock Origin bản đầy đủ | Bộ chặn của Brave: tải bộ lọc sau khi mở, bỏ sót quảng cáo của chính trang |
| Tường lửa chiều ra | OpenSnitch 1.6.9 đã vá | Bản gốc: cho kết nối qua khi quá tải hoặc sập |
| Tra cứu tên trang | Danh sách trên máy | Dịch vụ trên mạng: lộ trang bạn truy cập |
| Quyền clipboard | Chỉ hỏi khi ứng dụng tự đọc | Hỏi cả khi bạn dán: phiền tới mức sẽ bị tắt |
| Font Office | Font miễn phí của Microsoft, cộng font bạn tự lấy từ Windows | Kho font trên mạng: không có giấy phép, không kiểm chứng được |

Muốn biết lý do của những quyết định nhỏ hơn, bạn xem [decisions.md](decisions.md).
