from django.contrib.auth import get_user_model

User = get_user_model()


def get_or_create_telegram_user(chat_id: int | str, telegram_username: str | None = None, first_name: str = ""):
    """
    بر اساس chat_id تلگرام کاربر را پیدا می‌کند یا کاربر جدید می‌سازد.
    """
    chat_id_str = str(chat_id)
    user = User.objects.filter(telegram_chat_id=chat_id_str).first()

    if user:
        return user, False

    # اگر کاربر جدید بود، یک نام کاربری یکتا براش می‌سازیم
    base_username = telegram_username or f"tg_{chat_id_str}"
    username = base_username

    counter = 1
    while User.objects.filter(username=username).exists():
        username = f"{base_username}_{counter}"
        counter += 1

    user = User.objects.create_user(
        username=username,
        first_name=first_name or "",
        telegram_chat_id=chat_id_str,
    )
    # پسورد غیرقابل استفاده می‌ذاریم چون فعلا لاگین عادی نداره
    user.set_unusable_password()
    user.save()

    return user, True
