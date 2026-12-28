# Lọc Hình Ảnh Pro (v4.1 — AI Lớp 2 Bắt buộc & Cài Key Vĩnh viễn)

Phần mềm phân loại hình ảnh và video thông minh chạy trực tiếp trên máy tính (Windows / macOS / Linux) với giao diện **Studio gọn đẹp 1 hàng tiêu đề**, **khóa cứng chỉ phân loại khi AI Lớp 2 (Gemini Vision) đã bật & nhìn đủ 100% ảnh/video** (kèm ghép 3 khung hình video Đầu/Giữa/Cuối), **Trí nhớ AI tự học (`learning_memory`)**, hiệu ứng ảnh/video **bay vào từng thư mục đích bằng GPU WAAPI siêu nhẹ** và tối ưu chuyên sâu cho **Sony (ARW / XAVC XML)** & **iPhone (HEIC / Live Photo / ProRAW)**.

## Tính năng nổi bật

1. **AI Lớp 2 bắt buộc & Cài key gốc trên máy (`setup_key.bat` / `setup_key.sh`) (v4.1)**
   - **Không dùng Lớp 1 đoán mò để xếp tệp**: nếu chưa gắn Gemini API Key hoặc còn ảnh/video chưa được AI Lớp 2 nhìn nội dung thật, nút **Bắt đầu phân loại** và cột thư mục đích sẽ khóa lại để tránh xếp nhầm.
   - **Cài key 1 lần dùng vĩnh viễn**: chạy `setup_key.bat` (Windows) hoặc `./setup_key.sh` (macOS/Linux) để dán key ngay ngoài trình duyệt — lưu an toàn vào `%APPDATA%\LocHinhAnhPro\vision_config.json`, kho mật khẩu hệ điều hành (nếu có `keyring`), và biến môi trường người dùng `GEMINI_VISION_KEY` trên Windows.
   - **Ghép Storyboard 3 khung hình cho Video**: tự trích khung hình tại `15%`, `50%`, `82%` bằng PyAV `NONKEY` và ghép ngang trước khi gửi Gemini Vision giúp nhận diện nội dung video chuẩn xác hơn nhiều so với 1 frame đầu.
   - **Trợ lý AI Chat bằng mắt thật**: lọc theo vật thể/bối cảnh thật + ngày/địa điểm/thiết bị. Ghi nhớ 2–3 lệnh chat gần đây thành nút bấm nhanh và có nút **`×`** xóa nhanh.
   - **Bảo mật, lưu vĩnh viễn & Tiết kiệm chi phí**: chỉ gửi thumbnail nhỏ `≤384px` với `store=False` (không lưu ảnh gốc lên máy chủ), cặp `RAW+JPG` / `Live Photo` chỉ gửi **1 ảnh đại diện**. Cache AI Vision, trí nhớ tự học, quy tắc và lịch sử cũng lưu **ngoài thư mục app** (`%APPDATA%\LocHinhAnhPro\` / `~/Library/Application Support/LocHinhAnhPro/` / `~/.config/loc-hinh-anh-pro/`) nên không bao giờ mất khi cập nhật hoặc tải bản ZIP mới. Hỗ trợ `Kiểm tra key` trực tiếp và ưu tiên khóa đã lưu.

2. **Trí nhớ AI tự học — Càng dùng càng thông minh (v4.0)**
   - Mỗi khi bạn kéo thả hoặc đổi thư mục cho một ảnh/tài liệu, thông báo hiện ngay nút **Nhớ gu này** (và có nút **Dạy AI nhớ thư mục này** ngay trong cửa sổ xem ảnh Inspector).
   - Lưu đồng thời **dHash (Hamming ≤ 8)** để nhận diện bố cục giống nhau (phiếu lương, hóa đơn mẫu lặp lại), **từ khóa/OCR bigram tiếng Việt**, và tự **nhúng sở thích few-shot** thẳng vào câu lệnh Gemini Vision.
   - Quản lý trực quan tại **Tùy chọn Pro → mục 6. Trí nhớ AI tự học** (xóa lẻ từng mẫu hoặc đặt lại toàn bộ) và chip **`Đã học N gu`** ngay trên thanh phân tích AI.

3. **Quét đa luồng siêu tốc & Cache SQLite WAL (LRU 400 MB)**
   - Hỗ trợ ảnh: `JPG, JPEG, PNG, WebP, GIF, BMP, TIFF, HEIC/HEIF, AVIF, RAW (CR2, NEF, ARW, DNG)`.
   - Hỗ trợ video: `MP4, MOV, MKV, AVI, WebM, M4V, 3GP, FLV, WMV` + đọc sidecar Sony XAVC `.XML`.
   - Giải mã nhanh JPEG bằng `draft()`, trích keyframe video bằng PyAV `NONKEY`, lưu cache SQLite WAL (tăng tốc >100× khi mở lại) kèm nút **Dọn cache thumbnail** và tự động giới hạn LRU 400 MB.
   - Tự khóa cặp **RAW+JPG** & **Live Photo (HEIC+MOV)** để không bao giờ tách rời nhau khi sắp xếp.
   - Tích hợp sẵn thư mục **Demo (33 ảnh & video mẫu + 1 sidecar Sony XML)** để trải nghiệm ngay (có sẵn cả bản sao trùng 100% SHA-256 & ảnh burst mờ).

4. **Bộ lọc đa tiêu chí, Sắp xếp & Dọn ảnh trùng an toàn**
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
