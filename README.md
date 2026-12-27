# Lọc Hình Ảnh Pro (v3.2 AI Vision)

Phần mềm phân loại hình ảnh và video thông minh chạy trực tiếp trên máy tính (Windows / macOS / Linux) với giao diện trực quan 4 bước, **trợ lý AI chat 2 lớp (Lớp 1 offline tiếng Việt + Lớp 2 Gemini Vision nhìn nội dung ảnh thật)**, hiệu ứng ảnh/video **bay vào từng thư mục đích bằng GPU WAAPI siêu nhẹ** và tối ưu chuyên sâu cho **Sony (ARW / XAVC XML)** & **iPhone (HEIC / Live Photo / ProRAW)**.

## Tính năng nổi bật

1. **Trợ lý AI Chat lọc ảnh 2 lớp (v3.2 · Lớp 1 Offline + Lớp 2 Nhìn ảnh thật)**
   - **Lớp 1 (Offline, ~1ms)**: thanh chat gọn ngay trên dải phân tích AI, hiểu tự nhiên tiếng Việt (bí danh Sài Gòn/TP.HCM/ĐL/PQ/ĐN, ngày/tháng/năm/khoảng ngày, chủ đề, thiết bị/lens, RAW/Live Photo, ảnh mờ/trùng, tên thư mục tùy chỉnh).
   - **Lớp 2 (AI Vision · Gemini Interactions API)**: bấm nút **`Lớp 1 · Offline`** để chuyển sang **`Lớp 2 · Nhìn ảnh`**, lọc theo nội dung hình ảnh thật ngay cả khi tên file là `DSC09999.JPG` (ví dụ: `"lọc ảnh có ly cà phê đặt trên bàn gỗ"`, `"ảnh có người mặc áo trắng"`). Hỗ trợ nút **`Nhìn ảnh AI`** để quét mô tả + OCR toàn thư mục một lần và lưu cache SQLite (`vision_cache`) dùng lại vĩnh viễn.
   - **Bảo mật & Tiết kiệm chi phí**: chỉ gửi thumbnail nhỏ `≤384px` với `store=False` (không lưu ảnh gốc lên máy chủ), tự lọc sơ bộ bằng metadata trước khi gọi AI, và cặp `RAW+JPG` / `Live Photo` chỉ gửi **1 ảnh đại diện**. Cấu hình `GEMINI_API_KEY` qua biến môi trường hoặc trong **Tùy chọn Pro → AI Nhìn ảnh**.
   - Đồng bộ 2 cột: tự tạo **1 thư mục mới nổi bật** ở cột phải + **lọc sẵn danh sách bên trái** để xem trước, kèm chip tiêu chí bấm **`×`** để nới lọc, gợi ý nới điều kiện khi 0 tệp khớp, và nút **Chỉ chạy nhóm này**.

2. **Quét đa luồng siêu tốc & Cache SQLite WAL (LRU 400 MB)**
   - Hỗ trợ ảnh: `JPG, JPEG, PNG, WebP, GIF, BMP, TIFF, HEIC/HEIF, AVIF, RAW (CR2, NEF, ARW, DNG)`.
   - Hỗ trợ video: `MP4, MOV, MKV, AVI, WebM, M4V, 3GP, FLV, WMV` + đọc sidecar Sony XAVC `.XML`.
   - Giải mã nhanh JPEG bằng `draft()`, trích keyframe video bằng PyAV `NONKEY`, lưu cache SQLite WAL (tăng tốc >100× khi mở lại) kèm nút **Dọn cache thumbnail** và tự động giới hạn LRU 400 MB.
   - Tự khóa cặp **RAW+JPG** & **Live Photo (HEIC+MOV)** để không bao giờ tách rời nhau khi sắp xếp.
   - Tích hợp sẵn thư mục **Demo (33 ảnh & video mẫu + 1 sidecar Sony XML)** để trải nghiệm ngay (có sẵn cả bản sao trùng 100% SHA-256 & ảnh burst mờ).

3. **Bộ lọc đa tiêu chí, Sắp xếp & Dọn ảnh trùng an toàn**
   - **Bộ lọc + đa tiêu chí**: kết hợp cùng lúc nhiều định dạng, thiết bị, ống kính, địa điểm/GPS, khoảng thời gian (`Từ → Đến` hoặc nhanh), dung lượng (`<1MB` → `>20MB`), tỉ lệ khung hình/4K, trạng thái AI/cặp ảnh, kèm preset nhanh và chip xóa lọc 1 click.
   - **7 kiểu sắp xếp**: Mới nhất, Cũ nhất, Nặng nhất, Nhẹ nhất, **Nét nhất / Mờ nhất**, Tên A–Z.
   - **Dọn ảnh trùng & Gợi ý xóa an toàn**: so sánh song song bản nên giữ vs bản kém hơn (chênh lệch độ nét, độ phân giải, EXIF, xác minh **SHA-256**), tùy chỉnh độ nhạy (`Chặt` / `Cân bằng` / `Rộng`), mặc định cách ly vào `_Trash_TrungLap/` để **Khôi phục 1-click**, khóa bảo vệ luôn giữ ≥1 ảnh mỗi cụm và yêu cầu xác nhận 2 bước khi xóa vĩnh viễn.
   - **Tùy chọn Pro**: Chia thư mục 2 cấp (`RAW/` · `JPG/` · `VIDEO/`), Backup/Merge chống chép trùng bằng SHA-256, Đổi tên thông minh (đồng bộ cặp RAW+JPG/Live), và **Quy tắc phân loại tự động**.

4. **Giao diện Studio & Animation GPU WAAPI siêu nhẹ**
   - Chuyển đổi giao diện Sáng (**Tactile Daylight Studio**) / Tối (**Dark Lightroom Studio**), 3 chế độ xem: Lưới / Dòng thời gian / Bản đồ GPS Việt Nam offline.
   - Động cơ **Web Animations API thuần GPU** (bỏ forced layout reflow), thẻ tự **nghiêng theo hướng bay (tangent banking)**, **bay theo sóng từng nhóm thư mục**, vòng sóng **ripple** khi chạm đích, quạt thumbnail mini, chế độ hiệu năng (`Tự động` / `Đầy đủ` / `Nhẹ`), **Stacked Pair Flight**, **SVG Hover Arc Preview**, **Reverse Flight Undo**, âm thanh màn trập Web Audio (tùy chọn).

5. **Kiểm chứng SHA-256, Nhật ký & Hoàn tác 1-click**
   - Kiểm chứng SHA-256 tự động sau khi sắp xếp (khớp tệp, cặp nguyên vẹn, sidecar XML, nút **Kiểm chứng lại**).
   - Xuất nhật ký **CSV (UTF-8 BOM)** và **HTML** để lưu trữ/đối chiếu.
   - Hỗ trợ **Di chuyển**, **Sao chép** hoặc **Hoàn tác toàn bộ** về đúng vị trí ban đầu và dọn thư mục rỗng.

## Cách chạy trên máy tính cá nhân

### Yêu cầu
- Python 3.10+

### Chạy nhanh
- **Windows:** Nhấp đúp `start.bat`
- **macOS / Linux:**
  ```bash
  chmod +x start.sh
  ./start.sh
  ```

Hoặc chạy thủ công:
```bash
pip install -r requirements.txt
python3 app.py --open-browser
```

Trình duyệt sẽ tự mở tại `http://127.0.0.1:8765`.
