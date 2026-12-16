import html
import re
from django.core.management.base import BaseCommand
from django.conf import settings
from telebot import TeleBot, types
from apps.accounts.models import User
from apps.tasks.models import Task, Category

bot = TeleBot(settings.TELEGRAM_BOT_TOKEN)


def setup_bot_commands():
    """ثبت خودکار دستورات در منوی تلگرام کاربر"""
    commands = [
        types.BotCommand("start", "شروع و راهنمای ربات"),
        types.BotCommand("list", "نمایش لیست کارهای من"),
        types.BotCommand("categories", "نمایش دسته‌بندی‌ها"),
        types.BotCommand("help", "نحوه ثبت کار با دسته‌بندی و ددلاین"),
    ]
    try:
        bot.set_my_commands(commands)
    except Exception as e:
        print(f"Error setting bot commands: {e}")


def get_user_by_chat_id(chat_id, username=None):
    user, _ = User.objects.get_or_create(
        telegram_chat_id=str(chat_id),
        defaults={
            'username': f"tg_{chat_id}" if not username else username,
        }
    )
    return user


def format_task_card(task):
    """قالب‌بندی امن و زیبای نمایش هر تسک با فرار دادن کاراکترهای خاص HTML"""
    status_icon = "✅" if task.is_completed else "⏳"
    priority_icons = {
        'low': '🟢 کم',
        'medium': '🟡 متوسط',
        'high': '🔴 فوری',
    }
    p_text = priority_icons.get(task.priority, '⚪ نامشخص')

    cat_name = html.escape(task.category.name) if task.category else "بدون دسته‌بندی"
    cat_text = f"📁 {cat_name}"

    if task.deadline:
        try:
            deadline_str = task.deadline.strftime('%Y-%m-%d %H:%M')
        except Exception:
            deadline_str = str(task.deadline)
        deadline_text = f"⏰ ددلاین: {deadline_str}"
    else:
        deadline_text = "⏰ بدون ددلاین"

    safe_title = html.escape(task.title)
    text = (
        f"{status_icon} <b>{safe_title}</b>\n"
        f"├ {cat_text}\n"
        f"├ 🎯 اولویت: {p_text}\n"
        f"└ {deadline_text}\n"
    )
    if task.description:
        safe_desc = html.escape(task.description)
        text += f"📝 <i>{safe_desc}</i>\n"
    return text


@bot.message_handler(commands=['start'])
def send_welcome(message):
    try:
        user = get_user_by_chat_id(message.chat.id, message.from_user.username)
        first_name = html.escape(message.from_user.first_name or "کاربر")
        welcome_text = (
            f"سلام <b>{first_name}</b> عزیز! خوش اومدی 🌿\n\n"
            "اینجا می‌تونی کارهای روزمره‌ت رو به سادگی مدیریت کنی.\n\n"
            "📌 <b>دستورات سریع:</b>\n"
            "📋 /list - دیدن همه کارهای در حال انجام\n"
            "📂 /categories - دیدن دسته‌بندی‌ها\n"
            "ℹ️ /help - راهنمای ساخت کار پیشرفته\n\n"
            "✨ برای ثبت کار سریع: فقط متن کار رو بفرست!\n"
            "مثلاً: <code>مطالعه فصل سوم #دانشگاه !فوری</code>"
        )
        bot.reply_to(message, welcome_text, parse_mode="HTML")
    except Exception as e:
        print(f"Error in start: {e}")


@bot.message_handler(commands=['help'])
def send_help(message):
    help_text = (
        "💡 <b>نحوه ثبت کار با دسته‌بندی و اولویت:</b>\n\n"
        "۱. <b>ساده‌ترین حالت:</b>\n"
        "فقط متن کار رو تایپ کن و بفرست.\n\n"
        "۲. <b>ثبت با دسته‌بندی (با هشتگ #):</b>\n"
        "<code>خرید قطعه الکترونیکی #پروژه</code>\n"
        "<i>(اگه دسته‌بندی وجود نداشته باشه خودکار برات ساخته میشه!)</i>\n\n"
        "۳. <b>تعیین اولویت:</b>\n"
        "می‌تونی از کلمات <code>!فوری</code> یا <code>!کم</code> توی متنت استفاده کنی."
    )
    bot.reply_to(message, help_text, parse_mode="HTML")


