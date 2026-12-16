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

# حافظه موقت برای وضعیت‌های ویرایش کاربر
# ساختار: {chat_id: {'task_id': int, 'action': str}}
USER_STATES = {}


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
        description = task.description
        if len(description) > 700:
            description = description[:700] + "…"
        lines.append(f"📝 <i>{html.escape(description)}</i>")

    return "\n".join(lines)


def parse_task_text(raw_text):
    text = raw_text.strip()
    deadline = None

    normalized = text.translate(DIGIT_MAP)
    markers = list(DEADLINE_MARKER_RE.finditer(normalized))

    if markers:
        match = DEADLINE_RE.search(normalized)
        if len(markers) != 1 or not match or match.start() != markers[0].start():
            raise ValueError(
                "ددلاین رو این‌طوری بنویس: @2026-12-20 18:30 (تاریخ میلادی، ساعت ۲۴ساعته)."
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


def get_task_action_keyboard(task_id):
    """ساخت کیبورد شیشه‌ای سه دکمه‌ای برای هر تسک: انجام، ویرایش، حذف"""
    markup = types.InlineKeyboardMarkup(row_width=3)
    btn_done = types.InlineKeyboardButton("✅ انجام شد", callback_data=f"done_{task_id}")
    btn_edit = types.InlineKeyboardButton("✏️ ویرایش", callback_data=f"menu_edit_{task_id}")
    btn_del = types.InlineKeyboardButton("🗑 حذف", callback_data=f"del_{task_id}")
    markup.add(btn_done, btn_edit, btn_del)
    return markup


@bot.message_handler(commands=["start"], chat_types=["private"])
def send_welcome(message):
    USER_STATES.pop(message.chat.id, None)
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
    USER_STATES.pop(message.chat.id, None)
    bot.reply_to(
        message,
        "💡 <b>راهنمای ثبت و ویرایش کار</b>\n\n"
        "۱. ساده: <code>خرید قطعه الکترونیکی</code>\n"
        "۲. با دسته‌بندی: <code>خرید قطعه #پروژه</code>\n"
        "۳. با اولویت: <code>خرید قطعه #پروژه !فوری</code>\n"
        "۴. با ددلاین: <code>خرید قطعه #پروژه !فوری @2026-12-20 18:30</code>\n\n"
        "✏️ <b>ویرایش:</b> در دستور /list روی دکمه ✏️ ویرایش زیر هر کار بزن.",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["categories"], chat_types=["private"])
def list_categories(message):
    USER_STATES.pop(message.chat.id, None)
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
            bot.reply_to(message, "هنوز دسته‌بندی نداری. مثلاً بنویس: تمرین پایتون #درس")
            return

        heading = "📂 <b>دسته‌بندی‌های شما:</b>\n\n"
        lines = [
            f"• <b>{html.escape(cat.title)}</b> (کارهای فعال: {cat.active_count})"
            for cat in categories
        ]
        bot.send_message(message.chat.id, heading + "\n".join(lines), parse_mode="HTML")
    except Exception:
        logger.exception("Could not list categories")
        bot.reply_to(message, "خطایی در دریافت دسته‌بندی‌ها رخ داد.")


@bot.message_handler(commands=["list"], chat_types=["private"])
def list_tasks(message):
    USER_STATES.pop(message.chat.id, None)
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
            bot.send_message(
                message.chat.id,
                format_task_card(task),
                reply_markup=get_task_action_keyboard(task.pk),
                parse_mode="HTML",
            )
    except Exception:
        logger.exception("Could not list tasks")
        bot.reply_to(message, "خطایی در دریافت لیست کارها رخ داد.")


# منوی ویرایش تسک
@bot.callback_query_handler(func=lambda call: call.data.startswith("menu_edit_"))
def handle_menu_edit(call):
    task_id = int(call.data.split("_")[2])
    markup = types.InlineKeyboardMarkup(row_width=2)
    btn_title = types.InlineKeyboardButton("✏️ متن عنوان", callback_data=f"edtitle_{task_id}")
    btn_prio = types.InlineKeyboardButton("🎯 اولویت", callback_data=f"edprio_{task_id}")
    btn_back = types.InlineKeyboardButton("🔙 بازگشت", callback_data=f"cancel_edit_{task_id}")
    markup.add(btn_title, btn_prio)
    markup.add(btn_back)

    bot.edit_message_reply_markup(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=markup
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data.startswith("cancel_edit_"))
def handle_cancel_edit(call):
    task_id = int(call.data.split("_")[2])
    USER_STATES.pop(call.message.chat.id, None)
    bot.edit_message_reply_markup(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=get_task_action_keyboard(task_id)
    )
    bot.answer_callback_query(call.id, "ویرایش لغو شد.")


# درخواست ارسال عنوان جدید
@bot.callback_query_handler(func=lambda call: call.data.startswith("edtitle_"))
def prompt_edit_title(call):
    task_id = int(call.data.split("_")[1])
    USER_STATES[call.message.chat.id] = {
        'task_id': task_id,
        'action': 'waiting_for_new_title',
        'msg_id': call.message.message_id
    }
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "✍️ لطفاً <b>عنوان جدید</b> کار رو تایپ کن و بفرست:\n(می‌تونی هشتگ دسته‌بندی و اولویت هم اضافه کنی)",
        parse_mode="HTML"
    )


