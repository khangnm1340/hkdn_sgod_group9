from django.contrib import admin
from .models import Annotation

@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):
    list_display = ("id", "image", "kind", "version", "created_by", "updated_at")
    list_filter = ("kind",)
    search_fields = ("id", "transcription", "image__original_filename")
    readonly_fields = ("created_at", "updated_at")