@bot.message_handler(commands=['categories'])
def list_categories(message):
    try:
        user = get_user_by_chat_id(message.chat.id)
        categories = Category.objects.filter(user=user)

        if not categories.exists():
            bot.reply_to(message, "شما هنوز هیچ دسته‌بندی‌ای نساختید. با هشتگ دسته‌بندی بسازید (مثلاً: #درس).")
            return

        text = "📂 <b>دسته‌بندی‌های شما:</b>\n\n"
        for cat in categories:
            count = Task.objects.filter(category=cat, is_completed=False).count()
            text += f"• <b>{html.escape(cat.name)}</b> (کارهای فعال: {count})\n"

        bot.reply_to(message, text, parse_mode="HTML")
    except Exception as e:
        print(f"Error in categories: {e}")
        bot.reply_to(message, "خطایی در دریافت دسته‌بندی‌ها رخ داد.")


@bot.message_handler(commands=['list'])
def list_tasks(message):
    try:
        user = get_user_by_chat_id(message.chat.id)
        tasks = Task.objects.filter(user=user, is_completed=False).order_by('-created_at')

        if not tasks.exists():
            bot.reply_to(message, "🎉 هیچ کار باز و انجام‌نشده‌ای نداری! برای ثبت کار، متنش رو برام بفرست.")
            return

        bot.send_message(message.chat.id, f"📋 <b>لیست کارهای در انتظار ({tasks.count()} مورد):</b>", parse_mode="HTML")

        for task in tasks:
            markup = types.InlineKeyboardMarkup()
            btn_done = types.InlineKeyboardButton("✅ انجام شد", callback_data=f"done_{task.id}")
            btn_delete = types.InlineKeyboardButton("🗑 حذف", callback_data=f"del_{task.id}")
            markup.add(btn_done, btn_delete)

            bot.send_message(
                message.chat.id,
                format_task_card(task),
                reply_markup=markup,
                parse_mode="HTML"
            )
    except Exception as e:
        print(f"Error in list_tasks: {e}")
        bot.reply_to(message, f"❌ خطای دریافت لیست:\n<code>{html.escape(str(e))}</code>", parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: call.data.startswith('done_'))
def handle_done_task(call):
    task_id = int(call.data.split('_')[1])
    try:
        task = Task.objects.get(id=task_id)
        task.is_completed = True
        task.save()
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"<s>{html.escape(task.title)}</s>\n\n✅ <b>این کار با موفقیت انجام شد!</b>",
            parse_mode="HTML"
        )
    except Task.DoesNotExist:
        bot.answer_callback_query(call.id, "این کار پیدا نشد یا قبلاً حذف شده.")
    except Exception as e:
        print(f"Error in handle_done: {e}")


@bot.callback_query_handler(func=lambda call: call.data.startswith('del_'))
def handle_delete_task(call):
    task_id = int(call.data.split('_')[1])
    try:
        task = Task.objects.get(id=task_id)
        task.delete()
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="🗑 <b>این کار حذف شد.</b>",
            parse_mode="HTML"
        )
    except Task.DoesNotExist:
        bot.answer_callback_query(call.id, "این کار قبلاً حذف شده.")
    except Exception as e:
        print(f"Error in handle_delete: {e}")


@bot.message_handler(func=lambda msg: msg.text and not msg.text.startswith('/'))
def handle_quick_add_task(message):
    try:
        text = message.text.strip()
        if not text:
            return

        user = get_user_by_chat_id(message.chat.id, message.from_user.username)

        # ۱. استخراج دسته‌بندی با هشتگ
        category = None
        tags = re.findall(r'#([^\s#]+)', text)
        if tags:
            category_name = tags[0]
            category, _ = Category.objects.get_or_create(user=user, name=category_name)
            text = re.sub(r'#[^\s#]+', '', text).strip()

        # ۲. تعیین اولویت با کلمات کلیدی
        priority = 'medium'
        if '!فوری' in text or '!مهم' in text:
            priority = 'high'
            text = text.replace('!فوری', '').replace('!مهم', '').strip()
        elif '!کم' in text or '!پایین' in text:
            priority = 'low'
            text = text.replace('!کم', '').replace('!پایین', '').strip()

        if not text:
            text = "کار بدون عنوان"

        # ایجاد تسک جدید
        task = Task.objects.create(
            user=user,
            title=text,
            category=category,
            priority=priority
        )

        response_text = (
            "✅ <b>کار جدید با موفقیت ثبت شد:</b>\n\n"
            f"{format_task_card(task)}\n"
            "برای دیدن همه کارها: /list"
        )
        bot.reply_to(message, response_text, parse_mode="HTML")
    except Exception as e:
        print(f"Error in quick_add: {e}")
        bot.reply_to(message, f"❌ خطای دیتابیس:\n<code>{html.escape(str(e))}</code>", parse_mode="HTML")


class Command(BaseCommand):
    help = "Run the Telegram Bot"

    def handle(self, *args, **options):
        setup_bot_commands()
        self.stdout.write(self.style.SUCCESS("ربات با منوی آماده روشن شد و منتظر پیام است..."))
        bot.infinity_polling()
