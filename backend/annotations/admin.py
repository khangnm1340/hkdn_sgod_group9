from django.contrib import admin

from .models import Annotation, Label


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "task", "color", "created_at")
    search_fields = ("name", "task__name")
    list_filter = ("kind",)


@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):
    list_display = ("id", "image", "label", "shape_type", "created_by", "created_at")
    list_filter = ("shape_type", "label__kind")
    readonly_fields = ("created_at", "updated_at")
