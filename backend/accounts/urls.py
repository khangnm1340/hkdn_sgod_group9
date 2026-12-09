from django.urls import path

from .views import (
    AdminUserDeleteView,
    AdminUserListView,
    AssignRoleView,
    AuthRulesView,
)

urlpatterns = [
    path("rules", AuthRulesView.as_view(), name="auth_rules"),
    path("assign-role", AssignRoleView.as_view(), name="auth_assign_role"),
    path("users", AdminUserListView.as_view(), name="auth_user_list"),
    path("users/<str:user_id>", AdminUserDeleteView.as_view(), name="auth_user_delete"),
]
