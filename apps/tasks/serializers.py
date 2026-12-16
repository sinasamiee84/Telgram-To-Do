from rest_framework import serializers

from .models import Category, Task


class CategoryListSerializer(serializers.ModelSerializer):
    task_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "title", "task_count"]


class CategoryDetailSerializer(serializers.ModelSerializer):
    task_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "title", "task_count"]


class CategoryWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "title"]
        read_only_fields = ["id"]


class TaskListSerializer(serializers.ModelSerializer):
    category_title = serializers.CharField(
        source="category.title",
        read_only=True,
        default=None,
    )
    priority_display = serializers.CharField(
        source="get_priority_display",
        read_only=True,
    )

    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "category",
            "category_title",
            "priority",
            "priority_display",
            "deadline",
            "is_done",
            "created_at",
        ]


class TaskDetailSerializer(serializers.ModelSerializer):
    category_title = serializers.CharField(
        source="category.title",
        read_only=True,
        default=None,
    )
    priority_display = serializers.CharField(
        source="get_priority_display",
        read_only=True,
    )

    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "description",
            "category",
            "category_title",
            "priority",
            "priority_display",
            "deadline",
            "is_done",
            "created_at",
            "updated_at",
        ]


class TaskWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "description",
            "category",
            "priority",
            "deadline",
            "is_done",
        ]
        read_only_fields = ["id"]

    def validate_category(self, category):
        """اجازه نمی‌دهد تسک به دسته‌بندی کاربر دیگری وصل شود."""
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if category and user and category.user_id != user.id:
            raise serializers.ValidationError(
                "این دسته‌بندی متعلق به حساب شما نیست."
            )

        return category
