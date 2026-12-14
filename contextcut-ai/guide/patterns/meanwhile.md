---
title: Hai mạch song song ("Trong lúc đó:")
summary: Kể trọn một mạch rồi chuyển sang mạch song song tương phản của người khác, mở bằng thẻ chữ "Trong lúc đó:".
order: 21
---
# Hai mạch song song ("Trong lúc đó:")

Chỉ thêm POV bạn bè khi Nhan yêu cầu. Đọc mục “Góc quay của bạn bè” trong `software` để đăng ký, đồng bộ và chọn đúng track.

## Khi dùng

Hai mạch diễn ra cùng lúc trong bản ghi và tương phản nhau. Ví dụ trong Minecraft, Nhan và bạn A cố giữ nhà ban đêm, còn bạn B thong thả đào tài nguyên dưới hang. Kể trọn mạch giữ nhà, rồi mở mạch đào hang với thẻ **“Trong lúc đó:”**. Có thể quay lại mạch giữ nhà sau khi mạch đào hang kết thúc một nhịp.

Với một sự kiện có nguyên nhân và kết quả, **kể nhân trước, quả sau**. Ví dụ trong Among Us, xem trọn góc của người ra tay và để tràng cười kết thúc rồi mới xem góc người bị hạ. Góc mở đầu theo người ra tay, dù đó là Nhan hay bạn.

## Chọn hai mép chuyển

1. Kiểm đúng cặp file bằng `list_povs` và `sync_pov`. Khi đồng bộ âm thanh chưa đạt, dùng cặp mốc tay do Nhan chọn. Đổi frame timeline qua clip của Nhan về frame nguồn rồi cộng `offset_f` để tìm frame nguồn bạn. Dùng `get_source_frames(on="source")` quanh mốc vào `start_f` và frame cuối `end_f - 1` đã quy đổi trên **cả hai POV**. Đối chiếu mốc chung ở hai đầu và xác nhận hai mạch thực sự diễn ra cùng lúc. Khi chưa có file, dùng `pov_placeholder` với tên, khoảng và `reason` đã chọn. Kiểm hình và đồng bộ khi thay khung chờ.
2. Nghe quanh điểm vào và ra, dùng `get_transcript(words=true)` để kiểm mép câu. Để hành động, câu thoại và phản ứng ở mạch đang kể kết thúc trước khi sang mạch kia. `pov_switch` chỉ thêm hình và nhãn, giữ nguyên tiếng đã dựng. Nếu phát lại cùng khoảng nguồn để kể mạch B, có thể đặt lại **chỉ hình** của Nhan bằng `insert_clip(audio=false)` làm clip nền 1×, rồi bố trí tiếng cho mạch B. Nghe lại để tránh phát trùng câu thoại Discord hoặc làm tiếng mạch A lấn mạch B. Validator của `pov_switch` kiểm độ dài shot. Agent vẫn phải tự kiểm lời và phản ứng đang nghe.
3. Với montage hài khi bị hù hoặc trúng đòn, cho thấy nguyên nhân và để người xem nghe rõ tiếng hét thật của pha đó. Có thể ngắt giữa tiếng hét đúng phách nếu cú ngắt gây cười. Giữ trọn lời thoại có nghĩa và tràng cười. Nếu chấp nhận một mép cắt tiếng bị validator chặn hoặc một POV ngắn hơn 1,5 giây, ghi lý do trong `allow_cut` trên `insert_clip` hoặc `pov_switch` tương ứng. Xem `patterns/beat-montage`.

## Đặt thẻ chữ

`title_card` chỉ đè hình trên track phía dưới trong `[start_f, end_f)`. Timeline giữ nguyên độ dài và tiếng tiếp tục phát. Đặt thẻ khoảng 1–2 giây trên track hình trống phía trên POV và nhãn. Với `style: "dim"`, chọn phần mở đầu mạch B còn đủ thoáng để đọc chữ và vẫn thấy hành động cần thiết. Kiểm chữ trung tâm và nhãn POV có che chi tiết quan trọng hay không. Nếu muốn `style: "black"`, dành sẵn một khoảng riêng giữa hai mạch rồi đặt thẻ vào khoảng đó. Nghe cả khoảng để giữ phần tiếng chủ ý và tránh để tiếng của cảnh bị che phát ngoài ý muốn. Tính lại mốc POV nếu việc dành khoảng đã dời clip.

Ví dụ ở 60 fps, mạch giữ nhà đã đặt ở `[600, 900)`. Mạch đào hang đặt ở `[900, 1200)` trên V2, phía trên một clip V1 1× trỏ tới khoảng nguồn cùng thời điểm với mạch giữ nhà. Quân đã được đăng ký, đồng bộ và có file trong bin. V2, V3 và V4 đang hiển thị, mở khóa và trống trong khoảng cần dùng. Đoạn mở đầu mạch đào hang đủ thoáng cho 90 frame chữ.

```json
[
  {
    "type": "pov_switch",
    "pov": "Quân",
    "start_f": 900,
    "end_f": 1200,
    "main_track": "V1",
    "track": "V2",
    "label_track": "V3",
    "reason": "Kết thúc pha giữ nhà rồi cho thấy Quân đang đào hang cùng lúc."
  },
  {
    "type": "title_card",
    "text": "Trong lúc đó:",
    "start_f": 900,
    "end_f": 990,
    "track": "V4",
    "style": "dim",
    "reason": "Báo chuyển sang việc Quân làm cùng lúc và vẫn cho thấy phần mở đầu dưới chữ."
  }
]
```

Đọc track và `revision` từ `get_editor_state`, chạy `validate_operations(ops)` rồi gửi cùng danh sách vào `apply_operations` với `base_revision` và nhãn đợt sửa. Kiểm `get_timeline` và `render_frames` quanh các mép. Trong ví dụ, xem 899, 900, 989, 990, 1199 và 1200 nếu timeline còn hình ở đó. Kiểm hình dưới thẻ, nhãn và viền ở hai đầu POV, rồi phát qua cả hai mép để nghe câu thoại, tràng cười và chuyển tiếng.
