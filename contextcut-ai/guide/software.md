---
title: Cách dùng phần mềm
summary: Đơn vị, ID, track, revision, op sửa timeline, lỗi và danh sách tool hiện có.
order: 3
---
# ContextCut qua MCP

ContextCut là Kdenlive 26.08.2 sửa nhẹ, thêm cầu nối cho AI. Timeline đang mở trong app là nguồn sự thật: agent không giữ bản sao riêng và không sửa file `.kdenlive`. Project vẫn mở được bằng Kdenlive gốc.

## Đơn vị

- Thời gian là **frame nguyên** theo fps của project (`profile.fps`). fps là phân số `{num, den}`; `30000/1001` giữ nguyên, không làm tròn.
- Frame sang giây: frame × den / num. Giây sang frame: làm tròn giây × num / den.
- Mọi khoảng là **nửa mở** `[start_f, end_f)`: `end_f` là frame đầu tiên *không* thuộc khoảng. Clip dài 300 frame đặt ở frame 100 có `start_f: 100, end_f: 400`.
- Khoảng nguồn của clip cũng vậy: `src_in_f` thuộc clip, `src_out_f` không thuộc.
- `null` nghĩa là chưa có nguồn tin đáng tin, không phải 0.

## Id

- Id clip, composition, track là số nguyên, chỉ đúng trong một lần chạy app (`session`). Mở lại app thì id đổi.
- Id nguồn (bản ghi, bin clip) là chuỗi (`kdenlive:id`), ổn định giữa các lần mở. Mọi dữ liệu phân tích về sau (transcript, khoảnh khắc) mang id này.

## Track

- `tracks` xếp theo thứ tự hiển thị từ trên xuống: V2, V1, A1, A2… `tag` là nhãn Kdenlive (`V1`, `A2`), `name` là tên người dùng đặt. Tool nhận track bằng id (số) hoặc tag (chuỗi).
- Track video nằm trên che track video nằm dưới: chữ và meme đặt ở track trên cùng.
- Kdenlive tách clip có tiếng thành hai clip: `content: "video"` trên track V và `content: "audio"` trên track A, nối nhau qua `linked`. Cắt hay dời một bên thì nhớ bên kia.
- `hidden` chỉ có nghĩa với track video, `muted` với track audio; `locked` là track không sửa được.
- Tên track dự kiến của ContextCut (theo sơ đồ OBS bên dưới): Video, Chữ, Nhạc/SFX, Mic, Discord, Game. Project hiện tại có thể vẫn là tên mặc định: luôn đọc `tracks` từ `get_editor_state`, đừng đoán.

## Bản ghi

- Bản ghi là video nguồn, thường là file OBS `.mkv` nhiều track audio. Một project có thể có nhiều bản ghi (OBS chia file, ghép nhiều buổi).
- Sơ đồ OBS khuyến nghị: track 1 trộn chung (Discord + Game + Mic), 2 Mic của người quay, 3 Discord (giọng bạn bè), 4 âm thanh game, 5 Desktop Audio dự phòng.
- `audio_streams[].index` là chỉ số stream MLT (đếm cả stream hình), nên OBS track 1 thường là `index: 1`. `name` là mô tả Kdenlive (`Stereo 48kHz aac`), chưa phải tên track OBS.
- `track_map` ghi stream nào là gì: `[{index, obs_track, title, role, speaker, transcribe}]`, `role` ∈ `mix | mic | discord | game | desktop | other`. ContextCut đoán theo tên stream OBS (Mic, Discord…) rồi theo thứ tự trên; file chỉ có một track audio → `mix`, phiên âm track đó, `speaker: null`. `null` tới lần `transcribe`/`set_track_map` đầu. Sửa bằng `set_track_map(recording, tracks)`; chỉ track `transcribe: true` được phiên âm.
- `on_timeline`: bản ghi đã có clip trên timeline chưa. `ready: false`: Kdenlive chưa nạp xong clip.
- `list_sources` liệt kê **mọi** clip trong bin (bản ghi, nhạc, SFX, ảnh, title). Dùng `id` làm `source` của `insert_clip`/`add_music`. Kiểm `list_sources` trước để khỏi nhập trùng. Nếu thiếu, gọi `import_media(path)` với đường dẫn tuyệt đối tới file media người dùng cung cấp hoặc SFX Myinstants đã tải theo `workflow` (không qua symlink).

## Thư viện nhạc, SFX và meme

