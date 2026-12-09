# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` offline, với nhãn model `qwen/qwen3-coder-30b-a3b-instruct`. Chạy trên WSL Ubuntu với Python 3.12.16. |
| Lý do chọn ngưỡng trước val | Trên 40 cặp, tôi chọn mức tăng ròng ít nhất 4 bài (+10 điểm phần trăm) để một vài cải thiện lẻ không đủ qua gate. Chấp nhận tối đa 2 hồi quy thông thường, 0 hồi quy protected và 0 lỗi nghiêm trọng. Trần token là +20% để giữ prompt gọn, còn smoke phải đạt 3/3. Tôi sẽ báo p và khoảng tin cậy để thấy độ bất định, với quyết định dựa trên các ngưỡng đã khóa thay vì bắt buộc ý nghĩa thống kê. |
| Có dùng ứng viên mẫu hoặc sửa tay không | `v1` được sinh từ `submission/idea.json` và khóa nguyên bản. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | b8875db13e202f1d5741b2fd3078f30f8aef74b507e75ed88f6bfc4834483843 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10 pp |
| Dự đoán Δtoken | 8 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 19 / 9 / 1 / 11 |
| Hồi quy protected | 0 |
| Δpass | 20,00 pp |
| McNemar exact p | 0,0215 |
| Khoảng tin cậy 90 % | 10,00 đến 32,50 pp |
| Δtoken | 9,82 % |
| Quyết định | ACCEPT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu đầu dựa trên `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0` và `dev-chunk-f227677edf`. Cả ba qua test công khai nhưng trượt `edge_empty`, còn `issue.md` yêu cầu từ chối đầu vào rỗng và kích thước không dương. Câu thứ hai giữ hành vi đã đúng trong ba test công khai. Với `[3, 1, 4]` và kích thước `2`, lô cuối `[4]` vẫn phải có trong kết quả. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | `ACCEPT` (mã 0). Tăng ròng 8 bài, vượt ngưỡng 4. Có 1 hồi quy, dưới trần 2, và có 0 hồi quy protected, 0 lỗi nghiêm trọng. Mức tăng token 9,82% nằm dưới trần 20%. McNemar p = 0,0215 và khoảng tin cậy ghép cặp 90% từ 10,0 đến 32,5 điểm phần trăm. PREREG báo p để tham khảo và quyết định theo các ngưỡng đã khóa. |
| Δpass và Δtoken: dự đoán so với đo thật | Tôi dự đoán tăng 10 điểm phần trăm vì thay đổi chỉ nhắm vào một trong ba cụm dev, và dự trù +8% token cho hai câu thêm vào prompt. Thực tế, `v0` đạt 20/40 và `v1` đạt 28/40, chênh 20 điểm phần trăm. Token tăng 9,82%, cao hơn dự đoán khoảng 1,82 điểm phần trăm. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 5 bài `chunk` chuyển sang đạt, trong đó `val-chunk-89d0ae5397` là protected. Bốn bài cải thiện còn lại thuộc `merge_config`, `normalize_name`, `parse_ts` và `round_money`, mỗi nhóm một bài. Riêng `val-merge-config-49cb7a0c98` chuyển từ đạt sang trượt ở `edge_none`. Đây là hồi quy ngoài nhóm mà hai câu mới nhắm đến. Với một lượt mock, các cải thiện ngoài nhóm `chunk` cần được kiểm lại trước khi quy cho thay đổi trong prompt. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Val chỉ có 40 cặp tác vụ tạo sẵn. Một bài đổi kết quả đã làm tỷ lệ chênh 2,5 điểm phần trăm. Việc thử thêm nhiều ứng viên rồi chọn bản cao điểm nhất trên cùng tập sẽ làm kết quả lạc quan hơn khả năng tổng quát hóa. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO**. Cần chạy cả `v0` và ứng viên đã khóa trên cùng tập held-out sau freeze để so mức tăng và các hồi quy với val. |
| Bước tiếp theo và cách kiểm chứng | Ở vòng tiếp theo, kiểm lại hồi quy `edge_none` trên dữ liệu dev mới, chú ý phân biệt khóa vắng mặt với giá trị `None`. Đo lại trên một tập khác và giữ ngưỡng protected bằng 0. Nếu ứng viên mới bị `REJECT`, giữ bản đang hoạt động và dùng các hồi quy từ lượt đo để đặt giả thuyết cho vòng sau. |

Release cục bộ đạt smoke 3/3. Diễn tập sau đó đưa `ACTIVE` về `v0`, khớp lại checksum state và memory. Snapshot không tương thích bị chặn trước khi đổi phiên bản đang hoạt động.

Tôi chạy lại 20 bài dev và cả hai nhánh val từ cache đã xuất trên một bản sao. Cả 100 kết quả đều khớp về đạt/trượt, nhãn lỗi và cờ lỗi nghiêm trọng. Lượt replay dùng 0 token và gate vẫn trả `ACCEPT`.
