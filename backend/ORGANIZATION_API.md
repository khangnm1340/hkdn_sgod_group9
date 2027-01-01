# Organization và QC trong Label Space

Backend này phát triển từ ZIP `hkdn_sgod_group9-main (2).zip`. Tài khoản, session, Task cá nhân, định nghĩa thuộc tính, Annotation OCR/Face, ảnh, điều hướng theo Job, import và export tiếp tục dùng API của bản merge.

## Chạy local

Giải nén ZIP vào một thư mục riêng trong VS Code. Cấu hình `DATABASE_URL` trong file `.env` ở cùng cấp với `backend/`. Dùng một database PostgreSQL trống nếu chỉ muốn chạy thử. Backend dùng PostgreSQL cho các bản ghi, còn ảnh và ZIP dùng storage trên ổ đĩa hiện có.

Trong Terminal tích hợp của VS Code, từ thư mục `backend` với môi trường Python của dự án:

```powershell
python -m pip install -r requirements.txt
python manage.py migrate
python -m pytest -q
python manage.py runserver
```

Tài khoản PostgreSQL chạy pytest cần quyền tạo database test. Trong repo cũ, thư mục migration bị loại khỏi ZIP. Bản này bổ sung migration nền được sinh từ đúng model trong ZIP và migration Organization kế tiếp. Với database đã áp dụng cùng migration nền, `migrate` nâng cấp trực tiếp. Nếu database đang có bảng nhưng lịch sử migration khác, hãy dùng database thử riêng hoặc xác minh schema và lịch sử migration trên bản sao trước khi nâng cấp dữ liệu.