MCP đọc `manifest.json` trong `%LOCALAPPDATA%\contextcut\assets`. Nếu đặt `CONTEXTCUT_ASSETS` thì thư mục này được ưu tiên. `path` tương đối được tính từ thư mục chứa manifest. Mỗi mục cần một `id` riêng, `kind` là `music`, `sfx` hoặc `meme`, cùng `title` và `path`. Ví dụ dưới đây minh họa cách ghi một âm đã tải về máy.

```json
{
  "assets": [
    {
      "id": "vine-boom",
      "kind": "sfx",
      "title": "Vine Boom",
      "path": "sfx/vine-boom.mp3",
      "tags": ["giật mình", "nhấn mạnh"],
      "source_url": "https://www.myinstants.com/en/instant/vine-boom-sound-70972/",
      "license": null
    }
  ]
}
```

- `list_assets(kind="sfx", query="vine", tags=["giat minh"])` tìm theo một phần tên, id, thẻ, nghệ sĩ hoặc ghi chú. Phải khớp đủ từng thẻ trong `tags`, nguyên thẻ. Cả hai cách tìm đều bỏ qua hoa thường, dấu tiếng Việt và khoảng trắng thừa.
- `list_assets(issues_only=true)` liệt kê mục thiếu file (`missing`) hoặc chưa rõ nguồn hay giấy phép (`unverified`). Xem `unverified_fields` để biết cần kiểm tra `source_url`, `license` hay cả hai. Thông tin trong manifest do người dùng khai báo. Đọc `workflow` trước khi dùng âm từ Myinstants.
- Nếu `in_bin` là true, dùng lại `source`. Nếu chưa nhập, kiểm file và quyền sử dụng trước khi gọi `import_media(path=abs_path)`. Công cụ tìm kiếm chỉ đọc thư viện.

## Góc quay của bạn bè (P4)

Mặc định chỉ dùng POV của Nhan. Chỉ thêm góc quay khi Nhan yêu cầu. Lưu project trước để có thư mục đi kèm chứa `pov.json`.

1. `list_povs()` đọc tên, màu, thư mục và kết quả đồng bộ gần nhất. `register_pov(name, color, folder?)` dùng màu `#RRGGBB`. Có thể đăng ký tên trước rồi bổ sung đường dẫn tuyệt đối khi nhận được video. Đổi thư mục sẽ xóa liên kết đồng bộ cũ. Bỏ qua folder thì giữ liên kết.
2. `sync_pov(name)` chạy nền trên CPU. Khi có nhiều bản ghi, chỉ rõ `recording` là id bản ghi của Nhan từ `list_recordings`, `friend_file` là tên file ngay trong thư mục của bạn. Theo dõi bằng `get_job(job_id, wait_s=50)`.
3. Công cụ ưu tiên Discord rồi thử Mix. Dùng `main_stream` và `friend_stream` để chọn chỉ số audio tuyệt đối nếu tiếng chung nằm ở track khác. Khi không khớp, hỏi Nhan một mốc chung nhìn thấy trên cả hai nguồn. Gọi lại `sync_pov` với cả `main_f` và `friend_f` theo fps project, bỏ hai tham số stream. Không tự đoán mốc. Kiểm lại ở đầu và cuối đoạn nếu độ trễ cuộc gọi thay đổi.
4. Job thành công trả `result.sync` với `offset_s`, `offset_f` và `fps`. **Giây nguồn bạn = giây nguồn Nhan + offset_s**. Ví dụ nguồn Nhan ở giây 40 và nguồn bạn ở giây 35 cho offset −5 giây. Sau khi cắt, cần đổi frame timeline về nguồn Nhan qua clip tương ứng trước khi cộng độ lệch. Nếu job thất bại, `list_povs` vẫn giữ lần thành công trước. Kiểm lại đúng file trước khi dùng.

