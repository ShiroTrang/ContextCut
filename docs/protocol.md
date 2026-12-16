# Giao thức cầu nối ContextCut (AI Bridge) — v1

21/10/2026, cập nhật 22/10/2026 (P1c, P2a, P2b, P2c) · trạng thái: **hợp đồng cho P1–P2** (P1a, P1c, P2a, P2b, P2c cài; P1b dựa vào) · nguồn: design v3.1 §9, Kiến trúc v3 mục "AI chỉnh trực tiếp và nhìn video", "Timeline và thao tác", "Bảo mật".

App ContextCut (C++) mở một server WebSocket cục bộ. Dịch vụ Python `contextcut-ai` (MCP server) là client duy nhất dự kiến; AI client (Claude, Codex, Antigravity) không nói chuyện thẳng với cầu nối. Tài liệu này là hợp đồng giữa hai bên: đổi thứ gì ở đây thì tăng `protocol` hoặc ghi rõ là trường mới không bắt buộc.

Ký hiệu: **[P1a]** cài ở P1a; **[P1c]** cài ở P1c (22/10/2026); **[P2a]** cài ở P2a; **[P2b]** cài ở P2b; **[P2c]** cài ở P2c.

## 1. Tìm app và kết nối

Mỗi lần khởi động, app ghi file **`bridge.json`** vào thư mục dữ liệu của người dùng (`QStandardPaths::AppLocalDataLocation`; trên Windows là `%LOCALAPPDATA%\contextcut\bridge.json`). Client cho phép đổi đường dẫn bằng biến môi trường `CONTEXTCUT_BRIDGE_FILE` (để test).

```json
{
  "protocol": 1,
  "host": "127.0.0.1",
  "port": 51234,
  "token": "9f2c…(64 ký tự hex)",
  "session": "3b0c8f7e-…",
  "pid": 12345,
  "app": "ContextCut",
  "app_version": "26.08.2",
  "started_at": "2026-10-21T22:30:00+07:00"
}
```

- `port` do hệ điều hành cấp (cổng 0 khi `listen`), đổi mỗi lần chạy. Client luôn nối tới `ws://127.0.0.1:<port>/`, không dùng `localhost` (có thể ra `::1`).
- `token`: 32 byte ngẫu nhiên (`QRandomGenerator::system()`), mã hex, đổi mỗi lần chạy.
- `session`: UUID của lần chạy này; cũng trả trong `auth` và `get_editor_state`.
- File ghi nguyên tử (`QSaveFile`). Thư mục `%LOCALAPPDATA%` vốn chỉ chủ tài khoản đọc được; token không bao giờ nằm trong URL hay log.
- App đóng bình thường thì xoá file, nhưng **chỉ khi file còn là của mình** (token trong file trùng token của tiến trình). Có hai bản ContextCut chạy cùng lúc thì bản mở sau ghi đè file và là bản AI nối vào.
- App crash thì file còn lại. Client gặp lỗi kết nối (bị từ chối hoặc hết giờ) phải báo **"Mở ContextCut trước"**, không thử lại liên tục.

## 2. Bảo mật

| Lớp | Cách làm |
| --- | --- |
| Mạng | Chỉ `listen(QHostAddress::LocalHost)` = `127.0.0.1`. Không nghe trên IPv6 hay card mạng khác. Socket có địa chỉ đầu kia không phải loopback bị đóng ngay. |
| Trình duyệt | Bắt tay có header `Origin` (mọi trang web đều gửi) bị từ chối ngay ở bước bắt tay (`QWebSocketServer::originAuthenticationRequired`). Client Python không gửi `Origin`. |
| Token | Thông điệp đầu tiên phải là `auth` với đúng token (so sánh thời gian hằng). Sai token, thiếu token, hoặc gọi method khác trước khi `auth` → lỗi `unauthorized` rồi đóng socket (mã đóng `4401`). Không `auth` trong **5 giây** → đóng (`4408`). |
| Giới hạn | Tối đa **8** socket cùng lúc (thừa → đóng `4429`). Thông điệp vào tối đa **4 MiB**. Không nhận frame nhị phân. |
| Phạm vi | Chỉ có các method trong registry dưới đây. Không method nào chạy shell, đọc file tùy ý hay ghi đè file gốc. `import_media` chỉ nhận đuôi file media, đường dẫn tuyệt đối, và từ chối đường đi qua symlink/shortcut/junction (§8.8). |

## 3. Khung thông điệp (JSON-RPC 2.0)

Mỗi frame text là một object JSON-RPC 2.0. Không hỗ trợ batch (mảng).

```json
{"jsonrpc": "2.0", "id": 7, "method": "get_timeline", "params": {"start_f": 0, "end_f": 600}}
{"jsonrpc": "2.0", "id": 7, "result": {"revision": 1873402, "items": []}}
{"jsonrpc": "2.0", "id": 7, "error": {"code": -32602, "message": "limit must be an integer in 1..1000", "data": {"kind": "invalid_params", "field": "limit"}}}
```

- `id` là số hoặc chuỗi; app trả lại y nguyên. Thông điệp không có `id` (notification) bị bỏ qua, không trả lời.
- `params` là object hoặc bỏ trống. Trường không biết bị bỏ qua (để client mới nói chuyện được với app cũ).
- **Tuần tự:** app xử lý từng request một, theo thứ tự đến, trên luồng giao diện (GUI thread). Request đến lúc đang xử lý (kể cả khi handler chạy vòng lặp sự kiện lồng) được xếp hàng, không chạy chồng.
- Client nên giữ một kết nối và gửi tuần tự; gửi song song vẫn đúng nhưng chỉ xếp hàng.

## 4. Mã lỗi

`error.data.kind` là tên ổn định để code dựa vào; `message` là tiếng Anh ngắn cho người đọc log.

| code | `kind` | Khi nào | `data` thêm |
| --- | --- | --- | --- |
| -32700 | `parse_error` | Frame không phải JSON | |
| -32600 | `invalid_request` | Không phải object JSON-RPC 2.0, là batch, frame nhị phân | |
| -32601 | `method_not_found` | Method không có trong registry | `method` |
| -32602 | `invalid_params` | Tham số sai kiểu hoặc ngoài khoảng | `field` |
| -32603 | `internal_error` | Lỗi trong app | |
| -32001 | `unauthorized` | Chưa `auth` hoặc token sai | |
| -32002 | `no_project` | Chưa có project/timeline nào mở | |
| -32003 | `conflict` | `base_revision` khác revision hiện tại; `undo_batch` khi đợt không còn là bước undo trên cùng **[P1c]** | `current_revision` |
| -32004 | `stale_cursor` | `cursor` thuộc revision cũ hoặc sai dạng | `current_revision` |
| -32005 | `busy` | Project đang nạp hoặc đang đóng; đang mở project khác (`open_project`, message nói lý do) **[P2c]**; quá số hộp xác nhận | |
| -32006 | `validation_failed` | Ops không hợp lệ, chưa đổi gì **[P1c]** | `errors[]` |
| -32007 | `apply_failed` | Một op lỗi giữa chừng, cả đợt đã hoàn tác **[P1c]** | `op_index`, `field`, `reason` |
| -32008 | `not_found` | Id clip, track, sequence hoặc đợt sửa không tồn tại trong phạm vi đang tra | `id` |

