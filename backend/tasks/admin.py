from django.contrib import admin

from .models import Job, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "dataset",
        "owner",
        "status",
        "created_at",
    )

    search_fields = (
        "name",
        "owner__email",
    )

    list_filter = ("status",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "task",
        "assignee",
        "state",
        "created_at",
    )

    list_filter = ("state",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False