from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.models import Group
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import User

# آن‌رجیستر کردن گروه پیش‌فرض و استفاده از تم Unfold
admin.site.unregister(Group)


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


@admin.register(User)
class UserAdmin(ModelAdmin):
    # فرم‌های سازگار با استایل Unfold
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm

    list_display = ["username", "email", "telegram_chat_id", "is_active", "is_staff"]
    list_filter = ["is_staff", "is_superuser", "is_active"]
    search_fields = ["username", "email", "telegram_chat_id"]
    ordering = ["-date_joined"]

    fieldsets = (
        ("اطلاعات ورود", {"fields": ("username", "password")}),
        ("اطلاعات فردی", {"fields": ("first_name", "last_name", "email")}),
        (
            "اتصال به ربات تلگرام",
            {
                "classes": ["tab"],
                "fields": ("telegram_chat_id",),
                "description": "شناسه Chat ID کاربری که ربات تلگرام به آن متصل است.",
            },
        ),
        (
            "دسترسی‌ها",
            {
                "classes": ["tab"],
                "fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions"),
            },
        ),
        ("تاریخ‌ها", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ["wide"],
                "fields": ("username", "telegram_chat_id", "password", "password_confirmation"),
            },
        ),
    )
