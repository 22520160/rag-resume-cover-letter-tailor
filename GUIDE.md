# Hướng dẫn sử dụng grounded-cv-jd-tailor

**Link trải nghiệm trực tiếp (Live Demo):** https://rag-resume-cover-letter-tailor.vercel.app/

Tài liệu này hướng dẫn chi tiết cách dùng **grounded-cv-jd-tailor** từ lúc đăng nhập, tải CV/JD, duyệt chỉnh sửa có chứng cứ, kiểm định bằng LLM-as-a-Judge cho đến khi tải file PDF/DOCX chuẩn ATS.

---

## 1. Truy cập & Đăng nhập

1. Mở trình duyệt và truy cập: https://rag-resume-cover-letter-tailor.vercel.app/
2. Nếu chưa đăng nhập, bạn sẽ thấy **Landing Page** giới thiệu tổng quan. Chọn 1 trong 2 cách đăng nhập:
   - **Tiếp tục với Google** *(khuyến nghị, nhanh nhất)*
   - **Đăng nhập bằng Email** (hoặc chuyển sang **Đăng ký** để tạo tài khoản mới bằng Email & Mật khẩu)
3. **Lưu ý lần đầu mở app (Render Free Cold Start):**
   - Backend chạy trên Render Free Tier nên nếu lâu không có người dùng, lần xác thực đầu tiên có thể mất khoảng **20–30 giây** để khởi động lại máy chủ.
   - Màn hình chờ sẽ tự hiển thị thông báo *"Đang đánh thức máy chủ backend..."* kèm bộ đếm giây — bạn chỉ cần chờ một chút, **không cần F5 liên tục**.

> Mọi phiên phân tích, bản chỉnh sửa và báo cáo kiểm định đều được lưu riêng theo tài khoản của bạn.

---

## 2. Nhập CV gốc & Mô tả công việc (JD)

Sau khi đăng nhập vào **Workspace**, bạn nhập 2 nguồn dữ liệu:

- **1. CV gốc của bạn (Nguồn sự thật duy nhất):**
  - Bấm **Tải file CV** hỗ trợ `.pdf`, `.docx`, `.md`, `.txt` — hoặc dán trực tiếp nội dung vào ô văn bản.
  - *Mẹo giữ giao diện CV gốc:* Nếu bạn có file **`.docx`** chuẩn, hãy tải file `.docx` để hệ thống thay thế nội dung **in-place** (giữ nguyên font, màu sắc, bảng biểu, bố cục). Nếu dùng **`.pdf`**, hãy đảm bảo file PDF có thể bôi đen copy chữ được.
- **2. Mô tả công việc (JD):**
  - Bấm **Tải file JD** (`.pdf`, `.docx`, `.md`, `.txt`) hoặc dán trực tiếp nội dung JD tuyển dụng.
- Bấm nút **Phân tích & Tạo bản nháp**.

### Lưu ý khi hệ thống cảnh báo đầu vào (Input Guardrails)
Hệ thống kiểm tra tự động 4 lớp trước khi gọi AI:
- **File quá lớn / quá dài:** Tối đa `5 MB`, tối đa `10 trang` (CV) / `15 trang` (JD), nội dung sạch từ `100` đến `30.000` ký tự.
- **PDF dạng ảnh scan (`SCANNED_PDF`):** File PDF không chứa lớp chữ sẽ bị chặn để tránh AI đọc rỗng → hãy dùng file `.docx`, xuất lại PDF có lớp chữ hoặc dán text trực tiếp.
- **Dán nhầm ô CV ↔ JD (`POSSIBLE_CV_JD_SWAP`):** Nếu bạn dán nhầm CV vào ô JD và ngược lại, bấm nút **Đổi chỗ CV ↔ JD** hiện ngay trên khung thông báo.
- **Nội dung chứa lệnh điều hướng AI (`PROMPT_INJECTION_DETECTED`):** Các câu lệnh cố can thiệp prompt hệ thống sẽ bị chặn tự động.

---

## 3. Làm việc trên Focused Workspace (3 Tab tập trung)

Sau khi phân tích xong, giao diện chia làm 3 tab rõ ràng theo đúng thứ tự xử lý:

