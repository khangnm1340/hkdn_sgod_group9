TEST CHỨC NĂNG BẰNG THUNDER CLIENT
Cài extension Thunder Client
Nhấn biểu tượng ⚡ ở thanh bên trái VS Code. Nếu không thấy, nhấn Ctrl+Shift+P, gõ Thunder Client, chọn lệnh mở giao diện.

Phần 1: Làm quen Thunder Client (có thể pass)
1.2 Các vùng chính
Thanh URL: ô phương thức (GET, POST, PATCH, DELETE) bên trái, ô URL bên phải.
Tab Query: tham số URL (không dùng trong bộ test này).
Tab Headers: header HTTP. Với POST và PATCH có body JSON, cần Content-Type: application/json.
Tab Auth: xác thực. Dùng Basic.
Tab Body: nội dung gửi đi. Chọn JSON cho POST và PATCH.
Khung phản hồi bên dưới: trạng thái (Status), kích thước, thời gian và nội dung trả về.

1.3 Thiết lập xác thực
Mỗi request cần:
Tab Auth.
Ô Type: chọn Basic.
Username: email tài khoản superuser.
Password: mật khẩu tài khoản đó.
Với request mới, tab Auth mặc định là No Auth. Phải cấu hình lại. Clone request sẽ giữ nguyên Auth.

1.4 Lưu request để dùng lại
Nhấn Save (hoặc Ctrl+S) để lưu request vào Collection bên trái.
Đặt tên theo test, ví dụ 1 - Draw rectangle, 2 - Resize.
Clone bằng chuột phải → Clone.

1.5 Quy tắc chung khi gửi
Nhấn Send để gửi.
Kiểm tra dòng Status trước khi đọc body.
Nếu Body bị trống khi có yêu cầu JSON, server trả 400 với lỗi version là bắt buộc. Đây là lỗi thường gặp nhất.

Phần 0: Chuẩn bị
0.1 Chạy server
Mở PowerShell tại thư mục backend và chạy:

powershell
python manage.py runserver

Đợi dòng Starting development server at http://127.0.0.1:8000/. Giữ cửa sổ này mở trong suốt quá trình test.

****************PHẦN CHÍNH****************************
Mở http://127.0.0.1:8000/admin/ và đăng nhập bằng tài khoản superuser.
Dataset: nhập tên, chọn Created by là tài khoản của bạn.
Image: chọn dataset, nhập width = 800 và height = 600.
Tạo Label đầu tiên: chọn dataset, tên text_region.
Label thứ hai (cho Test 4): cùng dataset, tên face.
Lấy ID từ URL sau khi lưu. Ví dụ /admin/datasets/image/5a3f.../change/ thì 5a3f... là ID. Ghi lại từng ID của label 1, label 2, image, annotation ở dâu đó để xíu còn testư

**Phần 2: Các test**

**Test 1: Vẽ rectangle (POST)**
Mục đích: kiểm tra việc tạo một box hình chữ nhật trên ảnh.
Cấu hình:

Method: POST
URL: http://127.0.0.1:8000/api/v1/images/<IMAGE_ID>/annotations/
Auth: Basic
Body → JSON:
{
  "label_id": "<LABEL_ID>",
  "shape": "rectangle",
  "points": [[10, 10], [200, 120]]
}

Kết quả đúng:
Status: 201 Created
Body có "shape": "rectangle", "version": 1, và một trường "id".
Copy giá trị "id" và lưu làm <ANNOTATION_ID> cho các test sau.
Giải thích: server kiểm tra rectangle có đúng 2 điểm (góc trên-trái và dưới-phải), tọa độ nằm trong ảnh 800×600, và góc trên-trái nằm trước góc dưới-phải.

**Test 1b: Vẽ polygon (POST)**
Mục đích: kiểm tra việc tạo một đa giác. Test này chưa được chạy qua Thunder Client, nên cần làm để đủ bốn tính năng.
Cấu hình: giống Test 1, chỉ đổi Body:
{
  "label_id": "<LABEL_ID>",
  "shape": "polygon",
  "points": [[10, 10], [100, 10], [100, 80], [10, 80]]
}