5. Khi chờ video, đặt `pov_placeholder` trên track hình trống. Khi có video, dùng `list_sources` kiểm bin và `import_media` nếu thiếu. Xem cả hai nguồn quanh mốc chuyển. Chọn `pov_switch` đúng tên, track và khoảng chờ, hoặc đặt thẳng ở chỗ trống. Cần một track hình trống phía trên cho nhãn. Chỉ lấy hình của bạn, giữ nguyên tiếng đã dựng. Ghi rõ lý do cho cả hai op.
6. Đọc lại `list_povs` và `get_timeline` sau khi sửa tay. Mốc chuyển là frame timeline. Mỗi khoảng phải nằm trong một clip 1× của Nhan. Tránh clip đổi tốc độ theo thời gian (Time Remapping). Kiểm hình qua `render_frames` ngay trước, trong và sau cú chuyển. Nếu thấy `pov_save_failed` thì kiểm timeline trước, vì batch đã áp dụng.
7. Khi đổi góc, dùng khung ngoài màu riêng của người quay, đủ rõ trên màn hình nhỏ. `pov_switch` thu hình vào trong khung, chừa 1,5% mỗi cạnh (29 px hai bên và 16 px trên dưới ở 1080p). Nhãn trắng viền cùng màu nằm dưới HUD bên trái. Kiểm cả bốn cạnh và nhãn ở frame đầu và cuối của góc bạn. Khung phải biến mất ngay khi trở về góc Nhan.
8. Nếu tiếng chung rõ nhưng có độ trễ thay đổi, `sync_pov` có thể kiểm thêm nhiều lần màn hình cùng chuyển đen. Khi `refinement` là `shared_fades`, lấy `offset_s` đã chốt theo hình. `audio_offset_s` chỉ là ước lượng thô. Xem `visual_anchors` và mốc bị loại trong `visual_rejected`. Nếu thiếu bằng chứng, dùng mốc tay. Kiểm trực quan lại cả hai mép, nhất là khi có trôi đồng hồ hoặc độ trễ mạng.
9. Cả hai op POV kiểm độ dài và mốc nguồn Nhan trên `main_track`. Với dữ liệu phân tích sẵn có, mép giữa từ, tiếng la hay tiếng cười bị chặn. Gợi ý `suggest_f` của POV tính theo timeline. Lời thoại giữa hai từ, pha hành động và phản ứng nghi vấn cần xem lại. Khi tiếng được dịch riêng, phải nghe đúng clip âm đang phát trên timeline. Chỉ dùng `allow_cut` với lý do cụ thể theo quy tắc dựng.

## Revision

- Kết quả đọc timeline có `revision`. Khác lần trước nghĩa là timeline có thể đã đổi (người dùng sửa, undo, redo, đổi sequence hay project). Chỉ dùng phép so sánh bằng vì giá trị không có thứ tự.
- Chọn clip, dời playhead, zoom timeline không đổi `revision`.
- Lệnh sửa gửi `base_revision` = `revision` vừa đọc. Người dùng sửa chen ngang thì lệnh bị từ chối (`conflict`), timeline không đổi gì: đọc lại rồi đề xuất lại.
- `get_editor_state` có `undo`: `next_undo` là nhãn bước Ctrl+Z sẽ hoàn tác (đợt của agent mang nhãn `AI: …`).

## Sửa timeline

- Một lần `apply_operations` là **một đợt**: danh sách op chạy theo thứ tự, thành **một bước undo** nhãn `AI: …` (app tự thêm `AI: ` nếu thiếu). Ctrl+Z một lần hoàn tác cả đợt; `undo_batch(batch_id)` làm việc đó khi đợt còn là bước trên cùng.
- Op sau thấy timeline đã bị op trước đổi: sau `cut_range`, mọi thứ phía sau dời sớm hơn đúng độ dài đã cắt. Tính mốc frame cho op sau theo timeline mới, hoặc tách thành đợt khác rồi đọc lại.
- Một op lỗi thì cả đợt tự hoàn tác (`apply_failed` kèm `op_index`); tham số sai thì không đổi gì (`validation_failed`). `validate_operations` kiểm trước mà không đổi gì.
- Kết quả: `batch_id`, `revision` mới (dùng làm `base_revision` cho đợt sau, khỏi đọc lại), `created` (id clip mới theo chỉ số op), `warnings` (đọc và báo người dùng).
- Ghi `reason` một câu cho mỗi op cắt hay chuyển cảnh.

