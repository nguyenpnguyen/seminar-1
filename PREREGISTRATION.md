# Đăng ký trước: Ảnh hưởng của harness lên tác tử lập trình khi giữ cố định model

- Ngày viết: 2026-12-01 (bản nháp, cần chốt trước lượt chạy chính thức đầu tiên)
- Ngày chốt: ____________
- Người thực hiện: ____________

File này ghi lại giả thuyết, chỉ số và cách phân tích **trước khi** có dữ liệu chính thức. Mọi thay đổi sau ngày chốt được ghi vào mục "Nhật ký thay đổi" ở cuối file, kèm ngày và lý do. Lý do định vị nghiên cứu là lặp lại và mở rộng Liu & Han (2026) được trình bày trong [RESEARCH_DIRECTION.md](RESEARCH_DIRECTION.md).

## 1. Câu hỏi nghiên cứu

- **RQ1 (lặp lại).** Đổi harness có làm đổi kết quả nhiều hơn chạy lại cùng harness không? Đổi model có làm đổi kết quả nhiều hơn đổi harness không?
- **RQ2 (lặp lại).** Có harness nào dẫn đầu với cả hai model không?
- **RQ3 (mở rộng).** Một harness tối giản chỉ có lệnh bash (mini-swe-agent) có giải đúng ít hơn một harness đầy đủ công cụ (Claude Code) không, và chênh lệch chi phí giữa hai harness là bao nhiêu?
- **RQ4 (mở rộng).** Bao nhiêu nhiệm vụ giải được mà không cần thấy repo, và các kết luận có đổi khi bỏ chúng không?
- **RQ5 (mở rộng).** Các harness khác nhau ở hành vi, kiểu thất bại và chất lượng patch ra sao?

## 2. Thiết kế

| Yếu tố | Các mức |
|---|---|
| Harness | Claude Code 2.1.333, mini-swe-agent 2.4.6; OpenCode 2.4.3 được thêm sau khi đã có dữ liệu (xem nhật ký thay đổi) |
| Model | `anthropic/claude-haiku-5.5`, `deepseek/deepseek-v4.1-flash-1017` (qua OpenRouter) |
| Nhiệm vụ | 15 nhiệm vụ trong `tasks.jsonl`, chọn bằng `select_tasks.py` (seed 20261201) |
| Lặp lại | 3 lần cho mỗi ô (harness, model, nhiệm vụ) |
| Mốc so sánh | `blind`: model chỉ thấy mô tả issue, không thấy repo, 3 lần cho mỗi model |

Tổng cộng có 2 × 2 × 15 × 3 = 180 lượt chạy harness và 2 × 15 × 3 = 90 lượt gọi `blind`.

Hai harness được chọn vì chúng nằm ở hai đầu của thang độ phức tạp. Claude Code có nhiều công cụ chuyên dụng, quản lý ngữ cảnh và cache. mini-swe-agent chỉ có một vòng lặp gọi lệnh bash. Nếu đổi giữa hai harness khác nhau nhiều như vậy mà kết quả vẫn đổi ít hơn khi đổi model, thì kết luận của Liu & Han càng được củng cố.

**Chọn nhiệm vụ.** Từ 500 nhiệm vụ của nhánh `verified` trong SWE-bench-Live, giữ lại nhiệm vụ có issue tạo năm 2025, bản vá gốc sửa tối đa 3 file và 80 dòng, test chạy bằng `pytest`, và repo không thuộc danh sách loại trừ (8 repo có môi trường nặng, cùng repo của Aider vì Aider là một harness được thử). Còn 136 nhiệm vụ. Sau đó lấy mẫu ngẫu nhiên theo ba tầng kích thước bản vá: 5 nhiệm vụ dễ (tối đa 8 dòng), 7 vừa (9 đến 30 dòng), 3 khó (31 đến 80 dòng), mỗi repo tối đa một nhiệm vụ. Nhãn lỗi hay tính năng được gán bằng tay sau khi lấy mẫu (`categories.json`): 12 lỗi và 3 tính năng.