Kết quả đúng:
Status: 201 Created
"shape": "polygon", 4 điểm trong points, "version": 1.
Giải thích: polygon cần ít nhất 3 điểm và phải có diện tích khác 0. Nếu gửi 3 điểm thẳng hàng như [[0,0],[5,5],[10,10]], server trả 400 với thông báo "non-zero area".
Lưu ý: polygon không tạo được tương tự rectangle trong cùng một request. Các điểm được kiểm tra hoàn toàn theo shape gửi lên.

**Test 2: Resize (PATCH)**
Mục đích: thay đổi kích thước hoặc vị trí của box. Đây là thao tác chỉnh sửa tọa độ.
Cấu hình:
Method: PATCH
URL: http://127.0.0.1:8000/api/v1/annotations/<ANNOTATION_ID>/
Auth: Basic
Body → JSON:
{
  "version": 1,
  "points": [[10, 10], [300, 200]]
}

Kết quả đúng:
Status: 200 OK
"version": 2, points là [[10.0, 10.0], [300.0, 200.0]].
Giải thích: version là version bạn đã đọc trước đó (1). Vì khớp với version hiện tại trên server, yêu cầu được chấp nhận và version tăng lên 2. Đây là thao tác resize trong MVP.

**Test 3: Kiểm tra chống ghi đè bằng version cũ (PATCH)**
Mục đích: chứng minh server từ chối yêu cầu dựa trên dữ liệu cũ, để không ghi đè thay đổi của người khác.
Cấu hình:
Method: PATCH
URL: giống Test 2
Body: giữ nguyên như Test 2, tức "version": 1
Lúc này annotation đã ở version 2, nên version: 1 là dữ liệu cũ.

Kết quả đúng:
Status: 409 Conflict
Body:
{
  "error": {
    "code": "stale_version",
    "message": "This annotation was changed by someone else. Reload it before saving.",
    "details": {}
  }
}
Xác nhận dữ liệu không đổi: gửi GET tới cùng URL (xóa Body). Kết quả phải là 200 với "version": 2 và points không đổi.
Giải thích:
Version không tự cập nhật box về bản mới nhất. Server chỉ từ chối yêu cầu có version cũ.
Việc lấy bản mới nhất là trách nhiệm của client: GET lại để lấy version và tọa độ hiện tại, rồi áp dụng thay đổi và gửi lại.
Test này mô phỏng tình huống hai người cùng sửa một box. Người gửi sau bị từ chối thay vì ghi đè.

**Test 4: Đổi label (PATCH)**
Mục đích: thay đổi nhãn của một box mà không đổi hình dạng.
Cấu hình:
Method: PATCH
URL: giống Test 2
Body → JSON, dùng version hiện tại (2):
    {
  "version": 2,
  "label_id": "<LABEL2_ID>"
}

Kết quả đúng:
Status: 200 OK
"label_id" là <LABEL2_ID>, "version": 3.
points không đổi.
Xác nhận: GET tới cùng URL, kết quả phải có label_id mới và version là 3.
Giải thích:
Label phải thuộc cùng dataset với ảnh. Nếu chọn label của dataset khác, server trả 400 với "label_id" trong details.
Thao tác đổi label cũng tăng version, để những người khác đang giữ version cũ phải đọc lại.

**Test 5: Xóa (DELETE) và xác nhận (GET)**
Mục đích: xóa hẳn một box và kiểm tra nó không còn tồn tại

Bước 1: DELETE
Method: DELETE
URL: giống Test 2
Không có Body
Auth: Basic
Kết quả đúng: Status 204 No Content, không có nội dung

Bước 2: GET xác nhận
Method: GET
Cùng URL, không có Body
Kết quả đúng: Status 404 Not Found, body có "code": "not_found".

Giải thích:
DELETE xóa bản ghi khỏi database, không chỉ đánh dấu.
Hiện DELETE không yêu cầu version. Nghĩa là nếu một người đã resize, người khác vẫn có thể xóa box bằng dữ liệu cũ. Đây là một hạn chế của thiết kế MVP cần ghi nhận.

Phần 4: Bảng tổng kết
Test	Chức năng	    Method	    Kết quả đúng
1	    Vẽ rectangle	POST	    201, version 1
1b	    Vẽ polygon	    POST	    201, shape polygon
2	    Resize	        PATCH	    200, version 2
3	    Chống ghi đè	PATCH	    409 stale_version
4	    Đổi label	    PATCH	    200, version 3
5	    Xóa	DELETE      GET	        204, sau đó 404