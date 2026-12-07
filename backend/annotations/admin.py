from django.contrib import admin

from .models import Annotation


@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):
    list_display = ("id", "dataset", "media", "kind", "label", "shape_type", "created_by")
    list_filter = ("kind", "shape_type", "status")
    search_fields = ("label", "transcription", "media__original_filename")
    readonly_fields = ("created_at", "updated_at")