### Tab 1 — Phân tích JD
- Hệ thống tách toàn bộ JD thành từng yêu cầu (`R001`, `R002`...) theo 3 nhóm: **Yêu cầu bắt buộc**, **Trách nhiệm**, **Điểm cộng**.
- Mỗi yêu cầu gắn 1 nhãn độ phủ đối chiếu với CV gốc:
  - **Khớp** *(xanh lá)*: CV gốc đã có kinh nghiệm/dự án đáp ứng trực tiếp.
  - **Liền kề** *(vàng hổ phách)*: CV gốc có kỹ năng gần tương tự, AI sẽ diễn đạt thận trọng.
  - **Thiếu** *(đỏ)*: Không có trong CV gốc. Hệ thống **cấm tuyệt đối** tự bịa kỹ năng này vào CV hay Cover Letter, thay vào đó liệt kê ở mục **Câu hỏi gợi ý Skill Gap** để bạn tự kiểm tra xem mình có kinh nghiệm thực tế nhưng quên ghi vào CV không.
- **Xem bằng chứng gốc:** Bấm vào các mã chip `F00x` / `R00x` ở chân mỗi thẻ để mở bảng bên phải xem nguyên văn câu gốc trong CV/JD.

### Tab 2 — Sửa CV (Duyệt từng Diff)
- Hiển thị từng đề xuất viết lại bullet theo dạng **Trước** *(chữ xám gạch ngang)* → **Sau** *(nền xanh nhạt)* kèm mã nguồn `F00x` và yêu cầu JD tương ứng `R00x`.
- Chọn **Chấp nhận** hoặc **Từ chối** cho từng mục:
  - Chỉ các đề xuất ở trạng thái **Đã chấp nhận** mới được ghép vào CV cuối cùng.
  - Các đề xuất **Từ chối** hoặc **Chờ duyệt** sẽ tự động giữ nguyên nội dung CV gốc.
- **Phím tắt duyệt nhanh:**
  - `J` — Chuyển xuống đề xuất kế tiếp
  - `K` — Quay lên đề xuất trước
  - `A` — Chấp nhận (Accept) đề xuất đang chọn
  - `R` — Từ chối (Reject) đề xuất đang chọn

### Tab 3 — Cover Letter
- Thư giới thiệu được soạn theo mẫu tối giản 1 trang A4 (gồm đúng **3 đoạn văn xuôi**, không gạch đầu dòng, không mã `[Fxxx]` trong bản xuất).
- Kiểm tra nhanh khung **Trạng thái kiểm chứng (Verifier)** ở đầu tab để đảm bảo không có cảnh báo lệch số liệu hoặc công nghệ ngoài CV, rồi bấm **Chấp nhận / Từ chối** từng đoạn bạn muốn đưa vào thư cuối.

---

## 4. Kiểm định AI (LLM-as-a-Judge), Chỉnh sửa & Xuất file ATS

Khi đã duyệt xong các thay đổi, bấm nút **Chấm điểm & Xuất** ở góc trên bên phải Header để mở Modal 2 cột:

### A. Chấm điểm tách biệt CV và Cover Letter (Cột trái)
- Cột trái tự động đồng bộ theo tab bạn đang mở ở cột phải (**CV** hoặc **Cover Letter**):
  - **Tab CV:** chấm 3 tiêu chí *Độ trung thực (Groundedness)*, *Độ khớp JD*, và *Chuẩn ATS & Súc tích*.
  - **Tab Cover Letter:** chấm 3 tiêu chí *Độ trung thực (Groundedness)*, *Độ khớp JD*, và *Giọng văn tự nhiên & Tính cụ thể*.
- Bấm **Chạy kiểm định** để nhận điểm thang 10, trạng thái `PASS` / `CẦN XEM LẠI` và danh sách lỗi chi tiết.
- Kết quả chấm được lưu vào tài khoản của bạn — đóng modal hoặc F5 trang sẽ hiển thị lại ngay mà không phải chấm lại từ đầu.

### B. Sửa lỗi tự động bằng AI & Quay lại bản cũ (Rollback)
Trong mục **Chi tiết rà soát**, với từng lỗi bạn có thể:
- **AI sửa mục này:** Yêu cầu AI xử lý riêng 1 lỗi đó dựa trên gợi ý của Judge (không bịa thêm thông tin ngoài CV gốc).
- **Bỏ qua / Hoàn tác:** Đánh dấu bỏ qua các góp ý không cần chỉnh.
- **AI tự sửa tất cả lỗi chưa bỏ qua:** Xử lý hàng loạt toàn bộ lỗi đang mở của tài liệu hiện tại (tab **CV** chỉ sửa CV; tab **Cover Letter** chỉ sửa Cover Letter).
- Sau khi sửa, bấm **Chạy lại kiểm định** để xem chênh lệch điểm cũ → điểm mới (ví dụ `6.8 → 8.6 (+1.8)`).
- **Quay lại bản cũ (Rollback):** Nếu điểm mới **thấp hơn** điểm trước khi AI sửa, thanh thông báo kèm nút **Quay lại bản cũ** sẽ xuất hiện để bạn khôi phục nguyên vẹn cả nội dung lẫn báo cáo cũ chỉ bằng 1 click.