| Op | Tham số | Việc |
| --- | --- | --- |
| `cut_range` | `start_f`, `end_f` | Cắt bỏ khoảng trên mọi track không khoá, kéo phần sau lên (ripple); marker và phụ đề sau khoảng dời theo, phụ đề trong khoảng bị xoá, cắt ngang thì thu lại. Track khoá thì lệch đồng bộ (có cảnh báo) |
| `split` | `clip_id`, `at_f` | Cắt clip (cả clip cặp `linked`) làm đôi; `created` = nửa sau |
| `trim` | `clip_id`, `start_f?`, `end_f?` | Đặt mép mới trên timeline; điểm vào nguồn dời theo mép trái |
| `move` | `clip_id`, `at_f`, `track?` | Dời clip (cả clip cặp) tới `at_f`; chỗ đích phải trống |
| `insert_clip` | `source`, `in_f`, `out_f`, `track`, `at_f`, `audio_track?`, `audio_stream?`, `audio?`, `gain_db?`, `allow_cut?` | Đặt khoảng nguồn `[in_f, out_f)` vào chỗ trống. Track video nhận hình, tiếng vào `audio_track` (mặc định là track đối xứng). Track audio chỉ nhận tiếng. `allow_cut` ghi lý do chấp nhận điểm cắt (xem `editing-rules`) |
| `pov_placeholder` | `pov`, `start_f`, `end_f`, `reason`, `main_track?`, `track?`, `allow_cut?` | Khung chờ trên track hình, mặc định V2. Đăng ký tên và màu trước. |
| `pov_switch` | `pov`, `start_f`, `end_f`, `reason`, `main_track?`, `track?`, `label_track?`, `allow_cut?` | V1 là nguồn Nhan, V2 là hình bạn, V3 cho nhãn và viền theo mặc định. MCP tự tính mốc nguồn và màu. Đoạn dưới 1,5 giây cần lý do ngoại lệ trong `allow_cut`. |
| `add_music` | `source`, `at_f`, `in_f?`, `out_f?`, `track?`, `gain_db?` | Phần tiếng của nguồn lên track `Nhạc`/`Music` (hoặc `track`), `gain_db` -60…20 |
| `title_card` | `text`, `start_f`, `end_f`, `track?`, `style?` | Thẻ chữ toàn màn hình (`black` nền đen, `dim` nền mờ), vd. "Trong lúc đó:" |
| `caption` | `text`, `start_f`, `end_f`, `speaker?`, `track?`, `style?`, `color?`, `uppercase?`, `label?` | Câu đắt chữ viền đen (`bottom`, `top`) hoặc vàng to (`pop`); `color` `#RRGGBB`, `uppercase` in hoa, `label` thêm "<speaker>: ". Có `speaker` mà bỏ trống ba trường kia thì MCP server điền theo người nói (`speakers.json`) và bắt mép về đầu/cuối từ (`snap: false` để tắt) |
| `add_subtitles` | `items` (`[{start_f, end_f, text, speaker?}]`, tối đa 5000), `layer?` | Thêm dòng vào track phụ đề (tạo nếu chưa có); các dòng không chồng nhau và không chồng phụ đề có sẵn. Thường dùng tool `add_subtitles` thay vì tự soạn |
| `clear_subtitles` | `start_f`, `end_f`, `layer?` | Xoá phụ đề bắt đầu trong khoảng; đặt trước `add_subtitles` cùng đợt để thay một đoạn |
| `zoom` | `start_f`, `end_f`, `scale?` (1.05…4, mặc định 1.2), `focus_x?`, `focus_y?` (0…1, mặc định 0.5), `ramp_in_f?` (≈ 0,2 s), `ramp_out_f?` (0), `ease?` (`out`, `in`, `linear`, `smooth`), `track?` | Zoom vào khung trong `[start_f, end_f)`: cắt clip hình ở hai mốc, thêm hiệu ứng Transform có keyframe vào mảnh giữa (vào trong `ramp_in_f`, giữ, ra trong `ramp_out_f`; 0 = cắt thẳng). Điểm (`focus_x`, `focus_y`) của khung đứng yên: đặt vào chỗ chuyện xảy ra (0,0 = góc trái trên). Track mặc định: track video trên cùng có clip từ file (bỏ qua title). Khoảng phải nằm trong một clip; clip đã có Transform (zoom trước) thì lỗi |
| `visual_preset` | `clip_id`, `start_f`, `end_f`, `preset` (`freeze_red`, `freeze_bw`, `flash`, `glitch`, `shake`), `reason` | Hiệu ứng hình trên `[start_f, end_f)` của một clip hình, `end_f` không tính. Op cắt clip và clip tiếng `linked` ở hai mốc, tiếng giữ nguyên, rồi thêm hiệu ứng vào mảnh giữa (`created`). `freeze_red` và `freeze_bw` giữ khung `start_f` kèm phủ đỏ hoặc đen trắng. `flash` là xung sáng tắt dần. `glitch` làm lệch hàng và nhiễu màu. `shake` rung ngắn rồi về khung thường tại `end_f`, cần ít nhất 3 frame. Khoảng phải nằm trong clip, clip phải tốc độ thường và chưa có cùng hiệu ứng (zoom và `shake` cùng dùng Transform). Thiếu plugin thì lỗi `preset … is unavailable` |

