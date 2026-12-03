# Hướng nghiên cứu: Lặp lại và mở rộng Liu & Han (2026)

## 1. Định vị

B1 là một **nghiên cứu lặp lại có mở rộng** (*replication with extension*) của bài:

> Liu, Y. & Han, Z. (2026). *What Does a Harness Buy? Tokens, Mostly.* arXiv:2610.04433 (v2, 11/2026).

Bài gốc giữ cố định model, đổi harness, và kết luận rằng harness tạo ra rất ít khác biệt về tỉ lệ giải đúng. B1 kiểm tra xem kết luận đó còn đúng không khi đổi benchmark, đổi đường gọi model, và kiểm soát việc model ghi nhớ lời giải. B1 chỉ giữ hai harness ở hai đầu thang độ phức tạp của bài gốc: Claude Code và mini-SWE-agent.

Cách định vị này có ba lợi ích. Thứ nhất, kết quả của B1 có giá trị dù theo hướng nào: nếu khớp với bài gốc, B1 củng cố một phát hiện mới; nếu không khớp, B1 chỉ ra điều kiện mà phát hiện đó không còn đúng. Thứ hai, B1 có sẵn một thiết kế đã được công bố để đối chiếu, nên ít phải tự biện minh cho từng lựa chọn. Thứ ba, ngành học máy đang thiếu các nghiên cứu lặp lại, nên đây là một đóng góp được ghi nhận.

## 2. Bài gốc làm gì và tìm thấy gì

| Khía cạnh | Liu & Han (2026) |
|---|---|
| Harness | Claude Code 2.1.259 đến 2.1.280, mini-SWE-agent 2.4.6, OpenCode 1.18.30 đến 1.18.31 |
| Model | 7 model, gồm DeepSeek-V4.1-Flash, Claude Opus 5.5, Qwen, GLM. Model ngoài Anthropic vào Claude Code qua một lớp tương thích. |
| Benchmark | SWE-bench Verified: 492 nhiệm vụ, chia thành hard45 và pool447 |
| Lặp lại | Phần lớn cấu hình chạy 1 hoặc 2 lần, một số chạy 3 lần |
| Mạng | Chặn hết, chỉ cho phép gọi model. Các lượt chạy có web ban đầu bị loại vì agent tải bản sửa thật trong 71% lượt của DeepSeek và Qwen. |
| Chỉ số | Tỉ lệ giải đúng, chênh lệch ghép cặp, tỉ lệ đổi kết quả (*flip rate*), độ trùng file được sửa (Jaccard), chi phí |

Ba phát hiện chính của bài gốc:

1. Không harness nào dẫn đầu ổn định qua các model. OpenCode kém 8 đến 9 điểm với một model nhưng dẫn 14 điểm với model khác.
2. Khi dữ liệu đủ để giới hạn chênh lệch giữa hai harness, giới hạn đó chỉ 2 đến 5 điểm.
3. Đổi harness làm đổi kết quả của khoảng 13% nhiệm vụ, bằng với việc chạy lại cùng harness. Đổi model làm đổi 26%.

## 3. Đối chiếu thiết kế

| Khía cạnh | Bài gốc | B1 | Loại |
|---|---|---|---|
| Claude Code | 2.1.259 đến 2.1.280 | 2.1.333 | Lặp lại, phiên bản mới hơn |
| mini-SWE-agent | 2.4.6 | 2.4.6 | Lặp lại, cùng phiên bản |
| OpenCode | 1.18.x | Không có | Bỏ, để giảm thời gian chạy và chi phí |
| DeepSeek-V4.1-Flash | API của nhà cung cấp | OpenRouter | Lặp lại, khác đường gọi |
| Model thứ hai | Claude Opus 5.5 (giao diện Anthropic gốc) | Claude Haiku 5.5 (OpenRouter) | Thay đổi |
| Benchmark | SWE-bench Verified (issue đến 2023) | SWE-bench-Live (issue năm 2025) | **Mở rộng**: ít nguy cơ bị ghi nhớ hơn |
| Số nhiệm vụ | 492 | 15, lấy mẫu phân tầng có seed | Nhỏ hơn nhiều |
| Lặp lại | 1 đến 3 | 3 cho mọi ô | Đồng đều hơn |
| Mạng | Chỉ cho phép gọi model | Chỉ cho phép OpenRouter qua proxy. Trên Kaggle, proxy chỉ được áp qua biến môi trường. | Lặp lại, yếu hơn trên Kaggle |
| Mốc không có repo | Không có | Có | **Mở rộng** |
| Phân loại thất bại | Một phần | Bộ nhãn cố định, hai người gán, có kappa | **Mở rộng** |
| Chất lượng patch | Không có | CORRECT / OVERFIT / PARTIAL | **Mở rộng** |

Vì chỉ còn hai harness, mọi so sánh `harness_swap` là so sánh giữa Claude Code và mini-SWE-agent. Hai harness này khác nhau nhiều nhất trong bài gốc, nên nếu đổi giữa chúng vẫn làm đổi ít kết quả, kết luận của bài gốc được củng cố mạnh hơn.