**Điều kiện được giữ giống nhau cho mọi lượt:**

- Cùng một prompt (hằng `PROMPT` trong `run.py`), chỉ chứa mô tả issue và hướng dẫn chung.
- Cùng giới hạn 20 phút, không có người can thiệp.
- Cùng Docker image của nhiệm vụ, lịch sử git bị xoá trước khi chạy. Trên Kaggle, image được giải nén thành thư mục và chạy bằng `proot`, nên môi trường bên trong giống hệt image.
- **Cô lập mạng:** khi chạy bằng Docker, container không có internet, và lối ra duy nhất là một proxy chỉ cho phép `openrouter.ai` và `models.opencode.ai`. Trên Kaggle không tạo được mạng riêng, nên mọi lệnh chỉ được trỏ tới cùng proxy đó qua biến môi trường. Một chương trình bỏ qua biến proxy vẫn ra được internet, nên các lượt chạy trên Kaggle được kiểm tra thêm bằng `web_lookup_suspect`.
- Mỗi harness dùng cấu hình mặc định của chính nó (system prompt, nhiệt độ, công cụ). Những khác biệt này là một phần của "harness" mà nghiên cứu muốn đo.
- Thứ tự nhiệm vụ được xáo trộn theo seed cố định trong mỗi lần lặp.

## 3. Chỉ số

- **Chỉ số chính:** `resolved`, tức patch qua mọi test `FAIL_TO_PASS` và không làm hỏng test `PASS_TO_PASS` nào, theo trình chấm chính thức của SWE-bench-Live.
- **Chỉ số lặp lại từ bài gốc:** flip rate theo ba kiểu so sánh (`rerun`, `harness_swap`, `model_swap`); chênh lệch ghép cặp với khoảng tin cậy 90% và 95%.
- **Chỉ số phụ:** thời gian chạy, chi phí thật (đọc từ API `/key` của OpenRouter), chi phí cho mỗi lượt giải đúng, pass@3, số lượt hết giờ và số lượt trong đó vẫn giải đúng, tỉ lệ patch rỗng.
- **Chỉ số hành vi:** có chạy test sau khi sửa không (cho H6), có sửa file test không (cho quy tắc loại trừ).
- **Chất lượng patch:** nhãn CORRECT / OVERFIT / PARTIAL cho các lượt giải đúng, do model chấm (`openai/gpt-5.4-mini`, khác họ với hai model được thử) và do người kiểm tra lại.

## 4. Giả thuyết

Mức ý nghĩa α = 0,05 cho mọi kiểm định. Các so sánh từng cặp dùng hiệu chỉnh Holm.

- **H1 (RQ1, theo bài gốc).** Với mỗi model, trung vị flip rate của `harness_swap` chênh không quá 5 điểm phần trăm so với trung vị của `rerun`.
- **H2 (RQ1, theo bài gốc).** Với mỗi harness, trung vị flip rate của `model_swap` lớn hơn trung vị của `harness_swap`.
- **H3 (RQ2, theo bài gốc).** Không harness nào có tỉ lệ giải đúng cao nhất với cả hai model, hoặc mọi khoảng tin cậy 95% của chênh lệch ghép cặp đều chứa 0.
- **H4 (RQ1).** Trong hồi quy logistic `resolved ~ harness + model + nhiệm vụ`, việc bỏ biến model làm tăng deviance nhiều hơn việc bỏ biến harness. Giả thuyết này theo Liu & Han và ngược với Zhang et al. (2026).
- **H5 (RQ3).** Với mỗi model, khoảng tin cậy 95% của chênh lệch tỉ lệ giải đúng giữa Claude Code và mini-swe-agent chứa 0, trong khi chi phí trung bình mỗi lượt của Claude Code cao hơn. Giả thuyết này theo kết luận "harness chủ yếu mua thêm token" của Liu & Han.
- **H6 (RQ5).** Các lượt có chạy test sau khi sửa có tỉ lệ giải đúng cao hơn các lượt không chạy test (kiểm định Fisher). Đây là quan hệ tương quan, không phải nhân quả.
- **H7 (RQ4).** Mốc `blind` giải đúng không quá 1 trong 15 nhiệm vụ cho mỗi model. Nếu vượt quá, các nhiệm vụ đó bị coi là có thể đã bị ghi nhớ.

