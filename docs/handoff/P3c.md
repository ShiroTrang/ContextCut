# Bàn giao P3c — Phách, montage theo phách, thư viện asset

03/12/2026 · kế hoạch: `docs/plans/P3.md` (P3c = Task 8–11) · giao thức: `docs/protocol.md` §8.5 (`insert_clip.gain_db`) · session P3 (Claude Opus 5.5 điều phối, worker GPT-6.2 Sol qua Codex CLI). **Code xong, kiểm live trên `p1-gate`; montage trên bản ghi thật để cho cổng P3e.**

## Đã xong

| Việc | Ở đâu |
| --- | --- |
| Thư viện asset (`%LOCALAPPDATA%\contextcut\assets\manifest.json`: id, kind, path, giấy phép, tag) + tool `list_assets` | `contextcut-ai/src/contextcut_ai/assets.py`, `mcp_server.py` |
| `detect_beats` (job nền, cache theo file nhạc): librosa `beat_track` hop 256, mỗi phách dời về đỉnh onset mịn (hop 64, ±35 ms), chọn nhịp 4/3/2 theo độ mạnh | `analysis/beats.py` |
| `beat_montage`: lưới `g_k = at_f + round((t_k − music_in)·fps)`, khoảnh khắc chính rơi đúng ô `lead`, nguồn hụt thì dồn ô trước/sau giữ tổng, không được thì bỏ + cảnh báo; `preview` → áp dụng một bước undo; nhạc thư viện chưa có trong bin thì nhập trước (bước undo riêng, báo `batch_id`) | `montage.py`, `mcp_server.py` |
| Op `insert_clip` nhận `gain_db` (hiệu ứng Volume lên clip tiếng vừa tạo; không có clip tiếng → cảnh báo) | `src/contextcut/ops/{opregistry,timelineops}.cpp` |
| Click track để thử: `uv run --directory contextcut-ai --no-sync python tools/make_click_track.py` | `tools/make_click_track.py` |

## Bằng chứng

| Kiểm | Kết quả |
| --- | --- |
| `pytest -m "not live"` | 265 xanh, 1 bỏ qua (cần model AudioSet) |
| `pytest -m live tests/test_live_ops.py tests/test_live_montage.py` trên `p1-gate` (build Release mới) | 35 xanh: `insert_clip` + `gain_db` (V1 có/không tiếng, A1), `add_music` mặc định lên track `Music`, montage 4 shot trên click track: `max_cut_error_f ≤ 1`, hoàn tác về đúng timeline cũ |
| Can Can (`can-can-musopen`, 1:47) | 218 phách, ~128 bpm, nhịp 4, phách đầu ô nhịp đầu 2,42 s; khoảng phách 0,38–0,53 s (p5–p95, dàn nhạc co giãn nhịp) |

## Review của điều phối (đã sửa)

1. **Điểm vào nhạc lệch phách** khi `music_in` rơi giữa hai phách: clip nhạc đặt ở phách đầu nhưng vẫn phát từ `music_in`, mọi phách trễ so với mép cắt (worker chỉ thêm cảnh báo). Giờ `in_f` dời theo đúng số frame tới phách đầu.
2. `max_cut_error_f` trước so mép clip với chính lưới đã đặt (luôn 0). Giờ so với **thời điểm phách thật** trong bản nhạc đã đặt (`at_f − in_f + t·fps`), số thực 2 chữ số.
3. Hai test live worker không chạy được trong sandbox (khoảng vượt `blue.mpg` 5 frame; fixture đã có track `Music` nên test "thiếu track nhạc" sai) và test khoá GPU canh giờ 1 s (hỏng khi máy bận) — đã sửa.

## Lệch kế hoạch

- Fixture `p1-gate` đặt tên A2 là `Music` (kiểm đường mặc định của `add_music`); test "không có track nhạc" bỏ.
- `beat_montage` nhận `audio` = `none` \| `original` \| `game` (stream vai trò `game` theo `track_map`), `clip_gain_db` mặc định −12.

## Việc dở

- Montage trên bản ghi Content Warning + Can Can, Nhan nghe và chấm (cổng P3e).
- Bản Can Can có đoạn nhịp co giãn: nếu Nhan nghe thấy lệch, thử `unit="downbeat"` hoặc chọn `music_in_f` ở đoạn nhịp đều.
