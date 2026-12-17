from django.contrib import admin

from organizations.admin import OrganizationWorkAdmin

from .models import Annotation


@admin.register(Annotation)
class AnnotationAdmin(OrganizationWorkAdmin):
    list_display = ("id", "task", "image", "kind", "shape_type", "created_by")
    list_filter = ("kind", "shape_type")
    search_fields = ("transcription", "image__original_filename")
    readonly_fields = ("created_at", "updated_at")
