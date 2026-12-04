# B1: So sánh ba harness Claude Code, mini-SWE-agent và OpenCode

Ngày chạy: 2026-12-04, trên máy local (Docker, Apple Silicon giả lập amd64).
Mô hình chung: `anthropic/claude-haiku-5.5` qua OpenRouter. 15 task SWE-bench-Live, mỗi harness chạy 3 lần, tổng cộng 135 lượt và cả 135 lượt đều được chấm bằng grader chính thức.

## Kết luận chính

Với cùng một mô hình, mini giải được nhiều task nhất (38%), Claude Code đứng thứ hai (33%) và OpenCode thấp nhất (24%). Không có cặp nào khác nhau có ý nghĩa thống kê ở mức 95%, vì mẫu chỉ có 15 task.

Khoảng cách giữa OpenCode và hai harness kia gần như đến hết từ hai task. OpenCode thua cả 3 lần trên `pybamm-4865` và thua 2 trên 3 lần trên `beancount-931`, trong khi Claude Code và mini đều giải được cả 3 lần.

Đổi harness làm thay đổi kết quả nhiều hơn chạy lại cùng harness. Tỉ lệ task đổi kết quả khi đổi harness có trung vị 13,3%, còn khi chạy lại cùng harness thì trung vị là 0%.

OpenCode rẻ nhất và nhanh nhất mỗi lượt, nhưng vì giải được ít task hơn nên chi phí cho mỗi task giải được gần bằng Claude Code. Cả ba harness đều tốn dưới 0,26 USD cho 45 lượt.

## 1. Kết quả tổng hợp

| Harness | Tỉ lệ giải [CI 95%] | Số lượt giải theo lần chạy | pass@3 | Trung vị phút/lượt | Tổng chi phí (USD) | USD / task giải được | Tỉ lệ patch rỗng |
|---|---|---|---|---|---|---|---|
| mini | 0,38 [0,13; 0,62] | 6 / 5 / 6 | 0,400 | 1,07 | 0,247 | 0,015 | 0% |
| Claude Code | 0,33 [0,13; 0,60] | 5 / 5 / 5 | 0,333 | 0,80 | 0,256 | 0,017 | 0% |
| OpenCode | 0,24 [0,07; 0,47] | 5 / 3 / 3 | 0,333 | 0,61 | 0,202 | 0,018 | 4,4% |

CI được tính bằng bootstrap lấy mẫu lại theo task (10.000 lần, seed 0). Chi phí là chi phí thật, đo bằng phần chênh lệch usage của khóa OpenRouter riêng cho từng harness.

## 2. Kết quả theo từng task

Mỗi ô ghi kết quả của 3 lần chạy (1 là giải được, 0 là không).

| Task | Độ khó | Claude Code | mini | OpenCode |
|---|---|---|---|---|
| BerriAI__litellm-10284 | vừa | 111 | 111 | 111 |
| home-assistant__supervisor-5747 | dễ | 111 | 111 | 111 |
| pylint-dev__pylint-10350 | dễ | 111 | 111 | 111 |
| pybamm-team__pybamm-4865 | vừa | 111 | 111 | **000** |
| beancount__beancount-931 | khó | 111 | 111 | **100** |
| koxudaxi__datamodel-code-generator-2259 | vừa | 000 | **101** | **100** |
| 9 task còn lại | | 000 | 000 | 000 |

Có 9 trên 15 task không harness nào giải được, kể cả cả ba task khó còn lại. Chỉ 3 task cho thấy khác biệt giữa các harness, nên mọi so sánh bên dưới thực chất dựa trên 3 task đó.

## 3. Đổi harness so với chạy lại (H1, H3, H5)

Tỉ lệ đổi kết quả (flip rate) là phần trăm task có kết quả khác nhau giữa hai lượt chạy.

| Loại cặp | Số cặp | Trung vị | Trung bình | Thấp nhất | Cao nhất |
|---|---|---|---|---|---|
| Chạy lại cùng harness | 9 | 0,000 | 0,044 | 0,000 | 0,133 |
| Đổi harness | 9 | 0,133 | 0,104 | 0,000 | 0,200 |

Khi chỉ có Claude Code và mini, trung vị khi đổi harness là 0,067. Việc thêm OpenCode làm con số này tăng lên 0,133, vì OpenCode cho kết quả khác hẳn trên `pybamm` và `beancount`.

Hiệu chênh lệch ghép cặp theo task được tính như sau.

