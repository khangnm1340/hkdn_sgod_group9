package cvat.authz

# Mặc định cấm tất cả truy cập
default allow = false

# 1. Superuser có toàn quyền
allow {
    input.user.is_superuser == true
}

# 2. Staff/Admin có toàn quyền
allow {
    input.user.is_staff == true
}

# 3. Chủ sở hữu tài nguyên (Project / Task / Job) có toàn quyền
allow {
    input.user.id == input.resource.owner_id
}

# 4. Người được phân công (Assignee) có quyền xem dữ liệu
allow {
    input.action == "view"
    input.user.id == input.resource.assignee_id
}

# 5. Người được phân công (Assignee) có quyền cập nhật dữ liệu gán nhãn cho Job
allow {
    input.action == "update"
    input.resource.type == "job"
    input.user.id == input.resource.assignee_id
}
