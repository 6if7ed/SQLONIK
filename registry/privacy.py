"""Заголовки ответов приложения и короткие сообщения без деталей сервера."""

from django.http import HttpResponseForbidden
from django.utils.cache import add_never_cache_headers


def csrf_failure(request, reason=""):
	return HttpResponseForbidden(
		"Проверка формы не пройдена. Откройте страницу заново и повторите действие."
	)


def private_responses(get_response):
	def middleware(request):
		response = get_response(request)
		# Не оставляем копии приватных страниц в общих кешах.
		add_never_cache_headers(response)
		response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
		response.setdefault(
			"Content-Security-Policy",
			"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
			"img-src 'self' data:; media-src 'self'; object-src 'none'; "
			"frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
		)
		return response

	return middleware
