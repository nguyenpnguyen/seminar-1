# Nghiên cứu liên quan

Tổng hợp ngày 2026-12-01. Các số liệu của nhóm 1 được đọc từ bản HTML trên arXiv. Một số chi tiết ở phần sau của bài được tóm tắt tự động, nên cần kiểm tra lại với bản PDF trước khi trích dẫn con số cụ thể.

## 1. Giữ model, đổi harness (sát đề tài nhất)

| Bài | Thiết kế | Kết quả chính | Liên hệ với B1 |
|---|---|---|---|
| Liu & Han (2026), *What Does a Harness Buy? Tokens, Mostly.* [arXiv:2610.04433](https://arxiv.org/abs/2610.04433) (v2, 11/2026) | Claude Code, mini-SWE-agent 2.4.6, OpenCode × 7 model (có DeepSeek-V4.1-Flash, Claude Opus 5.5) trên SWE-bench Verified (492 nhiệm vụ). Mạng bị chặn, chỉ cho phép gọi model. | Không harness nào dẫn đầu ổn định qua các model. Khi đo được, chênh lệch giữa hai harness chỉ 2 đến 5 điểm. Đổi harness làm đổi kết quả của khoảng 13% nhiệm vụ, bằng với chạy lại cùng harness; đổi model làm đổi 26%. OpenCode kém 8 đến 9 điểm với một model nhưng dẫn 14 điểm với model khác. Chi phí chênh từ dưới 10% đến 3 đến 4 lần. | Gần như trùng thiết kế: 3 trong 4 harness, cùng model DeepSeek. B1 nên định vị là **lặp lại và mở rộng** bài này. |
| Arjmandi (2026), *Harness or Model? Isolating the Harness Effect in Agentic Coding with a Contamination-Controlled Private Suite.* [arXiv:2609.11987](https://arxiv.org/abs/2609.11987) | Harness của nhà cung cấp (Claude Agent SDK, Codex SDK) so với một harness trung lập (deepagents) trên cùng model; 80 nhiệm vụ riêng tư; 2 lần lặp. | Chênh lệch không có ý nghĩa: −1,25 điểm cho Opus 4.8 (CI [−10,0; +7,5]) và +1,25 điểm cho GPT-5.5. 22 trong 81 lượt bị dừng vì hết giờ đã có patch đúng. Harness trung lập tốn gấp 1,2 đến 1,6 lần trên mỗi nhiệm vụ giải đúng. | Dùng bootstrap theo nhiệm vụ, giống B1. Gợi ý ghi nhận riêng các lượt hết giờ nhưng vẫn có patch đúng. |
| Zheng et al. (2026), *Claw-SWE-Bench.* [arXiv:2606.12344](https://arxiv.org/abs/2606.12344) | 7 harness đa năng × 3 model (có DeepSeek-V4.1-Flash) qua OpenRouter; 350 nhiệm vụ đa ngôn ngữ; 3 lần lặp. | Chênh lệch giữa harness tốt nhất và kém nhất lên tới 24,3 điểm với cùng model. Thứ hạng thay đổi theo model. Lớp chuyển patch thô chỉ đạt 19,3% so với 71,2% khi hoàn thiện, chủ yếu do patch không áp được. Không báo cáo khoảng tin cậy. | Cho thấy cách lấy patch ảnh hưởng mạnh đến kết quả. B1 lấy patch bằng `git diff` cho mọi harness. |
| Zhang et al. (2026), *Stop Comparing LLM Agents Without Disclosing the Harness.* [arXiv:2605.23950](https://arxiv.org/abs/2605.23950) | Bài quan điểm, kèm một thí nghiệm: 3 harness tự xây × 3 model, 100 nhiệm vụ SWE-bench Verified, 2 lần lặp. | Phương sai do harness lớn gấp 7,8 lần phương sai do model; 6 lần đảo thứ hạng trong 9 so sánh. Đề xuất công bố đầy đủ cấu hình harness. | Ủng hộ giả thuyết ngược với H3 của B1. Kết quả của B1 sẽ góp thêm bằng chứng cho một trong hai phía. |
| Ariño de la Rubia & Pafka (2026), *Identical Runs, Different Results.* [arXiv:2609.33812](https://arxiv.org/abs/2609.33812) | 6 harness (có Claude Code, OpenCode) trên một nhiệm vụ học máy, tới 52 lần lặp cho mỗi cặp. | Các lần chạy giống hệt nhau của một cặp dao động nhiều hơn khoảng cách giữa các cặp. Claude Code chỉ dùng cache cho 2% đến 11% đầu vào, so với 92% đến 98% của các harness khác, nên đắt hơn tới 23 lần. | Ủng hộ việc chạy lặp. Gợi ý ghi lại token cache khi so chi phí. |
| Kapoor et al. (2026), *Holistic Agent Leaderboard.* ICLR 2026. [arXiv:2510.11977](https://arxiv.org/abs/2510.11977) | 21.730 lượt chạy, 9 model, 9 benchmark, nhiều harness. | Harness ảnh hưởng mạnh đến cả độ chính xác và chi phí. Đọc log phát hiện agent tìm đáp án của benchmark trên HuggingFace. | Lý do để kiểm tra log tìm dấu hiệu tra cứu trên mạng. |
| Kapoor et al. (2025), *AI Agents That Matter.* TMLR. [arXiv:2407.01502](https://arxiv.org/abs/2407.01502) | Bài phương pháp. | Đánh giá agent phải kiểm soát chi phí và báo cáo đường Pareto giữa độ chính xác và chi phí. | Cơ sở cho chỉ số chi phí trên mỗi nhiệm vụ giải đúng và biểu đồ chi phí so với tỉ lệ. |

## 2. So sánh các công cụ và hệ thống

- Meng et al. (2024), *An Empirical Study on LLM-based Agents for Automated Bug Fixing.* [arXiv:2411.10213](https://arxiv.org/abs/2411.10213). So sánh 6 đến 7 hệ thống sửa lỗi trên SWE-bench, gồm độ chính xác khi định vị lỗi ở mức file và mức hàm, và khả năng tái hiện lỗi. Cơ sở cho chỉ số `loc_hit` và `repro_before_edit`.
- *Terminal-Bench.* [arXiv:2601.11868](https://arxiv.org/abs/2601.11868). Đánh giá Claude Code, Codex CLI, Gemini CLI và các agent mã nguồn mở trên nhiệm vụ dòng lệnh.
- *ABTest: Behavior-Driven Testing for AI Coding Agents.* [arXiv:2604.03362](https://arxiv.org/abs/2604.03362). Kiểm thử hành vi của Claude Code, Codex CLI và Gemini CLI với các model nhỏ, tìm ra 642 hành vi bất thường.

## 3. Benchmark và tính hợp lệ của phép đo

- Zhang et al. (2025), *SWE-bench Goes Live!* [arXiv:2505.23419](https://arxiv.org/abs/2505.23419). Bài gốc của SWE-bench-Live, bộ dữ liệu mà B1 dùng.
- Liang et al. (2025), *The SWE-Bench Illusion.* NeurIPS 2025. [arXiv:2506.12286](https://arxiv.org/abs/2506.12286). Model đoán đúng file cần sửa tới 76% chỉ từ mô tả issue trên SWE-bench Verified, nhưng chỉ 53% trên các repo ngoài SWE-bench. Cơ sở trực tiếp cho mốc `blind` của B1.
- Wang, Pradel & Liu (2026), *Are "Solved Issues" in SWE-bench Really Solved Correctly?* ICSE 2026. [arXiv:2503.15223](https://arxiv.org/abs/2503.15223). Trung bình 7,8% patch qua test nhưng sai, làm tỉ lệ giải đúng giảm 4,5 điểm. Cơ sở cho bước kiểm tra chất lượng patch (`judge.py resolved`).
- Aleithan et al. (2024), *SWE-Bench+.* [arXiv:2410.06992](https://arxiv.org/abs/2410.06992). Chỉ ra lời giải bị lộ trong issue và test yếu trong SWE-bench.

## 4. Trajectory và nguyên nhân thất bại

- Bouzenia & Pradel (2025), *Understanding Software Engineering Agents: A Study of Thought-Action-Result Trajectories.* ASE 2025. [arXiv:2506.18824](https://arxiv.org/abs/2506.18824). Phân tích 120 trajectory của 3 agent. Trajectory thất bại của agent dựa vào test thì dài và tốn token hơn.
- Liu et al. (2025), *An Empirical Study on Failures in Automated Issue Solving.* [arXiv:2509.13941](https://arxiv.org/abs/2509.13941). Bộ nhãn thất bại gồm 3 giai đoạn (định vị, sửa, lặp và kiểm tra), 9 nhóm và 25 nhóm con, lấy từ 150 lượt thất bại. Nên đối chiếu với bộ nhãn của `judge.py`.
- Majgaonkar et al. (2025), *Understanding Code Agent Behaviour.* [arXiv:2511.00197](https://arxiv.org/abs/2511.00197). Trajectory thất bại dài hơn và dao động nhiều hơn trajectory thành công.
- Chen et al. (2025). [arXiv:2503.12374](https://arxiv.org/abs/2503.12374). Phân tích gần 4.000 trajectory của 8 agent. Lỗi khi chạy Python trong lúc sửa đi kèm tỉ lệ giải đúng thấp hơn.
- Yang et al. (2024), *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering.* [arXiv:2405.15793](https://arxiv.org/abs/2405.15793). Chứng minh thiết kế giao diện giữa agent và máy tính, tức một phần của harness, ảnh hưởng đến kết quả.

## 5. Tác động lên lập trình viên thật

- METR (2025), *Measuring the Impact of Early-2025 AI on Experienced Open-Source Developer Productivity.* [arXiv:2507.09089](https://arxiv.org/abs/2507.09089). Thử nghiệm ngẫu nhiên có đối chứng với 16 lập trình viên và 246 nhiệm vụ: dùng AI làm thời gian hoàn thành tăng 19%, dù người tham gia tin rằng họ nhanh hơn 20%. Dùng để nói rõ rằng B1 đo agent tự động, không đo năng suất của người.

## Điểm mới của B1 so với các bài trên

1. **Aider** không có trong bài nào ở nhóm 1.
2. **SWE-bench-Live**: các bài nhóm 1 dùng SWE-bench Verified, Multilingual hoặc bộ riêng tư.
3. **Mốc không có repo** để phát hiện nhiệm vụ bị ghi nhớ: không bài nào ở nhóm 1 có.
4. **Phân loại thất bại có kiểm tra độ đồng thuận** giữa người và model chấm.
5. **Kiểm tra chất lượng patch** của các lượt giải đúng, theo cách của Wang et al.
6. **Mọi model đi qua cùng một lớp định tuyến (OpenRouter)**, kể cả khi chạy Claude Code.
