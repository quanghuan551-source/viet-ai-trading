VIET AI TRADING — MULTI-TIMEFRAME BUILD (NO SSI)

Đã thêm:
- Nến M5, M15, H1, D1 (nguồn dự phòng Yahoo Finance .VN).
- MA20/MA50, RSI, MACD, nến cơ bản.
- Chấm điểm tổng hợp trọng số D1 40%, H1 30%, M15 20%, M5 10%.
- Quét lại mỗi 5 phút trên backend.
- Cảnh báo khi bộ lọc đa khung đạt điều kiện.
- Báo cáo cuối ngày dự kiến lúc 15:05 giờ Việt Nam.
- RSS tin tức: Stockbiz, Vietstock, VnEconomy.
- Giao diện iPhone: tổng quan, đa khung, tin tức, cảnh báo, báo cáo.

QUAN TRỌNG:
1) Yahoo Finance .VN là fallback không chính thức, có thể thiếu hoặc trễ dữ liệu, không đảm bảo intraday realtime; không dùng như feed được cấp phép hoặc để giao dịch thật.
2) Để nhận dữ liệu intraday đáng tin cậy, cần tài khoản API có quyền sử dụng từ nhà cung cấp. Vietstock DataFeed có API history hỗ trợ resolution 5,15,60,D và Streaming; cần đăng ký và được cấp ApiKey/ApiSecret/BASE_URL. Không phải SSI. Tài liệu: https://datafeed.vietstock.vn/Home/ApiDocumentation và https://datafeed.vietstock.vn/Streaming
3) Quét 5 phút là lịch chạy trên server, không có nghĩa giá realtime. Gói hosting free có thể ngủ, tác vụ bị gián đoạn, SQLite có thể mất dữ liệu khi redeploy.
4) Cần PostgreSQL/persistent disk và hosting luôn bật nếu vận hành nghiêm túc.
5) Đây là bộ lọc kỹ thuật dựa trên quy tắc, chưa phải AI học máy, không phân tích đầy đủ báo cáo tài chính/định giá, không gửi lệnh mua bán.
6) Cảnh báo trên trang chỉ thấy khi mở app; push/email/Telegram cần tích hợp dịch vụ thông báo riêng.
7) Kiểm tra giấy phép RSS và dữ liệu trước khi tái phân phối hoặc dùng thương mại.

TRIỂN KHAI TRÊN RENDER:
- Upload 4 tệp backend.py, requirements.txt, render.yaml, index.html lên repository GitHub (root).
- Render.com > New > Blueprint > kết nối repo > Apply.
- Mở URL Render, kiểm tra /api/health.
- Không commit API key/secret.
- Trước khi thay app cũ, sao lưu index.html cũ.