Mở [Swagger](http://127.0.0.1:8000/api/docs/). Đăng nhập bằng `POST /api/auth/login/` với tài khoản Label Space và dùng cùng hostname trong cả Swagger lẫn backend. Sau khi đăng nhập, tải lại trang Swagger để nhận CSRF token của phiên mới, rồi mới gửi các request tạo hoặc sửa dữ liệu. Để thử với người dùng khác, dùng cửa sổ trình duyệt riêng hoặc đăng xuất qua `POST /api/auth/logout/`, đăng nhập lại và tải lại Swagger.

## Quyền

| Thao tác | Owner | Supervisor | Worker |
|---|---|---|---|
| Sửa Organization, mời người, đổi role, xóa thành viên | Có | | |
| Tạo và quản lý Task/Job, xem tiến độ toàn Organization | Có | Có | |
| Phân công và chuyển giai đoạn | Có | Có | |
| Xem Job đang được giao | Có | Có | Có |
| Annotation hoặc Validation theo Job đang được giao | Có | Có | Có |
| Acceptance khi được giao | Có | Có | |
| Import/Export dữ liệu Organization | Có | Có | |

Worker xem được các ảnh, annotation và phản hồi QC trong Job hiện đang được giao. Người ngoài Organization không đọc được dữ liệu của Organization đó. Quản lý thành viên giữ lại ít nhất một Owner và yêu cầu phân công lại Job đang mở trước khi xóa thành viên. Lời mời dành cho một tài khoản Label Space đang hoạt động, xuất hiện trong inbox của tài khoản đó và hết hạn sau 7 ngày. Luồng này dùng thông báo trong ứng dụng.

## Kiểm tra tổ chức và phân công trong Swagger

Các endpoint trong bảng có tiền tố `/api/v1`.

| Thao tác | API và dữ liệu mẫu | Kết quả |
|---|---|---|
| Tạo Organization | `POST /organizations/` với `{"name":"Nhóm thử","description":"QC local"}` | `201`, có `id` và người tạo trở thành Owner |
| Xem, đổi tên, xóa Organization | `GET /organizations/`, `GET/PATCH/DELETE /organizations/{organization_id}/` | Xóa Organization trống trả `204` |
| Mời người tham gia | `POST /organizations/{organization_id}/invitations/` với `{"email":"worker@example.com","role":"worker"}` | `201`, lưu `id` lời mời |
| Nhận hoặc từ chối lời mời | Với tài khoản được mời, `GET /invitations/` rồi `POST /invitations/{invitation_id}/respond/` với `{"decision":"accept"}` hoặc `{"decision":"decline"}` | `200`, accept tạo Membership |
| Quản lý danh sách và lời mời | `GET /organizations/{organization_id}/members/`, `PATCH/DELETE /organizations/{organization_id}/members/{user_id}/`, hoặc `POST /organizations/{organization_id}/invitations/{invitation_id}/revoke/` | Owner đổi role hoặc thu hồi lời mời |
| Tạo Task | `POST /tasks/` với `{"name":"Test QC","organization_id":"<organization_id>","segment_size":10}` | `201`, lưu số ảnh mỗi Job (1–100). Lọc bằng `GET /tasks/?organization_id=<id>`. |
| Thêm ảnh vào Task trống | `POST /tasks/{task_id}/images/` với multipart `files`, hoặc `POST /tasks/{task_id}/dataset/import/?format=auto` với multipart `file` | Upload trực tiếp trả `201`. Import ZIP trả `202`, kiểm tra `GET /requests/{rq_id}/`. Nếu Task có `segment_size`, ảnh và Job được lưu cùng lúc. 95 ảnh với size 10 tạo 9 Job × 10 và 1 Job × 5. |
| Chia ảnh cho Task chưa đặt segment size | `POST /tasks/{task_id}/jobs/split/` với `{"images_per_job":10}` | `201`, danh sách Job thủ công theo thứ tự. |
| Chạy Auto-Label cấp Task | `POST /tasks/{task_id}/auto-label/` không cần body | `202` khi đưa ảnh đang chờ vào xử lý, `200` khi đã xử lý xong, `409` nếu chưa sẵn sàng. Job giữ nguyên ID và ảnh. |
| Tạo một Job qua API cũ | `POST /jobs/` với `{"task_id":"<task_id>","quantity":3,"assignee_id":2}` | `201`, Stage `annotation`, State `new` |
| Đổi người được giao | `POST /jobs/{job_id}/assign/` với `{"assignee_id":3}` | `200`. Chọn ID từ danh sách thành viên của chính Organization |
| Xem lịch sử | `GET /jobs/{job_id}/history/` | `assignments` ghi người giao, người nhận, Stage và thời điểm. `workflow` ghi các lần chuyển trạng thái |

Có thể bỏ `organization_id` khi tạo Task cá nhân. Task cũ tiếp tục dùng quy tắc người tạo. Job của Task cá nhân giữ API sửa `status` cũ. Job thuộc Organization đổi Stage/State qua workflow. Trình sửa ảnh tiếp tục lưu vị trí bằng PATCH Job với `last_image_id`.

## Kiểm tra một vòng QC

Dùng một Job có ít nhất hai ảnh, hai Worker A/B và một Supervisor. Dùng `GET /jobs/{job_id}/images/{ordinal}/` để lấy `image.id`, sau đó đọc hoặc ghi annotation qua `/images/{image_id}/annotations/` như trên bản merge.

1. **Worker A gán nhãn.** Save annotation, rồi gọi `POST /jobs/{job_id}/workflow/` với `{"action":"submit"}`. Có thể gọi `{"action":"start"}` khi bắt đầu.
2. **Supervisor chuyển QC.** Gửi `{"action":"to_validation","assignee_id":<ID Worker B>}` tới workflow. Thử ID của A trước để thấy `409`, kể cả khi A đã từng phụ trách Annotation rồi được thay bằng người khác.
3. **Worker B đánh giá từng ảnh.** Gửi `POST /jobs/{job_id}/images/{image_id}/qc/` với `{"decision":"accepted"}` cho ảnh đạt và `{"decision":"rejected","comment":"Box bị thiếu một phần chữ"}` cho ảnh lỗi. Có thể gửi thêm `annotation_id` của box trên chính ảnh đó. Reject thiếu comment trả `400`.
4. **Worker B nộp kết quả.** Gọi workflow `submit`. Khi mọi ảnh trong lượt QC đã có quyết định, Job chuyển sang `validation/rejected` nếu còn ảnh lỗi. Ảnh còn `pending` hoặc `resubmitted` sẽ chặn bước này.
5. **Supervisor trả Job.** Gửi `{"action":"return_to_annotation"}`. Backend tự giao lại cho người đã nộp lượt Annotation trước đó. Dùng `GET /jobs/{job_id}/qc/?status=rejected` để lọc ảnh lỗi và `GET /jobs/{job_id}/images/{image_id}/qc/` để đọc lịch sử. Thử sửa ảnh đã Accepted và kiểm tra API trả `403`.
6. **A sửa và gửi từng ảnh lỗi.** Khi đã sửa, gửi `{"decision":"resubmitted"}` tới QC của từng ảnh Rejected. Nộp Job với workflow `submit`. Supervisor lại gọi `to_validation` và giao cho B.
7. **B chỉ kiểm tra lại ảnh Resubmitted.** Dùng `GET /jobs/{job_id}/qc/?status=resubmitted`, đánh giá lại và gọi workflow `submit`. Nếu vẫn còn lỗi, lặp lại bước trả về và sửa cho riêng các ảnh bị Reject.
8. **Duyệt cuối.** Khi tất cả ảnh Accepted, Supervisor gọi `{"action":"to_acceptance","assignee_id":<ID Supervisor>}`, rồi `{"action":"accept"}`. Kỳ vọng cùng Job ID, `stage: acceptance`, `state: completed` và `status: completed`.

Job detail trả `qc_progress` theo bốn trạng thái `pending`, `accepted`, `rejected` và `resubmitted`. Với Job 100 ảnh và 90 ảnh đã Accepted, 90 ảnh đó giữ nguyên annotation qua mọi vòng sửa.

## Kiểm tra AI Label

1. Tạo Task Organization với `segment_size` rồi upload ảnh hoặc đợi import ZIP hoàn tất. Supervisor gọi `POST /tasks/{task_id}/auto-label/` sau khi ảnh đã được chia hết vào Job. Job thủ công phải chưa bắt đầu và ảnh chưa có annotation. Nếu đã giao người làm thì Job giữ người được giao.
2. Supervisor gọi `POST /jobs/{job_id}/assign/` để giao từng Job. Theo dõi `ai_progress` gồm `pending`, `correct`, `return` trong Job Detail. Worker bắt đầu sửa khi Job hết ảnh `pending`.
3. Nếu hơn 10% annotation của ảnh có confidence dưới 0,90, backend gắn `return` và để ảnh trống. Nếu tỷ lệ bằng hoặc dưới 10%, backend giữ annotation và gắn `correct`. Ảnh không có annotation từ AI được gắn `return`.
4. Dùng `GET /jobs/{job_id}/images/{ordinal}/?prioritize_tag=return` để đưa nhóm Return lên đầu, hoặc chọn `correct` để xem nhóm Correct trước. Dùng cùng query khi bấm ảnh trước, ảnh sau hoặc jump. Khi đổi tag ưu tiên, bắt đầu từ `ordinal=0`.
5. Worker giữ hoặc sửa ảnh Correct, đánh nhãn ảnh Return rồi gửi `{"action":"done"}` qua `POST /jobs/{job_id}/workflow/`. Nếu ảnh Return thực sự không có đối tượng, thêm ID vào `empty_image_ids` trong lần Done để xác nhận đã kiểm tra ảnh trống. Job chuyển thẳng sang `completed` và không có Validation hay Acceptance.

### Nối phần AI của nhóm

Mặc định `AI_LABEL_PROVIDER=datasets.nuclio_provider.predict`. Backend gọi Nuclio cho mọi ảnh của Task qua `predict(image_bytes, *, image_id, job_id, task_id)`. Nếu Task chỉ khai báo attribute `face` thì dùng `yolov8n-face`. Nếu chỉ khai báo `ocr` thì dùng `paddleocr-vietocr`. Task không giới hạn kind thì chạy cả hai model. Hàm trả về danh sách dict theo định dạng ghi annotation hiện có, mỗi dict có thêm `confidence` từ 0 đến 1. Ví dụ `[{"kind":"face","bbox":[10,20,40,50],"confidence":0.97}]`. Danh sách `[]` có nghĩa là AI đã xử lý ảnh và không phát hiện đối tượng. Khi xử lý thất bại, hàm cần báo lỗi để ảnh tiếp tục ở trạng thái chờ.

Có thể đổi provider trong `.env`. Nếu để trống `AI_LABEL_PROVIDER`, Auto-Label trả `409`. Task vẫn dùng được theo luồng thủ công. Sau khi cấu hình provider, gọi API Auto-Label để kích hoạt hoặc thử lại ảnh đang chờ. Với Task đã chuyển sang AI, cũng có thể dùng `python manage.py run_ai_label <task_id>`. Cả hai cách thử lại chỉ xử lý ảnh chưa có tag.

## Import và Export

Các endpoint ZIP và annotation import/export của bản merge vẫn dùng định dạng, thuộc tính và luồng `rq_id` như trước. Owner/Supervisor của đúng Organization thực hiện import hoặc export theo phạm vi Task/Job. Worker truy cập ảnh của Job qua API editor và được export Job đang được giao. Nếu một lần import annotation đụng vào ảnh bị khóa, toàn bộ thao tác trả `409` trước khi ghi dữ liệu. Đặc biệt, chế độ `replace` áp dụng cho toàn bộ phạm vi đã chọn.

Import ZIP ghi cảnh báo và bỏ qua ảnh hỏng hoặc tệp thừa. Nếu sau khi lọc không còn ảnh JPG/PNG hợp lệ, import báo `no_images`. Chọn sai định dạng annotation vẫn báo `wrong_format`.

## Dữ liệu mới

| Model | Dữ liệu |
|---|---|
| `Organization` | UUID, tên, mô tả, thời điểm tạo |
| `Membership` | Organization, User, Role. Duy nhất theo cặp Organization/User |
| `Invitation` | Organization, tài khoản nhận, email, role, người mời, trạng thái, thời hạn |
| `Task` | Thêm khóa ngoại Organization, có thể để trống cho Task cá nhân |
| `Job` | Thêm assignee, stage, state |
| `JobAssignment` và `JobWorkflowEvent` | Lịch sử giao việc và các lần đổi giai đoạn/trạng thái |
| `Image` và `ImageQCEvent` | Trạng thái QC hiện tại, lịch sử đánh giá, comment và UUID annotation tùy chọn |
