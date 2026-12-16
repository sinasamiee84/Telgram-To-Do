import html
import logging
import re
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from telebot import TeleBot, types

from apps.accounts.models import User
from apps.tasks.models import Category, Task


logger = logging.getLogger(__name__)
bot = TeleBot(settings.TELEGRAM_BOT_TOKEN)

TAG_RE = re.compile(r"(?<!\S)#([^\s#]+)")
PRIORITY_RE = re.compile(r"(?<!\S)!(فوری|مهم|کم|پایین)(?=\s|$)")
DEADLINE_MARKER_RE = re.compile(r"(?<!\S)@(?=[0-9])")
DEADLINE_RE = re.compile(
    r"(?<!\S)@([0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"[ \t]+([0-9]{2}:[0-9]{2})(?=\s|$)"
)
DIGIT_MAP = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

PRIORITY_LABELS = {
    Task.Priority.LOW: "🟢 کم",
    Task.Priority.MEDIUM: "🟡 متوسط",
    Task.Priority.HIGH: "🔴 فوری",
}


def setup_bot_commands():
    commands = [
        types.BotCommand("start", "شروع و راهنمای ربات"),
        types.BotCommand("list", "نمایش کارهای انجام‌نشده"),
        types.BotCommand("categories", "نمایش دسته‌بندی‌ها"),
        types.BotCommand("help", "راهنمای دسته‌بندی، اولویت و ددلاین"),
    ]
    try:
        bot.set_my_commands(commands)
    except Exception:
        logger.exception("Could not register Telegram commands")


def get_user_by_chat_id(chat_id):
    # کاربران قبلی همچنان با همان telegram_chat_id پیدا می‌شوند.
    user, _ = User.objects.get_or_create(
        telegram_chat_id=str(chat_id),
        defaults={"username": f"tg_{chat_id}"},
    )
    return user


def format_task_card(task):
    status = "✅" if task.is_done else "⏳"
    priority = PRIORITY_LABELS.get(task.priority, "⚪ نامشخص")
    category = (
        html.escape(task.category.title)
        if task.category_id
        else "بدون دسته‌بندی"
    )

    if task.deadline:
        deadline = task.deadline
        if timezone.is_aware(deadline):
            deadline = timezone.localtime(deadline)
        deadline_text = f"⏰ ددلاین: {deadline:%Y-%m-%d %H:%M}"
    else:
        deadline_text = "⏰ بدون ددلاین"

    lines = [
        f"{status} <b>{html.escape(task.title)}</b>",
        f"├ 📁 {category}",
        f"├ 🎯 اولویت: {priority}",
        f"└ {deadline_text}",
    ]

    if task.description:
        # توضیحات طولانیِ ثبت‌شده از ادمین/API فقط در پیش‌نمایش کوتاه می‌شوند.
        description = task.description
        if len(description) > 700:
            description = description[:700] + "…"
        lines.append(f"📝 <i>{html.escape(description)}</i>")

    return "\n".join(lines)


