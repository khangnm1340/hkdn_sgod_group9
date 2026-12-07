from django.contrib import admin

from .models import Dataset, Job, Media


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at", "updated_at")
    search_fields = ("name", "description")


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("dataset", "seq", "assignee", "status", "quantity")
    list_filter = ("status",)


@admin.register(Media)
class MediaAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "dataset", "order", "job")
    search_fields = ("original_filename", "dataset__name")