# منوی تغییر سریع اولویت
@bot.callback_query_handler(func=lambda call: call.data.startswith("edprio_"))
def prompt_edit_priority(call):
    task_id = int(call.data.split("_")[1])
    markup = types.InlineKeyboardMarkup(row_width=3)
    btn_h = types.InlineKeyboardButton("🔴 فوری", callback_data=f"setprio_{task_id}_high")
    btn_m = types.InlineKeyboardButton("🟡 متوسط", callback_data=f"setprio_{task_id}_medium")
    btn_l = types.InlineKeyboardButton("🟢 کم", callback_data=f"setprio_{task_id}_low")
    btn_back = types.InlineKeyboardButton("🔙 بازگشت", callback_data=f"menu_edit_{task_id}")
    markup.add(btn_h, btn_m, btn_l)
    markup.add(btn_back)

    bot.edit_message_reply_markup(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=markup
    )
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data.startswith("setprio_"))
def apply_priority_change(call):
    _, _, task_id, new_prio = call.data.split("_")
    try:
        task = Task.objects.get(pk=int(task_id), user__telegram_chat_id=str(call.from_user.id))
        task.priority = new_prio
        task.save(update_fields=['priority', 'updated_at'])

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=format_task_card(task),
            reply_markup=get_task_action_keyboard(task.pk),
            parse_mode="HTML"
        )
        bot.answer_callback_query(call.id, "اولویت تغییر کرد ✅")
    except Exception:
        bot.answer_callback_query(call.id, "خطا در تغییر اولویت")


@bot.callback_query_handler(
    func=lambda call: bool(re.fullmatch(r"(done|del)_[0-9]+", call.data or ""))
)
def handle_task_action(call):
    message = call.message
    if not message or message.chat.type != "private":
        bot.answer_callback_query(call.id, "فقط در چت خصوصی.")
        return

    action, raw_task_id = call.data.split("_", 1)

    try:
        tasks = Task.objects.filter(
            pk=int(raw_task_id),
            user__telegram_chat_id=str(call.from_user.id),
        )

        if action == "done":
            task = tasks.get()
            task.is_done = True
            task.save(update_fields=["is_done", "updated_at"])
            result = f"<s>{html.escape(task.title)}</s>\n\n✅ <b>انجام شد!</b>"
        else:
            tasks.delete()
            result = "🗑 <b>این کار حذف شد.</b>"

    except Task.DoesNotExist:
        bot.answer_callback_query(call.id, "این کار پیدا نشد یا قبلاً حذف شده.")
        return
    except Exception:
        bot.answer_callback_query(call.id, "خطایی رخ داد.")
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
        pass


@bot.message_handler(
    content_types=["text"],
    chat_types=["private"],
    func=lambda message: bool(message.text and not message.text.startswith("/")),
)
def handle_text_messages(message):
    chat_id = message.chat.id

    # بررسی اینکه آیا کاربر در حال ویرایش عنوان تسکی هست یا نه
    if chat_id in USER_STATES and USER_STATES[chat_id].get('action') == 'waiting_for_new_title':
        state = USER_STATES.pop(chat_id)
        task_id = state['task_id']
        try:
            title, category_title, priority, deadline = parse_task_text(message.text)
            user = get_user_by_chat_id(chat_id)
            task = Task.objects.get(pk=task_id, user=user)

            category = task.category
            if category_title:
                category, _ = Category.objects.get_or_create(user=user, title=category_title)

            task.title = title
            task.category = category
            if priority != Task.Priority.MEDIUM or ("!متوسط" in message.text):
                task.priority = priority
            if deadline:
                task.deadline = deadline

            task.save()
            bot.reply_to(
                message,
                f"✏️ <b>کار ویرایش شد:</b>\n\n{format_task_card(task)}",
                reply_markup=get_task_action_keyboard(task.pk),
                parse_mode="HTML"
            )
            return
        except ValueError as exc:
            bot.reply_to(message, str(exc))
            return
        except Exception:
            logger.exception("Error updating task title")
            bot.reply_to(message, "خطایی در ویرایش رخ داد.")
            return

    # در غیر این صورت: ایجاد کار جدید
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
        bot.reply_to(message, "ثبت کار ناموفق بود.")
        return

    bot.reply_to(
        message,
        f"✅ <b>کار جدید ثبت شد:</b>\n\n{format_task_card(task)}\n\n"
        "برای دیدن همه کارها: /list",
        reply_markup=get_task_action_keyboard(task.pk),
        parse_mode="HTML",
    )


class Command(BaseCommand):
    help = "Run the Telegram bot"

    def handle(self, *args, **options):
        setup_bot_commands()
        self.stdout.write(self.style.SUCCESS("ربات روشن شد و منتظر پیام است."))
        # پرش از پیام‌های معلق قبلی برای جلوگیری از خطای ۴۰۹ هنگام بالا آمدن مجدد
        bot.infinity_polling(skip_pending=True)
