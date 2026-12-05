from django.contrib import admin

from django.contrib import admin

from .models import Dataset, Image


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at")


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):

    list_display = (
        "original_filename",
        "dataset",
        "task",
        "job",
        "ordinal",
        "width",
        "height",
    )

    list_filter = (
        "dataset",
        "task",
        "job",
    )

    search_fields = (
        "original_filename",
    )

    readonly_fields = (
        "dataset",
        "task",
        "job",
        "ordinal",
    )
