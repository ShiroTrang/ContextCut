# P4c — Kiểm nhịp dựng và đồng bộ hai bản OBS độc lập

Ngày 15/12/2026. P4 đạt cổng trên cặp Content Warning của Nhan và Quân. Nhan đã duyệt checkpoint v4 viền vàng, dài 13,55 giây. Xem [kế hoạch](../plans/P4.md), [P4b](P4b.md), [quy tắc chuyển POV](../../contextcut-ai/guide/patterns/meanwhile.md) và [giao thức](../protocol.md).

## Đo độ lệch

Hai bản OBS ngày 29/10/2026, Nhan `22-45-21.mkv`, Quân `22-42-22.mkv`. Trong một project mới đã gọi `sync_pov` với tên, id bản ghi Nhan và tên file Quân. Không truyền độ lệch, mốc hay stream. Phép thử dùng lại cặp đã đo tay ở P4b để đối chiếu, chưa thử một cặp thứ hai.

Job `sync_pov-20261215-013039-3bb624` mất khoảng 244 giây. Discord 3 ↔ 3 có bốn vùng chung mạnh nhưng lệch nhau hơn ngưỡng 7 ms. Trung vị tiếng +179,659282 s muộn hơn mốc hình khoảng 10,56 frame. Quét keyframe nguồn chính tìm được chín vùng. Bảy vùng có một lần chuyển sang màn đen ở góc kia gần mốc tiếng. Sáu cặp dưới đây cho **+10.769 frame** ở 60 fps, tức +179,483333 s. Kết quả khớp mốc tay đầu tiên, sai tối đa một frame ở năm mốc đối chiếu.

| Frame Nhan | Frame Quân | Chênh so với kết quả |
| ---: | ---: | ---: |
| 13419 | 24188 | 0 |
| 32415 | 43183 | −1 |
| 48888 | 59657 | 0 |
| 80654 | 91424 | +1 |
| 135409 | 146178 | 0 |
| 147429 | 158198 | 0 |

Cặp 95729 ↔ 106494 lệch −4 frame, lưu riêng trong `visual_rejected`. Không suy luận động cơ người chơi từ màn đen. Hai khoảng khác không có mốc duy nhất trong cửa sổ tìm kiếm.

### Giới hạn

- Giữ đường đồng bộ tiếng cũ khi có đồng thuận. Nếu tiếng thay đổi độ trễ, chỉ dò hình khi có ít nhất bốn đỉnh độc nhất, trung vị tương quan ≥ 0,5 và độ trải ≤ 100 ms. `pov_visual.py` dùng FFmpeg trên CPU. Đo đầu đoạn đen bằng Y trung bình ≤ 17 trên khung 320×180 trong ít nhất 0,25 giây, sau đoạn có hình. Dò trong ±0,5 giây quanh mốc tiếng. Không dựa vào tên file.
- Cần ít nhất bốn cặp trong phạm vi ±1 frame của trung vị và trải trên ít nhất 60 giây. Chỉ cho bỏ một điểm ở giữa khi còn ít nhất sáu cặp tốt và hai cặp ngoài cùng ở mỗi đầu đều khớp. Từ chối khi thiếu bằng chứng. Thử stream khác hoặc mốc tay. Chưa hỗ trợ kéo giãn nguồn để bù trôi đồng hồ. Không dùng kết quả của game này làm hằng số cho game khác.
- Độ chính xác trên đo theo mốc chuyển cảnh. Độ trễ mạng, thời gian tải và các lần người chơi hành động riêng có thể làm hình khác nhau. Luôn kiểm cả hai POV ở hai mép. Khi dùng tiếng rời, kiểm riêng mốc clip âm vì kiểm tra theo hình V1 không thể thay thế việc nghe đúng bản mix.

## Dựng và thử lại

1. Checkpoint v4 dùng mốc tay P4b. NVENC H.264 + AAC, 1920×1080 60 fps, 813 frame, 41,4 MB. Đạt 6 kiểm tra xuất. Luồng AAC khớp SHA-256 v2 và v3, ba MP4 cũ không đổi. Không tự xuất lại. Dùng tên khác khi Nhan yêu cầu lần sau.
2. Bản P4c mới dựng từ 13 item v2, thêm khung chờ rồi thay bằng hình V2 và nhãn V3. Mọi item cũ giữ nguyên. Một lần hoàn tác phục hồi đủ 14 item kể cả khung chờ, áp lại được 15. Nguồn Quân [77249, 77304) ứng với timeline [400, 455). Sau khi lưu, đóng và mở lại app, so sánh theo tag track vì id thay đổi. Cả 15 item khớp bản v4 về mốc, nguồn, track và hiệu ứng. Render mới 399, 400, 420, 431, 454, 455 khớp từng byte với ảnh trước khi đóng và ảnh project v4 ở 960×540.
3. Nhan thấy quái áp sát rồi mới sang Quân, lóe đỏ ở 431. Tiếng A1 tiếp tục qua 400. Tại 455 chủ động bỏ phần sau của phản ứng để sang cảnh mới đúng phách. Clip âm stream 4 ở −7 dB kết thúc tại frame nguồn 66573. Phân tích đoạn ngắn không cho thấy rõ từ hoặc tràng cười bị ngắt. Không kết luận ai hét dựa trên nhãn máy. Nhan đã duyệt bản dựng.
4. Cả hai op kiểm `reason`, độ dài và mép từ, tiếng la, cười trong MCP dựa vào dữ liệu phân tích sẵn có. Cảnh báo câu đang nói, hành động và phản ứng cần người dựng xem lại. Thử trực tiếp cả hai op với shot 50 frame bị chặn. Thử apply khung chờ, chuyển POV và thêm thẻ “Trong lúc đó:” 90 frame ở vùng riêng. Render hai mép thẻ, hoàn tác cả ba batch. Timeline trở về y hệt, chỉ còn một quyết định POV đã duyệt. Thẻ chỉ dùng khi kể song song, không ghép vào montage nhân quả.

## Kiểm thử và bước tiếp

- `pytest -m "not live" tests` trong `contextcut-ai` qua 441 bài. `scripts/gen_agent_docs.py --check` đạt. Đã build lại stage mặc định bằng `packaging/build.ps1 -SkipDeps`. Trên fixture riêng `p1-gate` 720p25, qua ca thay POV và hoàn tác trong `test_live_ops.py` cùng sáu ca `test_live_zoom.py`. Không chạy toàn bộ 61 test live.
- Dữ liệu cục bộ tại `D:\ContextCut\gate\P4c`. Xem `sync-job.json`, `result.jpg`, `reopen.jpg`, `title.jpg`, `evidence/P4c-kiem-hai-mep.md` và `P4c - Auto POV Quan.kdenlive`. Không chạy lại kịch bản dựng ban đầu trên project đã có clip.
- Tiếp theo là P5 theo thiết kế §12. Còn cổng timing phụ đề P2a chờ mốc tay của Nhan. Các lưu ý về Time Remapping và `pov.json` khi sửa trực tiếp trên UI ở P4b vẫn áp dụng.
