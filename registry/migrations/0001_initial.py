import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
	initial = True

	dependencies = [
		migrations.swappable_dependency(settings.AUTH_USER_MODEL),
	]

	operations = [
		migrations.CreateModel(
			name="Event",
			fields=[
				(
					"id",
					models.BigAutoField(
						auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
					),
				),
				("username", models.CharField(blank=True, max_length=150)),
				("action", models.CharField(max_length=30)),
				("detail", models.TextField(blank=True)),
				("created_at", models.DateTimeField(auto_now_add=True)),
				(
					"user",
					models.ForeignKey(
						null=True,
						on_delete=django.db.models.deletion.SET_NULL,
						to=settings.AUTH_USER_MODEL,
					),
				),
			],
			options={
				"ordering": ["-created_at", "-pk"],
			},
		),
		migrations.CreateModel(
			name="Ownership",
			fields=[
				("publication_id", models.BigIntegerField(primary_key=True, serialize=False)),
				(
					"user",
					models.ForeignKey(
						on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL
					),
				),
			],
		),
		migrations.CreateModel(
			name="Profile",
			fields=[
				(
					"id",
					models.BigAutoField(
						auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
					),
				),
				(
					"role",
					models.CharField(
						choices=[
							("manager", "Капибарик (начальник центра)"),
							("admin", "Администратор"),
							("author", "Автор"),
							("reader", "Читатель"),
						],
						default="reader",
						max_length=10,
					),
				),
				("author_id", models.BigIntegerField(blank=True, null=True, unique=True)),
				(
					"user",
					models.OneToOneField(
						on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL
					),
				),
			],
		),
		migrations.RunSQL(
			sql="""
				ALTER TABLE app.registry_profile
					ADD CONSTRAINT profile_author_fk
						FOREIGN KEY (author_id) REFERENCES public.author (author_id) ON DELETE RESTRICT,
					ADD CONSTRAINT profile_role_check
						CHECK (role IN ('admin', 'author', 'reader', 'manager'));
				ALTER TABLE app.registry_ownership
					ADD CONSTRAINT ownership_publication_fk
						FOREIGN KEY (publication_id) REFERENCES public.publication (publication_id) ON DELETE CASCADE;
			""",
			reverse_sql=migrations.RunSQL.noop,
		),
	]
