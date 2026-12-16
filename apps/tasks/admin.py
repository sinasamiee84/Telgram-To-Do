from django.contrib import admin
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import (
    ChoicesDropdownFilter,
    RelatedDropdownFilter,
)
from unfold.decorators import display
from django.db.models import Count

from .models import Category, Task


@admin.register(Category)
class CategoryAdmin(ModelAdmin):
    list_display = ["title", "user", "task_count"]
    search_fields = ["title", "user__username"]
    list_filter = [
        ("user", RelatedDropdownFilter),
    ]
    list_select_related = ["user"]
    ordering = ["title"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _task_count=Count("tasks")
        )

    @display(description="تعداد وظایف", ordering="_task_count")
    def task_count(self, obj):
        return obj._task_count


@admin.register(Task)
class TaskAdmin(ModelAdmin):
    list_display = [
        "title",
        "user",
        "category",
        "priority_label",
        "status_label",
        "deadline",
        "created_at",
    ]
    list_filter = [
        ("priority", ChoicesDropdownFilter),
        "is_done",
        ("category", RelatedDropdownFilter),
        ("user", RelatedDropdownFilter),
    ]
    search_fields = [
        "title",
        "description",
        "user__username",
        "category__title",
    ]
    list_select_related = ["user", "category"]
    list_per_page = 25
    date_hierarchy = "created_at"
    ordering = ["is_done", "deadline", "-created_at"]
    list_filter_submit = True
    actions = ["mark_as_done", "mark_as_undone"]

    @display(
        description="وضعیت",
        label={
            True: "success",
            False: "warning",
        },
    )
    def status_label(self, obj):
        return obj.is_done, "انجام‌شده" if obj.is_done else "در انتظار"

    @display(
        description="اولویت",
        label={
            Task.Priority.LOW: "info",
            Task.Priority.MEDIUM: "warning",
            Task.Priority.HIGH: "danger",
        },
    )
    def priority_label(self, obj):
        return obj.priority, obj.get_priority_display()

    @admin.action(description="علامت‌گذاری به‌عنوان انجام‌شده")
    def mark_as_done(self, request, queryset):
        queryset.update(is_done=True)

    @admin.action(description="برگرداندن به انجام‌نشده")
    def mark_as_undone(self, request, queryset):
        queryset.update(is_done=False)