- Track nhận id, tag (`V2`) hoặc tên track. Chữ mặc định lên track tên `Chữ`/`Text`/`Title`, không có thì track video trên cùng (có cảnh báo).
- Chèn và dời chỉ vào chỗ trống: cần chỗ thì `cut_range`/`move` trước, trong cùng đợt.
- `add_markers(markers, base_revision)` thêm marker (`f`, `comment`, `category`) để chỉ chỗ cho người dùng xem: một bước undo riêng.

## Hoạt động AI

- Dock **Hoạt động AI** hiện nhãn, lý do và các op của mỗi đợt. Người dùng chọn đợt để xem chi tiết và nhảy tới mốc timeline nếu có. Tab **Dàn ý** trong cùng dock là nơi duyệt từng đoạn của dàn ý.
- `get_batch_status(batch_id)` đọc trạng thái `pending` (chờ xem), `kept` (đã bấm **Giữ**), `undone` (đã hoàn tác) hoặc `discarded` (đã bị bỏ khỏi nhánh làm lại). Để biết `undo_batch` có thể chạy ngay, xem `can_undo`.
- Chỉ người dùng bấm **Giữ** trong app để đánh dấu đã xem. Đợt đã giữ vẫn hoàn tác được nếu còn là bước undo trên cùng. Đợt nạp lại khi mở project có `historical: true` và chỉ để xem.

## Lời thoại (transcript)

- `transcribe(recording, tracks?, language="vi", model?, prompt?)` phiên âm theo từng từ các track `transcribe: true` của `track_map` (Mic = Nhan, Discord = "bạn bè"). Chạy nền trong worker riêng: trả `job_id`; `get_job(job_id, wait_s=50)` (chờ tới khi xong, tối đa 55 s mỗi lần gọi) cho `status` (`queued` khi đang chờ GPU vì job khác chạy, `running`, `done`, `failed`, `cancelled`), `stage`, `progress`, `eta_s`. Client đóng giữa chừng thì job vẫn chạy; job hỏng thì gọi lại `transcribe`, phần đã xong được giữ.
- Kết quả lưu ở `<project>.contextcut/analysis/<hash file>/transcript.json` theo **giây trên bản ghi gốc**; gọi lại với cùng model trả `cached: true` ngay. `force: true` để phiên âm lại. `prompt` là tên riêng/thuật ngữ để nghe đúng chính tả ("Minecraft, creeper, Sang").
- Trong **Phụ đề tự động**, mở **Chọn mô hình** để xem yêu cầu và cấu hình máy. Chỉ nút Tải mới tải từ Hugging Face. Có thể đổi thư mục tải và đặt mặc định. `transcribe` dùng lựa chọn đó nếu khả dụng, rồi mới xét các model đã có theo thứ tự `parakeet-ctc-vi`, `phowhisper-large`, `large-v3`, `small`. Hai model đầu chuyên tiếng Việt. Whisper small nhẹ hơn cho máy chỉ có CPU. `device` nhận `auto`, `cpu` hoặc `cuda`. Hỏi trước khi dùng `allow_download=true`.
- Hộp thoại tạo phụ đề chỉ ghi sau khi lưu dự án, giữ đúng bản ghi, kênh âm thanh và vùng chọn. Mặc định giữ phụ đề hiện có. Trong MCP, truyền rõ `replace=false` để giữ chúng. `speakers` cũng nhận chỉ số stream. `split_on_pause=false` bỏ ngắt ở quãng nghỉ ngắn, vẫn tách ở cuối câu và quãng nghỉ từ 1,5 giây.
- `get_transcript(recording?, start_f?, end_f?, track?, on, words?, limit, cursor)`: câu `{recording, track, speaker, start_f, end_f, tc, text}`; `tc` là `mm:ss.ff`. Mặc định `on="timeline"`: frame trên timeline đang mở, chỉ lời của đoạn bản ghi đang hiện (đoạn đã cắt không có; câu bị cắt dở có `partial: true`). `on="source"`: frame trên bản ghi gốc (để viết dàn ý theo bản ghi). `low_conf`: từ máy nghe chưa chắc. `words: true`: kèm từng từ `{w, start_f, end_f, p}`.
- Câu "ảo giác" quen của Whisper trên đoạn im lặng ("Hãy subscribe cho kênh…") đã bị lọc; vẫn có thể sai chữ: không trích nguyên văn một câu `low_conf` làm câu đắt khi chưa hỏi.

## Xem hình

