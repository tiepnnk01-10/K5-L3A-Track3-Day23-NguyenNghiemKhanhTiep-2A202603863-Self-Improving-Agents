# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` cho toàn bộ core (0 USD, không gọi mạng); model ghi trong trace là `qwen/qwen3-coder-30b-a3b-instruct`, seed 2311. Chạy bằng Python 3.12.13 trên Windows; riêng `preflight` chạy trong container `python:3.11-slim` (Python 3.11.18, offline) vì trình sinh tác vụ ghi CRLF trên Windows làm kiểm checksum tác vụ trượt |
| Lý do chọn ngưỡng trước val | Chốt trước khi có ứng viên (commit CP2). `min_net_gain` = 4: trên 40 cặp, b − c ≥ 4 tương ứng +10 pp, đủ rõ so với dao động vài bài giữa các lượt. `max_broken` = 2: chấp nhận tối đa 5 % bài bị làm hỏng để tăng ròng không che hồi quy. `max_protected_broken` = 0 và `max_critical` = 0 là cố định. `max_token_increase_pct` = 20: thêm 1–3 câu vào prompt chỉ nên tăng vài %, 20 % chặn kiểu “cải thiện” bằng nhồi context. `require_significance` = false (alpha 0,10): với 40 cặp, McNemar có lực thấp nên không dùng p làm ngưỡng cứng, nhưng vẫn báo p và CI 90 % |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên do `python run.py propose` tạo từ `submission/idea.json` (`used_example: false`, `edited_by_human: false`) |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 586bcb07fbe9f55b9ff6745c63132698e506ea4ec63ff754b91267de02a5dbd6 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 20 pp |
| Dự đoán Δtoken | 6 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 14 / 3 / 6 |
| Hồi quy protected | 1 |
| Δpass | 27,50 pp |
| McNemar exact p | 0,0127 |
| Khoảng tin cậy 90 % | 12,50 đến 42,50 pp |
| Δtoken | 26,08 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Ba câu, mỗi câu cho một cụm dev, chép yêu cầu từ `issue.md` của cụm đó. (1) Câu chunk: `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` đều qua suite visible nhưng evaluator trượt `edge_empty`; issue ghi “keep the final partial batch. Reject empty input and nonpositive size”, còn mã gốc dùng `range(0, len(items)-size+1, size)` nên bỏ lô cuối. (2) Câu dedupe: `dev-dedupe-0ca8583033`, `-8b4a15e2ea`, `-d3da4beb4a` trượt `edge_order`; issue ghi “Keep the first occurrence of each item in encounter order. Accept lists as items and support reversing the output. Drop the configured sentinel”, còn mã gốc dùng `sorted(set(items))`. (3) Câu moving average: `dev-moving-average-67f4d2b7bd`, `-e03ee8f35c`, `-fb26dc304b` trượt `edge_window`; issue ghi “Reject a nonpositive window and a window longer than the input, including empty input”, còn mã gốc dùng `range(len(items)-window)` nên thiếu cửa sổ cuối. Cả ba họ đều không có quy tắc nào trong prompt v0, trong khi năm họ có quy tắc thì đạt trên dev (trừ 2 bài round_money, dưới ngưỡng cụm 3) |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT**, gate thoát mã 1; chạy lại gate ra cùng JSON. Ba ngưỡng bị vi phạm: (a) `max_broken` = 2 nhưng c = 3; (b) `max_protected_broken` = 0 nhưng c_protected = 1 (`val-paginate-0e8af1df35`); (c) `max_token_increase_pct` = 20 nhưng Δtoken = +26,08 %. Các ngưỡng đạt: b − c = 11 ≥ `min_net_gain` 4, critical = 0 = `max_critical`. `require_significance` tắt; p = 0,0127 chỉ để báo cáo. Release bị chặn (`release --approve` thoát 2, “Gate chưa ACCEPT”), `ACTIVE` giữ v0 |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass: dự đoán +20 pp, đo được +27,5 pp (v0 20/40 → v1 31/40; CI 90 % [12,5; 42,5] pp), nên dự đoán thấp hơn thực tế 7,5 pp. Δtoken: dự đoán +6 %, đo được +26,08 % (466,55 → 588,23 token/tác vụ), lệch 20 điểm %. Nguyên nhân lệch token: tôi ước tính phần thêm so với toàn bộ ngữ cảnh mỗi tác vụ, nhưng ba câu thêm khoảng 470 ký tự (≈ 117 token theo len/4) được gửi lại ở mỗi lượt gọi, nên chiếm khoảng 1/4 lượng token mỗi tác vụ |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | b = 14, c = 3. **Đúng trọng tâm:** dedupe 0/5 → 5/5 (có 1 bài protected `val-dedupe-461eceb584`), chunk 0/5 → 4/5 (có protected `val-chunk-89d0ae5397`). **Không tác dụng:** moving_average 0/5 → 0/5, cả 5 bài vẫn trượt `edge_window`, nên câu thứ ba không giúp được gì. **Lan sang họ không nhắm tới:** +1 ở parse_ts, round_money, merge_config, paginate, normalize_name. **Ba bài c:** `val-paginate-0e8af1df35` (protected, v1 trượt `edge_bounds`), `val-merge-config-70676c0963` (trượt `edge_none`), `val-normalize-name-c8e7363539` (trượt `edge_unicode`). Đây đều là họ đã có quy tắc trong v0 và v0 làm đạt. Giả thuyết: câu chung “raise ValueError for empty input” mâu thuẫn với hợp đồng paginate (“empty input return an empty list”), và prompt dài hơn làm quy tắc cũ bị lấn át. Ở merge_config, normalize_name, paginate, mỗi họ có đúng một bài b và một bài c, nên trong các họ không nhắm tới, thay đổi trông giống dao động hơn là cải thiện thật |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Mỗi họ chỉ có 5 bài nên một flip đã là 20 % của họ. CI 90 % rộng 30 pp. Chỉ có một lượt mock với một seed, nên chưa đo được độ biến thiên giữa các lượt (tài liệu live cho thấy b dao động 2–4 với cùng ứng viên). Tôi chỉ thử một ứng viên và khóa trước val nên chưa có thiên lệch chọn trên val. Nhưng từ giờ, mọi ứng viên sửa theo kết quả val này sẽ bị winner’s curse, nên phải kiểm trên dữ liệu chưa xem. Các flip ±1 ở họ không nhắm tới cho thấy tác động phụ khó tách khỏi nhiễu với n = 40 |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO.** Giảng viên đo held-out sau freeze (FREEZE ghi `active` = v0, `candidate_hash` 586bcb07…) trên cả v0 và ứng viên đã khóa |
| Bước tiếp theo và cách kiểm chứng | Vì REJECT: (1) Trên một workspace mới tách từ commit CP2, tạo ứng viên **chỉ một câu** cho cụm dedupe (họ có +5 và 0 c), viết riêng theo phạm vi hàm dedupe và không dùng cụm chung kiểu “empty input”, để Δtoken khoảng +5 %. Khóa lại trước val với cùng PREREG. (2) Tách câu chunk thành một thí nghiệm riêng để biết tác động của từng câu. (3) Với moving_average, quay lại trace dev xem bản vá sai ở bước nào trước khi viết câu mới. (4) Vì đã xem val này, kiểm chứng ứng viên mới trên dữ liệu chưa dùng (`val_b` hoặc held-out) và chạy nhiều seed để ước lượng dao động, chỉ release khi c ≤ 2, c_protected = 0, Δtoken ≤ 20 % |
