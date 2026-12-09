from django.contrib import admin

from .models import Annotation


@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):
    list_display = ("id", "dataset", "image", "kind", "shape_type", "created_by")
    list_filter = ("kind", "shape_type")
    search_fields = ("transcription", "image__original_filename")
    readonly_fields = ("created_at", "updated_at")