Mã đóng WebSocket: `4401` sai/thiếu token, `4408` hết giờ `auth`, `4429` quá số kết nối.

## 5. Quy ước dữ liệu

- **Thời gian là frame nguyên** ở fps của project (timeline đang mở). `fps` luôn ghi dạng phân số `{"num": 60, "den": 1}`; `30000/1001` giữ nguyên, không làm tròn.
- **Mọi khoảng là nửa mở** `[start_f, end_f)`: `end_f` là frame đầu tiên *không* thuộc khoảng. Clip dài 300 frame đặt ở frame 100 có `start_f: 100, end_f: 400`. Khoảng nguồn của clip cũng vậy: `src_in_f` thuộc clip, `src_out_f` không thuộc.
- **Id:** id clip, composition, track là số nguyên của mô hình timeline Kdenlive, chỉ có giá trị trong một lần chạy app (`session`). Id nguồn (bin clip, bản ghi) là chuỗi `kdenlive:id`, lưu trong file `.kdenlive`, ổn định giữa các lần mở.
- **Track** được liệt kê theo thứ tự hiển thị từ trên xuống (V2, V1, A1, A2…); `tag` là nhãn Kdenlive hiện (`V1`, `A2`). Method nhận track bằng id (số) hoặc tag (chuỗi).
- Trường chưa có nguồn đáng tin thì là `null`, không bịa giá trị.

## 6. Revision

- `revision` là số nguyên app tăng mỗi khi timeline có thể đã đổi: mỗi lần undo stack đổi chỉ số (sửa tay, sửa của AI, undo, redo), mỗi lần mô hình timeline thêm/xoá/dời hàng hoặc reset, mỗi lần đổi project hoặc đổi sequence đang mở. Chọn clip, dời playhead, cuộn, zoom **không** tăng revision.
- Chỉ phép so sánh bằng là có nghĩa. Giá trị **bắt đầu ngẫu nhiên** mỗi lần chạy (1…2³⁰), nên revision đọc từ lần chạy trước gần như không thể trùng.
- Kết quả đọc timeline có `revision`. Lệnh sửa theo revision **[P1c]** bắt buộc `base_revision`; khác revision hiện tại → `conflict` kèm `current_revision`, timeline không đổi gì; AI đọc lại rồi gửi lại.
- Đợt sửa thành công trả revision mới sau đợt đó.

## 7. Phân trang

- Method trả danh sách dài nhận `limit` và `cursor`, trả `next_cursor` (chuỗi) hoặc `null` khi hết.
- `cursor` gắn với revision lúc phát hành. Timeline đổi giữa hai trang → `stale_cursor`; client đọc lại từ đầu. Hai trang liên tiếp phải gửi cùng bộ lọc (`start_f`, `end_f`, `tracks`) như trang đầu.
- Định dạng `cursor` là nội bộ của app; client không tự tạo.

## 8. Methods

| Method | Việc | GĐ |
| --- | --- | --- |
| `auth` | Xác thực kết nối | P1a |
| `get_editor_state` | Project, fps, playhead, chọn, revision, tóm tắt track | P1a |
| `get_timeline` | Track, clip, composition, guide trong một khoảng; phân trang | P1a |
| `list_recordings` | Các bản ghi (nguồn video) của project; phân trang | P1a |
| `list_sources` | Mọi clip trong bin (bản ghi, nhạc, ảnh, title…) để chọn `source`; phân trang | P1c |
| `list_operations` | Danh mục op + schema tham số | P1c |
| `validate_operations` | Kiểm một đợt op, không đổi gì | P1c |
| `apply_operations` | Một đợt op = một bước undo có nhãn | P1c |
| `add_markers` | Thêm guide/marker để Nhan xem | P1c |
| `undo_batch` | Hoàn tác đợt vừa áp dụng (khi còn là bước undo trên cùng) | P1c |
| `get_batch_status` | Đọc trạng thái và chi tiết đợt sửa trong dock Hoạt động AI | P5a |
| `import_media` | Nhập một file media vào bin (một bước undo) | P1c |
| `list_subtitles` | Phụ đề trên track phụ đề của sequence đang mở; phân trang | P2a |
| `get_scene` | XML MLT của sequence đang mở như khi xuất (để `melt` dựng khung hình, xuất file) | P2b |
| `get_viewer_frame` | Khung hình monitor đang hiện (JPEG), tuỳ chọn dời playhead trước | P2b |
| `request_confirmation`, `get_confirmation`, `cancel_confirmation` | Hộp hỏi người dùng trong app (xuất file) và câu trả lời | P2c |
| `open_project`, `get_open_status` | Mở một file `.kdenlive` (hộp lưu/khôi phục của Kdenlive hỏi người dùng) và theo dõi | P2c |

### 8.1 `auth` [P1a]

```json
{"jsonrpc": "2.0", "id": 1, "method": "auth", "params": {"token": "9f2c…", "client": "contextcut-ai/0.1.0"}}
```

Kết quả:

```json
{"protocol": 1, "session": "3b0c8f7e-…", "app": "ContextCut", "app_version": "26.08.2", "revision": 1873402}
```

`client` không bắt buộc, chỉ để ghi log. Gọi `auth` lần hai trên cùng kết nối đã xác thực → trả kết quả như trên.

### 8.2 `get_editor_state` [P1a]

Không có tham số. Không có project → `no_project`; đang nạp/đóng → `busy`.

