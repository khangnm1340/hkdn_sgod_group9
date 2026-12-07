from django.contrib import admin

from .models import Dataset, DatasetMember, Job, Media


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at", "updated_at")
    search_fields = ("name", "description")


@admin.register(DatasetMember)
class DatasetMemberAdmin(admin.ModelAdmin):
    list_display = ("dataset", "user", "role", "added_at")
    list_filter = ("role",)
    search_fields = ("dataset__name", "user__email")


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("dataset", "seq", "assignee", "stage", "status", "quantity")
    list_filter = ("stage", "status")


@admin.register(Media)
class MediaAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "dataset", "order", "job", "review_status")
    list_filter = ("review_status",)
    search_fields = ("original_filename", "dataset__name")
