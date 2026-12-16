from django.core.management.base import BaseCommand
from django.conf import settings
import telebot
from telebot import types

# ایمپورت سرویس‌های اکانت و تسک
from apps.accounts.services import get_or_create_telegram_user
from apps.tasks.services import (
    create_task,
    get_user_pending_tasks,
    mark_task_as_done
)


class Command(BaseCommand):
    help = "اجرای ربات تلگرام مدیریت تسک‌ها"

    def handle(self, *args, **options):
        # توکن رو از settings یا مستقیم می‌خونیم
        bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
        if not bot_token:
            self.stdout.write(self.style.ERROR("TELEGRAM_BOT_TOKEN تنظیم نشده است!"))
            return

        bot = telebot.TeleBot(bot_token)
        self.stdout.write(self.style.SUCCESS("ربات با موفقیت روشن شد و منتظر پیام است..."))

        # ۱. دستور /start
        @bot.message_handler(commands=['start'])
        def send_welcome(message):
            user, created = get_or_create_telegram_user(
                chat_id=message.chat.id,
                telegram_username=message.from_user.username,
                first_name=message.from_user.first_name or ""
            )
            text = (
                f"سلام {user.first_name or 'دوست من'}! 👋\n"
                f"به ربات مدیریت کارهای روزمره‌ات خوش اومدی.\n\n"
                f"📌 برای دیدن کارهات دستور /list رو بزن.\n"
                f"➕ برای ثبت کار جدید، فقط کافیه متنش رو برام بفرستی!"
            )
            bot.reply_to(message, text)

        # ۲. دستور /list (نمایش تسک‌های انجام‌نشده همراه با دکمه انجام شد)
        @bot.message_handler(commands=['list'])
        def list_tasks(message):
            user, _ = get_or_create_telegram_user(message.chat.id)
            tasks = get_user_pending_tasks(user)

            if not tasks.exists():
                bot.reply_to(message, "🎉 ایول! هیچ کار انجام‌نشده‌ای نداری.")
                return

            bot.send_message(message.chat.id, "📋 **لیست کارهای در انتظار شما:**", parse_mode="Markdown")

            for task in tasks:
                category_text = f"[{task.category.title}] " if task.category else ""
                msg_text = f"▫️ {category_text}*{task.title}*"

                # ساخت دکمه شیشه‌ای برای دان کردن تسک
                markup = types.InlineKeyboardMarkup()
                done_btn = types.InlineKeyboardButton(
                    text="✅ انجام شد",
                    callback_data=f"done_{task.id}"
                )
                markup.add(done_btn)

                bot.send_message(message.chat.id, msg_text, reply_markup=markup, parse_mode="Markdown")

        # ۳. کال‌بک دکمه شیشه‌ای (وقتی کاربر می‌زنه انجام شد)
        @bot.callback_query_handler(func=lambda call: call.data.startswith('done_'))
        def handle_done_callback(call):
            task_id = int(call.data.split('_')[1])
            user, _ = get_or_create_telegram_user(call.message.chat.id)

            success = mark_task_as_done(user, task_id)
            if success:
                bot.answer_callback_query(call.id, "آفرین! تسک انجام شد.")
                # ویرایش متن پیام به حالت خط خورده
                bot.edit_message_text(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    text=f"~{call.message.text}~ (انجام شد ✅)"
                )
            else:
                bot.answer_callback_query(call.id, "تسک پیدا نشد یا قبلاً انجام شده.")

        # ۴. دریافت هر پیام متنی ساده و ثبت آن به عنوان تسک جدید
        @bot.message_handler(func=lambda message: True)
        def add_quick_task(message):
            text = message.text.strip()
            # اگر با / شروع شده ولی دستور ناشناخته است کاری نکن
            if text.startswith('/'):
                return

            user, _ = get_or_create_telegram_user(
                chat_id=message.chat.id,
                telegram_username=message.from_user.username,
                first_name=message.from_user.first_name or ""
            )

            # ساخت سریع تسک
            task = create_task(user=user, title=text)
            bot.reply_to(message, f"✅ یادداشت شد:\n«{task.title}»")

        # شروع پولینگ برای گرفتن پیام‌ها
        bot.infinity_polling()
