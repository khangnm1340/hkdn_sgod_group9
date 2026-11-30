from django.contrib import admin

from .models import Job, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ['name', 'owner', 'created_at']
    search_fields = ['name', 'owner__email']
    readonly_fields = ['id', 'created_at', 'updated_at']


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ['id', 'task', 'assignee', 'status', 'created_at']
    list_filter = ['status']
    search_fields = ['task__name', 'assignee__email']
    readonly_fields = ['id', 'created_at', 'updated_at']