def parse_task_text(raw_text):
    text = raw_text.strip()
    deadline = None

    # ارقام فارسی و عربی فقط برای خواندن ددلاین تبدیل می‌شوند.
    # طول رشته عوض نمی‌شود؛ بنابراین عنوان از متن اصلی برداشته می‌شود.
    normalized = text.translate(DIGIT_MAP)
    markers = list(DEADLINE_MARKER_RE.finditer(normalized))

    if markers:
        match = DEADLINE_RE.search(normalized)
        if len(markers) != 1 or not match or match.start() != markers[0].start():
            raise ValueError(
                "ددلاین رو این‌طوری بنویس: @2026-12-20 18:30 "
                "(تاریخ میلادی، ساعت ۲۴ساعته)."
            )

        try:
            deadline = datetime.strptime(
                f"{match.group(1)} {match.group(2)}",
                "%Y-%m-%d %H:%M",
            )
        except ValueError:
            raise ValueError("تاریخ یا ساعت ددلاین معتبر نیست.") from None

        if settings.USE_TZ:
            deadline = timezone.make_aware(
                deadline, timezone.get_current_timezone()
            )

        text = text[:match.start()] + " " + text[match.end():]

    tags = TAG_RE.findall(text)
    if len(tags) > 1:
        raise ValueError("برای هر کار فقط یک دسته‌بندی با # بنویس.")

    category_title = tags[0] if tags else None
    if category_title and len(category_title) > 100:
        raise ValueError("عنوان دسته‌بندی نباید بیشتر از ۱۰۰ کاراکتر باشه.")
    text = TAG_RE.sub(" ", text)

    priority_words = PRIORITY_RE.findall(text)
    if any(word in {"فوری", "مهم"} for word in priority_words):
        priority = Task.Priority.HIGH
    elif any(word in {"کم", "پایین"} for word in priority_words):
        priority = Task.Priority.LOW
    else:
        priority = Task.Priority.MEDIUM
    text = PRIORITY_RE.sub(" ", text)

    title = " ".join(text.split())
    if not title:
        raise ValueError("قبل از دسته‌بندی یا ددلاین، عنوان کار رو هم بنویس.")
    if len(title) > 200:
        raise ValueError("عنوان کار نباید بیشتر از ۲۰۰ کاراکتر باشه.")

    return title, category_title, priority, deadline


@bot.message_handler(commands=["start"], chat_types=["private"])
def send_welcome(message):
    first_name = html.escape(message.from_user.first_name or "کاربر")
    bot.reply_to(
        message,
        f"سلام <b>{first_name}</b>، خوش اومدی 🌿\n\n"
        "برای ثبت کار، فقط متنش رو بفرست.\n\n"
        "📋 /list — کارهای انجام‌نشده\n"
        "📂 /categories — دسته‌بندی‌ها\n"
        "ℹ️ /help — راهنمای ثبت کار",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["help"], chat_types=["private"])
def send_help(message):
    bot.reply_to(
        message,
        "💡 <b>راهنمای ثبت کار</b>\n\n"
        "۱. ساده: <code>خرید قطعه الکترونیکی</code>\n"
        "۲. با دسته‌بندی: <code>خرید قطعه #پروژه</code>\n"
        "۳. با اولویت: <code>خرید قطعه #پروژه !فوری</code>\n"
        "۴. با ددلاین: <code>خرید قطعه #پروژه !فوری "
        "@2026-12-20 18:30</code>\n\n"
        "دسته‌بندی جدید خودکار ساخته می‌شه. "
        "برای اولویت کم از <code>!کم</code> استفاده کن.\n"
        "تاریخ ددلاین میلادیه، ساعت ۲۴ساعته‌ست "
        "و ارقام فارسی هم پذیرفته می‌شن.",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["categories"], chat_types=["private"])
def list_categories(message):
    try:
        user = get_user_by_chat_id(message.chat.id)
        categories = list(
            Category.objects.filter(user=user)
            .annotate(
                active_count=Count(
                    "tasks",
                    filter=Q(tasks__user=user, tasks__is_done=False),
                )
            )
            .order_by("title")
        )

        if not categories:
            bot.reply_to(
                message,
                "هنوز دسته‌بندی نداری. مثلاً بنویس: تمرین پایتون #درس",
            )
            return

        # دسته‌بندی‌ها در چند پیام فرستاده می‌شوند تا پیام بیش‌ازحد بلند نشود.
        heading = "📂 <b>دسته‌بندی‌های شما:</b>\n\n"
        for offset in range(0, len(categories), 20):
            batch = categories[offset:offset + 20]
            lines = [
                f"• <b>{html.escape(cat.title)}</b> "
                f"(کارهای فعال: {cat.active_count})"
                for cat in batch
            ]
            bot.send_message(
                message.chat.id,
                heading + "\n".join(lines),
                parse_mode="HTML",
            )
    except Exception:
        logger.exception("Could not list categories")
        bot.reply_to(message, "خطایی در دریافت دسته‌بندی‌ها رخ داد.")