| Cặp | Chênh lệch trung bình | CI 90% | CI 95% | CI 95% loại trừ 0? |
|---|---|---|---|---|
| Claude Code − OpenCode | +0,089 | [−0,02; 0,22] | [−0,04; 0,27] | không |
| Claude Code − mini | −0,044 | [−0,13; 0,00] | [−0,13; 0,00] | không |
| OpenCode − mini | −0,133 | [−0,27; −0,02] | [−0,29; 0,00] | không (chạm 0) |

Cặp OpenCode − mini có CI 90% nằm hẳn dưới 0, nên đây là tín hiệu yếu rằng OpenCode kém mini trên bộ task này. Ở mức 95%, cận trên chạm đúng 0, nên chưa đủ để kết luận.

## 4. Hiệu ứng harness trong mô hình GLM (H4)

Mô hình `resolved ~ harness + model + task` chỉ giữ lại 3 task có kết quả không đồng nhất. Kiểm định bỏ biến harness cho deviance chênh 11,67 với 2 bậc tự do, p = 0,003.

Kết quả này cần đọc thận trọng. Chỉ có một mô hình nên không tách được hiệu ứng mô hình (H2, H4 thực chất chưa kiểm định được). Ngoài ra, 3 task với các lượt chạy không độc lập khiến p-value dễ bị thấp hơn thực tế.

## 5. Hành vi chạy test (H6)

| Hành vi | Số lượt có | Tỉ lệ giải khi có | Số lượt không | Tỉ lệ giải khi không | Odds ratio | Fisher p |
|---|---|---|---|---|---|---|
| Chạy test sau khi sửa code | 109 | 0,312 | 26 | 0,346 | 0,86 | 0,82 |

Việc chạy test sau khi sửa code không đi kèm tỉ lệ giải cao hơn. Đây là so sánh tương quan, không kiểm soát harness hay độ khó task.

## 6. Vì sao OpenCode thua trên hai task

Trên `pybamm-4865`, OpenCode tạo ra cùng một patch 15 dòng ở cả 3 lần. Patch này chỉ thêm điều kiện `all_inputs_names and ...` trong `base_solver.py`. Claude Code và mini sửa thêm `idaklu_solver.py` (đổi `np.array([[]])` thành mảng có đúng số hàng), và phần sửa thứ hai này là phần mà test cần.

Trên `beancount-931`, lần chạy thứ 3 của OpenCode kết thúc mà không sửa file nào. Agent tự kiểm tra, kết luận rằng code hiện tại đã đúng, rồi trả lời như đang viết bình luận trên issue. Lần chạy thứ 2 tạo patch 72 dòng nhưng không qua test.

## 7. Kiểm tra quy trình

Có 1 lượt bị timeout: OpenCode trên `theoehrly__fast-f1-699` ở lần chạy thứ 2 (20 phút, patch rỗng). Lần chạy thứ 3 trên cùng task cũng mất 17 phút. Không harness nào giải được task này, nên timeout không làm đổi kết quả so sánh.

Có 14 lượt bị gắn cờ nghi tra cứu web, gồm 3 lượt của OpenCode trên `pybamm`. Nhiều khả năng đây là báo động giả: cờ được bật khi log có URL của repo (nằm sẵn trong mã nguồn), và proxy chỉ cho phép truy cập openrouter.ai và models.opencode.ai. Log có các dòng ProxyError cho thấy yêu cầu ra ngoài đã bị chặn.

Không lượt nào sửa file test. Không lượt nào gặp lỗi harness không khởi động được.

## 8. Giới hạn

OpenCode được thêm vào **sau khi đã xem kết quả** của Claude Code và mini, nên mọi so sánh có OpenCode là thăm dò, không phải kiểm định đã đăng ký trước. Thay đổi này đã được ghi trong nhật ký của `PREREGISTRATION.md`.

OpenCode chạy lúc 13:40–14:08, còn hai harness kia chạy lúc 10:45–11:15 cùng ngày. Nhà cung cấp mô hình trên OpenRouter có thể khác nhau giữa hai khung giờ.

15 task là quá ít. Chỉ 3 task phân biệt được các harness, nên một task đổi kết quả cũng đủ làm thay đổi thứ hạng.

Chỉ dùng một mô hình, nên các giả thuyết so sánh harness với mô hình (H2, H4) chưa kiểm định được. Kiểm tra nhiễm dữ liệu (H7, chạy blind) cũng chưa được thực hiện.

## Tệp dữ liệu

- `runs/report.md`: báo cáo tự động đầy đủ.
- `runs/results.csv`: mỗi dòng là một lượt chạy.
- `runs/costs.csv`: chi phí thật theo từng lần gọi `run.py`.
- `runs/grades/*.b1.json`: kết quả của grader chính thức.
