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
| Cấu hình khóa, ứng viên và cụm dev | _(điền)_ |
| Dự đoán, bảng ghép cặp và thống kê | _(điền)_ |
| Token, quyết định và rollback | _(điền)_ |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | _(điền)_ |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | _(điền)_ |
| Δpass và Δtoken: dự đoán so với đo thật | _(điền)_ |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | _(điền)_ |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | _(điền)_ |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | _(điền)_ |
| Bước tiếp theo và cách kiểm chứng | _(điền)_ |
