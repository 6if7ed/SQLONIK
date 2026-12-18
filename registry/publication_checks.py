"""Проверки карточки до начала записи в PostgreSQL."""

import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone

from .metadata import rows

MIN_YEAR = 1000
validate_url = URLValidator(schemes=["http", "https"])


def configure_fields(form, table):
	today = timezone.localdate()
	if table == "publication":
		year = form.fields["publication_year"]
		year.required = True
		year.widget.attrs.update(min=MIN_YEAR, max=today.year, step=1)
		year.help_text = f"Четыре цифры, от {MIN_YEAR} до {today.year}."
		year.error_messages.update(
			required="Укажите год публикации.",
			invalid="Введите год четырьмя цифрами.",
		)
		form.fields["doi"].help_text = "Можно вставить DOI или ссылку https://doi.org/…"
		form.fields[
			"vak"
		].help_text = "Да, нет или категория К1, К2, К3. Если неизвестно, оставьте пустым."
		form.fields["url"].widget.attrs["placeholder"] = "https://…"
		form.fields[
			"source_file"
		].help_text = "Ссылка на документ. Для загрузки с компьютера используйте поле PDF."
	if table == "bibliographic_description":
		form.fields["published_on"].widget.attrs["max"] = today.isoformat()
		form.fields["pages"].help_text = "Например, 12–19, 34 или e1052."


def check_link(form, data, key):
	value = data.get(key)
	if not value:
		return
	try:
		validate_url(value)
		url = urlsplit(value)
		if url.username is not None or url.password is not None or url.port == 0:
			raise ValueError
	except (ValidationError, ValueError):
		form.add_error(key, "Укажите полный адрес с http:// или https:// без логина и пароля.")


def check_article(form, data, record):
	title = data.get("title")
	if title:
		title = " ".join(title.split())
		if not any(c.isalnum() for c in title) or len(title) > 1000:
			form.add_error("title", "В названии нужны буквы или цифры. Максимум 1000 знаков.")
		else:
			data["title"] = title

	year = data.get("publication_year")
	current = timezone.localdate().year
	if year is not None and (
		not MIN_YEAR <= year <= current
		or not re.fullmatch(r"[0-9]{4}", str(form["publication_year"].value()).strip())
	):
		form.add_error(
			"publication_year", f"Введите год от {MIN_YEAR} до {current} без дробной части."
		)

	doi = data.get("doi")
	if doi:
		# У одной статьи может быть несколько вариантов записи одного DOI.
		doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I).lower()
		if not re.fullmatch(r"10\.[0-9]{4,}/\S+", doi) or not any(
			c.isalnum() for c in doi.split("/", 1)[-1]
		):
			form.add_error("doi", "Проверьте DOI. Пример формата — 10.1234/article.2026.1")
		elif rows(
			"SELECT 1 FROM public.publication WHERE doi=%s AND publication_id<>%s",
			[doi, record.get("publication_id", 0)],
		):
			form.add_error(
				"doi", "Статья с таким DOI уже есть в каталоге. Проверьте существующую запись."
			)
		else:
			data["doi"] = doi

	for key in ("url", "source_file"):
		if data.get(key) != record.get(key):
			check_link(form, data, key)

	if data.get("udc") and not any(c.isdigit() for c in data["udc"]):
		form.add_error("udc", "Укажите индекс УДК с цифрами, например 004.056.")
	vak = data.get("vak")
	if vak:
		code = vak.lower().replace("k", "к")
		if code not in {"да", "нет", "к1", "к2", "к3", "вак"} and vak != record.get("vak"):
			form.add_error("vak", "Введите «да», «нет», К1, К2 или К3.")
		elif code.startswith("к"):
			data["vak"] = code.upper()


def check_bibliography(form, data):
	date = data.get("published_on")
	if date and date > timezone.localdate():
		form.add_error("published_on", "Дата публикации ещё не наступила.")
	for key in ("volume", "issue"):
		value = data.get(key)
		if value and (not any(c.isalnum() for c in value) or re.fullmatch(r"[-−]\s*\d+", value)):
			form.add_error(key, "Укажите номер или обозначение выпуска без отрицательных чисел.")
	if data.get("language") and not any(c.isalpha() for c in data["language"]):
		form.add_error("language", "Укажите язык буквами, например ru или en.")
	pages = data.get("pages")
	if not pages:
		return
	# Проверяем числовые диапазоны отдельно. У электронных журналов встречаются номера вроде e1052.
	if not any(c.isdigit() for c in pages) or re.fullmatch(r"[-−]\s*\d+", pages):
		form.add_error("pages", "Укажите страницу или диапазон, например 12–19.")
	elif re.fullmatch(r"[\d\s,;–—-]+", pages):
		for part in re.split("[,;]", pages):
			match = re.fullmatch(r"\s*([0-9]{1,9})(?:\s*[-–—]\s*([0-9]{1,9}))?\s*", part)
			if not match or int(match[1]) < 1 or (match[2] and int(match[2]) < int(match[1])):
				form.add_error("pages", "Проверьте порядок страниц. Пример — 12–19, 25.")
				break