| Tool | Ảnh | Dùng khi |
| --- | --- | --- |
| `get_contact_sheet(recording, start_f, end_f, on?, cols?, rows?)` | Một ảnh lưới (mặc định 4×3 ô 256 px, ~600 token), ô rải đều trong khoảng, nhãn `mm:ss.ff` | Lướt đoạn dài để biết chỗ nào đáng xem |
| `get_source_frames(recording, frames, on?, width?)` | Khung bản ghi gốc ở từng frame (≤ 12, mặc định 512 px ≈ 200 token) | Hiểu chuyện trong game, chọn chỗ zoom |
| `render_frames(frames, width?, originals?)` | Khung timeline đã dựng, dựng bằng MLT như khi xuất | Tự kiểm sau khi sửa |
| `get_viewer_frame(monitor?, at_f?, width?)` | Khung monitor đang hiện trong app (proxy, chất lượng preview) | Bàn về "chỗ này" với người dùng; `at_f` dời playhead |

- `on: "source"` (mặc định của hai tool bản ghi): frame trên bản ghi gốc theo fps project; `on: "timeline"`: frame timeline, đổi qua clip của bản ghi (frame không có bản ghi thì báo lỗi riêng frame đó).
- Bản ghi fps khác project (OBS 60 fps, project 25 fps): ảnh là đúng frame app hiện ở mốc đó.
- `render_frames` chạy melt trong job nền, thường vài giây; quá 45 s thì trả `job_id`: `get_job(job_id, wait_s=50)` trả ảnh khi xong. Ảnh đã dựng của cùng timeline được dùng lại.
- Mọi ảnh cũng lưu thành file JPEG (`<project>.contextcut/…`, project chưa lưu thì `%LOCALAPPDATA%\contextcut\frames\…`), đường dẫn nằm trong phần chữ.

Client hiện ảnh từ tool (thử 22/10/2026 với video in số frame: agent phải đọc đúng số trong ảnh):

| Client | Ảnh từ tool MCP | Ghi chú |
| --- | --- | --- |
| Claude Code (CLI, `claude -p`, sonnet) | **Có**: đọc đúng | |
| Codex CLI (`codex exec`, gpt-5.6-terra, gói free) | **Có**: đọc đúng | Tool chỉ đọc chạy được ở `exec`; tool sửa cần chạy tương tác |
| Claude Desktop | Chưa thử | Chưa đăng ký server trên máy Nhan |
| Antigravity | Chưa thử | Đã đăng ký server; cần thử qua giao diện |

Client không hiện ảnh thì mở file theo đường dẫn trong phần chữ.

## Xuất file

`export(output, start_f?, end_f?, preset?, encoder?, overwrite?, originals?)` xuất timeline (hoặc `[start_f, end_f)`) ra MP4 H.264 + AAC 320k bằng melt trên chính timeline đang mở (cùng engine với preview và `render_frames`), file gốc thay proxy.

| Tham số | Ý nghĩa |
| --- | --- |
| `output` | Đường dẫn tuyệt đối `.mp4`, thư mục đã có; không trùng file nguồn nào của project (kể cả proxy) hay file `.kdenlive`; không qua symlink |
| `preset` | `youtube-1080p60` (mặc định; project phải 1920×1080, 60 hoặc 59,94 fps) hoặc `project` (giữ cỡ, fps của project). ContextCut không tự đổi cỡ khi xuất |
| `encoder` | `auto` (mặc định: NVENC trên GPU NVIDIA, hỏng thì x264), `nvenc`, `x264` (CPU, chậm hơn) |
| `overwrite` | Ghi đè file đã có; chỉ khi người dùng đồng ý |
| `originals` | `false` dùng proxy (nhanh, mờ): chỉ để thử |

- **Người dùng xác nhận trong app**: tool hiện hộp "AI muốn xuất video" (file, đoạn, preset, mã hoá) trong ContextCut và tạo job; job chờ tới khi người dùng bấm "Xuất" (nút mặc định là "Không xuất"; hộp tự đóng sau 15 phút). Tool chờ tối đa 50 s rồi trả `job_id` với `stage` cho biết còn chờ người dùng hay đang xuất. Agent không bấm thay.
- Job: lấy timeline lúc người dùng bấm Xuất → mã hoá ra `<tên>.part.mp4` cạnh file đích → kiểm bằng ffprobe → đổi tên thành `output`. Hỏng, huỷ hay từ chối thì không có file nào ở `output`. NVENC giữ khoá GPU (job phiên âm chờ), x264 thì không.
- `get_job` khi `done`: `result.ok`, `checks` (`streams`: 1 hình H.264 + 1 tiếng AAC; `frames`: đúng số frame của khoảng; `duration`, `av_offset`: lệch đầu hình/tiếng < 1 frame; `audio_length`; `format`: cỡ, fps), `encoder`, `fallback_reason`, `size_mb`, `encode_s`, `realtime_x`.

