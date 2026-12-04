# B1: Harness hay model? So sánh tác tử lập trình khi giữ cố định model

Repo này chứa toàn bộ mã để chạy một thí nghiệm so sánh 3 tác tử lập trình (harness) trên cùng các model, với 15 nhiệm vụ sửa lỗi thật lấy từ SWE-bench-Live. Thí nghiệm chạy được trên máy có Docker hoặc trên Kaggle. Nghiên cứu được định vị là lặp lại và mở rộng Liu & Han (2026), *What Does a Harness Buy? Tokens, Mostly.* ([arXiv:2610.04433](https://arxiv.org/abs/2610.04433)).

| Yếu tố | Các mức |
|---|---|
| Harness | Claude Code 2.1.333 (đầy đủ công cụ), mini-swe-agent 2.4.6 (chỉ có bash), OpenCode 2.4.3 (đầy đủ công cụ, mã nguồn mở; thêm sau như một so sánh thăm dò) |
| Model | `anthropic/claude-haiku-5.5`, `deepseek/deepseek-v4.1-flash-1017`, đều gọi qua OpenRouter |
| Nhiệm vụ | 15 nhiệm vụ từ nhánh `verified` của SWE-bench-Live, lấy mẫu phân tầng có seed |
| Lặp lại | 3 lần cho mỗi cặp (harness, model, nhiệm vụ) |
| Mốc so sánh | `blind`: model chỉ thấy mô tả issue, không thấy repo, để phát hiện nhiệm vụ đã bị ghi nhớ |

Câu hỏi nghiên cứu, giả thuyết và lý do của từng lựa chọn thiết kế nằm trong các tài liệu ở mục cuối.

## Cách thí nghiệm hoạt động

Mỗi lượt chạy diễn ra trong một container riêng, dựng từ Docker image của nhiệm vụ. Image này có sẵn repo ở `/testbed` cùng môi trường Python đã cài.

1. **Cài harness một lần.** Node, Python 3.12, các harness và `ripgrep` được cài vào Docker volume `b1-tools`. Volume được gắn chỉ-đọc vào mọi container, nên các harness không đụng vào môi trường của repo.
2. **Cô lập mạng.** Container chạy trong mạng nội bộ `b1-internal`, không có đường ra internet. Lối ra duy nhất là proxy `b1-proxy`, và proxy chỉ cho phép `openrouter.ai` cùng `models.opencode.ai`. Agent không tải được bản sửa thật từ GitHub hay gói từ PyPI.
3. **Chuẩn bị repo.** Lịch sử git bị xoá trước khi chạy, để agent không tìm được bản sửa trong các commit tương lai.
4. **Chạy harness.** Mọi harness nhận cùng một prompt, có giới hạn 20 phút, và chạy hoàn toàn tự động.
5. **Thu kết quả.** Patch là toàn bộ thay đổi theo `git diff`. Log của harness được lưu làm trajectory.
6. **Đo chi phí thật.** `run.py` đọc tổng tiền đã tiêu của key OpenRouter trước và sau mỗi lần gọi, rồi ghi một dòng vào `runs/costs.csv`. Các lượt trong một lần gọi chạy song song (`--workers`), nên chi phí được đo cho cả lần gọi, không đo cho từng lượt. Mỗi harness dùng một key riêng, nên các harness chạy cùng lúc không làm lẫn chi phí.
7. **Chấm điểm.** Trình chấm chính thức của SWE-bench-Live áp các test ẩn lên patch. Agent không bao giờ thấy các test này.

## Yêu cầu

- Docker Desktop (khoảng 30 GB cho 15 image nhiệm vụ). Image chỉ có bản x86_64, nên máy Apple Silicon chạy qua giả lập và chậm hơn. Nếu không có Docker hoặc máy quá chậm, hãy chạy trên Kaggle theo mục bên dưới.
- `python3` (3.9 trở lên) và [`uv`](https://docs.astral.sh/uv/).
- Tài khoản OpenRouter có tiền. Toàn bộ nghiên cứu ước tính tốn 5 đến 15 USD theo giá tháng 12/2026.

## Bắt đầu nhanh

Cài harness và dựng proxy (chạy một lần, mất vài phút):

```bash
./setup_tools.sh
```

Tạo file `.env` rồi điền một key OpenRouter cho mỗi harness, cùng key cho `blind` và `judge`:

```bash
cp .env.example .env
```

Chạy thử một harness trên một nhiệm vụ, rồi mở log trong `runs/` để chắc rằng harness gọi được model:

```bash
python3 run.py claude --tasks cyclotruc__gitingest-134
```

## Quy trình chạy đầy đủ

1. Chạy thử mỗi harness với mỗi model trên 1 nhiệm vụ. Sau đó xoá `runs/`, vì các lượt chạy thử không được tính.
2. Chốt [PREREGISTRATION.md](PREREGISTRATION.md): điền ngày chốt và cấu hình nhà cung cấp trên OpenRouter.
3. Chạy chính thức cho một model. Script chạy song song ba harness (`B1_HARNESSES`, mặc định `claude mini opencode`), mỗi harness 3 lượt cùng lúc (`B1_WORKERS`), rồi chấm điểm và tạo báo cáo. Hai model phải chạy lần lượt, vì chúng dùng chung key của mỗi harness:
   ```bash
   ./run_local.sh anthropic/claude-haiku-5.5
   ```
   Với một model, phần chạy agent mất khoảng 45 đến 60 phút và phần chấm điểm mất khoảng 20 đến 40 phút trên máy Apple Silicon.
4. Chạy mốc không có repo cho cả hai model:
   ```bash
   python3 blind.py --repeat 3 && python3 blind.py --model deepseek/deepseek-v4.1-flash-1017 --repeat 3
   ```
5. Chấm điểm. Script chỉ chấm những lượt chưa chấm, rồi tạo báo cáo:
   ```bash
   ./grade.sh
   ```
6. Gán nhãn nguyên nhân thất bại và kiểm tra chất lượng patch bằng model chấm. Sau đó hai người điền các cột `rater1_label` và `rater2_label` trong các file CSV:
   ```bash
   python3 judge.py failures && python3 judge.py resolved
   ```
7. Tạo báo cáo cuối:
   ```bash
   uv run --script report.py
   ```

`run.py` và `blind.py` bỏ qua các lượt đã có trong `runs/results.csv`, nên bạn có thể dừng rồi chạy tiếp bất cứ lúc nào.

## Chạy trên Kaggle

Kaggle không có Docker, nên repo chạy mỗi image nhiệm vụ theo cách khác. `crane` tải image và giải nén thành một thư mục. `proot` chạy lệnh bên trong thư mục đó như thể đó là container. Kaggle dùng CPU x86_64, nên không cần giả lập và chạy nhanh hơn máy Apple Silicon. Việc chấm điểm dùng `grade_local.py`, gọi lại đúng các hàm tạo script test và chấm kết quả của trình chấm chính thức.

1. Tải repo lên Kaggle dưới dạng Dataset (nén thư mục, bỏ `.cache/`, `.grader/`, `runs/` và `.env`), hoặc bỏ qua bước này: ô đầu của notebook tự `git clone` nhánh `kaggle-two-harnesses` từ GitHub khi không thấy Dataset.
2. Tạo notebook từ [kaggle/b1_kaggle.ipynb](kaggle/b1_kaggle.ipynb) và gắn Dataset vừa tạo.
3. Trong **Settings**, bật **Internet**. Kaggle yêu cầu xác minh số điện thoại để bật Internet.
4. Trong **Add-ons → Secrets**, thêm `OPENROUTER_API_KEY_CLAUDE` và `OPENROUTER_API_KEY_MINI`.
5. Đặt `MODEL` trong notebook, rồi chọn **Save Version → Save & Run All** để notebook chạy nền tối đa 12 giờ.
6. Khi phiên đầu xong, tạo phiên thứ hai cho model còn lại và gắn output của phiên đầu làm input. Notebook chép `runs/` cũ sang và chạy tiếp những lượt chưa có.

Notebook dừng khởi động lượt mới sau 9 giờ (biến `B1_RUN_HOURS`), để phần chấm điểm và báo cáo vẫn kịp chạy trong giới hạn 12 giờ. Ô kiểm tra `proot` dừng notebook ngay nếu máy Kaggle không chạy được image nhiệm vụ.

Hai model phải chạy **lần lượt**, không chạy hai phiên cùng lúc. Lý do là hai phiên dùng chung key của mỗi harness, nên chi phí đo được của hai phiên sẽ lẫn vào nhau.

## Cấu trúc repo

| File | Vai trò |
|---|---|
| `install_tools.sh` | Cài Node, Python, các harness và `ripgrep` vào `/opt/tools`; dùng chung cho Docker và Kaggle |
| `setup_tools.sh` | Chạy `install_tools.sh` để cài vào volume `b1-tools`, rồi gọi `setup_network.sh` |
| `setup_network.sh`, `proxy/` | Tạo mạng nội bộ và proxy chỉ cho phép các tên miền trong `proxy/filter` |
| `select_tasks.py` | Chọn 15 nhiệm vụ bằng lấy mẫu phân tầng có seed; sinh `tasks.jsonl` và `gold.jsonl` |
| `tasks.jsonl` | 15 nhiệm vụ: mô tả issue, độ khó, loại. Đây là phần duy nhất agent được thấy. |
| `gold.jsonl` | Bản vá gốc, danh sách test ẩn và lệnh test, chỉ dùng cho chấm điểm và phân tích |
| `categories.json` | Nhãn lỗi hay tính năng, gán bằng tay sau khi lấy mẫu |
| `run.py` | Chạy một harness với một model trên các nhiệm vụ, có `--repeat`; `--backend docker` hoặc `--backend proot` (Kaggle) |
| `blind.py` | Mốc không có repo: gọi thẳng model với mô tả issue |
| `grade.sh` | Chấm mọi lượt chưa chấm bằng trình chấm chính thức của SWE-bench-Live (cần Docker) |
| `grade_local.py` | Chấm không cần Docker: dùng lại các hàm chấm chính thức, chạy test bằng `proot` |
| `kaggle/` | `setup.sh`, `run_all.sh` và notebook `b1_kaggle.ipynb` để chạy trên Kaggle |
| `analyze.py` | Đọc log của các harness và tính chỉ số hành vi, độ chính xác khi định vị file, số token |
| `judge.py` | Gán nhãn nguyên nhân thất bại (`failures`) và chất lượng patch (`resolved`) bằng một model khác họ |
| `run_local.sh` | Chạy song song các harness cho một model bằng Docker, rồi chấm điểm và tạo báo cáo |
| `report.py` | Tạo `runs/report.md`, chỉ gồm các mục mà giả thuyết H1 đến H7 cần |
| `tests/fixture_check.py` | Kiểm tra `analyze.py`, `judge.py` và `report.py` trên dữ liệu giả |
| `.env.example` | Mẫu cấu hình key và model |

## Kết quả đầu ra

Mọi kết quả nằm trong `runs/`. Trên Kaggle, thư mục này là `/kaggle/working/runs` và được lưu làm Output của phiên bản notebook.

Git chỉ nhận các file tổng hợp: `results.csv`, `behaviors.csv`, `report.md`, `figures/*.png`, các file nhãn và review, cùng các file `.patch`. Log của harness và output của trình chấm bị bỏ qua, vì chúng lớn và có thể chứa thông tin nhạy cảm. Để lưu trữ toàn bộ, hãy nén cả `runs/` và đưa lên Kaggle Dataset hoặc Zenodo. Trước đó, hãy kiểm tra rằng không có key nào bị lộ trong log:

```bash
grep -rl "sk-or-" runs/
```

Chỉ đưa file nén lên khi lệnh trên không in ra file nào.

| Đường dẫn | Nội dung |
|---|---|
| `runs/results.csv` | Một dòng cho mỗi lượt: thời gian, mã thoát, hết giờ hay không, kích thước patch |
| `runs/costs.csv` | Chi phí thật của mỗi lần gọi `run.py`, đọc từ API `/key` của OpenRouter |
| `runs/<harness>/<model>/r<k>/` | Log, patch và `preds.jsonl` của một lần lặp |
| `runs/grades/` | Kết quả của trình chấm, gồm trạng thái từng test |
| `runs/behaviors.csv` | Chỉ số hành vi của từng lượt, do `analyze.py` tạo |
| `runs/failure_labels.csv`, `runs/patch_review.csv` | Nhãn của model chấm, cùng cột trống cho hai người gán nhãn |
| `runs/report.md` | Báo cáo cuối |

## Kiểm tra

Kiểm tra phần phân tích trên dữ liệu giả (không cần Docker hay API key):

```bash
python3 tests/fixture_check.py
```

## Tài liệu

- [RESEARCH_DIRECTION.md](RESEARCH_DIRECTION.md): định vị nghiên cứu, đối chiếu thiết kế với bài gốc, tiêu chí lặp lại thành công, độ mạnh thống kê.
- [PREREGISTRATION.md](PREREGISTRATION.md): giả thuyết, chỉ số và kế hoạch phân tích, viết trước khi có dữ liệu.
- [RELATED_WORK.md](RELATED_WORK.md): tổng quan 19 nghiên cứu liên quan.

## Hạn chế cần biết

- Với 15 nhiệm vụ, thí nghiệm chỉ phát hiện được chênh lệch khoảng 30 điểm trở lên, nên đây là nghiên cứu thăm dò.
- Trình đọc log của mini-swe-agent chưa được đối chiếu với log thật, nên cần kiểm tra sau lượt chạy thử đầu tiên.
- Trên Kaggle, proxy chỉ được áp qua biến môi trường, nên một chương trình cố tình bỏ qua proxy vẫn ra được internet.
- OpenRouter có thể chuyển một model sang các nhà cung cấp khác nhau. Bạn nên cố định nhà cung cấp trong tài khoản trước khi chạy.
- Phiên bản harness và model thay đổi nhanh, nên kết quả chỉ đúng với các phiên bản ghi ở trên.
