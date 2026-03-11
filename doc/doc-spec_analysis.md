# Phân Tích Tài Liệu Đặc Tả: WebUI cho Aider CLI

## 1. Tổng quan dự án

Dự án xây dựng một **WebUI độc lập** hoạt động như "Command Center" cho [Aider CLI](https://github.com/paul-gauthier/aider). Mục tiêu chính:

- **Giao diện Chat** sạch sẽ để đọc hiểu ngữ cảnh AI
- **Terminal thực thụ** để duy trì toàn quyền kiểm soát dòng lệnh
- Phục vụ các **phiên làm việc dài và phức tạp**

---

## 2. Phân tích các chức năng cốt lõi

### 2.1. Split-View (Trái 30% – Phải 70%)

| Khía cạnh | Chi tiết |
|---|---|
| **Layout** | Chat UI (trái 30%) + Terminal (phải 70%) |
| **Tương tác** | Splitter kéo thả bằng chuột |
| **Yêu cầu kỹ thuật** | Terminal phải auto-resize (cột/dòng) khi kéo splitter |

> [!IMPORTANT]
> Resize terminal là thao tác tốn chi phí. Cần debounce sự kiện kéo thả để tránh gọi `xterm.fit()` quá thường xuyên.

### 2.2. Terminal Emulator (xterm.js)

| Khía cạnh | Chi tiết |
|---|---|
| **Output** | Mã màu ANSI, progress bar, Git diff |
| **Input** | Nhận keyboard (trả lời Y/n prompt, gõ lệnh hệ thống) |
| **Phím tắt** | Hỗ trợ `Ctrl+C` để ngắt tiến trình |

> [!NOTE]
> `xterm.js` + `xterm-addon-fit` là combo tiêu chuẩn cho terminal trên browser. Cần thêm `xterm-addon-web-links` nếu muốn support click link trong terminal.

### 2.3. Chat UI & Markdown Rendering

| Khía cạnh | Chi tiết |
|---|---|
| **Render** | Markdown chuẩn: bold, list, syntax highlight cho code block |
| **Sạch** | Không dính ANSI codes, không terminal noise |
| **Nguồn dữ liệu** | File `.aider.chat.history.md` (file polling) |

> [!IMPORTANT]
> Đây là thiết kế thông minh — thay vì parse raw PTY output (rất khó và dễ lỗi), spec chọn đọc file history mà Aider tự ghi. Điều này đảm bảo dữ liệu chat luôn sạch.

### 2.4. State Synchronization (Khóa trạng thái)

```mermaid
stateDiagram-v2
    [*] --> Idle: Hiển thị prompt `aider>`
    Idle --> Busy: User gửi message
    Busy --> Busy: AI đang xử lý (Typing...)
    Busy --> Idle: PTY nhả prompt `aider>`
    
    state Busy {
        [*] --> InputDisabled
        InputDisabled --> ShowTyping
        ShowTyping --> WaitForPrompt
    }
```

| Trạng thái | Input Box | Indicator |
|---|---|---|
| **Idle** (có prompt `aider>`) | ✅ Enabled | Không |
| **Busy** (đang xử lý) | ❌ Disabled | "Typing..." |

> [!WARNING]
> Phát hiện prompt `aider>` trong PTY output để chuyển trạng thái là điểm mấu chốt. Cần xử lý cẩn thận vì chuỗi `aider>` có thể xuất hiện trong nội dung AI trả lời.

### 2.5. Session Isolation

| Khía cạnh | Chi tiết |
|---|---|
| **Mỗi tab** | 1 tiến trình PTY độc lập chạy Aider |
| **Đóng tab** | Tự động kill PTY process, giải phóng tài nguyên |
| **Cơ chế** | WebSocket connection lifecycle quản lý PTY lifecycle |

> [!CAUTION]
> Cần đảm bảo cleanup chính xác khi mất kết nối đột ngột (crash browser, mất mạng). Nên có cơ chế heartbeat hoặc timeout để phát hiện và dọn dẹp zombie processes.

### 2.6. Custom Environment Config

| Khía cạnh | Chi tiết |
|---|---|
| **Mục đích** | Ghi đè base URL và API keys |
| **Use case** | Trỏ API qua proxy nội bộ (Claude proxy tool) |
| **Lợi ích** | Bảo mật API key khi chia sẻ WebUI cho team qua mạng nội bộ |

---

## 3. Phân tích giới hạn phạm vi (Out of Scope)

| Tính năng bị loại | Lý do / Ghi chú |
|---|---|
| ❌ Code Editor & File Tree | Dùng IDE bên ngoài (VS Code, Neovim) |
| ❌ Parse PTY bằng Regex | Quá phức tạp, dễ lỗi — dùng file polling thay thế |
| ❌ GUI Git | Aider tự xử lý hoặc user gõ lệnh Git trong Terminal |
| ❌ User Authentication | Không JWT/OAuth trong MVP |

> [!TIP]
> Các giới hạn này hợp lý cho MVP. Đặc biệt việc bỏ parse PTY bằng regex là quyết định đúng đắn — giảm độ phức tạp rất nhiều.

---

## 4. Phân tích kiến trúc hệ thống

### 4.1. Tech Stack

```mermaid
graph TB
    subgraph Frontend ["Frontend (Browser)"]
        Vue3["Vue 3 (via NiceGUI)"]
        Xterm["xterm.js + fit addon"]
        MD["Markdown Renderer"]
    end
    
    subgraph Backend ["Backend (Python)"]
        FastAPI["FastAPI"]
        NiceGUI["NiceGUI"]
        PTY["ptyprocess"]
        Poller["File Poller (asyncio)"]
    end
    
    subgraph External ["External"]
        Aider["Aider CLI Process"]
        HistFile[".aider.chat.history.md"]
    end
    
    Vue3 --> FastAPI
    Xterm -->|WebSocket| PTY
    PTY -->|stdin/stdout| Aider
    Aider -->|writes| HistFile
    Poller -->|polls 500ms| HistFile
    Poller -->|delta text| MD
```

### 4.2. Dual Data Flow

| Luồng | Mục đích | Cơ chế | Độ trễ |
|---|---|---|---|
| **Real-time (Terminal I/O)** | Hiển thị raw output trên Terminal | WebSocket ↔ PTY stdin/stdout | ~Instant |
| **File Polling (Chat)** | Hiển thị chat sạch trên Chat UI | asyncio poll `.aider.chat.history.md` mỗi 500ms | ~500ms |

---

## 5. Đánh giá tổng thể

### ✅ Điểm mạnh

1. **Kiến trúc Dual Data Flow** — Tách biệt 2 luồng hiển thị (raw terminal vs clean chat) là giải pháp elegant, tránh được vấn đề khó nhất: parse ANSI output
2. **File Polling thay vì Regex Parsing** — Tận dụng file `.aider.chat.history.md` mà Aider tự ghi, rất thông minh
3. **Session Isolation** — Hỗ trợ multi-user/multi-tab đúng cách ngay từ đầu
4. **Scope rõ ràng** — Biết cắt bỏ gì, giữ lại gì cho MVP

### ⚠️ Điểm cần lưu ý / Rủi ro

1. **Phát hiện prompt `aider>`** — Logic detect khi nào Aider "idle" để mở khóa input box có thể tricky. Cần xử lý edge cases (ví dụ: prompt xuất hiện trong output của AI)
2. **NiceGUI + xterm.js** — NiceGUI dùng Vue 3 nội bộ, nhưng việc tích hợp `xterm.js` custom component vào NiceGUI cần custom JavaScript element. Đây có thể là phần phức tạp nhất
3. **Windows PTY** — Spec đề cập `ptyprocess` cho Linux/macOS. Trên Windows cần dùng `winpty` hoặc `pywinpty`. Cần test kỹ cross-platform
4. **File polling 500ms** — Đủ cho hầu hết use cases, nhưng nếu Aider ghi file liên tục (streaming response dài), có thể có delay nhỏ. Cân nhắc dùng `watchdog` (filesystem events) thay cho polling nếu cần real-time hơn
5. **Thiếu error handling** — Spec chưa đề cập cách xử lý khi Aider crash, PTY bị kill bất ngờ, hoặc file history bị corrupt
6. **Thiếu config UI** — Mục 2.6 đề cập custom env config nhưng chưa rõ cách user nhập config (file `.env`? form trên UI? environment variables?)

### 📋 Các thành phần cần implement

| # | Component | Độ phức tạp | Mô tả |
|---|---|---|---|
| 1 | Backend + FastAPI/NiceGUI setup | ⭐⭐ | Scaffold project, routes, WebSocket |
| 2 | PTY Manager | ⭐⭐⭐ | Spawn/manage/cleanup Aider processes |
| 3 | WebSocket bridge (Terminal) | ⭐⭐⭐ | Bidirectional PTY ↔ xterm.js |
| 4 | xterm.js integration | ⭐⭐⭐⭐ | Custom NiceGUI element cho xterm.js |
| 5 | File Poller (Chat history) | ⭐⭐ | asyncio task poll `.aider.chat.history.md` |
| 6 | Chat UI + Markdown render | ⭐⭐ | Vue component render clean markdown |
| 7 | Split-view + Splitter | ⭐⭐ | Draggable splitter với terminal resize |
| 8 | State Sync (lock/unlock) | ⭐⭐⭐ | Detect `aider>` prompt, manage input state |
| 9 | Session Manager | ⭐⭐⭐ | Map WebSocket ↔ PTY lifecycle |
| 10 | Env Config | ⭐⭐ | Config management cho API keys/base URLs |