## Mở project

`open_project(path, wait_s?)` mở file `.kdenlive` khác như File › Open. Project đang mở có thay đổi chưa lưu thì Kdenlive hỏi người dùng (Save / Don't Save / Cancel); hộp khôi phục file, file thiếu… cũng do người dùng trả lời. Trong lúc đó tool khác trả "ContextCut đang bận".

| `state` | Nghĩa |
| --- | --- |
| `opened` | Project mới đang mở; kèm `project`, `profile`, `sequence`, `counts`, `revision` |
| `pending` | App còn hỏi người dùng (`dialog`: tiêu đề + chữ) hoặc đang nạp: gọi lại `open_project` cùng path để chờ tiếp |
| `cancelled` | Người dùng bấm Cancel (hoặc lưu không được): project cũ còn nguyên |
| `failed` | Kdenlive không mở được file (người dùng đã thấy lý do) |

## Phân trang

- `get_timeline`: `start_f`, `end_f` (lấy item **giao** với khoảng), `tracks` (id hoặc tag), `limit` (mặc định 100, tối đa 1000), `cursor`.
- Còn trang thì `next_cursor` là chuỗi; trang sau gửi `cursor` cùng bộ lọc như trang đầu. Timeline đổi giữa hai trang thì lỗi `stale_cursor`: đọc lại từ đầu.
- `list_recordings`: `limit` (tối đa 500), `cursor`.
- `guides` (marker trên timeline: `f`, `comment`, `category`) có ở mọi trang. Người dùng hay đặt marker để chỉ chỗ quan trọng: đọc `comment`.
- `selection.zone` là vùng in/out người dùng đặt trên timeline (`null` khi chưa đặt): "đoạn này" thường là vùng đó hoặc chỗ `playhead_f`.

## Lỗi

| Lỗi | Nghĩa | Làm gì |
| --- | --- | --- |
| "Mở ContextCut trước (…)" | App chưa chạy, chưa mở project (màn hình chào, hộp File Recovery) hoặc đang nạp | Nhờ người dùng mở; gọi lại sau; không gọi lặp |
| "không trả lời sau … giây" | App đang bận, đang mở hộp thoại, hoặc treo | Nhờ người dùng xem app |
| "ContextCut đang bận (…)" | App đang hỏi người dùng (hộp thoại) hoặc đang mở project; tool sửa không chạy khi có hộp thoại modal | Nhờ người dùng trả lời hộp thoại trong app, rồi gọi lại; không gọi dồn |
| "Project đang là …, preset … cần …" | Project không hợp preset xuất | Dùng preset `project` hoặc nhờ người dùng đổi Project Settings |
| "output trùng file nguồn…" / "… đã có" | Đường dẫn xuất không an toàn | Hỏi người dùng tên khác (hoặc đồng ý ghi đè: `overwrite`) |
| `stale_cursor` | Timeline đổi giữa hai trang | Đọc lại từ trang đầu |
| "Timeline đã đổi từ lúc đọc" (`conflict`) | Người dùng vừa sửa, undo, hoặc đợt khác đã áp dụng; không có gì bị đổi | Đọc lại `get_timeline`, gửi lại với `base_revision` mới |
| "Đợt sửa không hợp lệ" (`validation_failed`) | Tham số sai; không có gì bị đổi | Sửa theo từng dòng `op <i> (<trường>)` |
| "op <i> lỗi khi áp dụng" (`apply_failed`) | Op đó không làm được trên timeline lúc tới lượt; cả đợt đã hoàn tác | Đọc lại, sửa op đó rồi gửi lại |
| "có thể đã được áp dụng" | Kết nối rớt sau khi gửi lệnh sửa | Xem `get_editor_state` (`undo.next_undo`) trước khi gửi lại, tránh áp dụng hai lần |
| Tham số sai | Sai kiểu hoặc ngoài khoảng | Sửa tham số |
| Không có `…` | Track hay clip không tồn tại | Xem lại `get_editor_state` |
| "Lưu project trước (Ctrl+S)…" | Project chưa lưu lần nào nên chưa có thư mục `.contextcut` để lưu transcript | Nhờ người dùng lưu project rồi gọi lại |
| "Chưa có transcript…" | Bản ghi chưa phiên âm, hoặc job chưa xong | `transcribe`, đợi `get_job` xong |
| "Chưa có model … (… GB)" / "Chưa cài thư viện phân tích…" | Thiếu model hoặc thư viện trên máy | Báo dung lượng, hỏi người dùng; đồng ý thì `allow_download: true` (model) hoặc người dùng chạy lệnh cài thư viện |

## Tool

| Tool | Việc | Có từ |
| --- | --- | --- |
| `get_editor_state` | Project, fps, kích thước, sequence, playhead, vùng chọn, track, số lượng, revision | **bây giờ** |
| `get_timeline` | Clip, composition, marker trong một khoảng; phân trang | **bây giờ** |
| `list_recordings` | Bản ghi của project: id, file, hash, độ dài, stream audio, đã lên timeline chưa | **bây giờ** |
| `get_guide` | Đọc hướng dẫn này theo topic | **bây giờ** |
| `list_sources` | Mọi clip trong bin (nhạc, ảnh, title, bản ghi): id làm `source` | **bây giờ** |
| `list_operations`, `validate_operations` | Danh mục op + schema; kiểm một đợt không đổi gì | **bây giờ** |
| `apply_operations` | Sửa timeline, mỗi đợt một bước undo nhãn `AI: …`. Có `cut_range`, `split`, `trim`, `move`, `insert_clip`, `add_music`, `title_card`, `caption`, `add_subtitles`, `clear_subtitles`, `zoom`, `visual_preset`, `pov_placeholder`, `pov_switch` | **bây giờ** |
| `add_markers`, `undo_batch` | Thêm marker hoặc hoàn tác đợt còn ở bước undo trên cùng | **bây giờ** |
| `get_batch_status` | Đọc chi tiết và trạng thái duyệt của đợt trong dock Hoạt động AI | **bây giờ** |
| `import_media` | Nhập file media (nhạc, SFX, video, ảnh) vào bin | **bây giờ** |
| `set_track_map` | Sửa sơ đồ track audio của bản ghi (stream nào là Mic, Discord, game) | **bây giờ** |
| `get_job`, `cancel_job` | Theo dõi / huỷ job nền (phiên âm, dựng khung hình, xuất) | **bây giờ** |
| `transcribe` | Phiên âm theo từ track Mic/Discord của bản ghi (job nền) | **bây giờ** |
| `get_transcript` | Lời thoại theo câu/từ, người nói, frame timeline hoặc nguồn; phân trang | **bây giờ** |
| `analyze_moments` | Dò phản ứng, khoảng im, cắt cảnh và sự kiện game trong job nền | **bây giờ** |
| `find_moments` | Lọc khoảnh khắc theo loại, điểm và khoảng frame; kèm lời thoại nếu có | **bây giờ** |
| `add_subtitles` | Phụ đề đầy đủ từ transcript vào track phụ đề Kdenlive (một bước undo; `preview` xem trước) | **bây giờ** |
| `get_contact_sheet`, `get_source_frames` | Xem bản ghi gốc: lưới ảnh một đoạn, khung ở từng frame | **bây giờ** |
| `render_frames` | Xem timeline đã dựng (như file xuất) để tự kiểm | **bây giờ** |
| `get_viewer_frame` | Khung người dùng đang xem trong monitor | **bây giờ** |
| `export` | Xuất MP4 (YouTube 1080p60 hoặc theo project) sau khi người dùng bấm Xuất trong app; kiểm ffprobe | **bây giờ** |
| `open_project` | Mở project `.kdenlive` khác (app hỏi lưu project đang sửa) | **bây giờ** |
| `get_outline`, `save_outline` | Đọc hoặc lưu dàn ý dùng chung với tab Dàn ý của dock Hoạt động AI. Nhan duyệt từng đoạn. Gửi lại `rev` vừa đọc | **bây giờ** |
| `list_assets` | Thư viện nhạc/SFX/meme của máy (id, giấy phép, tag) | **bây giờ** |
| `detect_beats` | Dò phách (job nền, cache theo file nhạc) | **bây giờ** |
| `beat_montage` | Xếp khoảnh khắc lên phách, cắt đúng phách ±1 frame; `preview` trước, áp dụng một bước undo | **bây giờ** |
| `register_pov`, `list_povs`, `sync_pov` | Khai báo góc quay và đồng bộ hai file nguồn bằng âm thanh hoặc cặp mốc tay | **bây giờ** |
| `scan_day_hud`, `set_recording_day`, `get_days` | Đọc HUD theo yêu cầu, khai lịch ngày, kiểm khoảng cắt, dàn ý và dung lượng. Xem `styles/series` | **bây giờ** |
| `export_chapters` | Lấy văn bản chương của timeline hiện tại để dán vào mô tả YouTube | **bây giờ** |
