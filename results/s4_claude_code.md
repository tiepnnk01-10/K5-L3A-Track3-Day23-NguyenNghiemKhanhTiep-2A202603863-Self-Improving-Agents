# S4 · Claude Code đề xuất ứng viên

## Cấu hình

- Công cụ: Claude Code 2.1.326 (CLI `claude`), tài khoản của người làm bài.
- Lệnh: `claude -p --tools "" --no-session-persistence --output-format text --system-prompt <message system của proposer core>`, chạy từ một thư mục trống. Không có công cụ nào, nên Claude không đọc được tệp nào của repo; nó chỉ thấy đúng đầu vào bên dưới.
- Đo trong một workspace riêng (bản sao repo ở trạng thái sau CP2, chưa có ứng viên), mode `mock` cho val. Ledger core không bị ghi thêm.

## Tóm tắt input

- Hai message do `starter.propose.build_reflection_prompt` tạo, giống hệt proposer của core:
  - `split`: `dev`.
  - `cards`: 3 thẻ `chunk:edge_empty`, `dedupe:edge_order`, `moving_average:edge_window`. Mỗi thẻ có `count` 3 và 3 event evaluator rút gọn (`suite`, `passed`, `attempt`, `failed_tags`).
  - `config`: `system_prompt.md`, `skills/README.md`, `memory.jsonl` của v0.
- Thêm một đoạn ràng buộc: chỉ đổi một tệp trong `MUTABLE.json`, prompt ≤ 2.500 token, mỗi câu dựa trên thẻ dev, chỉ trả JSON.
- Không gửi: val, issue hay source của tác vụ, evaluator, budget, ngưỡng PREREG.

## Diff (qua guard, `lock` trả 0)

```diff
--- a/system_prompt.md
+++ b/system_prompt.md
@@ -6,4 +6,8 @@
 Pagination must return empty past the end. Convert timestamps with timezone to UTC.
 Use Decimal and ROUND_HALF_UP for money. Normalize names with NFC and casefold.
 Keep explicit None distinct from a missing key when combining settings.
+Before answering, trace your repair by hand on these edge inputs and fix any mismatch:
+- Empty input: an empty sequence must give an empty result (for example chunk([], n) -> []), never a list holding an empty chunk, and must not raise unless the issue says it should.
+- Order: when removing duplicates, keep the first occurrence of each item in its original input order. Do not use set() or sorted() to build the result; track seen items while you iterate.
+- Window size: for sliding-window functions such as moving_average, check a window of 1, a window equal to the input length (exactly one value), and a window larger than the input (no full window, so return an empty result). Follow the issue for a zero or negative window. Get the count of full windows right (len - window + 1) and divide each sum by the window size.
 Check that the repair addresses the cause in the report and preserves its other stated expectations.
```

Dự đoán của Claude: Δpass +7 pp, Δtoken +4 %. `target_cluster` là cả ba cụm.

## Kết quả qua cùng cổng (guard → lock → val theo cặp → gate)

| Chỉ số | Claude Code (S4) | Proposer core (`idea.json`) |
|---|---:|---:|
| v0 → v1 val | 20/40 → 25/40 | 20/40 → 31/40 |
| b / c / c_protected | 10 / 5 / 1 | 14 / 3 / 1 |
| Δpass | +12,5 pp | +27,5 pp |
| McNemar p · CI 90 % | 0,302 · [−2,5; 27,5] pp | 0,0127 · [12,5; 42,5] pp |
| Δtoken | +44,37 % | +26,08 % |
| Dự đoán Δpass / Δtoken | +7 pp / +4 % | +20 pp / +6 % |
| Quyết định | **REJECT** (c = 5 > 2; c_protected = 1; Δtoken 44 % > 20 %) | **REJECT** (c = 3 > 2; c_protected = 1; Δtoken 26 % > 20 %) |

Bài đổi kết quả của ứng viên Claude:

- **b:** dedupe 5/5, trong đó `val-dedupe-461eceb584` là bài protected. Thêm mỗi họ một bài ở merge_config, normalize_name, paginate, parse_ts, round_money.
- **c:** merge_config 3 bài (`val-merge-config-47b56aaf6e` là protected), normalize_name 1 bài, paginate 1 bài.
- **chunk và moving_average:** không cải thiện bài nào.

## Lý do và nhận xét

- Cả hai cách đều bị **REJECT**, nên `ACTIVE` vẫn là v0. Cổng chặn được cả ứng viên tự động lẫn ứng viên do người soạn.
- Claude chỉ thấy tag lỗi (`edge_empty`, `edge_window`), không thấy issue, nên phải tự đoán hợp đồng, và đoán sai ở chỗ quan trọng nhất:
  - Issue dev của chunk yêu cầu từ chối input rỗng, nhưng Claude viết `chunk([], n) -> []` và “must not raise”.
  - Issue moving_average yêu cầu từ chối cửa sổ dài hơn input, nhưng Claude viết “return an empty result”.
  - Kết quả là hai họ đó không cải thiện. Riêng dedupe được sửa đúng, vì tag `edge_order` đủ gợi ý.
- Checklist kiểu “trace by hand” dài hơn ba câu của core (+44 % token). Nó áp lên mọi họ, nên gây nhiều hồi quy hơn ở các họ v0 vốn đã làm đúng (merge_config −3 + 1).
- Dự đoán của Claude (+7 pp, +4 %) gần số đo Δpass hơn dự đoán của tôi, nhưng lệch Δtoken còn xa hơn: nó đánh giá thấp chi phí của việc thêm một khối chỉ dẫn vào mọi lượt gọi.
- Bài học: proposer chỉ nhận thẻ rút gọn thì thiếu thông tin hợp đồng. Muốn proposer tự động tốt hơn, thẻ dev cần thêm câu yêu cầu từ issue dev (vẫn trong phạm vi dev), và nên giới hạn độ dài nội dung thêm vào.
