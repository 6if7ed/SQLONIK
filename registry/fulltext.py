"""Полные тексты статей. В базе хранится ключ файла, сам документ лежит вне открытой статики."""

import hashlib
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe

from .metadata import rows

# Подписи и лицензии поставляются вместе с архивом статей.
try:
	from .journal_credits import CREDITS
except ModuleNotFoundError:
	CREDITS = {}

MAX_PDF_SIZE = 12 * 1024 * 1024
MANAGED = re.compile(r"pdf/([1-9][0-9]*)/([a-f0-9]{64})\.pdf")


def directory():
	return Path(os.environ.get("SLONIK_PDF_ROOT", settings.BASE_DIR / "private-pdfs"))


def web_url(value):
	try:
		url = urlsplit(value or "")
		if url.scheme in ("http", "https") and url.hostname:
			return value
	except ValueError:
		pass
	return ""


def managed(record):
	match = MANAGED.fullmatch(record.get("source_file") or "")
	return bool(match and match[1] == str(record["publication_id"]))


def pdf_info(record):
	if managed(record):
		source = web_url(record.get("url"))
		credit = CREDITS.get(Path(record["source_file"]).stem)
		return {"local": True, "source": source, "credit": credit}
	return {"external": web_url(record.get("source_file")), "source": web_url(record.get("url"))}


def pdf_bytes(upload):
	if upload.size > MAX_PDF_SIZE:
		raise ValidationError("Размер PDF превышает 12 МБ.")
	content = upload.read(MAX_PDF_SIZE + 1)
	if (
		len(content) > MAX_PDF_SIZE
		or not content.startswith(b"%PDF-")
		or b"%%EOF" not in content[-2048:]
	):
		raise ValidationError("Выберите полный файл в формате PDF размером до 12 МБ.")
	return content


def store_pdf(publication_id, content):
	name = hashlib.sha256(content).hexdigest() + ".pdf"
	key = f"pdf/{int(publication_id)}/{name}"
	path = directory() / key
	path.parent.mkdir(parents=True, exist_ok=True)
	if not path.is_file():
		with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
			tmp = Path(handle.name)
			try:
				handle.write(content)
				handle.flush()
				os.fsync(handle.fileno())
			except BaseException:
				tmp.unlink(missing_ok=True)
				raise
		try:
			# Читатель увидит файл только после полной записи.
			os.replace(tmp, path)
		finally:
			tmp.unlink(missing_ok=True)
	return key


@login_required
@require_safe
def read_pdf(request, publication_id):
	matches = rows(
		"SELECT publication_id, source_file FROM public.publication WHERE publication_id=%s",
		[publication_id],
	)
	if not matches or not managed(matches[0]):
		raise Http404
	try:
		handle = (directory() / matches[0]["source_file"]).open("rb")
	except FileNotFoundError:
		raise Http404
	response = FileResponse(
		handle,
		content_type="application/pdf",
		as_attachment=request.GET.get("download") == "1",
		filename=f"publication-{publication_id}.pdf",
	)
	response["Content-Security-Policy"] = "sandbox; default-src 'none'; frame-ancestors 'self'"
	response["Cache-Control"] = "private, no-store"
	response["X-Content-Type-Options"] = "nosniff"
	return response