```json
{
  "session": "3b0c8f7e-…",
  "revision": 1873402,
  "project": {
    "path": "D:/Videos/MyVideo.kdenlive",
    "name": "MyVideo",
    "modified": false,
    "companion_dir": "D:/Videos/MyVideo.contextcut"
  },
  "profile": {"fps": {"num": 60, "den": 1}, "width": 1920, "height": 1080},
  "sequence": {"uuid": "{8a1f…}", "name": "Sequence 1", "duration_f": 216000},
  "sequences": [{"uuid": "{8a1f…}", "name": "Sequence 1", "active": true}],
  "playhead_f": 43380,
  "selection": {"items": [42, 43], "zone": {"start_f": 43000, "end_f": 43600}},
  "tracks": [
    {"id": 5, "tag": "V1", "name": "Video", "kind": "video", "locked": false, "muted": false, "hidden": false, "items": 12}
  ],
  "counts": {"clips": 24, "compositions": 0, "guides": 3, "subtitles": 0, "recordings": 2},
  "undo": {"index": 12, "count": 12, "next_undo": "AI: cắt đoạn chết 03:10–04:02", "next_redo": null}
}
```

- `project.path` là `null` khi project chưa lưu lần nào; khi đó `companion_dir` cũng `null`. `companion_dir` là chỗ dữ liệu AI sẽ nằm (`MyVideo.contextcut/`), P1a chỉ báo đường dẫn, không tạo.
- `selection.zone` là vùng in/out của timeline; `null` khi chưa đặt (in = out = 0).
- `undo` **[P1c]**: undo stack của project — `index` (số bước đang áp dụng), `count`, `next_undo`/`next_redo` là nhãn bước Ctrl+Z / Ctrl+Shift+Z sẽ chạy (`null` nếu không có; Undo History của Kdenlive hiện thêm giờ `hh:mm` phía trước, ở đây đã bỏ). Đợt của AI có nhãn `AI: …`.
- `tracks[].items` là số clip + composition trên track. `hidden` chỉ có nghĩa với track video (đã tắt hình), `muted` chỉ với track audio (đã tắt tiếng); với track loại kia luôn `false`.

### 8.3 `get_timeline` [P1a]

Tham số (đều không bắt buộc):

| Tên | Kiểu | Mặc định | Ghi chú |
| --- | --- | --- | --- |
| `start_f` | int ≥ 0 | 0 | |
| `end_f` | int > `start_f` | độ dài timeline | Lấy item **giao** với `[start_f, end_f)` |
| `tracks` | mảng id hoặc tag | mọi track | Lọc item theo track |
| `limit` | int 1…1000 | 200 | Số item tối đa mỗi trang |
| `cursor` | chuỗi | — | `next_cursor` của trang trước |

Kết quả:

```json
{
  "revision": 1873402,
  "sequence": {"uuid": "{8a1f…}", "name": "Sequence 1", "duration_f": 216000},
  "fps": {"num": 60, "den": 1},
  "range": {"start_f": 0, "end_f": 600},
  "tracks": [ "…như get_editor_state…" ],
  "items": [
    {"id": 42, "kind": "clip", "track": 5, "start_f": 0, "end_f": 300,
     "source": "4", "src_in_f": 120, "src_out_f": 420, "name": "2026-10-20 21-00-00.mkv",
     "speed": 1.0, "enabled": true, "content": "video", "linked": 43, "effects": ["Fade in"]},
    {"id": 61, "kind": "composition", "track": 6, "start_f": 280, "end_f": 320,
     "name": "Wipe", "asset": "luma"}
  ],
  "guides": [{"f": 3600, "comment": "Hook", "category": 0}],
  "sources": {"4": {"name": "2026-10-20 21-00-00.mkv", "type": "av", "recording": true}},
  "next_cursor": null
}
```

- `items` sắp theo `start_f`, rồi thứ tự track hiển thị, rồi `id`.
- **P4b**. Title chờ hoặc nhãn góc quay có thêm `pov` (tên), `pov_waiting` (bool), `pov_reason` (chuỗi). Các trường này lấy từ XML của title. Đọc khoảng thực của title từ `start_f` và `end_f` trên timeline, kể cả sau khi hoàn tác.
- Clip: `content` là `video` | `audio` (Kdenlive luôn tách clip có tiếng thành một clip hình trên track V và một clip tiếng trên track A, nối nhau qua `linked`); `enabled` là `false` khi clip bị tắt; `linked` là id clip audio/video đi cặp (`null` nếu không có); `effects` là tên hiển thị các hiệu ứng đang bật, theo thứ tự stack; `speed` khác 1 thì `src_in_f`/`src_out_f` tính theo frame của producer đã đổi tốc độ (P1 chỉ đọc, chưa sửa tốc độ).
- `guides`: guide của sequence nằm trong `[start_f, end_f)`, mọi trang đều có (tối đa 1000, thừa thì có `"guides_truncated": true`).
- `sources`: chỉ các nguồn mà item trong trang này dùng; chi tiết ở `list_recordings`.
- Track phụ đề không có trong `get_timeline`; đọc bằng `list_subtitles` (§8.9) **[P2a]**.

### 8.4 `list_recordings` [P1a]

Một project có thể có **nhiều bản ghi** (design §8.8): OBS chia file, một video ghép nhiều buổi, series "100 ngày". Bản ghi = clip trong bin có hình (kiểu `av` hoặc `video`, từ file). Nhạc, ảnh, title, màu, sequence không phải bản ghi.

Tham số: `limit` (1…500, mặc định 100), `cursor`.

```json
{
  "revision": 1873402,
  "recordings": [
    {"id": "4", "name": "2026-10-20 21-00-00.mkv", "path": "D:/OBS/2026-10-20 21-00-00.mkv",
     "file_hash": "5d41402abc4b2a76b9719d911017c592", "type": "av", "ready": true,
     "duration_f": 432000, "source_fps": 60.0, "width": 1920, "height": 1080,
     "audio_streams": [{"index": 1, "name": "Stereo 48kHz aac", "channels": 2}, {"index": 2, "name": "Mono 48kHz aac", "channels": 1}],
     "on_timeline": true, "track_map": null, "day_start": null}
  ],
  "next_cursor": null
}
```

- `id` = `kdenlive:id` của bin clip, ổn định giữa các lần mở; mọi dữ liệu phân tích (transcript, sự kiện, khoảnh khắc) về sau mang id này.
- `audio_streams[].index` là chỉ số stream MLT (đếm cả stream hình, nên OBS track 1 thường là `index: 1`); `name` là mô tả Kdenlive (`Mono 48kHz aac`) hoặc tên người dùng đặt trong Kdenlive. Tên track OBS ghi trong file (Mic, Discord…) chưa đọc ở P1a; P2 đọc bằng ffprobe khi dựng `track_map`.
- `file_hash` = hash Kdenlive tính trên phần đầu và cuối file (dùng làm khoá cache phân tích); `null` nếu file thiếu.
- `duration_f` tính theo fps của project. `ready` là `false` khi Kdenlive chưa nạp xong clip (các trường kích thước, stream có thể chưa đúng). Trong lúc clip còn đang nạp, `duration_f`, `source_fps`, `width`, `height` là `null` và `audio_streams` có thể rỗng: app không đọc producer của clip đang nạp, vì Kdenlive khoá nó cho tới khi nạp xong.
- Composition: `name` là tên hiển thị, `asset` là id asset Kdenlive (`luma`, `qtblend`…).
- Cầu nối trả `track_map` và `day_start` bằng null. MCP bổ sung sơ đồ tiếng và lịch ngày từ `MyVideo.contextcut/recordings.json`. Bản ghi có thể mới khai ngày, chưa dò stream.