@bot.message_handler(commands=["list"], chat_types=["private"])
def list_tasks(message):
    try:
        user = get_user_by_chat_id(message.chat.id)
        tasks = list(
            Task.objects.filter(user=user, is_done=False)
            .select_related("category")
            .order_by("-created_at")
        )

        if not tasks:
            bot.reply_to(message, "🎉 هیچ کار انجام‌نشده‌ای نداری!")
            return

        bot.send_message(
            message.chat.id,
            f"📋 <b>کارهای در انتظار ({len(tasks)} مورد):</b>",
            parse_mode="HTML",
        )

        for task in tasks:
            markup = types.InlineKeyboardMarkup()
            markup.add(
                types.InlineKeyboardButton(
                    "✅ انجام شد", callback_data=f"done_{task.pk}"
                ),
                types.InlineKeyboardButton(
                    "🗑 حذف", callback_data=f"del_{task.pk}"
                ),
            )
            bot.send_message(
                message.chat.id,
                format_task_card(task),
                reply_markup=markup,
                parse_mode="HTML",
            )
    except Exception:
        logger.exception("Could not list tasks")
        bot.reply_to(message, "خطایی در دریافت لیست کارها رخ داد.")


@bot.callback_query_handler(
    func=lambda call: bool(re.fullmatch(r"(done|del)_[0-9]+", call.data or ""))
)
def handle_task_action(call):
    message = call.message
    if (
        not message
        or message.chat.type != "private"
        or message.chat.id != call.from_user.id
    ):
        bot.answer_callback_query(call.id, "این دکمه فقط در چت خصوصی کار می‌کنه.")
        return

    action, raw_task_id = call.data.split("_", 1)

    try:
        tasks = Task.objects.filter(
            pk=int(raw_task_id),
            user__telegram_chat_id=str(call.from_user.id),
        )

        if action == "done":
            task = tasks.get()
            if not task.is_done:
                task.is_done = True
                task.save(update_fields=["is_done", "updated_at"])

            result = f"<s>{html.escape(task.title)}</s>\n\n✅ <b>انجام شد!</b>"
        else:
            _, deleted_by_model = tasks.delete()
            if not deleted_by_model.get(Task._meta.label):
                raise Task.DoesNotExist
            result = "🗑 <b>این کار حذف شد.</b>"

    except Task.DoesNotExist:
        bot.answer_callback_query(call.id, "این کار پیدا نشد یا قبلاً حذف شده.")
        return
    except Exception:
        logger.exception("Could not update task")
        bot.answer_callback_query(call.id, "خطایی رخ داد. دوباره امتحان کن.")
        return

    bot.answer_callback_query(call.id)
    try:
        bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=message.message_id,
            text=result,
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Task updated, but Telegram message could not be edited")
        bot.send_message(message.chat.id, result, parse_mode="HTML")


@bot.message_handler(
    content_types=["text"],
    chat_types=["private"],
    func=lambda message: bool(message.text and not message.text.startswith("/")),
)
def handle_quick_add_task(message):
    try:
        title, category_title, priority, deadline = parse_task_text(message.text)
    except ValueError as exc:
        bot.reply_to(message, str(exc))
        return

    try:
        with transaction.atomic():
            user = get_user_by_chat_id(message.chat.id)
            category = None
            if category_title:
                category, _ = Category.objects.get_or_create(
                    user=user,
                    title=category_title,
                )

            task = Task.objects.create(
                user=user,
                category=category,
                title=title,
                priority=priority,
                deadline=deadline,
            )
    except Exception:
        logger.exception("Could not create task")
        bot.reply_to(message, "ثبت کار ناموفق بود. جزئیات در لاگ برنامه ثبت شد.")
        return

    bot.reply_to(
        message,
        f"✅ <b>کار جدید ثبت شد:</b>\n\n{format_task_card(task)}\n\n"
        "برای دیدن همه کارها: /list",
        parse_mode="HTML",
    )


class Command(BaseCommand):
    help = "Run the Telegram bot"

    def handle(self, *args, **options):
        setup_bot_commands()
        self.stdout.write(self.style.SUCCESS("ربات روشن شد و منتظر پیام است."))
        bot.infinity_polling()
