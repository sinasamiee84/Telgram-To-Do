"""
Django settings for core project.
"""

from pathlib import Path
import environ

BASE_DIR = Path(__file__).resolve().parent.parent

# ساخت شیء env
env = environ.Env(
    DEBUG=(bool, False),
)

# خواندن فایل .env
environ.Env.read_env(BASE_DIR / '.env')

# تنظیمات اصلی
SECRET_KEY = env('SECRET_KEY')
DEBUG = env.bool('DEBUG', default=False)
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=['127.0.0.1', 'localhost'])
TELEGRAM_BOT_TOKEN = env('TELEGRAM_BOT_TOKEN', default='')

# تعریف اپلیکیشن‌ها
INSTALLED_APPS = [
    # قالب Unfold قبل از admin
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.inlines",

    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # پکیج‌های شخص ثالث
    'rest_framework',
    'django_filters',

    # اپ‌های اختصاصی پروژه
    'apps.accounts',
    'apps.tasks',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'

# مدل کاربر اختصاصی
AUTH_USER_MODEL = 'accounts.User'

# دیتابیس (لوکال SQLite، روی رندر خودکار PostgreSQL)
DATABASES = {
    'default': env.db('DATABASE_URL', default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# زبان و زمان (تهران)
LANGUAGE_CODE = 'fa-ir'
TIME_ZONE = 'Asia/Tehran'
USE_I18N = True
USE_TZ = True
import os
STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}
# ==========================================
# تنظیمات Django REST Framework
# ==========================================
REST_FRAMEWORK = {
    # پیش‌فرض احراز هویت (فعلاً سشن برای پنل/براوزر تا بعداً JWT اضافه شود)
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    # پیش‌فرض دسترسی: فقط کاربران وارد شده
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    # صفحه‌بندی پیش‌فرض
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    # بک‌اند فیلتر و سرچ
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    # فرمت تاریخ و ساعت خروجی
    'DATETIME_FORMAT': '%Y-%m-%d %H:%M:%S',
}

# ایمیل کنسولی برای محیط توسعه
MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

# ==========================================
# تنظیمات ظاهر پنل Unfold
# ==========================================
UNFOLD = {
    "SITE_TITLE": "مدیریت کارها",
    "SITE_HEADER": "پنل مدیریت Todo Bot",
    "SITE_SUBHEADER": "مدیریت تسک‌ها و کاربران تلگرام",
    "SITE_SYMBOL": "checklist",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "COLORS": {
        "primary": {
            "50": "250 245 255",
            "100": "243 232 255",
            "200": "233 213 255",
            "300": "216 180 254",
            "400": "192 132 252",
            "500": "168 85 247",
            "600": "147 51 234",
            "700": "126 34 206",
            "800": "107 33 168",
            "900": "88 28 135",
            "950": "59 7 100",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": "کاربران و دسترسی",
                "separator": True,
                "items": [
                    {
                        "title": "کاربران",
                        "icon": "person",
                        "link": lambda request: "/admin/accounts/user/",
                    },
                    {
                        "title": "گروه‌ها",
                        "icon": "group",
                        "link": lambda request: "/admin/auth/group/",
                    },
                ],
            },
            {
                "title": "مدیریت وظایف (Todo)",
                "separator": True,
                "items": [
                    {
                        "title": "تسک‌ها",
                        "icon": "task_alt",
                        "link": lambda request: "/admin/tasks/task/",
                    },
                    {
                        "title": "دسته‌بندی‌ها",
                        "icon": "category",
                        "link": lambda request: "/admin/tasks/category/",
                    },
                ],
            },
        ],
    },
}
