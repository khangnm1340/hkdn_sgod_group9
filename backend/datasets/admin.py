from django.contrib import admin
from .models import Dataset, Image

@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at")
    search_fields = ("name", "created_by__email")
    readonly_fields = ("created_at", "updated_at")

@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "dataset", "width", "height", "uploaded_by")
    search_fields = ("original_filename",)
    readonly_fields = ("created_at",)
