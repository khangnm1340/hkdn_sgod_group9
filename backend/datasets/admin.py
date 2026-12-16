from django.contrib import admin

from .models import GroundTruthImage, Image, Job, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at", "updated_at")
    search_fields = ("name", "description")
    readonly_fields = ("attributes",)


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("task", "seq", "job_type", "status", "is_validated", "quantity")
    list_filter = ("job_type", "status", "is_validated")


@admin.register(GroundTruthImage)
class GroundTruthImageAdmin(admin.ModelAdmin):
    list_display = ("job", "image", "created_at")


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