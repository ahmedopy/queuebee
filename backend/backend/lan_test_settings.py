import os

from .settings import *

LAN_IP = os.environ["QB_LAN_IP"]

ALLOWED_HOSTS = list(ALLOWED_HOSTS) + [
    LAN_IP,
    "localhost",
    "127.0.0.1",
]

CSRF_TRUSTED_ORIGINS = list(CSRF_TRUSTED_ORIGINS) + [
    f"http://{LAN_IP}:3000",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

SECURE_SSL_REDIRECT = False
