from django.contrib import admin

from .models import Annotation


@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):
    list_display = ("id", "task", "image", "job", "is_ground_truth", "kind", "shape_type", "created_by")
    list_filter = ("is_ground_truth", "kind", "shape_type")
    search_fields = ("transcription", "image__original_filename")
    readonly_fields = ("created_at", "updated_at")
