from django.contrib import admin

from .models import Task, Job, Image


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at", "updated_at")
    search_fields = ("name", "description")
    readonly_fields = ("attributes",)


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("task", "seq", "status", "quantity")
    list_filter = ("status",)


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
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