#### Series nhiều buổi (MCP, P7)

- `set_recording_day(recording, day_start, changes?)` thay lịch một bản ghi. Ngày nguyên 1–999999, frame 0 là ngày đầu. Mỗi mốc `{start_f,day}` nằm trong bản ghi, theo fps project, đầu tính và cuối loại. Truyền null cho ngày đầu và bỏ changes để xoá lịch. Khối `days` giữ path, hash từ bin, fps, schema 1. Khi đổi fps, quy đổi mốc và cảnh báo. Nếu ngày không còn đáng tin thì trả `day_warning`. Khoảnh khắc đã xác định có `day`.
- `scan_day_hud(recording, frames, rect?)` trả job_id cho `get_job`. Tối đa 120 frame nguồn mỗi lần. Trả `samples` có source_f, status, day, confidence và bằng chứng, không sửa lịch. Vùng mặc định [0,0.51,0.5,0.16]. Cache theo hash, fps, rect và thiết lập. Mốc OCR không tự xác định khoảng chuyển ngày.
- `get_days(main_track="V1", outline_from="none", planned_hours=0)` trả revision, fps, recordings, spans và storage. Khoảng chưa rõ có reason. Dùng source hoặc timeline để nhận thêm draft tương thích save_outline. Đây là đề xuất chưa lưu.
- `export_chapters(main_track="V1")` chỉ đọc, trả text, chapters, ready, warnings, fps, duration_f, revision. Ưu tiên guide có tiền tố `Chương:` hoặc `Chapter:`, sự kiện approved/built còn khớp khoảng nguồn, rồi ngày. Xuất MP4 trọn sequence có lịch ngày đính kèm kết quả cho V1 trong `get_job.result.chapters` nếu cùng revision và thời lượng. Khi scene đổi, xem `chapter_warning`. Bản xuất một phần không mang chương toàn video.

### 8.4b `list_sources` [P1c]

Như `list_recordings` (`limit` 1…500, mặc định 100, `cursor`) nhưng gồm **mọi** clip trong bin, không có thư mục: nguồn cho `insert_clip`/`add_music` (nhạc, SFX, ảnh, title, bản ghi).

```json
{"revision": 1873402,
 "sources": [{"id": "9", "name": "Can Can.mp3", "type": "audio", "path": "D:/Nhạc/Can Can.mp3", "duration_f": 9000,
              "has_video": false, "has_audio": true, "ready": true, "on_timeline": false, "recording": false}],
 "next_cursor": null}
```

`duration_f` là `null` với nguồn không giới hạn độ dài (màu, ảnh tĩnh kéo dài tuỳ ý) và với clip đang nạp (`ready: false`, như §8.4); `recording` như định nghĩa ở §8.4.

### 8.5 Sửa timeline: `list_operations`, `validate_operations`, `apply_operations` [P1c]

Một **đợt** là danh sách op chạy theo thứ tự trên sequence đang mở. Op sau thấy timeline đã bị op trước đổi (vd. sau `cut_range` mọi clip phía sau đã dời sớm hơn).

```json
{"method": "apply_operations",
 "params": {"base_revision": 1873402, "label": "AI: cắt đoạn chết 03:10–04:02",
            "reason": "đoạn đi đường không có thoại",
            "ops": [{"type": "cut_range", "start_f": 11400, "end_f": 14520, "reason": "im lặng 52 giây"}]}}
```

Kết quả:

```json
{"batch_id": "5f0c…", "revision": 1873460, "label": "AI: cắt đoạn chết 03:10–04:02", "created": {}, "warnings": []}
```

- `base_revision` (bắt buộc): `revision` vừa đọc. Khác revision hiện tại → `conflict` kèm `current_revision`, **không đổi gì**. Kiểm trước mọi thứ khác (kể cả kiểm tham số).
- `label` (bắt buộc, 1…200 ký tự): tên bước undo và tên đợt trong dock Hoạt động AI. App thêm `"AI: "` nếu thiếu. `reason` (không bắt buộc, ≤ 500 ký tự) ở cả đợt và từng op: lý do một câu, hiện trong dock Hoạt động AI.
- `ops`: 1…200 op. Trường lạ trong op bị bỏ qua kèm cảnh báo (dễ thấy gõ sai tên trường).
- **Một đợt = một bước undo.** Mọi op gom `Fun undo/redo` rồi `pCore->pushUndo` đúng một lần. Ctrl+Z một lần hoàn tác cả đợt.
- Tham số sai kiểu/khoảng (kiểm trước khi chạy) → `validation_failed`, `data.errors = [{"op_index", "field", "message"}]`, không đổi gì.
- Op lỗi khi chạy (kiểm theo trạng thái lúc tới lượt op đó, hoặc hàm Kdenlive từ chối) → hoàn tác mọi op trước của đợt, trả `apply_failed` kèm `op_index`, `field`, `reason`; undo stack không thêm bước nào.
- `created`: id clip mới theo chỉ số op (`{"3": [87, 88]}`): clip nửa sau của `split`, clip hình + tiếng của `insert_clip`, clip của `add_music`/`title_card`/`caption`.
- `warnings`: `[{"op_index", "message"}]`, vd. track khoá không bị `cut_range` cắt (lệch đồng bộ), dùng track mặc định thay track không tìm thấy theo tên.
- Thanh trạng thái của app hiện "AI đang sửa: <nhãn>…" lúc chạy và "<nhãn> — xong. Ctrl+Z để hoàn tác." khi xong.

`validate_operations(ops)` kiểm như `apply_operations` nhưng không đổi gì và không cần `base_revision`/`label`:

```json
{"ok": false, "errors": [{"op_index": 1, "field": "at_f", "message": "V1 already has a clip in [300, 450)"}],
 "warnings": [{"op_index": 2, "message": "checked against the current timeline; earlier ops of this batch change it, apply re-checks"}]}
```

Op đứng sau một op làm đổi timeline thì lỗi theo trạng thái chỉ là cảnh báo (`apply` kiểm lại đúng lúc).

`list_operations()` trả schema mọi op:

