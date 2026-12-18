import getpass

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from registry.metadata import rows
from registry.models import Profile


class Command(BaseCommand):
	help = "Создаёт администратора и связывает его с новой записью автора."

	def add_arguments(self, p):
		p.add_argument("username")
		p.add_argument("--last-name", required=True)
		p.add_argument("--first-name", required=True)
		p.add_argument("--middle-name", default="")

	def handle(self, **o):
		if User.objects.filter(username=o["username"]).exists():
			raise CommandError("Логин уже существует.")
		password = getpass.getpass("Пароль: ")
		validate_password(password, User(username=o["username"]))
		with transaction.atomic():
			aid = rows(
				(
					"INSERT INTO public.author(last_name,first_name,middle_name) VALUES(%s,%s,%s) "
					"RETURNING author_id"
				),
				[o["last_name"], o["first_name"], o["middle_name"] or None],
			)[0]["author_id"]
			u = User.objects.create_user(username=o["username"], password=password)
			Profile.objects.create(user=u, role="admin", author_id=aid)
		self.stdout.write(f"Создан пользователь ID {u.pk}; автор ID {aid}.")
