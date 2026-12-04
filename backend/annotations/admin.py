
from django.contrib import admin

from .models import Annotation



@admin.register(Annotation)
class AnnotationAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "image",
        "kind",
        "shape",
        "transcription",
    )

    list_filter = (
        "shape",
        "kind",
    )

    search_fields = (
        "label__name",
        "transcription",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