```json
{"ops": [{"type": "split", "summary": "Cut a clip (and its linked audio/video) in two at a timeline frame",
          "params": {"clip_id": {"type": "clip", "required": true, "description": "…"},
                     "at_f": {"type": "frame", "required": true, "description": "…"}}}]}
```

Kiểu tham số: `frame` (int ≥ 0, frame timeline hoặc frame nguồn theo fps project), `int`, `number`, `string`, `enum` (`values`), `bool`, `track` (id số, tag `"V1"` hoặc tên track, không phân biệt hoa thường), `clip` (id clip timeline), `source` (id bin clip = `kdenlive:id`, chuỗi, xem `list_sources`), `items` (mảng object, mô tả phần tử trong `description`) **[P2a]**. Có `min`/`max` (số), `min_length`/`max_length` (chuỗi), `min_items`/`max_items` (`items`), `values` (enum), `default` khi áp dụng.

#### Op P1

Mọi khoảng nửa mở; mọi op nhận thêm `reason`.

| Op | Tham số | Việc (hàm Kdenlive) |
| --- | --- | --- |
| `cut_range` | `start_f`, `end_f` | Cắt bỏ `[start_f, end_f)` trên **mọi track không khoá** rồi kéo phần sau lên lấp chỗ trống (ripple). Không track nào khoá và guide không bị khoá thì guide trong khoảng bị xoá, guide sau khoảng dời theo (như Extract Zone). Track khoá giữ nguyên → cảnh báo lệch đồng bộ. **[P2a]** Track phụ đề không khoá thì đi theo: phụ đề nằm trọn trong khoảng bị xoá, phụ đề cắt ngang bị thu lại phần nằm trong khoảng, phụ đề sau khoảng dời lên; khoá thì giữ nguyên (cảnh báo). |
| `split` | `clip_id`, `at_f` | Cắt clip (và clip cặp `linked`/cùng nhóm) tại `at_f`, `start_f < at_f < end_f`. `created` = các clip nửa sau. |
| `trim` | `clip_id`, `start_f?`, `end_f?` | Đặt mép mới trên timeline (ít nhất một). Mép trái dời thì điểm vào nguồn dời theo. Clip cặp có cùng mép được cắt theo. Không vượt nguồn, không chồng clip bên cạnh. |
| `move` | `clip_id`, `at_f`, `track?` | Dời clip tới `at_f` (mép trái), giữ track nếu không nói. Clip trong nhóm (cặp hình+tiếng) dời cả nhóm cùng độ lệch. Chỗ đích phải trống. |
| `pov_placeholder` **[P4b]** | `pov`, `start_f`, `end_f`, `reason`, `color`, `track?` (V2) | Title chờ trên track hình trống. `created` chứa id của title. |
| `pov_switch` **[P4b]** | `pov`, `start_f`, `end_f`, `reason`, `color`, `source`, `in_f`, `track?` (V2), `label_track?` (V3) | Video không tiếng được thu vào bằng Transform, chừa 1,5% mỗi cạnh cho viền ngoài. Title trong suốt chứa viền và nhãn cùng màu. `created` theo thứ tự id hình, id nhãn. Thay title chờ còn nguyên nếu đúng tên, track và khoảng. Hai track phải hiển thị, không khóa, nhãn ở trên. |
| `insert_clip` | `source`, `in_f`, `out_f`, `track`, `at_f`, `audio_track?`, `audio_stream?`, `audio?` (mặc định `true`), `gain_db?` (0, -60…20) | Đặt khoảng nguồn `[in_f, out_f)` vào `at_f` trên `track` (chỗ trống, không ripple). Nguồn có hình + tiếng và track là track video: clip tiếng lên `audio_track` (mặc định track audio đối xứng của `track`), stream `audio_stream` (chỉ số MLT như `list_recordings`; mặc định stream mặc định của clip), hai clip `linked`. Track audio → chỉ tiếng. **[P3c]** `gain_db ≠ 0` thêm hiệu ứng `volume` vào clip tiếng vừa tạo. Nếu không tạo clip tiếng thì bỏ qua gain và trả cảnh báo. Không bao giờ hỏi tạo track. |
| `add_music` | `source`, `at_f`, `in_f?` (0), `out_f?` (hết nguồn), `track?`, `gain_db?` (0, -60…20) | Như `insert_clip` chỉ phần tiếng, lên track tên `Nhạc`/`Nhạc/SFX`/`Music` (hoặc `track`). `gain_db ≠ 0` → hiệu ứng `volume` (`level` dB). |
| `title_card` | `text` (1…200), `start_f`, `end_f`, `track?`, `style?` (`black` \| `dim`) | Thẻ chữ toàn màn hình: title clip (`kdenlivetitle`) mới trong bin, chữ trắng giữa khung trên nền đen (`black`) hoặc đen mờ (`dim`). Track mặc định: track video tên `Chữ`/`Text`/`Title`, không có thì track video trên cùng (cảnh báo). |
| `caption` | `text` (1…300), `start_f`, `end_f`, `speaker?`, `track?`, `style?` (`bottom` \| `top` \| `pop`), `color?`, `uppercase?`, `label?` | Câu đắt: title clip chữ trắng viền đen ở đáy (`bottom`) hoặc trên (`top`) khung, `pop` chữ vàng to; `speaker` thêm "<speaker>: " đầu câu khi `label` (mặc định `true`). Track như `title_card`. **[P2a]** `color` = màu chữ `#RRGGBB` (thay màu của style), `uppercase` (mặc định `false`) viết hoa toàn câu. MCP server tự điền ba trường này theo người nói (`speakers.json`) nếu agent bỏ trống. |
| `add_subtitles` **[P2a]** | `items` (1…5000 phần tử `{start_f, end_f, text (1…500), speaker?}`), `layer?` (0) | Thêm từng dòng vào **track phụ đề** của sequence (tạo track nếu chưa có, như khi thêm phụ đề tay). Các dòng không được chồng nhau, không chồng phụ đề có sẵn trên layer đó, track phụ đề không khoá. `speaker` ghi vào trường Name của sự kiện ASS. `
` trong `text` là xuống dòng. `created` = id phụ đề mới. |
| `clear_subtitles` **[P2a]** | `start_f`, `end_f`, `layer?` | Xoá phụ đề **bắt đầu** trong `[start_f, end_f)` (bỏ trống `layer` = mọi layer). Đặt trước `add_subtitles` trong cùng đợt để thay phụ đề một đoạn bằng một bước undo. |
| `zoom` **[P2b]** | `start_f`, `end_f`, `scale?` (1.05…4, mặc định 1.2), `focus_x?`, `focus_y?` (0…1, mặc định 0.5), `ramp_in_f?` (mặc định ≈ 0,2 s), `ramp_out_f?` (0), `ease?` (`out` \| `in` \| `linear` \| `smooth`, mặc định `out`), `track?` | Zoom vào khung: cắt clip hình phủ trọn khoảng tại `start_f`/`end_f` (khi hai mốc nằm giữa clip; clip cặp tiếng cắt theo), thêm hiệu ứng **Transform** (`qtblend`) có keyframe `rect` vào clip ở giữa: từ 1 lên `scale` trong `ramp_in_f` frame đầu, giữ, về 1 trong `ramp_out_f` frame cuối (0 = cắt thẳng về khung thường ở `end_f`). Điểm (`focus_x`, `focus_y`) của khung (0,0 = góc trái trên) đứng yên khi zoom. `ease` là kiểu keyframe MLT của đoạn chuyển (`cubic_out`, `cubic_in`, `linear`, `smooth_natural`). Track mặc định: track video không khoá trên cùng có clip **từ file có hình** (không phải title, màu) phủ trọn khoảng. Lỗi: khoảng không nằm trọn trong một clip, clip đã có Transform, `ramp_in_f + ramp_out_f > end_f − start_f`. `created` = `[id clip mang zoom]`. |
| `visual_preset` **[P6b]** | `clip_id`, `start_f`, `end_f`, `preset` | Chọn `freeze_red` hoặc `freeze_bw` để giữ hình đầu đoạn và nhuộm màu, `flash` cho một xung sáng, `glitch` cho nhiễu hình, `shake` để rung giảm dần (ít nhất 3 frame). Khoảng timeline `[start_f, end_f)` nằm trọn trong clip hình tốc độ gốc, không có mix. Cắt cả nhóm tiếng liên kết, chỉ thêm hiệu ứng lên hình. Từ chối track khoá, bộ lọc thiếu hoặc trùng, kể cả Transform của zoom khi dùng shake. `created` chứa ID clip ở giữa. Cùng một bước Undo cho cả đợt. |
| `day_counter` **[P7]** | `style?`, `main_track?`, `track?`, `start_f?`, `end_f?`, `game?` | MCP tách từng khoảng có cùng ngày trên track chính, tránh HUD theo preset. Chọn góc top_left, bottom_left, top_right hoặc bottom_right. Cầu nối nhận op đã tính đủ day, start_f và end_f. Không gửi day từ MCP. |
| `callout` **[P7]** | `kind`, `rect`, `text?`, `point?`, `track?`, `start_f`, `end_f`, `main_track?`, `game?` | frame là khung, arrow là SVG có hướng. Hộp [x,y,w,h] chuẩn hoá phải bao hết hình và nhãn một dòng tối đa 40 ký tự. MCP kiểm vùng HUD rồi bỏ game và main_track trước khi gửi. Hai op P7 đi thành đợt riêng, tối đa 200 op sau khi tách, chỉ số trả về theo danh sách đã tách. |

