from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command
from django.conf import settings
from django.db import connection


class Command(BaseCommand):
	help = (
		"Initialize an empty database with the supplied SQL, then create service tables in "
		"app schema."
	)

	def handle(self, **options):
		with connection.cursor() as c:
			c.execute("SELECT to_regclass('public.author')")
			if c.fetchone()[0] is None:
				c.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'")
				if c.fetchone()[0]:
					raise CommandError(
						"Нужна отдельная пустая база. Существующие таблицы не изменены."
					)
				c.execute((settings.BASE_DIR / "schema.sql").read_text(encoding="utf-8-sig"))
			c.execute("CREATE SCHEMA IF NOT EXISTS app")
		call_command("migrate", interactive=False)
		self.stdout.write(
			self.style.SUCCESS(
				"База готова: public — исходная схема; app — учётные записи и журнал."
			)
		)
