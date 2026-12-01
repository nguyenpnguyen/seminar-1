# B1: Harness hay model? So sánh tác tử lập trình khi giữ cố định model

Repo này chứa toàn bộ mã để chạy một thí nghiệm so sánh 4 tác tử lập trình (harness) trên cùng các model, với 30 nhiệm vụ sửa lỗi thật lấy từ SWE-bench-Live. Nghiên cứu được định vị là lặp lại và mở rộng Liu & Han (2026), *What Does a Harness Buy? Tokens, Mostly.* ([arXiv:2610.04433](https://arxiv.org/abs/2610.04433)).

| Yếu tố | Các mức |
|---|---|
| Harness | Claude Code 2.1.333, OpenCode 2.4.3, Aider 0.86.2, mini-swe-agent 2.4.6 |
| Model | `anthropic/claude-haiku-5.5`, `deepseek/deepseek-v4.1-flash-1017`, đều gọi qua OpenRouter |
| Nhiệm vụ | 30 nhiệm vụ từ nhánh `verified` của SWE-bench-Live, lấy mẫu phân tầng có seed |
| Lặp lại | 3 lần cho mỗi cặp (harness, model, nhiệm vụ) |
| Mốc so sánh | `blind`: model chỉ thấy mô tả issue, không thấy repo, để phát hiện nhiệm vụ đã bị ghi nhớ |

Câu hỏi nghiên cứu, giả thuyết và lý do của từng lựa chọn thiết kế nằm trong các tài liệu ở mục cuối.

## Cách thí nghiệm hoạt động

Mỗi lượt chạy diễn ra trong một container riêng, dựng từ Docker image của nhiệm vụ. Image này có sẵn repo ở `/testbed` cùng môi trường Python đã cài.

1. **Cài harness một lần.** Node, Python 3.12, cả 4 harness và `ripgrep` được cài vào Docker volume `b1-tools`. Volume được gắn chỉ-đọc vào mọi container, nên các harness không đụng vào môi trường của repo.
2. **Cô lập mạng.** Container chạy trong mạng nội bộ `b1-internal`, không có đường ra internet. Lối ra duy nhất là proxy `b1-proxy`, và proxy chỉ cho phép `openrouter.ai` cùng `models.opencode.ai`. Agent không tải được bản sửa thật từ GitHub hay gói từ PyPI.
3. **Chuẩn bị repo.** Lịch sử git bị xoá trước khi chạy, để agent không tìm được bản sửa trong các commit tương lai.
4. **Chạy harness.** Mọi harness nhận cùng một prompt, có giới hạn 20 phút, và chạy hoàn toàn tự động.
5. **Thu kết quả.** Patch là toàn bộ thay đổi theo `git diff`. Log của harness được lưu làm trajectory.
6. **Đo chi phí thật.** `run.py` đọc tổng tiền đã tiêu của key OpenRouter trước và sau lượt chạy. Mỗi harness dùng một key riêng, nên chênh lệch là chi phí thật của lượt đó.
7. **Chấm điểm.** Trình chấm chính thức của SWE-bench-Live áp các test ẩn lên patch. Agent không bao giờ thấy các test này.

## Yêu cầu

- Docker Desktop (khoảng 60 GB cho 30 image nhiệm vụ). Image chỉ có bản x86_64, nên máy Apple Silicon chạy qua giả lập và chậm hơn.
- `python3` (3.9 trở lên) và [`uv`](https://docs.astral.sh/uv/).
- Tài khoản OpenRouter có tiền. Toàn bộ nghiên cứu ước tính tốn 30 đến 70 USD.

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
3. Chạy chính thức. Mỗi harness chạy trong một terminal riêng; hai model chạy lần lượt trong cùng terminal, vì chúng dùng chung key của harness:
   ```bash
   python3 run.py claude --repeat 3 && python3 run.py claude --model deepseek/deepseek-v4.1-flash-1017 --repeat 3
   ```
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

## Cấu trúc repo

| File | Vai trò |
|---|---|
| `setup_tools.sh` | Cài 4 harness và `ripgrep` vào volume `b1-tools`, rồi gọi `setup_network.sh` |
| `setup_network.sh`, `proxy/` | Tạo mạng nội bộ và proxy chỉ cho phép các tên miền trong `proxy/filter` |
| `select_tasks.py` | Chọn 30 nhiệm vụ bằng lấy mẫu phân tầng có seed; sinh `tasks.jsonl` và `gold.jsonl` |
| `tasks.jsonl` | 30 nhiệm vụ: mô tả issue, độ khó, loại. Đây là phần duy nhất agent được thấy. |
| `gold.jsonl` | Bản vá gốc và danh sách test ẩn, chỉ dùng cho phân tích |
| `categories.json` | Nhãn lỗi hay tính năng, gán bằng tay sau khi lấy mẫu |
| `run.py` | Chạy một harness với một model trên các nhiệm vụ, có `--repeat` |
| `blind.py` | Mốc không có repo: gọi thẳng model với mô tả issue |
| `grade.sh` | Chấm mọi lượt chưa chấm bằng trình chấm chính thức của SWE-bench-Live |
| `analyze.py` | Đọc log của cả 4 harness và tính chỉ số hành vi, độ chính xác khi định vị file, số token |
| `judge.py` | Gán nhãn nguyên nhân thất bại (`failures`) và chất lượng patch (`resolved`) bằng một model khác họ |
| `report.py` | Tạo `runs/report.md` gồm 16 mục thống kê và hai biểu đồ |
| `tests/fixture_check.py` | Kiểm tra `analyze.py`, `judge.py` và `report.py` trên dữ liệu giả |
| `.env.example` | Mẫu cấu hình key và model |

## Kết quả đầu ra

Mọi kết quả nằm trong `runs/` (không được commit):

| Đường dẫn | Nội dung |
|---|---|
| `runs/results.csv` | Một dòng cho mỗi lượt: thời gian, chi phí, mã thoát, hết giờ hay không, kích thước patch |
| `runs/<harness>/<model>/r<k>/` | Log, patch và `preds.jsonl` của một lần lặp |
| `runs/grades/` | Kết quả của trình chấm, gồm trạng thái từng test |
| `runs/behaviors.csv` | Chỉ số hành vi của từng lượt, do `analyze.py` tạo |
| `runs/failure_labels.csv`, `runs/patch_review.csv` | Nhãn của model chấm, cùng cột trống cho hai người gán nhãn |
| `runs/report.md`, `runs/figures/` | Báo cáo cuối và biểu đồ |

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

- Với 30 nhiệm vụ, thí nghiệm chỉ phát hiện được chênh lệch khoảng 20 điểm trở lên.
- Trình đọc log của OpenCode, Aider và mini-swe-agent chưa được đối chiếu với log thật, nên cần kiểm tra sau lượt chạy thử đầu tiên.
- OpenRouter có thể chuyển một model sang các nhà cung cấp khác nhau. Bạn nên cố định nhà cung cấp trong tài khoản trước khi chạy.
- Phiên bản harness và model thay đổi nhanh, nên kết quả chỉ đúng với các phiên bản ghi ở trên.
