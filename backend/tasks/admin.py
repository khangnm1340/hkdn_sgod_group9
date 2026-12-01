from django.contrib import admin

from .models import Image, Job, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "status", "created_at")
    search_fields = ("name", "owner__email")
    list_filter = ("status",)


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
    list_display = ("filename", "task", "ordinal", "width", "height")
    search_fields = ("filename", "task__name")


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("id", "task", "assignee", "state", "created_at")
    list_filter = ("state",)
    filter_horizontal = ("images",)
