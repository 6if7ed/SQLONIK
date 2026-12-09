"""Создаёт локальные ключи при первом запуске. Существующий .env не изменяется."""

from pathlib import Path
from secrets import token_urlsafe

path = Path(__file__).with_name(".env")
if not path.exists():
	with path.open("x", encoding="utf-8") as file:
		file.write(f"DB_PASSWORD={token_urlsafe(36)}\n")
		file.write(f"DJANGO_SECRET_KEY={token_urlsafe(56)}\n")
	print("Файл .env создан.")
else:
	print("Файл .env уже существует.")
