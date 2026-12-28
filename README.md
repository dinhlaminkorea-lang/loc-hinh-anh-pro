# Lọc Hình Ảnh Pro (v4.4 — Hyper-Speed AI Vision, Desktop `.exe` & Phím tắt Pro)

Phần mềm phân loại hình ảnh và video thông minh chạy trực tiếp trên máy tính (**bản đóng gói Windows Desktop `.exe` gốc Edge WebView2** hoặc Python/Web trên Windows / macOS / Linux) với giao diện **Studio gọn đẹp 1 hàng tiêu đề**, **AI Lớp 2 (Gemini Vision) siêu tốc (`gemini-3.1-flash-lite` + ghép lưới 4×4 + tự kiểm tra lại ảnh khó/hóa đơn + 6 luồng song song)**, **Chat AI lọc siêu tốc từ SQLite cache**, **Trí nhớ AI tự học (`learning_memory`)**, **kịch bản 1-click Sony/iPhone**, **phím tắt kiểu Lightroom**, hiệu ứng ảnh/video **bay vào từng thư mục đích bằng GPU WAAPI siêu nhẹ** và tối ưu chuyên sâu cho **Sony (ARW / XAVC XML)** & **iPhone (HEIC / Live Photo / ProRAW)**.

## Tính năng nổi bật

1. **Hyper-Speed AI Vision — Nhanh gấp 10×–30× & Rẻ gấp 4× (v4.4)**
   - **Model mặc định `gemini-3.1-flash-lite`**: phản hồi nhanh gấp ~10×–21× so với `gemini-3.5-flash-lite` trên cùng bộ ảnh; tự nâng cấp cấu hình cũ chưa khóa model.
   - **Ghép lưới Contact-Sheet 4×4 (16 ảnh / 1 tấm) + JSON mã số gọn**: giảm **4× token ảnh** (`1,089` tokens thay vì `4,480`), chạy song song **4 luồng × 16 ảnh = 64 ảnh cùng lúc** (tự hạ luồng khi chạm HTTP 429, client riêng từng luồng, timeout cứng `15s` + retry không treo).
   - **Tự kiểm tra 2 vòng (Auto-Verify)**: ảnh độ tin cậy `< 0.78`, bị sót, hoặc *Tài liệu & Hóa đơn* cần đọc chữ nhỏ (OCR) tự được quét lại riêng từng ảnh đơn để giữ độ chính xác tối đa.
   - **Thumbnail video siêu tốc & Chat AI ưu tiên cache**: không mở lại video gốc nhiều GB ở chế độ Siêu tốc (chỉ tua 3 khung ở chế độ *Chuyên sâu*); trợ lý chat AI lọc trực tiếp trên `caption + tags + OCR` trong SQLite cache trước khi gửi ảnh.
   - **Dự toán trước khi quét lớn (>96 tệp) + Nút Dừng / Chạy nối tiếp + ETA**: dừng bất kỳ lúc nào không mất phần đã đọc; hiển thị tốc độ (`ảnh/giây`) và thời gian còn lại theo thời gian thực.