## 4. Câu hỏi nghiên cứu

- **RQ1 (lặp lại).** Trên SWE-bench-Live, đổi harness có làm đổi kết quả nhiều hơn chạy lại cùng harness không? Đổi model có làm đổi kết quả nhiều hơn đổi harness không?
- **RQ2 (lặp lại).** Có harness nào dẫn đầu với cả hai model không, hay thứ hạng thay đổi theo model?
- **RQ3 (mở rộng).** Một harness tối giản chỉ có lệnh bash (mini-SWE-agent) có giải đúng ít hơn một harness đầy đủ công cụ (Claude Code) không, và chênh lệch chi phí giữa hai harness là bao nhiêu?
- **RQ4 (mở rộng).** Bao nhiêu nhiệm vụ có thể giải mà không cần thấy repo, và kết luận của RQ1 đến RQ3 có thay đổi khi bỏ các nhiệm vụ đó không?
- **RQ5 (mở rộng).** Các harness khác nhau ở hành vi nào (chạy test, tái hiện lỗi, sửa đúng file), ở kiểu thất bại nào, và ở chất lượng patch ra sao?

## 5. Tiêu chí kết luận "lặp lại thành công"

Các tiêu chí sau được đặt trước khi có dữ liệu:

1. Với mỗi model, trung vị flip rate của `harness_swap` chênh không quá 5 điểm phần trăm so với trung vị flip rate của `rerun`.
2. Với mỗi harness, trung vị flip rate của `model_swap` lớn hơn trung vị flip rate của `harness_swap`.
3. Không harness nào có tỉ lệ giải đúng cao nhất với cả hai model, hoặc khoảng tin cậy 95% của mọi chênh lệch ghép cặp đều chứa 0.

Nếu cả ba tiêu chí đều đạt, phát hiện của bài gốc được coi là lặp lại thành công. Nếu chỉ một phần đạt, báo cáo nêu rõ tiêu chí nào không đạt và các khác biệt thiết kế ở mục 3 có thể giải thích điều đó.

## 6. Độ mạnh thống kê

Với 15 nhiệm vụ, một nhiệm vụ đổi kết quả làm tỉ lệ thay đổi 6,7 điểm. Giả sử khoảng 25% nhiệm vụ có kết quả khác nhau giữa hai harness, độ lệch chuẩn của chênh lệch theo nhiệm vụ vào khoảng 0,45. Sai số chuẩn khi đó khoảng 0,45 / √15 ≈ 0,12, nên khoảng tin cậy 95% rộng khoảng ±23 điểm. Mức chênh lệch nhỏ nhất phát hiện được với độ mạnh 80% vào khoảng 30 điểm. B1 vì vậy là một nghiên cứu thăm dò.

Hệ quả: B1 **không thể** xác nhận giới hạn 2 đến 5 điểm của bài gốc. B1 chỉ có thể (a) phát hiện chênh lệch lớn nếu có, và (b) kiểm tra tiêu chí dựa trên flip rate ở mục 5, vốn ít phụ thuộc vào số nhiệm vụ hơn, vì mỗi cặp lượt chạy cho một giá trị trên cả 15 nhiệm vụ. Báo cáo phải nêu giới hạn này.

## 7. Đóng góp dự kiến

1. Một lần lặp lại độc lập của Liu & Han trên một benchmark mới hơn và khó bị ghi nhớ hơn.
2. Một cách chạy toàn bộ thí nghiệm trên Kaggle miễn phí, không cần Docker, vẫn dùng trình chấm chính thức.
3. Ước lượng mức độ ghi nhớ của hai model trên SWE-bench-Live bằng mốc không có repo.
4. Mô tả các khác biệt hành vi và kiểu thất bại giữa harness, kèm độ đồng thuận giữa người và model chấm.
5. Toàn bộ mã, prompt, cấu hình và log để người khác chạy lại.

## 8. Cấu trúc báo cáo đề xuất

1. Giới thiệu: vì sao câu hỏi "harness hay model" quan trọng; các kết quả trái ngược nhau trong tài liệu (Liu & Han so với Zhang et al.).
2. Nghiên cứu liên quan: theo [RELATED_WORK.md](RELATED_WORK.md).
3. Phương pháp: đối chiếu thiết kế với bài gốc (mục 3), chọn nhiệm vụ, cô lập mạng, chỉ số, kế hoạch phân tích.
4. Kết quả: RQ1 và RQ2 (lặp lại), sau đó RQ3 đến RQ5 (mở rộng).
5. Thảo luận: kết quả lặp lại hay không, và vì sao.
6. Hạn chế: độ mạnh thống kê, chỉ có hai harness, phiên bản, nhà cung cấp trên OpenRouter, cô lập mạng yếu hơn trên Kaggle.
7. Kết luận.
