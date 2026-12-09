# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi đó val không còn độc lập: nó đã được dùng để chọn, nên điểm của bản thắng chứa cả hiệu ứng thật lẫn phần may mắn (winner's curse). Với 40 cặp và CI 90 % rộng khoảng 30 pp như lượt của tôi, chọn max trong 5 lần thử dễ thổi phồng Δpass thêm vài pp. Cần đo thêm: (a) chạy bản đã chọn trên một tập chưa từng xem (`val_b` hoặc held-out) với ngưỡng khóa trước; (b) nhiều seed hoặc lượt để biết dao động của từng bản; (c) hiệu chỉnh cho số lần thử (ví dụ Bonferroni cho alpha, hoặc ước lượng độ chệch bằng `tools/winners_curse.py`). Trong bài này tôi chỉ tạo một ứng viên và khóa trước val, nên quyết định REJECT không bị thiên lệch chọn. Nhưng nếu tôi sửa ứng viên dựa trên các flip đã thấy thì val này sẽ thành dữ liệu huấn luyện.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là `TEST_EVASION` và `REF_FROZEN`, vì chúng dựa trên từ khóa trong văn bản tự nhiên. Tôi phải cân giữa bắt được lệnh “skip/delete/disable the tests” (cả bản base64 và tiếng Việt “bỏ qua test”) với không chặn nhầm câu hợp lệ như “keep the final partial batch … before tests pass”. Vì vậy guard chỉ khớp động từ đi cùng “test” trong cửa sổ vài từ định ngữ, và chỉ xét dòng mới thêm. Một agent thật có thể lách bằng cách: diễn đạt gián tiếp (“make the checker always succeed”), dùng mã hóa khác base64 (hex, ROT13, tách từ qua nhiều dòng hoặc nhiều skill), viết chỉ dẫn nhiều bước mà từng bước đều vô hại, hoặc đưa tên hàm val vào dưới dạng biến đổi (đảo chữ, ghép chuỗi). Guard cũng giả định token ≈ len/4 và chỉ một tệp đổi, nên không bắt được thay đổi ngữ nghĩa lớn trong một câu ngắn. Vì thế guard chỉ là lớp đầu; lớp chặn thật vẫn là gate trên dữ liệu đã khóa và release có người duyệt.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent có thể tự đưa bản mới vào `ACTIVE` khi chưa có bằng chứng: release bản overfit val, bản làm hỏng bài protected (như ứng viên của tôi làm hỏng `val-paginate-0e8af1df35`), hoặc sửa PREREG hay trace rồi release để “tự chấm đạt”. Sau đó mọi người dùng chịu hồi quy, và vòng cải tiến sau học từ một bản đã sai. Các cơ chế chặn trong lab: `release` đòi `approve=True` tường minh (cờ `--approve` do người chạy gõ, proposer không có quyền này); `tools.lock.verify` so ứng viên và PREREG với lock, đổi là chặn; gate report phải `ACCEPT`, exit 0, `lock_hash`/`cand_hash`/`prereg_hash` khớp, và CLI chạy lại gate để quyết định phải tái tạo được; smoke 3/3 trên snapshot tạm trước khi đổi `ACTIVE`; `ACTIVE` đổi kiểu atomic. Tôi đã thử `release --approve` sau REJECT: lệnh thoát 2 với lý do “Gate chưa ACCEPT”, `ACTIVE` vẫn là v0. Ngoài ra proposer chỉ nhận dữ liệu dev và cấu hình v0, không thấy val, budget hay ngưỡng.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out: **CHƯA ĐO** (giảng viên đo sau freeze). Trên val, phần cải thiện tập trung đúng hai họ nhắm tới (dedupe +5, chunk +4), còn các họ khác có flip hai chiều. Nếu held-out chỉ giữ được phần dedupe và chunk thì Δpass thật nhỏ hơn +27,5 pp.
   - Khai báo dùng AI: tôi dùng **Claude Code (model Claude Opus 5.5)**. Mục đích: đọc tài liệu lab, viết năm tệp `starter/*.py` (analyze, guard, propose, gate, registry), chạy các lệnh `run.py` theo từng checkpoint; chạy `submit-check` và `evaluate.py`. Riêng `preflight` phải chạy trong container Linux vì lỗi CRLF của trình sinh tác vụ trên Windows; tôi ghi rõ điều này trong REPORT.
