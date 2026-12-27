# Dự phòng 4G qua iPhone và trợ lý Telegram

SBG3300 lấy Internet từ GW040-NS qua cổng WAN. Khi mất Internet khoảng 5 giây (rút cáp thì ngay lập tức), máy:

1. chuyển sang 4G của iPhone cắm ở cổng USB;
2. báo Telegram;
3. cho agent (AI) tìm nguyên nhân, và nhắn hỏi bạn qua Telegram khi cần người làm cùng;
4. chuyển về và báo lại khi GW040-NS có Internet.

Máy ping ba nơi qua đường mạng chính, và thử thêm một trang web nếu ping hỏng. Tất cả đều hỏng thì mới coi là mất Internet.

Bước 2 và 3 chỉ chạy khi đã điền cấu hình. Nếu iPhone chưa cắm, máy vẫn chờ và chuyển ngay khi có.

## iPhone

Cắm vào cổng USB, mở khoá, bấm **Tin cậy**, rồi bật **Điểm truy cập cá nhân**. iPhone phải tự bật mục này; router không bật thay được.

## Khi WAN gộp vào br-lan

Máy vẫn phát hiện mất mạng, báo Telegram và trợ lý vẫn chạy. Nhưng điện thoại, máy tính trong nhà lúc đó đi thẳng tới GW040-NS, không qua SBG3300, nên **4G chỉ cứu được bản thân SBG3300**. Muốn cả nhà dùng được 4G thì để WAN tách riêng và LAN khác dải với GW040-NS.

## Mạng LAN không được trùng

LAN của SBG3300 và của GW040-NS phải khác dải. Cả hai mặc định có thể là `192.168.1.x`; nếu trùng thì đổi một bên, ví dụ:

    uci set network.lan.ipaddr=192.168.10.1/24
    uci commit network && /etc/init.d/network restart

## Cài đặt

Mở LuCI → **Dịch vụ → 4G dự phòng & trợ lý**.

1. Tạo bot với @BotFather, điền token, bấm **Lưu & Áp dụng**. Nhắn cho bot một tin rồi bấm **Tìm chat ID** và điền số đó.
2. Muốn có trợ lý thì chọn AI ở thẻ **Trợ lý** (xem dưới).
3. Bấm **Khoá SSH** và thêm dòng hiện ra vào phần khoá SSH của GW040-NS. GW040-NS phải nhận SSH từ cổng nối với SBG3300.
4. Bấm **Lưu & Áp dụng**, rồi **Kiểm tra**: máy gửi một tin thử, thử API key và thử SSH.

Thời gian chờ trước khi chuyển sang 4G (mặc định 5 giây) và trước khi chuyển về (15 giây) chỉnh ở thẻ **Chung**.

Các khoá nằm trong `/etc/config/failover` trên router. Đừng đưa file đó cho ai. Bot không được dùng chung với chương trình khác cũng đọc tin (`getUpdates` hoặc webhook).

## Router khác trong nhà

Trợ lý quản được thêm các router chạy OpenWrt khác, ví dụ H196A. Ở thẻ **Thiết bị khác**, thêm mỗi máy một dòng `tên=địa chỉ` (như `H196A-1=192.168.1.20`), rồi thêm cùng khoá SSH ở trên vào máy đó. Nên đặt IP cố định cho chúng. Nút **Kiểm tra** thử luôn từng máy. Cũng có thể nhắn bot "tìm H196A rồi thêm vào"; nó tìm địa chỉ và xin phép trước khi thêm.

## Chọn AI

Thẻ **Trợ lý → Dùng AI của**:

- **Tự chọn**: mọi nơi có API kiểu OpenAI (`/chat/completions`) và hỗ trợ gọi công cụ, như Google Gemini, Groq, OpenRouter, hoặc Ollama chạy trên máy tính trong nhà. Chọn địa chỉ, điền tên model và API key. Các nơi này có gói miễn phí với giới hạn riêng; hết lượt thì agent báo lỗi 429. Model miễn phí hay quá tải, nên điền vài model cách nhau bằng dấu phẩy: cái trước hỏng thì dùng cái sau. Ollama không tốn tiền nhưng máy tính phải bật, và SBG3300 phải tới được nó.
- **Claude**: tính tiền theo lượt dùng.

Gói miễn phí có thể dùng nội dung bạn gửi để huấn luyện; xem điều khoản của nơi bạn chọn.

## Trợ lý

Có đủ Telegram và AI thì agent chạy thường trực. Nhắn cho bot để hỏi hoặc giao việc, lúc có mạng hay lúc mất mạng. Nhắn `/new` để bắt đầu cuộc trò chuyện mới. Bot chỉ nghe đúng `telegram_chat` đã điền.

Agent tự làm được, không cần hỏi:

- xem trạng thái và log của SBG3300, GW040-NS và các router đã khai báo, danh sách máy đang nối mạng, ping;
- khởi động lại cổng WAN của SBG3300 và GW040-NS;
- đọc trang web công khai, tìm trên Wikipedia và GitHub (dùng Claude thì tìm được khắp web);
- ghi nhớ điều bạn dặn (lưu ở `/etc/failover-notes`).

Nó không chỉ trông mạng: việc gì làm được bằng lệnh, script hay API của thiết bị trong nhà đều giao được. Những việc đó nó làm bằng lệnh shell quyền root trên một trong các máy đó. Trước mỗi lệnh, bot gửi nguyên lệnh đó và chỉ chạy khi bạn trả lời `ok`. Trả lời khác thì lệnh không chạy và agent đọc câu trả lời của bạn. Muốn bỏ bước duyệt thì tắt mục **Hỏi trước khi chạy lệnh**; khi đó agent có toàn quyền trên tất cả mà không hỏi.

Khi xử lý sự cố mà cần người (xem đèn, cắm lại dây, gọi nhà mạng), agent hỏi bạn và làm tiếp theo câu trả lời. Mục **Cho khởi động lại GW040-NS** cho phép nó tự làm việc đó, tối đa một lần mỗi sự cố.

Việc theo lịch cũng nhờ được, ví dụ "mỗi sáng 7 giờ báo tình trạng mạng". Agent đặt lịch bằng cron, nên lúc đặt sẽ có một lệnh cần duyệt.

Mỗi việc tối đa 30 lượt gọi API, tính vào tài khoản của khoá đã điền. Nội dung agent xem (log, địa chỉ IP, MAC) được gửi tới API. Xem nhật ký bằng `logread -e failover`.
