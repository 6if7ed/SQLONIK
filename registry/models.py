"""Служебные модели Django для профилей, владения статьями и журнала действий."""

from django.db import models
from django.conf import settings


class Profile(models.Model):
	user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
	role = models.CharField(
		max_length=10,
		choices=[
			("manager", "Капибарик (начальник центра)"),
			("admin", "Администратор"),
			("author", "Автор"),
			("reader", "Читатель"),
		],
		default="reader",
	)
	author_id = models.BigIntegerField(null=True, blank=True, unique=True)


class Ownership(models.Model):
	publication_id = models.BigIntegerField(primary_key=True)
	user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class Event(models.Model):
	user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
	username = models.CharField(max_length=150, blank=True)
	action = models.CharField(max_length=30)
	detail = models.TextField(blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-created_at", "-pk"]
