# TÀI LIỆU ĐẶC TẢ MVP: WEBUI CHO AIDER CLI

## 1. Tổng quan (Overview)

Dự án là một giao diện Web độc lập (WebUI) đóng vai trò như một "Bảng điều khiển" (Command Center) cho Aider CLI. Ứng dụng tập trung giải quyết bài toán hiển thị và tương tác: cung cấp một luồng Chat sạch sẽ để đọc hiểu ngữ cảnh AI, song song với một Terminal thực thụ để duy trì toàn quyền kiểm soát môi trường dòng lệnh, phục vụ tốt cho các phiên làm việc dài và phức tạp.

## 2. Chức năng cốt lõi (Core Features)

### 2.1. Giao diện Split-View (Trái - Phải)

* **Mô tả:** Màn hình được chia làm 2 khu vực độc lập. Bên trái (30%) dành cho Chat UI. Bên phải (70%) dành cho Terminal.
* **Tính năng:**
* Cho phép người dùng dùng chuột kéo thả thanh chia (splitter) để thay đổi tỷ lệ màn hình.
* Khi kéo thả, Terminal phải tự động tính toán lại số cột/dòng (resize) để text không bị vỡ.



### 2.2. Terminal Emulator Thực thụ

* **Mô tả:** Nửa phải màn hình là một terminal giả lập chạy trực tiếp trên trình duyệt.
* **Tính năng:**
* Hiển thị mượt mà mọi output từ Aider: mã màu ANSI, thanh tiến trình (progress bar), và Git diff.
* Nhận input từ bàn phím người dùng (để trả lời các prompt Y/n của Aider hoặc gõ lệnh hệ thống).
* Hỗ trợ chuẩn xác các phím tắt ngắt tiến trình (đặc biệt là `Ctrl+C`).


### 2.3. Luồng Chat UI & Render Markdown sạch

* **Mô tả:** Nửa trái màn hình hiển thị lịch sử hội thoại giữa người dùng và AI.
* **Tính năng:**
* Render các câu trả lời của AI với định dạng Markdown chuẩn (có in đậm, danh sách, và syntax highlight cho code block).
* Chỉ hiển thị nội dung trao đổi, tuyệt đối không dính các ký tự nhiễu (terminal noise, ANSI codes) từ quá trình xử lý.


### 2.4. Khóa Trạng thái Đồng bộ (State Synchronization)

* **Mô tả:** Ngăn chặn lỗi Race Condition khi người dùng thao tác quá nhanh.
* **Tính năng:**
* Khi Terminal đang chạy code/AI đang suy nghĩ, ô nhập liệu (Input box) ở Chat UI sẽ bị vô hiệu hóa (disabled).
* Hiển thị hiệu ứng "Typing..." (đang gõ) trên Chat UI để báo hiệu hệ thống đang bận.
* Chỉ mở khóa Input box khi Terminal trả lại dấu nhắc lệnh (`aider> `).


### 2.5. Cô lập Phiên làm việc (Session Isolation)

* **Mô tả:** Hỗ trợ nhiều người dùng/nhiều tab mở cùng lúc một cách an toàn.
* **Tính năng:**
* Mỗi lần mở một tab trình duyệt mới, hệ thống tự động sinh ra một tiến trình ngầm (PTY) chạy Aider độc lập.
* Khi đóng tab (mất kết nối WebSocket), hệ thống tự động dọn dẹp, kill tiến trình PTY tương ứng để giải phóng tài nguyên.



### 2.6. Quản lý Môi trường Tùy biến (Custom Environment Config)

* **Mô tả:** Cấu hình linh hoạt các biến môi trường trước khi khởi chạy tiến trình CLI.
* **Tính năng:**
* Cho phép ghi đè base URL và API keys. Thay vì nhập trực tiếp key của Anthropic hay OpenAI vào hệ thống, ứng dụng hỗ trợ cấu hình trỏ luồng API LLM qua các gateway nội bộ (ví dụ: một Claude proxy tool do team tự phát triển) thông qua biến môi trường. Điều này giúp bảo mật API key tuyệt đối khi cấp quyền truy cập WebUI cho nhiều thành viên trong mạng nội bộ.


---

## 3. Giới hạn Phạm vi (Out of Scope / Must-Not-Have)

Để đảm bảo MVP được hoàn thành nhanh chóng, các tính năng sau **bị loại bỏ hoàn toàn** khỏi thiết kế:

* **Không Code Editor & File Tree:** Không tích hợp trình soạn thảo mã nguồn hay cây thư mục. Người dùng sử dụng IDE bên ngoài (VS Code, Neovim) để xem code.
* **Không Parse PTY bằng Regex:** Không cố gắng trích xuất câu trả lời của AI bằng cách đọc luồng raw terminal.
* **Không GUI Git:** Không có nút bấm cho các thao tác Git (Commit, Push, Pull). Mọi thao tác quản lý phiên bản được thực hiện tự động bởi Aider hoặc người dùng tự gõ lệnh vào khung Terminal bên phải.
* **Không User Authentication:** Không triển khai hệ thống đăng nhập/đăng ký phức tạp (JWT, OAuth) trong MVP.

---

## 4. Thiết kế Hệ thống (System Architecture)

### 4.1. Technical Stack

* **Backend:** `FastAPI` + `NiceGUI` (Python 3.10+).
* **Frontend Components:** `Vue 3` (thông qua NiceGUI) + `xterm.js` (Terminal engine) + `xterm-addon-fit`.
* **Process Manager:** `ptyprocess` (Linux/macOS) hoặc thư viện PTY tương đương trên Windows.

### 4.2. Luồng Dữ liệu Kép (Dual Data Flow)

Kiến trúc sử dụng hai luồng xử lý bất đồng bộ (async) độc lập để giải quyết bài toán hiển thị:

1. **Luồng Real-time (Terminal I/O):**
* Backend mở một Pseudo-Terminal (PTY) chạy subprocess Aider.
* `stdout` từ PTY được đẩy liên tục qua WebSocket xuống thẻ `div` chứa `xterm.js` ở nửa phải màn hình.
* Input từ `xterm.js` được gửi ngược lên qua WebSocket và ghi thẳng vào `stdin` của PTY.


2. **Luồng File Polling (Chat History):**
* Backend chạy một task `asyncio` thăm dò (poll) sự thay đổi metadata (`st_mtime`, kích thước file) của file `.aider.chat.history.md` mỗi 500ms.
* Khi phát hiện có nội dung mới VÀ tiến trình PTY báo hiệu đã nhả dấu nhắc lệnh (`aider> `), hệ thống sẽ đọc phần văn bản mới (delta text), làm sạch, và đẩy lên UI Chat nửa trái màn hình.