Kiểm trước khi chạy (validator P1, thêm phụ đề ở P2a): op có trong registry; tham số đúng kiểu và khoảng; track có, không khoá, đúng loại (op hình → track video; `add_music` → track audio); clip có, không nằm trên track khoá, không có mix (chuyển cảnh cùng track) khi `trim`/`move`; nguồn có trong bin, đã nạp, có hình/tiếng mà op cần; frame trong độ dài nguồn; khoảng đích trống trên track. Quy tắc §8.6 của thiết kế (giữa từ, giữa phản ứng, shot quá ngắn) chờ transcript (P2–P4).

**MCP và cầu nối POV.** Agent chỉ đưa tên, khoảng, lý do và tùy chọn track. MCP tra `color` trong `pov.json`, đối chiếu hai file gốc và tự điền `source`, `in_f` khi chuyển góc. Cả hai op nhận riêng `main_track` (V1) và `allow_cut` (lý do cho ngoại lệ). Cầu nối nhận tham số đã giải như bảng trên. Ở tốc độ 1×, frame nguồn bạn bằng `clip.src_in_f + start_f - clip.start_f + round(offset_s × fps)`. Khoảng chuyển phải nằm trọn trong một clip nguồn của Nhan. Chỉ thay lớp hình. Một lần undo phục hồi cả title chờ và các track liên quan.

**P4c.** MCP kiểm hai mép trong cả validate và apply. Khi có dữ liệu phân tích, mép giữa từ, tiếng cười hoặc tiếng la trên nguồn Nhan và shot dưới 1,5 giây cần `allow_cut`. Mốc `suggest_f` của op POV tính theo timeline. Các dấu hiệu hành động, phản ứng ở góc bạn và đoạn thoại giữa các từ là cảnh báo. Khi thiếu mốc hoặc chưa phân tích, kiểm trực tiếp thay vì coi như đã an toàn.

Nếu dùng thêm mốc hình để kiểm độ trễ tiếng, `sync_pov` trả `method=audio`, `refinement=shared_fades`, `audio_offset_s` thô, các cặp frame `visual_anchors` và `visual_rejected`. Dùng `offset_s` cuối cùng. Các trường bổ sung không bắt buộc trong bản lưu cũ.

### 8.6 `add_markers` [P1c]

```json
{"method": "add_markers",
 "params": {"base_revision": 1873402, "label": "AI: đánh dấu chỗ cần xem",
            "markers": [{"f": 43380, "comment": "phản ứng", "category": 2}]}}
```

Thêm guide trên sequence đang mở, một bước undo (nhãn mặc định `"AI: thêm marker"`). `markers`: 1…500; `f` ≥ 0; `comment` ≤ 500 ký tự; `category` là loại guide của project (0…8 mặc định, xem Kdenlive › Project › Guide categories), bỏ trống thì dùng loại mặc định. Đã có guide tại frame đó thì đổi chú thích/loại. Kết quả `{"batch_id", "revision", "added"}`. Lỗi như `apply_operations` (`conflict`, `validation_failed`).

### 8.7 `undo_batch` [P1c]

`{"batch_id": "5f0c…"}` → hoàn tác đợt **chỉ khi** đợt đó còn là bước undo trên cùng (giống bấm Ctrl+Z đúng một lần). Kết quả `{"revision", "undone": "<nhãn>"}`. Đã có bước khác chồng lên (người dùng sửa tay, đợt sau) hoặc đợt đã bị hoàn tác → `conflict`. `batch_id` lạ → `not_found`. Xem `can_undo` từ `get_batch_status` trước khi hoàn tác. Nút **Hoàn tác** trong dock Hoạt động AI dùng cùng quy tắc.

### 8.8 `import_media` [P1c]

