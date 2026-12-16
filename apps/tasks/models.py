from django.conf import settings
from django.db import models


class Category(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="categories",
        verbose_name="کاربر",
    )
    title = models.CharField(
        max_length=100,
        verbose_name="عنوان",
    )

    class Meta:
        verbose_name = "دسته‌بندی"
        verbose_name_plural = "دسته‌بندی‌ها"
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "title"],
                name="unique_category_title_per_user",
            )
        ]

    def __str__(self):
        return self.title


class Task(models.Model):
    class Priority(models.TextChoices):
        LOW = "low", "کم"
        MEDIUM = "medium", "متوسط"
        HIGH = "high", "زیاد"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tasks",
        verbose_name="کاربر",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        related_name="tasks",
        null=True,
        blank=True,
        verbose_name="دسته‌بندی",
    )
    title = models.CharField(
        max_length=200,
        verbose_name="عنوان",
    )
    description = models.TextField(
        blank=True,
        verbose_name="توضیحات",
    )
    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.MEDIUM,
        verbose_name="اولویت",
    )
    deadline = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="مهلت انجام",
    )
    is_done = models.BooleanField(
        default=False,
        verbose_name="انجام شده",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="زمان ایجاد",
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name="آخرین ویرایش",
    )

    class Meta:
        verbose_name = "وظیفه"
        verbose_name_plural = "وظایف"
        ordering = ["is_done", "deadline", "-created_at"]
        indexes = [
            models.Index(fields=["user", "is_done"]),
            models.Index(fields=["user", "deadline"]),
        ]

    def __str__(self):
        return self.title
