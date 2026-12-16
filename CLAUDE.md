# ContextCut — ghi chú cho AI agent

ContextCut = bản fork mỏng của Kdenlive 26.08.2 (C++/Qt 6, MLT) + dịch vụ Python MCP (`contextcut-ai/`) để AI agent (Claude, Codex, Antigravity) sửa timeline đang mở, mỗi đợt sửa là một bước undo có nhãn. Công cụ cá nhân của Nhan, chia cho 2–3 bạn qua repo private `ShiroTrang/ContextCut`. Nói chuyện với Nhan bằng tiếng Việt.

`AGENTS.md` và `CLAUDE.md` có cùng nội dung; sửa file này thì chép sang file kia.

## Đọc trước

1. `docs/handoff/` — ghi chú bàn giao của giai đoạn trước (đọc file mới nhất).
2. `docs/specs/2026-10-21-contextcut-design.md` — thiết kế v3.1 (thắng khi mâu thuẫn).
3. `docs/specs/kien-truc-v3.md` — kiến trúc v3 (bản gốc: `D:\ContextCut\ContextCut MCP — Kiến trúc v3.md`).
4. `patches.md` — mọi chỗ đã sửa vào mã gốc Kdenlive.
5. `docs/plans/P1.md` (P1 chia P1a/P1b/P1c) và `docs/protocol.md` — hợp đồng cầu nối app ↔ `contextcut-ai`.

## Giao diện và hiệu năng