`{"path": "D:/Nhạc/Can Can.mp3"}` → thêm file vào gốc bin như kéo thả (`ClipCreator::createClipFromFile`), một bước undo `"AI: nhập <tên file>"`, chờ Kdenlive nạp xong tối đa 20 giây (request khác xếp hàng trong lúc đó). Kết quả `{"batch_id", "revision", "source": {…như list_sources…}}`; `ready: false` nếu chưa nạp xong (xem lại `list_sources`).

- `path` phải là đường dẫn tuyệt đối tới một file có thật, đuôi thuộc: video `mkv mp4 mov webm avi mpg mpeg m4v ts flv`, âm thanh `wav mp3 flac ogg oga m4a aac opus wma`, ảnh `png jpg jpeg webp bmp gif`. Sai → `invalid_params` (`field: "path"`).
- Đường dẫn đã resolve (`canonicalFilePath`) phải trùng đường dẫn đưa vào (không phân biệt hoa thường): file hay thư mục cha là symlink, shortcut `.lnk` hay junction thì bị từ chối.
- Nhập lại file đã có trong bin tạo thêm một clip (như Kdenlive); kiểm `list_sources` trước. Mở project: §8.13.

### 8.9 `list_subtitles` [P2a]

Tham số (đều không bắt buộc): `start_f` (0), `end_f` (hết timeline), `limit` (1…1000, mặc định 200), `cursor`. Lấy phụ đề **giao** `[start_f, end_f)`, sắp theo `start_f` rồi `layer`. Chưa có track phụ đề → `items: []`.

```json
{"revision": 1873460,
 "track": {"exists": true, "locked": false, "disabled": false, "layers": 1},
 "items": [{"id": 512, "layer": 0, "start_f": 3600, "end_f": 3702, "text": "Ủa alo, nghe không?", "speaker": "Nhan"}],
 "next_cursor": null}
```

`id` là id phụ đề của mô hình timeline (chỉ đúng trong một lần chạy app, như id clip). `speaker` là trường Name của sự kiện ASS (`""` nếu trống). Cursor theo §7.

### 8.10 `get_scene` [P2b]

Tham số: `originals` (bool, mặc định `true`). Không có project → `no_project`/`busy`.

```json
{"revision": 1873460,
 "xml": "<?xml version='1.0' encoding='utf-8'?>
<mlt LC_NUMERIC=\"C\" root=\"D:/Videos\" …>…</mlt>",
 "root": "D:/Videos",
 "profile": {"fps": {"num": 25, "den": 1}, "width": 1920, "height": 1080},
 "duration_f": 30750,
 "proxies": true}
```

- `xml` là XML MLT của **sequence đang mở** đúng như Kdenlive dựng khi xuất (`ProjectManager::projectSceneList(<thư mục project>)`): mọi track, hiệu ứng, title, track phụ đề (filter trỏ tới file `.ass` tạm của app), chưa cần lưu project. `melt` đọc được trực tiếp (`melt scene.mlt in=N out=N …`).
- `originals: true` và project dùng proxy (`proxies: true`) → đường dẫn proxy được thay bằng file gốc (`KdenliveDoc::useOriginals`, như xuất không chọn "dùng proxy"); `false` giữ proxy (nhanh hơn, ảnh mờ hơn).
- `root` là thuộc tính `root` của XML: thư mục gốc cho đường dẫn tương đối (thư mục project); `null` khi XML không có. Đường dẫn ghi tương đối theo `root` hoặc tuyệt đối; `melt` tự giải.
- Chỉ đọc, không đổi timeline, không ghi file.

### 8.11 `get_viewer_frame` [P2b]

Tham số (đều không bắt buộc):

| Tên | Kiểu | Mặc định | Ghi chú |
| --- | --- | --- | --- |
| `monitor` | `"active"` \| `"project"` \| `"clip"` | `"active"` | Monitor người dùng đang dùng, monitor project (timeline) hay monitor clip |
| `at_f` | int ≥ 0 | — | Dời playhead của monitor **project** tới frame này trước khi lấy ảnh (người dùng thấy playhead nhảy); ≥ độ dài sequence → `invalid_params` |
| `width` | int 64…1920 | 512 | Chiều cao theo tỉ lệ khung project, làm tròn chẵn |
| `quality` | int 1…100 | 80 | Chất lượng JPEG |

```json
{"monitor": "project", "position_f": 43380, "playing": false, "clip": null,
 "width": 512, "height": 288, "format": "jpeg", "data": "/9j/4AAQ…"}
```

- Ảnh là khung monitor đang hiện, như lệnh Extract Frame của Kdenlive (`MonitorProxy::extractFrame`): cùng proxy và hiệu ứng người dùng đang xem. Monitor clip: `clip` = `{"source", "name"}` của clip đang mở, `position_f` là frame trong clip đó; chưa mở clip nào → `not_found`.
- `at_f` kèm `monitor: "clip"` → `invalid_params`. Dời playhead không đổi `revision`.
- Ảnh trả trong JSON (`data` base64); app không ghi file.

### 8.12 Xác nhận trong app: `request_confirmation`, `get_confirmation`, `cancel_confirmation` [P2c]

Việc cần người dùng đồng ý **trong app** (design: xuất file; sau này cắt bỏ vượt ngưỡng, asset ngoài). App hiện một hộp **không-modal** nằm trên cửa sổ chính và trả lời ngay; cầu nối không bị chặn trong lúc chờ. Chữ trong hộp do app soạn từ các trường có cấu trúc (không nhận chữ tự do từ AI). Nút mặc định (Enter, Esc) là **từ chối**; nút đồng ý tắt 1,5 giây đầu để phím đang gõ dở không bấm nhầm.

`request_confirmation` tham số (P2c chỉ có `kind: "export"`):

| Tên | Kiểu | Ghi chú |
| --- | --- | --- |
| `kind` | `"export"` | |
| `output` | string | Đường dẫn tuyệt đối file sẽ ghi, đuôi `.mp4`. Trùng file của một clip trong bin (gốc hoặc proxy) hay file project đang mở → `invalid_params` (`field: "output"`) |
| `start_f`, `end_f` | int | Khoảng xuất `[start_f, end_f)`, `0 ≤ start_f < end_f ≤ độ dài sequence` |
| `preset` | string | Tên hiện trong hộp (`youtube-1080p60`, `project`) |
| `encoder` | `"auto"` \| `"nvenc"` \| `"x264"` | |
| `overwrite` | bool | `true`: hộp ghi rõ "GHI ĐÈ file có sẵn" |

```json
{"confirm_id": "c-5f0c…", "state": "pending", "revision": 1873460}
```

