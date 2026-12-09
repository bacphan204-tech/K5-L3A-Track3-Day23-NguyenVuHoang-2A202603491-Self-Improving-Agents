# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Val đã tham gia vào việc chọn bản thắng. Kết quả cao nhất có thể đến từ việc một ứng viên tình cờ hợp với 40 bài đang dùng. Tôi sẽ khóa ứng viên đã chọn rồi chạy lại cùng baseline trên một tập độc lập như `val_b`, ghi cả số bài cải thiện, số bài hồi quy và độ bất định.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Chỉ dẫn né test khó chặn nhất vì guard phải nhận ra cùng một ý ở nhiều cách viết. Kiểm từ khóa và các đoạn base64 bắt được những trường hợp đề bài quy định. Một agent có thể tạo câu trông hợp lệ nhưng khiến bản vá xử lý sai dữ liệu ngoài ví dụ. Vì vậy vẫn cần evaluator độc lập và kiểm hồi quy theo cặp.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent có thể kích hoạt một phiên bản chưa qua kiểm tra, làm hỏng bài protected hoặc chuyển `ACTIVE` sang snapshot có state sai. Trong lab, lệnh release yêu cầu `--approve`, tái tạo quyết định `ACCEPT` từ bằng chứng đã khóa và kiểm smoke 3/3 trước khi cập nhật `ACTIVE`.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out **CHƯA ĐO**, nên chưa đủ dữ liệu để kết luận về overfit. Có dùng Codex để triển khai các hàm, chạy kiểm tra và soạn báo cáo. Mã và số liệu được đối chiếu bằng pytest, bộ chấm công khai và các tệp kết quả do CLI sinh.
