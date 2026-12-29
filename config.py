"""Настройки единственного личного MTProxy. Ключ задаёт AnixiHost или локальный CLI."""
import os
import re

secret = os.environ.get("PROXY_SECRET", "")
# AnixiHost создаёт 32 случайных байта, для MTProxy нужны первые 16.
if re.fullmatch(r"[a-fA-F0-9]{64}", secret):
    secret = secret[:32]
if not re.fullmatch(r"[a-fA-F0-9]{32}", secret) or len(set(secret.lower())) < 2:
    raise SystemExit("Некорректный PROXY_SECRET. Проверьте APP_SECRET или локальный ключ.")

limit = int(os.environ.get("MAX_CONNECTIONS", "64"))
if not 1 <= limit <= 512:
    raise SystemExit("MAX_CONNECTIONS должен быть от 1 до 512")

PORT = 8443
LISTEN_ADDR_IPV4 = "0.0.0.0"
LISTEN_ADDR_IPV6 = None
USERS = {"private": secret}
USER_MAX_TCP_CONNS = {"private": limit}
MODES = {"classic": False, "secure": True, "tls": False}
MASK = False
FAST_MODE = False
USE_MIDDLE_PROXY = False
PREFER_IPV6 = False
CLIENT_IPS_LEN = 0
METRICS_PORT = None
