from django.contrib import admin

from organizations.admin import OrganizationWorkAdmin

from .models import Task, Job, Image


@admin.register(Task)
class TaskAdmin(OrganizationWorkAdmin):
    list_display = ("name", "created_by", "created_at", "updated_at")
    search_fields = ("name", "description")
    readonly_fields = ("attributes", "organization")

    def organization_id(self, obj):
        return obj.organization_id


@admin.register(Job)
class JobAdmin(OrganizationWorkAdmin):
    list_display = ("task", "seq", "status", "quantity")
    list_filter = ("status",)
    readonly_fields = ("assignee", "stage", "state")


@admin.register(Image)
class ImageAdmin(OrganizationWorkAdmin):
    readonly_fields = ("qc_status",)
    list_display = (
        "original_filename",
        "task",
        "order",
        "job"
    )

    search_fields = (
        "original_filename",
        "task__name"
    )