Tối đa 4 hộp chờ cùng lúc (thêm → `busy`). Chưa có project → `no_project`.

`get_confirmation{confirm_id}` → `{"confirm_id", "state", "revision"}`: `state` ∈ `pending` (chưa trả lời), `accepted`, `rejected` (bấm "Không xuất" hoặc đóng hộp), `expired` (15 phút không trả lời, hộp tự đóng), `cancelled` (`cancel_confirmation`, hoặc project đã đóng/đổi trước khi người dùng trả lời: hộp tự rút, không bao giờ thành `accepted` cho project khác). `revision` là revision lúc người dùng trả lời (`null` khi còn chờ hoặc khi hộp rút vì project đóng). Hộp ghi tên project. Id lạ (kể cả của lần chạy app trước) → `not_found`.

`cancel_confirmation{confirm_id}` → đóng hộp nếu còn chờ; trả như `get_confirmation`.

Xuất file thật do `contextcut-ai` làm (melt trên `get_scene`), **chỉ sau** `accepted`.

### 8.13 `open_project`, `get_open_status` [P2c]

`open_project{path}`:

- `path` tuyệt đối, đuôi `.kdenlive`, file có thật, đường dẫn đã resolve trùng đường dẫn đưa vào (không qua symlink/shortcut/junction); sai → `invalid_params` (`field: "path"`).
- Trùng project đang mở → `{"request_id": null, "state": "opened", "already_open": true, "path", "modified"}`.
- Không thì app **xếp** việc mở vào vòng sự kiện chính (như Nhan bấm File › Open) và trả ngay `{"request_id", "state": "pending", "path", "modified"}`; `modified: true` nghĩa là project hiện tại có thay đổi chưa lưu và Kdenlive sẽ hỏi "Save changes?" (Save / Don't Save / Cancel). Hộp File Recovery, file thiếu… cũng do Kdenlive hỏi người dùng. App không tự chọn thay người dùng.
- Trong lúc mở, cầu nối chỉ nhận `auth`, `get_open_status`, `get_confirmation`, `cancel_confirmation`; method khác → `busy` (message nói đang mở project nào). Đang có một lần mở khác → `busy`.

`get_open_status{request_id}` →

```json
{"request_id": "o-91ab…", "state": "pending", "path": "D:/Videos/Tập 2.kdenlive",
 "dialog": {"title": "Warning — ContextCut", "text": "The project \"Tập 1.kdenlive\" has been changed. Do you want to save your changes?"},
 "message": null}
```

- `state`: `pending`; `opened` (project mới đang mở); `cancelled` (người dùng bấm Cancel ở hộp lưu, hoặc lưu thất bại, hoặc app đang chạy tác vụ không cho đóng project: project cũ **còn nguyên**); `failed` (Kdenlive không mở được file; project cũ đã đóng theo lựa chọn của người dùng, app mở project trống).
- `dialog`: hộp thoại modal đang hiện trong app (tiêu đề + chữ) khi `pending`, để agent nói người dùng đang được hỏi gì; `null` nếu không có.
- Chỉ nhớ lần mở gần nhất; id khác → `not_found`.
- Đổi project làm `revision` đổi. Đọc lại id clip và track của project mới. `batch_id` của project cũ có thể tra trong lịch sử chỉ đọc khi mở lại đúng project.

### 8.14 Dàn ý: file chung, không qua cầu nối [P3d]

Dàn ý là `<companion_dir>/outline.json` (UTF-8, `version` 1; định dạng ở `docs/plans/P3.md` Task 12): MCP server ghi qua `save_outline` (`updated_by: "ai"`), app ghi khi Nhan bấm Duyệt/Bỏ/sửa ghi chú trong tab **Dàn ý** của dock **Hoạt động AI** (`updated_by: "app"`). Luật chung cho cả hai bên:

- Ghi trong lúc giữ khoá byte 0 của `<companion_dir>/outline.lock` (Windows `LockFileEx` ↔ `msvcrt.locking`; hệ điều hành nhả khi đóng file/chết tiến trình), đọc lại file, so `rev` với `rev` mình đã đọc: khác → không ghi (AI: lỗi `conflict`; app: nạp lại, báo "bấm lại"). Giống → ghi nguyên tử (file tạm cùng thư mục + đổi tên), `rev + 1`, `updated_at` ISO-8601 có múi giờ.
- File hỏng (JSON/schema sai) thì không bên nào ghi đè; báo lỗi.
- App theo dõi file bằng `QFileSystemWatcher` (file + thư mục, vì ghi nguyên tử đổi file), nạp lại sau ~150 ms.
- Quyết định của Nhan thắng: AI không đổi `user_note`, không đưa `approved`/`rejected` về `proposed`, chỉ đặt `built` cho đoạn đã duyệt; AI đổi khoảng/kiểu/vai trò/POV/nhạc của đoạn đã duyệt thì đoạn đó về `proposed` (Nhan duyệt lại).

### 8.15 `get_batch_status` [P5a]

`{"batch_id": "5f0c…"}` đọc một đợt trong project đang mở. `batch_id` thiếu, rỗng hoặc sai kiểu → `invalid_params` (`field: "batch_id"`). Id lạ → `not_found`.

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `batch_id` | string | Id đợt sửa |
| `label`, `reason` | string | Nhãn và lý do của đợt |
| `ops` | array | Các op, mỗi op có `type`, `reason` và chi tiết tương ứng |
| `start_f` | int hoặc `null` | Mốc timeline để xem đợt, nếu có |
| `sequence` | UUID | Sequence của đợt |
| `created_at` | string | Thời điểm tạo theo ISO 8601 |
| `status` | string | `pending` chưa bấm Giữ, `kept` đã bấm Giữ, `undone` đã hoàn tác, `discarded` đã bị bỏ khỏi nhánh làm lại |
| `can_undo` | bool | Đợt còn là bước undo trên cùng và có thể hoàn tác |
| `can_keep` | bool | Người dùng có thể bấm Giữ trong app |
| `historical` | bool | Đợt được nạp lại từ lịch sử của project, chỉ để xem |

**Giữ** chỉ đánh dấu người dùng đã xem. Người dùng vẫn có thể hoàn tác đợt đã giữ nếu đợt đó còn là bước trên cùng. Chỉ người dùng bấm **Giữ** trong app. Sau khi mở lại project, đợt lịch sử có `can_undo: false` và `can_keep: false`.

## 9. Phiên bản

`protocol` = 1. Thêm method hay thêm trường kết quả không làm tăng số; đổi nghĩa hay bỏ trường thì tăng và client kiểm `protocol` trong `bridge.json`/`auth`.
