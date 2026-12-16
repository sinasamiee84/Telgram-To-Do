from django.db.models import Count
from rest_framework import permissions, viewsets
from rest_framework.exceptions import NotAuthenticated

from .models import Category, Task
from .serializers import (
    CategoryDetailSerializer,
    CategoryListSerializer,
    CategoryWriteSerializer,
    TaskDetailSerializer,
    TaskListSerializer,
    TaskWriteSerializer,
)


class TelegramUserRequiredMixin:
    """
    برای استفاده، باید یک روش امن برای شناسایی کاربر تلگرام داشته باشیم.
    """

    def get_current_user(self):
        user = getattr(self.request, "user", None)

        if not user or not user.is_authenticated:
            raise NotAuthenticated(
                "کاربر احراز هویت نشده است."
            )

        if not getattr(user, "telegram_chat_id", None):
            raise NotAuthenticated(
                "برای این حساب شناسه تلگرام ثبت نشده است."
            )

        return user


class CategoryViewSet(TelegramUserRequiredMixin, viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.get_current_user()

        return (
            Category.objects
            .filter(user=user)
            .annotate(task_count=Count("tasks"))
            .order_by("title")
        )

    def get_serializer_class(self):
        if self.action == "list":
            return CategoryListSerializer

        if self.action == "retrieve":
            return CategoryDetailSerializer

        return CategoryWriteSerializer

    def perform_create(self, serializer):
        serializer.save(user=self.get_current_user())


class TaskViewSet(TelegramUserRequiredMixin, viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.get_current_user()

        return (
            Task.objects
            .filter(user=user)
            .select_related("category")
            .order_by("is_done", "deadline", "-created_at")
        )

    def get_serializer_class(self):
        if self.action == "list":
            return TaskListSerializer

        if self.action == "retrieve":
            return TaskDetailSerializer

        return TaskWriteSerializer

    def perform_create(self, serializer):
        serializer.save(user=self.get_current_user())
