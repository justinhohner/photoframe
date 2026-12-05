# ABOUTME: Configures isolated Django regression tests.
# ABOUTME: Uses an in-memory database without production credentials.
import os

os.environ.setdefault('SECRET_KEY', 'test-only-key-for-isolated-regression-tests')
os.environ.setdefault('ALLOWED_HOSTS', 'testserver')

from photoframe.settings import *

SECRET_KEY = 'test-only-key-for-isolated-regression-tests'
DEBUG = False
ALLOWED_HOSTS = ['testserver']
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
STATICFILES_DIRS = []
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

STATIC_ROOT = None
