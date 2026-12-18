# Việc còn lại (19/12/2026, sau v2.0.0-beta4)

Ai làm: tác tử sửa mã (Antigravity) làm phần A; chủ máy làm phần B; Claude chỉ kiểm chứng.
Luật: theo `goal.md` §3. Mỗi test đọc giá trị từ firmware gốc lúc chạy, có ít nhất một mẫu hỏng,
và không đưa bảng/firmware của Broadcom hay Zyxel vào Git (xem `AGENTS.md`).

## Đã đạt

- T0–T5: 38/38 PASS trên beta4 (`reports/EVIDENCE.md`).
- Máy thật: boot từ NAND, SSH qua LAN, `lan1` có link, Wi-Fi 2,4 GHz chạy (`reports/T6-HARDWARE.md`).

## A. Việc cho tác tử sửa mã

1. **Test cho 3 thay đổi Wi-Fi chưa có đối chứng** (bản vá 0005/0006):
   - b43 không ghi `CHIPCTL |= 0x40` trên 6362: chứng minh wl.ko gốc không ghi thanh ghi đó.
   - `bcma_pmu_spuravoid_pllupdate` cho 6362: giá trị PLL ghi ra phải trùng `si_pmu_spuravoid`
     của wl.ko ở cả spurmode 0/1/2.
   - Thứ tự bật `TXPCTL_CMD` cho PHY rev ≥ 7: trùng `wlc_phy_txpwrctrl_enable_nphy`.
   Mỗi test kèm mẫu hỏng (ví dụ bỏ nhánh 6362, đảo thứ tự).
2. **Build lặp lại được**: hai lần build sạch beta4 phải ra cùng SHA-256 (`goal.md` §8).
   Lần kiểm gần nhất là beta1.
3. **Script thu log trên máy** cho T6/T7: một lệnh chủ máy chạy qua SSH, in ra phiên bản, `dmesg`
   (đã xóa MAC), trạng thái cổng, `iw` station/survey, `logread` Wi-Fi, uptime, bộ đếm lỗi
   của từng cổng. Kết quả dán vào `reports/T6-HARDWARE.md`.
4. **Cập nhật tài liệu cũ**: `goal.md` (mục "Tình trạng" còn ghi 33/33 ngày 14/12) và
   `STATUS.md` (còn ghi chưa chạy trên máy, cấm nạp).

## B. Việc chủ máy làm trên máy thật (T6/T7)

| Việc | Đạt khi |
|---|---|
| Cổng WAN | Cắm modem, nhận IP, ping ra Internet |
| LAN 2–4 | Máy tính cắm vào từng cổng đều vào mạng |
| Thứ tự cổng | Ghi lại `lanN` trong OpenWrt ứng với số in trên vỏ |
| Wi-Fi WPA2 | Đặt mật khẩu, điện thoại kết nối, chạy ổn định vài giờ |
| Sóng Wi-Fi | So RSSI trên điện thoại ở cùng chỗ giữa firmware gốc và OpenWrt |
| LED, nút Reset/WPS, USB | Đúng đèn, nút có tác dụng, USB nhận ổ |
| Tải dài | 24 giờ có tải, không lỗi CRC, không rớt Wi-Fi |
| Bật nguồn | 20 lần bật nguồn liên tiếp đều boot |
| Nâng cấp | `sysupgrade` 10 lần, giữ cấu hình |
| Cứu máy | Giữ reset vào trang CFE, nạp `V1.01(AADY.9)C0.bin` về firmware gốc, rồi nạp lại OpenWrt |

## C. Khi xong

Ra bản `v2.0.0` (không còn prerelease) khi T0–T7 đều đạt và không còn mục `CHƯA CHỨNG MINH`.