2. **Ứng dụng Desktop gốc Windows (`.exe` · Edge WebView2) & Tích hợp sâu (v4.2–v4.3)**
   - **Không cần cài Python**: tải `LocHinhAnhPro-Windows-x64.zip` tại [GitHub Releases](https://github.com/dinhlaminkorea-lang/loc-hinh-anh-pro/releases), giải nén và nhấp đúp `LocHinhAnhPro.exe`.
   - **Single-Instance & Menu chuột phải Explorer**: nhấp đúp lần 2 tự đưa cửa sổ cũ lên trước; hỗ trợ kéo thả thư mục vào icon `.exe` và công tắc **Thêm vào menu chuột phải Windows Explorer** (HKCU, không cần quyền Admin).
   - **Kịch bản làm việc 1-click & Thư mục Ghim/Gần đây**: sẵn 3 kịch bản (*Đổ thẻ Sony*, *Dọn kho iPhone/PC*, *Gom hóa đơn & tài liệu*) + tự lưu kịch bản riêng; ghim sao thư mục yêu thích ngay hộp thoại chọn thư mục.
   - **Phím tắt kiểu Lightroom trong Inspector**: `←`/`→` lướt ảnh mượt (tự nạp trước ảnh kế), `1`–`9` chuyển nhanh thư mục đích, `L` dạy AI nhớ gu, `Space` đóng/mở.
   - **Thông báo cập nhật gọn nhẹ**: kiểm tra GitHub Releases 1 lần / 24 giờ, không chạy ngầm tốn RAM.
   - **Tích hợp Windows gốc**: chọn thư mục **Windows Explorer** (`Ctrl+O`), nút **Mở trong Explorer**, hộp thoại **Save As** cho CSV/HTML, lưu key vào **Windows Credential Manager**, icon `.ico`, SSL `certifi`, log `%APPDATA%\LocHinhAnhPro\desktop.log`.

3. **AI Lớp 2 bắt buộc & Cài key gốc trên máy (`setup_key.bat` / `setup_key.sh`) (v4.1)**
   - **Không dùng Lớp 1 đoán mò để xếp tệp**: nếu chưa gắn Gemini API Key hoặc còn ảnh/video chưa được AI Lớp 2 nhìn nội dung thật, nút **Bắt đầu phân loại** và cột thư mục đích sẽ khóa lại để tránh xếp nhầm.
   - **Cài key 1 lần dùng vĩnh viễn**: ngay trong bản Desktop (hoặc chạy `setup_key.bat` / `./setup_key.sh`), dán key từ Google AI Studio (có nút **Lấy key** mở trình duyệt ngay) — lưu an toàn vào **Windows Credential Manager** + `%APPDATA%\LocHinhAnhPro\vision_config.json`.
   - **Ghép Storyboard 3 khung hình cho Video**: tự trích khung hình tại `15%`, `50%`, `82%` bằng PyAV `NONKEY` và ghép ngang trước khi gửi Gemini Vision giúp nhận diện nội dung video chuẩn xác hơn nhiều so với 1 frame đầu.
   - **Trợ lý AI Chat bằng mắt thật**: lọc theo vật thể/bối cảnh thật + ngày/địa điểm/thiết bị. Ghi nhớ 2–3 lệnh chat gần đây thành nút bấm nhanh và có nút **`×`** xóa nhanh.
   - **Bảo mật, lưu vĩnh viễn & Tiết kiệm chi phí**: chỉ gửi thumbnail nhỏ `≤384px` với `store=False` (không lưu ảnh gốc lên máy chủ), cặp `RAW+JPG` / `Live Photo` chỉ gửi **1 ảnh đại diện**. Cache AI Vision, trí nhớ tự học, quy tắc và lịch sử cũng lưu **ngoài thư mục app** (`%APPDATA%\LocHinhAnhPro\` / `~/Library/Application Support/LocHinhAnhPro/` / `~/.config/loc-hinh-anh-pro/`) nên không bao giờ mất khi cập nhật hoặc tải bản ZIP mới.

3. **Trí nhớ AI tự học — Càng dùng càng thông minh (v4.0)**
   - Mỗi khi bạn kéo thả hoặc đổi thư mục cho một ảnh/tài liệu, thông báo hiện ngay nút **Nhớ gu này** (và có nút **Dạy AI nhớ thư mục này** ngay trong cửa sổ xem ảnh Inspector).
   - Lưu đồng thời **dHash (Hamming ≤ 8)** để nhận diện bố cục giống nhau (phiếu lương, hóa đơn mẫu lặp lại), **từ khóa/OCR bigram tiếng Việt**, và tự **nhúng sở thích few-shot** thẳng vào câu lệnh Gemini Vision.
   - Quản lý trực quan tại **Tùy chọn Pro → mục 6. Trí nhớ AI tự học** (xóa lẻ từng mẫu hoặc đặt lại toàn bộ) và chip **`Đã học N gu`** ngay trên thanh phân tích AI.

4. **Quét đa luồng siêu tốc & Cache SQLite WAL (LRU 400 MB)**
   - Hỗ trợ ảnh: `JPG, JPEG, PNG, WebP, GIF, BMP, TIFF, HEIC/HEIF, AVIF, RAW (CR2, NEF, ARW, DNG)`.
   - Hỗ trợ video: `MP4, MOV, MKV, AVI, WebM, M4V, 3GP, FLV, WMV` + đọc sidecar Sony XAVC `.XML`.
   - Giải mã nhanh JPEG bằng `draft()`, trích keyframe video bằng PyAV `NONKEY`, lưu cache SQLite WAL (tăng tốc >100× khi mở lại) kèm nút **Dọn cache thumbnail** và tự động giới hạn LRU 400 MB.
   - Tự khóa cặp **RAW+JPG** & **Live Photo (HEIC+MOV)** để không bao giờ tách rời nhau khi sắp xếp.
   - Tích hợp sẵn thư mục **Demo (33 ảnh & video mẫu + 1 sidecar Sony XML)** để trải nghiệm ngay (có sẵn cả bản sao trùng 100% SHA-256 & ảnh burst mờ).

5. **Bộ lọc đa tiêu chí, Sắp xếp & Dọn ảnh trùng an toàn**
   - **Bộ lọc + đa tiêu chí**: kết hợp cùng lúc nhiều định dạng, thiết bị, ống kính, địa điểm/GPS, khoảng thời gian (`Từ → Đến` hoặc nhanh), dung lượng (`<1MB` → `>20MB`), tỉ lệ khung hình/4K, trạng thái AI/cặp ảnh, kèm preset nhanh và chip xóa lọc 1 click.
   - **7 kiểu sắp xếp**: Mới nhất, Cũ nhất, Nặng nhất, Nhẹ nhất, **Nét nhất / Mờ nhất**, Tên A–Z.
   - **Dọn ảnh trùng & Gợi ý xóa an toàn**: so sánh song song bản nên giữ vs bản kém hơn (chênh lệch độ nét, độ phân giải, EXIF, xác minh **SHA-256**), tùy chỉnh độ nhạy (`Chặt` / `Cân bằng` / `Rộng`), mặc định cách ly vào `_Trash_TrungLap/` để **Khôi phục 1-click**, khóa bảo vệ luôn giữ ≥1 ảnh mỗi cụm và yêu cầu xác nhận 2 bước khi xóa vĩnh viễn.
   - **Tùy chọn Pro**: Chia thư mục 2 cấp (`RAW/` · `JPG/` · `VIDEO/`), Backup/Merge chống chép trùng bằng SHA-256, Đổi tên thông minh (đồng bộ cặp RAW+JPG/Live), và **Quy tắc phân loại tự động**.

6. **Giao diện Studio, Animation GPU WAAPI & Kiểm chứng SHA-256**
   - Chuyển đổi giao diện Sáng (**Tactile Daylight Studio**) / Tối (**Dark Lightroom Studio**), 3 chế độ xem: Lưới / Dòng thời gian / Bản đồ GPS Việt Nam offline.
   - Động cơ **Web Animations API thuần GPU** (bỏ forced layout reflow), thẻ tự nghiêng theo hướng bay, bay theo sóng từng nhóm thư mục, ripple, **Stacked Pair Flight**, **SVG Hover Arc Preview**, **Reverse Flight Undo**, âm thanh màn trập Web Audio (tùy chọn).
   - Kiểm chứng SHA-256 tự động sau khi sắp xếp, xuất nhật ký **CSV (UTF-8 BOM)** và **HTML**, hỗ trợ **Di chuyển**, **Sao chép** và **Hoàn tác 1-click**.

## Cách cài đặt & chạy trên máy tính cá nhân

### Cách 1 (Khuyên dùng): Tải bản đóng gói Windows `.exe` (không cần Python)
1. Mở trang [GitHub Releases](https://github.com/dinhlaminkorea-lang/loc-hinh-anh-pro/releases) và tải **`LocHinhAnhPro-Windows-x64.zip`** ở phiên bản mới nhất.
2. **Giải nén** toàn bộ thư mục (không chạy trực tiếp trong file `.zip`).
3. Nhấp đúp **`LocHinhAnhPro.exe`**.
   > **Lưu ý Windows SmartScreen:** Do ứng dụng cá nhân mã nguồn mở chưa mua chứng chỉ ký số thương mại, nếu thấy màn hình xanh *"Windows protected your PC"*, hãy bấm **More info → Run anyway**.

*(Tự đóng gói lại trên máy Windows: nhấp đúp `build_windows.bat`.)*

### Cách 2: Chạy cửa sổ Desktop gốc từ mã nguồn (Python 3.10+)
- **Windows:** Nhấp đúp **`start_desktop.bat`**
- **macOS / Linux:**
  ```bash
  chmod +x start_desktop.sh
  ./start_desktop.sh
  ```

### Cách 3: Chạy trên trình duyệt Web (`start.bat` / `start.sh`)
- **Windows:** Nhấp đúp `start.bat` (chạy `setup_key.bat` trước nếu muốn cài key ngoài trình duyệt)
- **macOS / Linux:**
  ```bash
  chmod +x start.sh
  ./start.sh
  ```
Trình duyệt sẽ tự mở tại `http://127.0.0.1:8765`.