H1, H2 và H3 cùng đạt nghĩa là phát hiện của Liu & Han được lặp lại thành công.

## 5. Kế hoạch phân tích

Toàn bộ phân tích chạy bằng `uv run --script report.py`. Script này sinh `runs/report.md`.

1. Bảng chính theo (harness, model): tỉ lệ giải đúng trung bình qua 3 lần lặp, khoảng tin cậy 95% bằng bootstrap trên nhiệm vụ.
2. Hồi quy logistic có hiệu ứng cố định theo nhiệm vụ (H4).
3. Phân tích độ nhạy: lặp lại bảng chính sau khi bỏ các nhiệm vụ mà `blind` giải được.
4. Kiểm định Fisher cho việc chạy test sau khi sửa (H6), phân loại thất bại và chất lượng patch.
5. Flip rate và chênh lệch ghép cặp (H1 đến H3).

## 6. Quy tắc loại trừ và xử lý lỗi

- **Lượt chạy thử** (pilot) dùng để kiểm tra hạ tầng không được tính vào kết quả. Thư mục `runs/` được xoá sau pilot.
- **Lỗi hạ tầng** (Docker hoặc proot lỗi, phiên Kaggle bị ngắt, proxy ngừng, OpenRouter trả lỗi 5xx liên tục, hết tiền trong key) được chạy lại một lần và ghi vào nhật ký thay đổi. Lỗi do chính harness gây ra (crash, không gọi được tool) không được chạy lại, vì đó là một phần kết quả cần đo.
- **Ô không chạy được:** nếu một harness hoàn toàn không chạy được với một model, ô đó được báo cáo là "không tương thích". Đây là một phát hiện, không phải dữ liệu bị thiếu.
- **Vi phạm giao thức:** lượt có dấu hiệu tra cứu bản sửa (`web_lookup_suspect`) hoặc sửa file test được báo cáo riêng.

## 7. Nhà cung cấp trên OpenRouter

OpenRouter có thể chuyển một model sang các nhà cung cấp khác nhau, và chất lượng có thể khác nhau giữa các nhà cung cấp. Trước lượt chạy chính thức, người thực hiện ghi lại cấu hình nhà cung cấp trong tài khoản OpenRouter vào đây:

- Claude Haiku 5.5: ____________
- DeepSeek V4.1 Flash: ____________

Sau khi chạy, người thực hiện xuất trang Activity của OpenRouter để kiểm tra nhà cung cấp thật sự đã phục vụ từng lượt.

## 8. Hạn chế đã biết trước

- Với 15 nhiệm vụ, mức chênh lệch nhỏ nhất phát hiện được với độ mạnh 80% vào khoảng 30 điểm. Nghiên cứu vì vậy là một nghiên cứu thăm dò, và các khoảng tin cậy quan trọng hơn kết quả kiểm định. B1 không thể xác nhận giới hạn 2 đến 5 điểm của bài gốc. Kết quả "không có ý nghĩa thống kê" không có nghĩa là "không có khác biệt".
- Các issue có từ năm 2025, nên có thể nằm trong dữ liệu huấn luyện của cả hai model. Mốc `blind` chỉ phát hiện được một phần việc ghi nhớ.
- OpenCode được thêm sau khi đã thấy kết quả của Claude Code và mini-swe-agent, nên mọi so sánh có OpenCode chỉ mang tính thăm dò. Aider vẫn chưa được so sánh.
- Lượt chạy trên Kaggle đi qua `proot`, và lượt chạy trên máy Apple Silicon đi qua giả lập x86. Cả hai đều làm chậm lệnh, nên thời gian tuyệt đối không so sánh được với các kết quả công bố khác. Mọi lượt chính thức nên chạy trên cùng một nền tảng.
- Phiên bản harness và model thay đổi nhanh. Kết quả chỉ đúng với các phiên bản ghi ở mục 2.