### C. Tự sửa tay trực tiếp
- Ở thanh công cụ cột phải, chuyển từ **Xem trước** sang **Sửa tay** để chỉnh trực tiếp từng mục CV hoặc từng đoạn Cover Letter, sau đó bấm **Lưu thay đổi**.

### D. Chuyển đổi ngôn ngữ (`Auto` / `EN` / `VI`)
- Chọn `EN` (tiếng Anh) hoặc `VI` (tiếng Việt) ngay trên thanh công cụ cột phải để xuất hồ sơ đúng ngôn ngữ nhà tuyển dụng yêu cầu:
  - Chuyển sang **EN**: tự động bỏ dấu tên ứng viên chuẩn quốc tế (`Phạm Lê Chuẩn` → `Pham Le Chuan`) và chuyển địa chỉ sang tiếng Anh.
  - Chuyển sang **VI**: giữ tên có dấu tiếng Việt và dịch địa chỉ tự nhiên sang tiếng Việt.
- Hệ thống cache sẵn cả 2 bản `EN` và `VI` trong phiên — chuyển qua lại sau lần đầu gần như tức thì và không tốn thêm token.

### E. Xuất file chuẩn ATS (PDF / DOCX)
- Ở tab **CV**, bạn có thể bật tùy chọn **Chế độ gọn (Ép 1 trang)** nếu nội dung hơi dài sang trang 2.
- Bấm nút tải ở chân cột phải:
  - Đang ở tab **CV**: **[Tải CV (PDF)]** hoặc **[Tải CV (DOCX)]**.
  - Đang ở tab **Cover Letter**: **[Tải Cover Letter (PDF)]** hoặc **[Tải Cover Letter (DOCX)]**.

---

## 5. Quản lý lịch sử phiên & Mẹo sử dụng hiệu quả

- **Xem lại phiên cũ:** Bấm nút **Lịch sử** trên Header để mở lại bất kỳ phiên phân tích nào trước đây (đầy đủ diff đã duyệt, bản chỉnh sửa tay, bản dịch và báo cáo Judge) hoặc xóa phiên không dùng nữa.
- **Tạo phiên mới:** Bấm **Nhập CV/JD mới** trên Header để bắt đầu tối ưu cho một vị trí ứng tuyển khác.
- **Mẹo để đạt điểm Judge cao (`>= 8.5/10`):**
  1. Cung cấp CV gốc rõ ràng, có con số thực tế (%, số lượng người dùng, thời gian xử lý, quy mô dữ liệu) — hệ thống sẽ giữ nguyên 100% số liệu này và không tự bịa số mới.
  2. Dán đầy đủ phần *Responsibilities* và *Requirements* của JD thay vì chỉ dán vài dòng mô tả ngắn.
  3. Duyệt kỹ các diff quan trọng ở Tab 2 trước khi mở Modal chấm điểm, sau đó dùng **AI tự sửa** + **Sửa tay** để tinh chỉnh câu chữ tự nhiên nhất.

---

## 6. Xử lý nhanh các tình huống thường gặp

| Tình huống | Cách xử lý |
|---|---|
| Màn hình chờ đứng ở *"Đang xác thực phiên đăng nhập..."* hơn 4 giây | Bình thường khi backend trên Render Free đang cold-start (~20–30 giây). Đợi bộ đếm chạy xong, app sẽ tự vào thẳng Workspace. |
| Báo lỗi `SCANNED_PDF` khi tải CV/JD | File PDF là ảnh chụp/scan không có text. Hãy đổi sang file `.docx`, xuất lại PDF có thể bôi đen chữ, hoặc copy-paste nội dung trực tiếp. |
| Báo lỗi `POSSIBLE_CV_JD_SWAP` | Ô CV và ô JD bị dán ngược nhau. Bấm nút **Đổi chỗ CV ↔ JD** rồi bấm phân tích lại. |
| Điểm Judge bị giảm sau khi bấm *AI tự sửa* | Bấm nút **Quay lại bản cũ** ngay dưới thanh điểm Judge để khôi phục nguyên bản trước khi sửa. |
| Đã sửa tay nhưng muốn cập nhật bản ngôn ngữ còn lại (`EN`/`VI`) | Hệ thống tự làm mới cache ngôn ngữ còn lại khi bạn bấm **Lưu thay đổi** — chỉ cần bấm lại nút `EN` hoặc `VI` để đồng bộ bản mới nhất. |
