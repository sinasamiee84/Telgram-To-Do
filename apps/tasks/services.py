from django.db import transaction
from django.utils import timezone
from .models import Task, Category


def create_task(user, title: str, category_title: str | None = None, priority: str = Task.Priority.MEDIUM, deadline=None, description: str = "") -> Task:
    """
    ساخت یک تسک جدید برای کاربر.
    اگر دسته‌بندی وجود نداشت، خودکار ساخته می‌شود.
    """
    category = None
    if category_title:
        category_title = category_title.strip()
        # گرفتن یا ساختن دسته‌بندی مخصوص همین کاربر
        category, _ = Category.objects.get_or_create(
            user=user,
            title=category_title
        )

    task = Task.objects.create(
        user=user,
        category=category,
        title=title.strip(),
        description=description.strip(),
        priority=priority,
        deadline=deadline
    )
    return task


def get_user_pending_tasks(user):
    """
    لیست تسک‌های انجام‌نشده کاربر را برمی‌گرداند.
    """
    return (
        Task.objects
        .filter(user=user, is_done=False)
        .select_related("category")
        .order_by("deadline", "-created_at")
    )


def get_user_completed_tasks(user, limit: int = 10):
    """
    لیست تسک‌های انجام‌شده (اخیر) کاربر.
    """
    return (
        Task.objects
        .filter(user=user, is_done=True)
        .select_related("category")
        .order_by("-updated_at")[:limit]
    )


def mark_task_as_done(user, task_id: int) -> bool:
    """
    تغییر وضعیت یک تسک به انجام‌شده (فقط اگر مال خود این کاربر باشد).
    """
    updated_count = Task.objects.filter(
        id=task_id,
        user=user,
        is_done=False
    ).update(is_done=True, updated_at=timezone.now())

    return updated_count > 0


def delete_user_task(user, task_id: int) -> bool:
    """
    حذف تسک متعلق به کاربر.
    """
    deleted_count, _ = Task.objects.filter(
        id=task_id,
        user=user
    ).delete()

    return deleted_count > 0
