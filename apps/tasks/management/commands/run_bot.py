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
DEADLINE_MARKER_RE = re.compile(r"(?<!\S)@(?=[0-9۰-۹٠-٩])")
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

# نگهداری وضعیت کاربر: {chat_id: {'task_id': int, 'action': str, 'msg_id': int}}
USER_STATES = {}


def setup_bot_commands():
    commands = [
        types.BotCommand("start", "شروع و راهنمای ربات"),
        types.BotCommand("list", "نمایش کارهای انجام‌نشده"),
        types.BotCommand("categories", "نمایش دسته‌بندی‌ها"),
        types.BotCommand("help", "راهنمای کار با ربات"),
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
        if len(markers) != 1:
            raise ValueError("برای هر کار فقط یک ددلاین با فرمت @YYYY-MM-DD HH:MM بنویس.")

        marker = markers[0]
        match = DEADLINE_RE.match(normalized, marker.start())

        if not match:
            raise ValueError(
                "ددلاین رو این‌طوری بنویس:\n@2026-12-20 18:30 (تاریخ میلادی، ساعت ۲۴ساعته)."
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

        text = text[:marker.start()] + " " + text[match.end():]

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
    """کیبورد اصلی هر تسک"""
    markup = types.InlineKeyboardMarkup(row_width=3)
    markup.add(
        types.InlineKeyboardButton("✅ انجام شد", callback_data=f"done_{task_id}"),
        types.InlineKeyboardButton("✏️ ویرایش", callback_data=f"menu_edit_{task_id}"),
        types.InlineKeyboardButton("🗑 حذف", callback_data=f"del_{task_id}"),
    )
    return markup


def get_edit_submenu_keyboard(task_id):
    """منوی تفکیک‌شده ویرایش فیلدها"""
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("✏️ متن عنوان", callback_data=f"edtitle_{task_id}"),
        types.InlineKeyboardButton("🎯 اولویت", callback_data=f"edprio_{task_id}"),
        types.InlineKeyboardButton("⏰ ددلاین", callback_data=f"edtime_{task_id}"),
        types.InlineKeyboardButton("📁 دسته‌بندی", callback_data=f"edcat_{task_id}"),
    )
    markup.add(types.InlineKeyboardButton("🔙 بازگشت به تسک", callback_data=f"cancel_edit_{task_id}"))
    return markup


@bot.message_handler(commands=["start"], chat_types=["private"])
def send_welcome(message):
    USER_STATES.pop(message.chat.id, None)
    first_name = html.escape(message.from_user.first_name or "کاربر")
    bot.reply_to(
        message,
        f"سلام <b>{first_name}</b> خوش اومدی 🌿\n\n"
        "برای ثبت کار جدید، فقط متنش رو بفرست:\n"
        "<code>خواندن جزوه #درس !کم @2026-12-20 18:30</code>\n\n"
        "📋 /list — کارهای انجام‌نشده\n"
        "📂 /categories — دسته‌بندی‌ها\n"
        "ℹ️ /help — راهنما",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["help"], chat_types=["private"])
def send_help(message):
    USER_STATES.pop(message.chat.id, None)
    bot.reply_to(
        message,
        "💡 <b>راهنمای ثبت و ویرایش کارها:</b>\n\n"
        "• <b>ثبت کار ساده:</b> <code>خرید قطعه</code>\n"
        "• <b>با دسته‌بندی:</b> <code>خرید قطعه #پروژه</code>\n"
        "• <b>با اولویت:</b> <code>خرید قطعه !کم</code> یا <code>!فوری</code>\n"
        "• <b>با ددلاین:</b> <code>خرید قطعه @2026-12-20 18:30</code>\n\n"
        "✏️ <b>ویرایش کارها:</b> با دستور /list روی دکمه «✏️ ویرایش» بزنید؛ سپس می‌توانید هر بخش (عنوان، اولویت، ددلاین، دسته) را جداگانه عوض کنید.",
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
            bot.reply_to(message, "هنوز دسته‌بندی نداری. هنگام ثبت کار از # استفاده کن (مثل: #درس).")
            return

        lines = [
            f"• <b>{html.escape(cat.title)}</b> (کارهای فعال: {cat.active_count})"
            for cat in categories
        ]
        bot.send_message(message.chat.id, "📂 <b>دسته‌بندی‌های شما:</b>\n\n" + "\n".join(lines), parse_mode="HTML")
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


# --- هندلرهای منوی ویرایش ---

@bot.callback_query_handler(func=lambda call: call.data.startswith("menu_edit_"))
def handle_menu_edit(call):
    task_id = int(call.data.split("_")[2])
    bot.edit_message_reply_markup(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=get_edit_submenu_keyboard(task_id)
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
    bot.answer_callback_query(call.id, "منوی اصلی تسک بازگردانده شد.")


# ۱. ویرایش عنوان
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
        "✍️ لطفاً <b>عنوان جدید</b> تسک را بفرستید:",
        parse_mode="HTML"
    )


# ۲. ویرایش اولویت
@bot.callback_query_handler(func=lambda call: call.data.startswith("edprio_"))
def prompt_edit_priority(call):
    task_id = int(call.data.split("_")[1])
    markup = types.InlineKeyboardMarkup(row_width=3)
    markup.add(
        types.InlineKeyboardButton("🔴 فوری", callback_data=f"setprio_{task_id}_high"),
        types.InlineKeyboardButton("🟡 متوسط", callback_data=f"setprio_{task_id}_medium"),
        types.InlineKeyboardButton("🟢 کم", callback_data=f"setprio_{task_id}_low"),
    )
    markup.add(types.InlineKeyboardButton("🔙 بازگشت", callback_data=f"menu_edit_{task_id}"))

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
        task = Task.objects.select_related("category").get(
            pk=int(task_id),
            user__telegram_chat_id=str(call.from_user.id)
        )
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


# ۳. ویرایش ددلاین
@bot.callback_query_handler(func=lambda call: call.data.startswith("edtime_"))
def prompt_edit_deadline(call):
    task_id = int(call.data.split("_")[1])
    USER_STATES[call.message.chat.id] = {
        'task_id': task_id,
        'action': 'waiting_for_new_deadline',
        'msg_id': call.message.message_id
    }
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "⏰ لطفاً ددلاین جدید را بفرستید:\n"
        "نمونه: <code>@2026-12-25 14:00</code>\n"
        "یا برای حذف ددلاین بنویسید: <code>حذف</code>",
        parse_mode="HTML"
    )


# ۴. ویرایش دسته‌بندی
@bot.callback_query_handler(func=lambda call: call.data.startswith("edcat_"))
def prompt_edit_category(call):
    task_id = int(call.data.split("_")[1])
    USER_STATES[call.message.chat.id] = {
        'task_id': task_id,
        'action': 'waiting_for_new_category',
        'msg_id': call.message.message_id
    }
    bot.answer_callback_query(call.id)
    bot.send_message(
        call.message.chat.id,
        "📁 لطفاً دسته‌بندی جدید را بفرستید (مثال: <code>#پروژه</code>)\n"
        "یا برای بدون دسته‌بندی شدن بنویسید: <code>حذف</code>",
        parse_mode="HTML"
    )


# دکمه‌های انجام شد یا حذف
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


# پردازش پیام‌های متنی (ثبت کار جدید یا ثبت مقادیر ویرایش)
@bot.message_handler(
    content_types=["text"],
    chat_types=["private"],
    func=lambda message: bool(message.text and not message.text.startswith("/")),
)
def handle_text_messages(message):
    chat_id = message.chat.id
    user = get_user_by_chat_id(chat_id)

    # اگر کاربر در وضعیت ویرایش یکی از فیلدها باشد
    if chat_id in USER_STATES:
        state = USER_STATES.pop(chat_id)
        task_id = state['task_id']
        action = state.get('action')

        try:
            task = Task.objects.select_related("category").get(pk=task_id, user=user)
        except Task.DoesNotExist:
            bot.reply_to(message, "تسک مورد نظر دیگر وجود ندارد.")
            return

        text = message.text.strip()

        # الف) ویرایش عنوان
        if action == 'waiting_for_new_title':
            if not text or len(text) > 200:
                USER_STATES[chat_id] = state  # حفظ وضعیت تا ورودی معتبر
                bot.reply_to(message, "عنوان باید بین ۱ تا ۲۰۰ کاراکتر باشد.")
                return
            task.title = text
            task.save(update_fields=['title', 'updated_at'])

        # ب) ویرایش ددلاین
        elif action == 'waiting_for_new_deadline':
            if text.lower() in {"حذف", "none", "بدون ددلاین"}:
                task.deadline = None
            else:
                norm = text.translate(DIGIT_MAP)
                match = DEADLINE_RE.search(norm)
                if not match:
                    USER_STATES[chat_id] = state
                    bot.reply_to(
                        message,
                        "فرمت ددلاین درست نیست. لطفاً مثل این ارسال کنید:\n"
                        "<code>@2026-12-25 18:30</code>\n"
                        "یا برای حذف بنویسید: <code>حذف</code>",
                        parse_mode="HTML"
                    )
                    return
                try:
                    dt = datetime.strptime(f"{match.group(1)} {match.group(2)}", "%Y-%m-%d %H:%M")
                    if settings.USE_TZ:
                        dt = timezone.make_aware(dt, timezone.get_current_timezone())
                    task.deadline = dt
                except ValueError:
                    USER_STATES[chat_id] = state
                    bot.reply_to(message, "تاریخ یا ساعت نامعتبر است.")
                    return

            task.save(update_fields=['deadline', 'updated_at'])

        # ج) ویرایش دسته‌بندی
        elif action == 'waiting_for_new_category':
            if text.lower() in {"حذف", "none", "بدون دسته"}:
                task.category = None
            else:
                tag_match = TAG_RE.search(text)
                cat_title = tag_match.group(1) if tag_match else text.replace("#", "").strip()
                if not cat_title or len(cat_title) > 100:
                    USER_STATES[chat_id] = state
                    bot.reply_to(message, "عنوان دسته‌بندی باید حداکثر ۱۰۰ کاراکتر باشد.")
                    return
                cat_obj, _ = Category.objects.get_or_create(user=user, title=cat_title)
                task.category = cat_obj

            task.save(update_fields=['category', 'updated_at'])

        bot.reply_to(
            message,
            f"✅ <b>تسک به‌روزرسانی شد:</b>\n\n{format_task_card(task)}",
            reply_markup=get_task_action_keyboard(task.pk),
            parse_mode="HTML"
        )
        return

    # در غیر این صورت: ثبت تسک جدید
    try:
        title, category_title, priority, deadline = parse_task_text(message.text)
    except ValueError as exc:
        bot.reply_to(message, str(exc))
        return

    try:
        with transaction.atomic():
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
        bot.infinity_polling(skip_pending=True)