## Nhật ký thay đổi

| Ngày | Thay đổi | Lý do |
|---|---|---|
| 2026-12-01 | Tăng từ 15 lên 30 nhiệm vụ; chọn lại bằng lấy mẫu phân tầng có seed thay cho chọn tay | Tăng độ mạnh thống kê và bỏ thiên lệch chọn mẫu (trước khi có dữ liệu) |
| 2026-12-01 | Thêm cô lập mạng và sửa prompt cho phù hợp | Liu & Han (2026) ghi nhận agent tải bản sửa thật trong 71% lượt khi có web (trước khi có dữ liệu) |
| 2026-12-01 | Định vị là lặp lại và mở rộng Liu & Han; viết lại H1 đến H7 | Tìm thấy nghiên cứu gần như cùng thiết kế khi rà soát tài liệu (trước khi có dữ liệu) |
| 2026-12-03 | Giảm từ 4 xuống 2 harness (giữ Claude Code và mini-swe-agent) và từ 30 xuống 15 nhiệm vụ (cùng seed, hạn mức tầng 5/7/3); viết lại RQ3, H5, H7 | Giới hạn thời gian chạy và ngân sách 20 USD (trước khi có dữ liệu) |
| 2026-12-03 | Thêm cách chạy trên Kaggle bằng `proot` và trình chấm không cần Docker (`grade_local.py`, dùng lại hàm chấm chính thức) | Kaggle không có Docker (trước khi có dữ liệu) |
| 2026-12-04 | Bỏ lượt chạy Kaggle ngày 2026-12-03, chạy lại toàn bộ trên Docker ở máy local | Cả 45 lượt `mini` không khởi động được (`uv` dùng Python của Kaggle nên lệnh `mini` không chạy được trong rootfs của nhiệm vụ). Lượt này được coi là lượt chạy thử hạ tầng theo mục 6 |
| 2026-12-04 | Chạy song song nhiều nhiệm vụ của cùng một harness; chi phí thật được đo cho mỗi lần gọi `run.py` thay vì cho từng lượt | Rút ngắn thời gian chạy. Tổng chi phí, chi phí trung bình mỗi lượt và chi phí mỗi lượt giải đúng vẫn tính được chính xác |
| 2026-12-04 | Rút gọn báo cáo: bỏ phần chia theo độ khó và loại, độ dao động giữa các lần lặp, Cochran's Q và McNemar, độ trùng file (Jaccard), tỉ lệ dùng cache và các chỉ số hành vi ngoài kiểm định của H6 | Chỉ giữ các mục mà H1 đến H7 và quy tắc loại trừ cần. Với hai harness, McNemar trùng ý với khoảng tin cậy của chênh lệch ghép cặp |
| 2026-12-04 | Thêm OpenCode 2.4.3 làm harness thứ ba, cùng prompt, cùng giới hạn 20 phút, cùng 15 nhiệm vụ và 3 lần lặp, với key riêng `OPENROUTER_API_KEY_OPENCODE`. Giữ nguyên 90 lượt đã chạy của Claude Code và mini-swe-agent | Người thực hiện muốn so sánh thêm một harness đầy đủ công cụ khác. Thay đổi này được quyết định **sau khi** đã thấy kết quả của hai harness đầu, nên mọi kết luận có OpenCode chỉ là thăm dò, không phải kiểm định đã đăng ký trước. Các lượt OpenCode chạy vào thời điểm khác, nên phiên bản model và nhà cung cấp trên OpenRouter có thể đã thay đổi so với hai harness đầu |
