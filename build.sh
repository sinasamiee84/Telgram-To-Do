#!/usr/bin/env bash
# خروج در صورت بروز خطا
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate
python manage.py create_admin
# اجرای ربات تلگرام در پس‌زمینه با &
python manage.py run_bot &

exec gunicorn core.wsgi:application --bind 0.0.0.0:$PORT