- Với công việc giao diện, dùng Claude Opus 5.5 qua Claude Code làm worker. Phác thảo đủ màn hình, thành phần và trạng thái trong [Figma ContextCut](https://www.figma.com/design/R11IZp4gU38PedbRxCq3NF/ContextCut---User-Interface?node-id=20-2) và chờ Nhan duyệt trước khi triển khai. Bản Dễ 28, các trạng thái 29 và Pro đã được duyệt cho P5b. Nhan đã duyệt thêm các màn phụ đề AI 30–59 cho P6b, gồm bảng chọn mô hình 43:2.
- Giữ phong cách tối giản, nút viên thuốc, ít viền và gradient. Có thể dùng gradient cho dấu hiệu AI. Dùng SVG hoặc ảnh GPT Image cho icon, tránh ký tự mũi tên và gạch ngang dài. Kiểm chữ tiếng Việt, cửa sổ nhỏ và DPI cao.
- Dùng chung bộ phát, timeline và lịch sử hoàn tác. Không tạo job, tải model hay nhân đôi bộ đệm video chỉ để đổi giao diện. Đo CPU, RAM khi nghỉ và khi phát, số khung xem trước và VRAM khi thay đường xử lý video. Giữ ngân sách VRAM 6 GB và phương án CPU theo spec.

## Build và chạy (Windows, PowerShell)

```powershell
# Build một lệnh: cài phụ thuộc (pacman --needed), configure, build, cài vào stage\
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1
#   -SkipDeps  bỏ pacman · -Reconfigure  chạy lại cmake · -ConfigureOnly · -Msys2Root <dir>
# Chạy bản vừa build (thêm ucrt64\bin vào PATH)
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\run.ps1
```

- MSYS2 riêng: `D:\ContextCut\env\msys64` (UCRT64; mặc định `<repo>\..\env\msys64`, đổi bằng `-Msys2Root` hoặc `CONTEXTCUT_MSYS2`). **Không đụng `C:\msys64`** (Python trên PATH của Nhan lấy từ đó).
- Thư mục: `build\` (Ninja), `stage\` (cài thử, `stage\bin\contextcut.exe`), ccache dùng chung `D:\ContextCut\env\ccache`.
- Thời gian (8 nhân): build đầy đủ 22–27 phút; không đổi gì thì ~10 giây; sửa một file `.cpp` thì vài chục giây (ccache).
- Chưa có test C++ trong CMake (`BUILD_TESTING=OFF`). Op sửa timeline (P1c) kiểm qua cầu nối: `uv run contextcut-ai/tools/p1_fixture.py --out <dir>` dựng project `p1-gate` và in lệnh mở app, rồi `uv run --directory contextcut-ai pytest -m live` (`test_live_ops.py`: mỗi op apply → `undo_batch` → so toàn bộ timeline; chỉ chạy khi project tên `p1-gate`).
- Cầu nối AI (P1a): app ghi `%LOCALAPPDATA%\contextcut\bridge.json` (cổng + token mỗi lần chạy). Khi app đang chạy: `uv run contextcut-ai/tools/bridge_probe.py check` (20 kiểm tra), `… call get_timeline limit=5`, `… watch`.
- MCP server (P1b–P1c, `contextcut-ai/README.md`): `uv run --directory contextcut-ai pytest` (test sống `-m live` tự bỏ qua khi app không chạy); đăng ký cho client: `uv run --directory contextcut-ai python scripts/register_clients.py [--dry-run]` (hỏi y/N từng thay đổi). Sửa `contextcut-ai/guide/` thì chạy `scripts/gen_agent_docs.py`.
- Op sửa timeline (P1c): `src/contextcut/ops/` — thêm op = `OpSpec` (`opregistry.cpp`) + `checkState` (`opvalidator.cpp`) + hàm trong `timelineops.cpp`, mọi lời gọi Kdenlive qua `TimelineOps::step()`. Thành viên `protected` của Kdenlive lấy qua `timelineaccess.h` (không sửa mã gốc).

## Quy tắc fork mỏng

- Code mới vào `src/contextcut/` (C++) và `contextcut-ai/` (Python). Sửa file gốc Kdenlive chỉ khi buộc phải; mỗi chỗ ghi vào `patches.md` và chú thích `// ContextCut:` tại chỗ (`git grep -n "ContextCut:"`).
- Không đổi định dạng `.kdenlive`; project phải mở được bằng Kdenlive gốc. Version ghi vào file vẫn là `KDENLIVE_VERSION`.
- Tên app nội bộ là `contextcut`: config `%LOCALAPPDATA%\contextcutrc`, dữ liệu `%LOCALAPPDATA%\contextcut\`, giao diện `%LOCALAPPDATA%\kxmlgui5\contextcut\`, dữ liệu cài `stage\bin\data\contextcut\`. Miền dịch i18n vẫn `kdenlive`.
- Remote: `origin` = GitHub ContextCut, `upstream` = invent.kde.org (push bị tắt). Cập nhật upstream bằng merge tag KDE Gear (`git fetch upstream --tags; git merge v26.12.x`), không bám `master`.

## Bẫy đã gặp

- Đường dẫn `/d/...` đưa cho công cụ Windows (cmake, gcc, melt) thành `D:\d\...`: luôn `cygpath -m`.
- PowerShell 5.1 làm hỏng dấu ngoặc kép khi truyền lệnh inline cho bash: viết file `.sh` rồi chạy `bash -l file.sh` với `MSYSTEM=UCRT64`.
- Không chạy `du -sh /` trong MSYS2 (quét cả ổ C và D).
- Máy Nhan có `core.autocrlf=true`: `.gitattributes` giữ `*.sh` ở LF.
- CMake `FindPython3` lấy Python Windows qua registry: `build.sh` ghim `Python3_EXECUTABLE` về `ucrt64/bin/python3.exe`.
- MLT trên Windows **bỏ qua `MLT_REPOSITORY`**, luôn nạp module từ `<exe>\..\lib\mlt` (data `<exe>\..\share\mlt`, frei0r `<exe>\..\lib\frei0r-1`). `build.sh` chép ba thư mục này từ `ucrt64` vào `stage\` (~15 MB); thiếu chúng thì wizard báo "Missing MLT module avformat/sdl…" và không qua được.
- Plugin **Waves SoundGrid** trên máy Nhan bị MLT nạp qua `jackrack`/`ladspa`: ContextCut chặn bằng `MLT_REPOSITORY_DENY` trong `src/main.cpp`. Đặt biến này từ launcher là vô tác dụng vì `main.cpp` ghi đè.
- Gói `mingw-w64-ucrt-x86_64-kdenlive` của MSYS2 (`ucrt64\bin\kdenlive.exe`) **crash** khi dựng cửa sổ chính (`Qt6Widgets.dll` gọi từ `libkddockwidgets-qt62.dll`; nghi lệch ABI: gói kdenlive build 12/10, kddockwidgets 2.5.0 build 19/10). Đừng dùng nó làm Kdenlive gốc để so sánh; build từ nguồn thì chạy được.
- Lần chạy đầu hiện hộp Quick Setup bằng QML: phím Enter không bấm được; tự động hoá bằng UI Automation `InvokePattern` trên nút "Start Editing". Màn hình chào chặn việc khởi tạo MLT cho tới khi qua nó (`--no-welcome` để bỏ).
- App GUI không in log ra stderr khi bị chuyển hướng, trừ khi đặt `QT_FORCE_STDERR_LOGGING=1`.
- File khoá `%TEMP%\kdenlivelock` dùng chung với Kdenlive gốc (xem `patches.md`).
- Thêm thư viện Qt vào link `PUBLIC` của `kdenliveLib` đổi cờ biên dịch của mọi file: lần build sau biên dịch lại cả thư viện (~10 phút); code của `src/contextcut/` nên dùng thư viện đã có.
- Tự động hoá UI ContextCut: computer-use không thấy `contextcut.exe`. Dùng UI Automation của PowerShell: bấm được nút thanh công cụ, nút hộp thoại, tab sequence; **menu Qt thì không**. Chạy lệnh theo tên bằng SendKeys `^%i` (Find Action) + tên + Enter. Hộp "Project Settings" không có trong cây UIA: chụp cửa sổ để xem. Nút Forward/Rewind thứ hai mới là của Project Monitor.
- Giết app thì lần sau hộp "File Recovery" chặn việc nạp project (cầu nối trả `no_project` tới khi bấm "Do not recover").
- Ở màn hình chào (cửa sổ `Splash`, khi mở app không kèm project và không `--no-welcome`) cửa sổ chính chưa dựng nên **cầu nối chưa mở**, chưa có `bridge.json`.
- Thử agent bằng `claude -p` từ trong phiên Claude Code của app desktop: bỏ các biến `CLAUDE*`, `ANTHROPIC_*` thừa hưởng từ app trước khi chạy; CLI báo 401 "token revoked" thì Nhan chạy `claude auth login`. Trong Git Bash, đối số `/mcp__…` bị đổi thành `C:/Program Files/Git/mcp__…`: đặt `MSYS_NO_PATHCONV=1`.
- Đóng app khi project đã sửa: `WindowPattern.Close` của UIA treo vì hộp "save changes?" là modal, và UIA không thấy nút trong hộp đó. Gửi `WM_CLOSE` cho cửa sổ chính, rồi `PostMessage` nhấp chuột vào "Do Not Save" bằng **toạ độ client** ≈ 394,63 (hộp `Warning - ContextCut` 549×125, client 533×86).
- `-i` của app nhận **một** danh sách file phân cách dấu phẩy; lặp `-i` thì chỉ cái cuối có tác dụng.
- Phím tắt (Ctrl+Z, Ctrl+Shift+Z, Ctrl+S) gửi bằng `SendKeys` sau `SetForegroundWindow` cửa sổ chính thì ăn; Home thì không (focus ở bin). Lưu lần đầu project tạo bằng Kdenlive cũ hiện hộp "modified by Kdenlive… backup" (Enter).
- Kdenlive thêm "hh:mm " trước mọi nhãn undo; tham số keyframe của hiệu ứng (vd. `level` của Volume) phải là chuỗi animation MLT (`0=-6`), số trần bị đọc thành rỗng.
- Thông báo "đang xử lý" trên thanh trạng thái của Kdenlive giữ tối thiểu 4 s trước khi thông báo khác thay.
- Dựng một khung hình từ `.kdenlive` để tự kiểm: trong bash UCRT64 `MLT_REPOSITORY_DENY=libmltjackrack:libmltladspa melt -quiet x.kdenlive in=N out=N -consumer avformat:f.png vcodec=png an=1`.
- `codex exec` không duyệt được tool MCP sửa (chính sách `never`): thử sửa bằng Codex thì chạy tương tác.
- `uv sync` cài lại project khi `pyproject.toml` đổi: đóng mọi AI client đang chạy server `contextcut-ai` trước (Windows khoá `contextcut-ai.exe`), giữ đúng các `--extra`; test chạy `uv run --no-sync`. Server đăng ký bằng `uv run --no-sync` (không tự cài; trước đây `--frozen` tự cài nên client mới báo "Connection closed" khi client khác còn giữ khoá). Client còn đăng ký `--frozen`: chạy lại `register_clients.py`.
- Kdenlive treo khi tạo proxy (bản ghi OBS HEVC; luồng giao diện kẹt trong `ProxyTask::processLogInfo`): `QProcess` bị đọc chéo luồng. **Đã vá** (`proxytask.cpp`, `patches.md`); cách tái hiện chắc chắn (`-loglevel debug` trong `proxyparams`) ở cuối `docs/handoff/P2a.md`. Các job Kdenlive khác cùng kiểu kết nối chưa vá.
- `-i` với một mục rỗng (`",a.mkv"`) nhập **cả thư mục hiện tại, đệ quy**. PowerShell 5.1 đọc `.ps1` UTF-8 không BOM như ANSI: đừng để tên có dấu trong script.
- Chạy bản sao `stage` ở thư mục khác thì nó ghi `mltpath` của nó vào `contextcutrc`; sửa lại về `…/contextcut/stage/share/mlt/profiles`.
- Clip bin đang nạp (`StatusWaiting`, tốt hay hỏng đều vậy) bị Kdenlive khoá ghi producer trên luồng giao diện tới khi nạp xong: cầu nối gọi `frameDuration()`, `getFrameSize()`, `getOriginalFps()`, `getProducerIntProperty()`… trên clip đó là app treo vĩnh viễn. Kiểm `clipStatus() != StatusWaiting` hoặc `statusReady()` trước (`stillLoading` trong `editorreader.cpp`; `patches.md`, `docs/handoff/P2a.md`).
- melt dựng scene Kdenlive (`get_scene`, `.kdenlive`) với consumer có `width`/`height`: thiếu `progressive=1` thì crash, có thì vẫn chừa viền đen 16 px mỗi bên khi nguồn lớn hơn profile (transition `qtblend`). Dựng ở cỡ profile rồi thu nhỏ (`render.py`). argv của melt không giữ chữ có dấu: chạy với `cwd` = thư mục làm việc, đường dẫn có dấu để trong XML.
- Xem hình (P2b): `uv run --directory contextcut-ai --no-sync pytest -m live tests/test_live_vision.py tests/test_live_zoom.py` trên `p1-gate` (nhập video mã số frame rồi hoàn tác). `p1-gate` bật proxy: nhập file ≥ 1000 px làm Kdenlive thêm bước "Add proxy clip", đợt `import_media` trước đó không `undo_batch` được nữa.
- Xuất (P2c): melt trên `get_scene` với `<consumer avformat>` **trong XML** (đường dẫn có dấu được); NVENC hỏng thì melt segfault (0xC0000005) để lại file 48 byte → job tự rơi về x264. Thử nhánh rơi về: `CONTEXTCUT_FORCE_NVENC_FAIL=1` trong môi trường MCP server. Lớp exception dùng chung worker ↔ module job phải ở module khác `worker.py` (worker chạy là `__main__`).
- Kdenlive crash khi mở project thứ hai trong vòng 250 ms sau project trước (`refreshMonitorTimer` của monitor, `patches.md`): `open_project` tự đợi; mở bằng code khác cũng phải đợi.
- Hộp thoại của app từ tiến trình nền: `SendKeys` sau `SetForegroundWindow` thường lạc sang cửa sổ khác (khoá foreground). Dùng `contextcut-ai/tools/ui/dialog.ps1` (`PostMessage` nhấp chuột theo toạ độ client; toạ độ nút trong `docs/handoff/P2c.md`). Chạy `claude -p` thử cổng: `contextcut-ai/tools/agent_run.sh`. gdb: gắn vào app đang chạy (`gdb -batch -ex "attach <pid>" -ex continue -ex "bt 40"`), chạy từ đầu dưới gdb thì kẹt splash.
- Mở app mà cache của Kdenlive (`%LOCALAPPDATA%\contextcut\cache`, proxy/thumbnail) vượt `maxcachesize` thì Kdenlive tự bật hộp **"Manage Cache Data"** lúc khởi động (modal: method sửa của cầu nối bị `busy`). Đóng bằng `WM_CLOSE` vào cửa sổ đó, hoặc nhờ Nhan dọn cache. Từ P5a, Dàn ý nằm trong dock **Hoạt động AI** ở menu View. Dock có thể hiện nổi lần đầu. Nhan kéo vào chỗ muốn, Kdenlive nhớ vị trí.
- UIA trên dock/bảng Qt: nút bấm bằng `InvokePattern` theo tên (kể cả tên có dấu), chọn ô bảng bằng `SelectionItemPattern` (script mẫu trong scratchpad session P3: `uia_click.ps1`, `uia_select.ps1`).
- `D:\ContextCut` đang được loại khỏi Windows Defender: chỉ tải từ nguồn chính thức. Nhắc Nhan gỡ loại trừ khi xong dự án.
- Nhan đã cho phép agent tự chọn, tải MP3 và dùng SFX, meme SFX như Vine Boom từ [Myinstants Sound Effects](https://www.myinstants.com/en/categories/sound%20effects/us/) khi dựng (14/12/2026). Không cần hỏi lại từng âm. Ghi nguồn từng âm, báo nếu chưa rõ giấy phép và giữ hạn mức SFX trong `contextcut-ai/guide/editing-rules.md`. Quyền này chỉ áp dụng cho hiệu ứng âm thanh.

## Game và cách làm từ P3 (Nhan chốt 02/12/2026)

- Khi dựng montage hài bị hù hoặc trúng đòn, ưu tiên tiếng hét thật của Nhan và bạn bè trong cùng pha. Có thể ngắt giữa tiếng hét đúng phách đổi cảnh để gây cười, giữ trọn lời thoại và tràng cười. Nhan chấm bản Content Warning v2 này 4,5/5. Xem `contextcut-ai/guide/patterns/beat-montage.md` để đặt tiếng riêng và kiểm điểm cắt.
- Game đầu tiên theo bản ghi OBS có sẵn (design §2, §8.7): **Content Warning** (`C:\Users\VuNhan\Videos\2026-10-29 22-45-21.mkv`, 45 phút, dữ liệu cổng P3), **Too Deep Too Quit** (bản demo, co-op phiêu lưu rừng; `2026-10-27 23-55-04.mkv`, id `too-deep-too-quit`), Minecraft Forge 1.20.1 + Create (`Gaming.mkv`). Preset game là dữ liệu: `contextcut-ai/presets/games/<id>.json`.
- P3 chạy kiểu **điều phối + worker**: Claude viết kế hoạch/brief, review mọi diff, build, test, commit; worker là GPT-6.2 Sol qua Codex CLI: `codex exec -m gpt-6.2-sol --ignore-user-config -c model_reasoning_effort=high --sandbox workspace-write -C D:\ContextCut\contextcut - < brief.md` (`--ignore-user-config` bỏ MCP server/plugin của Codex, ~10k token nền mỗi lần). Worker không push, không sửa cấu hình client, không ghi ngoài repo; sandbox không có mạng, không build MSYS2.

## Giai đoạn

Từ sau P5e, giữ phiên chính làm điều phối. Ưu tiên tạo một phiên con riêng cho từng giai đoạn khi công cụ hỗ trợ. Ưu tiên worker Claude Opus 5.5 qua Claude Code CLI và dùng tối đa 3 worker GPT-6.2 Sol. Quy tắc giao diện ở trên vẫn áp dụng. Phiên chính chia phạm vi, duyệt thay đổi, tích hợp, kiểm thử và báo kết quả. Worker không tự push hay sửa cấu hình client.

Đầu giai đoạn đọc `.claude/handoffs/LATEST.md` và tài liệu bàn giao gần nhất, viết kế hoạch `docs/plans/Pn.md`, làm, kiểm cổng và ghi `docs/handoff/Pn.md` (đã xong, lệch thiết kế, lệnh, việc dở). Giai đoạn lớn chia nhiều phiên, mỗi phiên triển khai kết thúc bằng thứ chạy được và một commit. Hỏi Nhan trước khi push. **Trước khi hết quota**, phiên chính phải cập nhật `.claude/handoffs/LATEST.md` và bản cùng nội dung có ngày giờ, kể cả khi việc đang dở. Giữ hai bản ở máy, ngoài Git.

| GĐ | Nội dung | Trạng thái |
| --- | --- | --- |
| P0 | Nền: repo, build một lệnh, đổi tên tối thiểu, fix Waves | Xong 21/10/2026 (`docs/handoff/P0.md`) |
| P1 | Cầu nối: AiBridgeServer, JSON-RPC, ops cơ bản, MCP server Python | **Xong** 22/10/2026: P1a cầu nối C++ (`docs/handoff/P1a.md`), P1b MCP server + guide (`docs/handoff/P1b.md`), P1c op sửa timeline, một bước undo mỗi đợt, cổng P1 qua với Claude Code (`docs/handoff/P1c.md`, có tóm tắt P1) |
| P2 | Phụ đề chuẩn timing, vision, xuất, `zoom` | **Xong** 22/10/2026 trừ một cổng: P2a phiên âm + phụ đề (`docs/handoff/P2a.md`; **đo timing < 100 ms còn chờ mốc tay của Nhan**), P2b xem hình + `zoom` (`docs/handoff/P2b.md`), P2c `export` (xác nhận trong app, NVENC → x264, ffprobe) + `open_project`, review cả P2 (`docs/handoff/P2c.md`, có tóm tắt P2) |
| P3 | Dàn ý, `find_moments`, `detect_beats`, `beat_montage` | **Xong 14/12/2026**. Nhan chấm 4,2/5 cho cú cắt mỉa và 5 pha hù theo Can Can trên Content Warning. Lệch phách tối đa 0,92 frame. Xem `docs/handoff/P3e.md` và `docs/measurements/P3-moments.md`. |
| P4 | Multi-POV, placeholder, sync | **Xong 15/12/2026**. Nhan duyệt v4 viền vàng. Hai bản OBS Nhan và Quân khớp tự động +10.769 frame ở 60 fps bằng tiếng và 6 lần chuyển cảnh chung, sai tối đa 1 frame. Đã kiểm thay khung chờ, hoàn tác và mở lại. Xem `docs/handoff/P4c.md`. |
| P5 | Giao diện Dễ, dock Hoạt động AI, zip portable, logo | P5a–d có Hoạt động AI, Dễ/Pro, logo, thiết lập `--setup` và ZIP. Chỉ người dựng bấm Giữ trên dự án thật. Chỉ ghi cấu hình MCP sau khi xem trước và xác nhận từng đích. P5e có RC2 sau phản hồi của Minh (khoảng 13 phút, 4/5). **Đạt mốc thời gian theo báo cáo**, chờ xác nhận tự làm từ ZIP không cần hỏi. Quân là lượt riêng. Chỉ chia sẻ khi có phép. Xem `docs/handoff/P5e.md` và `docs/plans/P5.md`. |
| P6 | Hiệu ứng, thư viện meme/SFX, phụ đề AI | Đã triển khai P6a–c. RC3 có bốn lựa chọn mô hình, năm preset hình và hướng dẫn vlog, montage. B đã xuất thành checkpoint v5. Nhan chấm khoảng 4,6/5, vượt mốc P3 v2 là 4,5/5. Xem [P6b](docs/handoff/P6b.md) và [P6c](docs/handoff/P6c.md). |
| P7 | Series "100 ngày" | Đã triển khai lịch ngày, dò F3, DAY N, chú thích, dàn ý và chương YouTube. Đã kiểm trên hai đoạn cùng buổi. Cổng nhiều buổi Minecraft thật còn chờ nguồn. Xem [P7](docs/handoff/P7.md). |
| P8 | AI kể chuyện | Đề xuất phân tích hành trình, viết kịch bản, ghép lời thật với footage. Chưa bắt đầu. Xem [lộ trình sau P7](docs/plans/P8-P10.md). |
| P9 | TTS tiếng Việt theo giọng Nhan | Ưu tiên sau P8, làm sau. Chạy cục bộ, giữ chất giọng và nhịp kể theo từng đoạn. Chưa chọn model chính thức. |
| P10 | Mod Minecraft hỗ trợ ContextCut | Sau P9. Nhật ký sự kiện đồng bộ với bản ghi. Tùy chọn cho các buổi quay mới. |
