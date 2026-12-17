from django.contrib import admin


class OrganizationWorkAdmin(admin.ModelAdmin):
    """Keep organization work visible in admin and enforce edits through workflow APIs."""

    def organization_id(self, obj):
        return obj.task.organization_id

    def has_change_permission(self, request, obj=None):
        return (obj is None or not self.organization_id(obj)) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return (obj is None or not self.organization_id(obj)) and super().has_delete_permission(request, obj)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name in ("task", "job", "image", "last_image"):
            lookup = "organization__isnull" if db_field.name == "task" else "task__organization__isnull"
            kwargs["queryset"] = db_field.remote_field.model.objects.filter(**{lookup: True})
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
