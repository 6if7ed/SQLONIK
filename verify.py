"""Integration checks against a dedicated PostgreSQL database, never production."""

import os, json, unittest
from pathlib import Path
import psycopg
from psycopg import sql

root = Path(__file__).resolve().parent
local = json.loads((root / ".local.json").read_text())
name = local["database"] + "_verification"
os.environ.update(
	PGDATABASE=name, PGHOST="127.0.0.1", PGPORT=str(local["port"]),
	PGUSER=local["user"], PGPASSWORD=local["password"],
)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
with psycopg.connect(
	host="127.0.0.1",
	port=local["port"],
	user=local["user"],
	password=local["password"],
	dbname="postgres",
	autocommit=True,
) as c:
	if not c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
		c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
import django

django.setup()
from django.conf import settings

# Ускоряем создание временных пользователей только в процессе интеграционных тестов.
settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
from django.core.management import call_command
from django.test import Client
from django.test.utils import setup_test_environment
from django.db import connection
from django.contrib.auth.models import User
from registry.models import Profile, Ownership, Event
from registry.metadata import rows, tables, metadata, fetch, ident
from registry.views import version

call_command("init_registry", verbosity=0)
setup_test_environment()


class RegistryChecks(unittest.TestCase):
	def setUp(self):
		with connection.cursor() as c:
			c.execute(
				"TRUNCATE "
				+ ",".join("public." + ident(t) for t in tables())
				+ ",app.auth_user,app.django_session RESTART IDENTITY CASCADE"
			)
		self.aid = rows(
			(
				"INSERT INTO public.author(last_name,first_name,middle_name) VALUES('Иванов','Иван'"
				",'Иванович') RETURNING author_id"
			)
		)[0]["author_id"]
		self.bid = rows(
			(
				"INSERT INTO public.author(last_name,first_name,middle_name) VALUES('Иванов','Иван'"
				",'Иванович') RETURNING author_id"
			)
		)[0]["author_id"]
		self.users = {}
		for role, aid in [
			("admin", None),
			("author", self.aid),
			("reader", None),
			("other", self.bid),
		]:
			u = User.objects.create_user(username=role, password="Example-test-unique-251!")
			Profile.objects.create(
				user=u, role="author" if role == "other" else role, author_id=aid
			)
			self.users[role] = u
		self.client = Client()
		self.client.force_login(self.users["author"])

	def publication(self):
		response = self.client.post(
			"/tables/publication/new/",
			{"title": "Исследование", "publication_year": 2026, "authors": str(self.aid)},
		)
		self.assertEqual(response.status_code, 302, response.content.decode()[:1200])
		return rows("SELECT publication_id FROM public.publication")[0]["publication_id"]

	def payload(self, pid):
		row = fetch(metadata("publication"), str(pid))
		return {
			"title": row["title"],
			"publication_year": row["publication_year"],
			"authors": str(self.aid),
			"version": version(metadata("publication"), row),
		}

	def test_login_required_and_audit(self):
		c = Client()
		self.assertEqual(c.get("/").status_code, 302)
		c.post("/login/", {"username": "reader", "password": "wrong"})
		self.assertTrue(Event.objects.filter(action="login_failed").exists())
		self.assertEqual(
			c.post(
				"/login/", {"username": "reader", "password": "Example-test-unique-251!"}
			).status_code,
			302,
		)
		self.assertEqual(c.get("/logout/").status_code, 405)
		c.post("/logout/")
		self.assertTrue(Event.objects.filter(action="login").exists())
		self.assertTrue(Event.objects.filter(action="logout").exists())

	def test_duplicate_names_have_distinct_ids(self):
		found = self.client.get("/lookup/author/?q=Иванов").json()["results"]
		self.assertEqual({x["id"] for x in found}, {self.aid, self.bid})
		self.assertNotEqual(found[0]["text"], found[1]["text"])

	def test_author_coauthor_and_ownership(self):
		pid = self.publication()
		p = self.payload(pid)
		p["authors"] = f"{self.aid},{self.bid}"
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", p).status_code, 302)
		self.client.force_login(self.users["other"])
		self.assertContainsText(self.client.get("/tables/publication/?mine=1"), "Исследование")
		self.assertEqual(self.client.get(f"/tables/publication/{pid}/edit/").status_code, 403)
		self.assertEqual(
			self.client.post(
				"/tables/bibliographic_description/new/", {"publication_id": pid, "language": "ru"}
			).status_code,
			403,
		)

	def assertContainsText(self, response, text):
		self.assertIn(text, response.content.decode())

	def test_reader_cannot_write_or_escalate(self):
		self.client.force_login(self.users["reader"])
		self.assertEqual(self.client.post("/role/", {"role": "admin"}).status_code, 403)
		self.assertEqual(
			self.client.post(
				"/tables/author/new/", {"last_name": "A", "first_name": "B"}
			).status_code,
			403,
		)
		self.assertEqual(self.client.get("/accounts/").status_code, 403)

	def test_manager_edits_publications_across_owners(self):
		pid = self.publication()
		manager = User.objects.create_user("center_head")
		Profile.objects.create(user=manager, role="manager")
		self.client.force_login(manager)
		url = f"/tables/publication/{pid}/"
		self.assertEqual(self.client.get(url + "edit/").status_code, 200)
		post = dict(self.payload(pid), title="Уточнение", authors=f"{self.bid},{self.aid}")
		self.assertEqual(self.client.post(url + "edit/", post).status_code, 302)
		self.assertEqual(self.client.post(url + "edit/", post).status_code, 409)
		self.assertEqual(
			self.client.post(
				"/tables/bibliographic_description/new/", {"publication_id": pid, "language": "ru"}
			).status_code,
			302,
		)
		self.assertEqual(
			self.client.post(
				"/quick-create/keyword/", {"original_text": "Наука", "language": "ru"}
			).status_code,
			201,
		)
		self.assertEqual(
			self.client.post(
				"/tables/publication/new/", {"title": "Другая работа", "publication_year": 2026, "authors": str(self.bid)}
			).status_code,
			302,
		)
		self.assertEqual(
			self.client.post(
				url + "delete/", {"version": self.payload(pid)["version"]}
			).status_code,
			302,
		)
		self.assertEqual(rows("SELECT title FROM public.publication"), [{"title": "Другая работа"}])
		for path in ("/accounts/", "/activity/", "/tables/import_record/"):
			self.assertEqual(self.client.get(path).status_code, 403)
		self.assertEqual(self.client.post("/role/", {"role": "reader"}).status_code, 302)
		self.assertEqual(self.client.get("/tables/publication/new/").status_code, 403)

	def test_admin_switch_uses_authorship_not_import_ownership(self):
		admin = self.users["admin"]
		aid = rows("INSERT INTO public.author(last_name,first_name) "
			"VALUES ('Иванов','Иван') RETURNING author_id")[0]["author_id"]
		Profile.objects.filter(user=admin).update(author_id=aid)
		self.client.force_login(admin)
		pid = self.publication()
		self.assertEqual(self.client.post("/role/", {"role": "author"}).status_code, 302)
		mine = "/tables/publication/?mine=1"
		self.assertEqual(self.client.get(mine).context["count"], 0)
		self.assertEqual(self.client.get(f"/tables/publication/{pid}/edit/").status_code, 403)
		self.assertEqual(self.client.get(f"/tables/publication/{pid}/delete/").status_code, 403)
		self.assertEqual(self.client.post("/tables/publication/new/", {
			"title": "Своя работа", "authors": str(aid), "publication_year": 2026,
		}).status_code, 302)
		self.assertEqual(self.client.get(mine).context["count"], 1)
		self.assertEqual(self.client.get("/tables/publication/").context["count"], 2)
		self.client.post("/role/", {"role": "admin"})
		self.assertEqual(self.client.get(f"/tables/publication/{pid}/edit/").status_code, 200)

	def test_role_downgrade_enforced(self):
		self.client.force_login(self.users["admin"])
		self.assertEqual(self.client.post("/role/", {"role": "reader"}).status_code, 302)
		self.assertEqual(
			self.client.post(
				"/tables/author/new/", {"last_name": "A", "first_name": "B"}
			).status_code,
			403,
		)
		self.client.post("/role/", {"role": "admin"})
		self.assertEqual(self.client.get("/accounts/").status_code, 200)

	def test_stale_save_preserves_new_value(self):
		pid = self.publication()
		old = self.payload(pid)
		new = dict(old, title="Новая версия")
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", new).status_code, 302)
		old["title"] = "Устаревшая версия"
		response = self.client.post(f"/tables/publication/{pid}/edit/", old)
		self.assertEqual(response.status_code, 409)
		self.assertContainsText(response, "Устаревшая версия")
		self.assertEqual(rows("SELECT title FROM public.publication")[0]["title"], "Новая версия")

	def test_child_edit_invalidates_parent_form(self):
		pid = self.publication()
		old = self.payload(pid)
		self.assertEqual(
			self.client.post(
				"/tables/bibliographic_description/new/",
				{"publication_id": pid, "language": "日本語"},
			).status_code,
			302,
		)
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", old).status_code, 409)

	def test_doi_normalization_and_rollback(self):
		pid = self.publication()
		p = self.payload(pid)
		p["doi"] = "HTTPS://DOI.ORG/10.1234/ABC"
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", p).status_code, 302)
		self.assertEqual(rows("SELECT doi FROM public.publication")[0]["doi"], "10.1234/abc")
		p = self.payload(pid)
		p["publication_year"] = 0
		p["title"] = "Не должно сохраниться"
		response = self.client.post(f"/tables/publication/{pid}/edit/", p)
		self.assertEqual(response.status_code, 200)
		self.assertIn("publication_year", response.context["form"].errors)
		self.assertEqual(rows("SELECT title FROM public.publication")[0]["title"], "Исследование")

	def test_participation_and_affiliation_survive_reorder(self):
		pid = self.publication()
		p = self.payload(pid)
		p["authors"] = f"{self.aid},{self.bid}"
		self.client.post(f"/tables/publication/{pid}/edit/", p)
		oid = rows(
			"INSERT INTO public.organization(name) VALUES('ТУСУР') RETURNING organization_id"
		)[0]["organization_id"]
		participation = rows(
			"SELECT participation_id FROM public.publication_authors WHERE publication_id=%s AND author_id=%s",
			[pid, self.bid],
		)[0]["participation_id"]
		url = "/tables/publication_affiliations/new/"
		entry = {"participation_id": participation, "organization_id": oid}
		self.client.force_login(self.users["other"])
		self.assertEqual(self.client.post(url, entry).status_code, 403)
		self.client.force_login(self.users["author"])
		before = self.payload(pid)
		self.assertEqual(self.client.post(url, entry).status_code, 302)
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", before).status_code, 409)
		p = self.payload(pid)
		p["authors"] = f"{self.bid},{self.aid}"
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", p).status_code, 302)
		self.assertEqual(len(rows("SELECT * FROM public.publication_affiliations")), 1)
		self.assertEqual(
			rows("SELECT author_id FROM public.publication_authors ORDER BY author_order")[0][
				"author_id"
			],
			self.bid,
		)
		self.assertEqual(
			self.client.get(f"/tables/publication_authors/{participation}/").status_code, 200
		)

	def test_admin_json_and_all_tables(self):
		self.client.force_login(self.users["admin"])
		sid = rows(
			(
				"INSERT INTO public.data_source(name,url) VALUES('Источник','https://example.org') "
				"RETURNING source_id"
			)
		)[0]["source_id"]
		self.assertEqual(
			self.client.post(
				"/tables/parser/new/", {"source_id": sid, "raw_data": '{"language":"中文"}'}
			).status_code,
			302,
		)
		self.assertEqual(
			rows("SELECT raw_data FROM public.parser")[0]["raw_data"], {"language": "中文"}
		)
		for t in tables():
			self.assertEqual(self.client.get("/tables/" + t + "/").status_code, 200, t)
		self.assertEqual(self.client.get("/reports/").status_code, 200)

	def test_account_creation_links_exact_author_and_stable_id(self):
		self.client.force_login(self.users["admin"])
		response = self.client.post(
			"/accounts/new/",
			{
				"username": "new",
				"password": "Example-distinct-711!",
				"role": "author",
				"create_author": "on",
				"last_name": "Иванов",
				"first_name": "Иван",
				"middle_name": "Иванович",
				"active": "on",
			},
		)
		self.assertEqual(response.status_code, 302)
		u = User.objects.get(username="new")
		p = Profile.objects.get(user=u)
		self.assertNotIn(p.author_id, [self.aid, self.bid])
		c = Client()
		c.post("/login/", {"username": "new", "password": "Example-distinct-711!"})
		self.assertEqual(int(c.session["_auth_user_id"]), u.pk)
		c.post("/logout/")
		c.post("/login/", {"username": "new", "password": "Example-distinct-711!"})
		self.assertEqual(int(c.session["_auth_user_id"]), u.pk)

	def test_csrf_required(self):
		c = Client(enforce_csrf_checks=True)
		c.force_login(self.users["admin"])
		self.assertEqual(
			c.post("/tables/author/new/", {"last_name": "A", "first_name": "B"}).status_code, 403
		)

	def test_forged_version_and_stale_delete(self):
		pid = self.publication()
		p = self.payload(pid)
		token = p["version"]
		p["version"] = "forged"
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", p).status_code, 409)
		p = self.payload(pid)
		p["title"] = "Changed"
		self.client.post(f"/tables/publication/{pid}/edit/", p)
		self.assertEqual(
			self.client.post(f"/tables/publication/{pid}/delete/", {"version": token}).status_code,
			409,
		)
		self.assertEqual(len(rows("SELECT * FROM public.publication")), 1)

	def bundle(self, pid=None):
		response = self.client.get(
			f"/tables/publication/{pid}/edit/" if pid else "/tables/publication/new/"
		)
		self.assertEqual(response.status_code, 200)
		payload = {"publication_bundle": "1"}
		forms = [response.context["form"], response.context["bibliography"]]
		for section in response.context["sections"]:
			fs = section["formset"]
			forms += [fs.management_form, *fs.forms]
		for form in forms:
			for field in form:
				value = field.value()
				if value is not None and value is not False:
					payload[field.html_name] = value
		for aid, info in response.context["author_info"].items():
			payload[f"author_info-{aid}-credited_name"] = info.get("credited_name") or ""
			if info.get("corresponding"):
				payload[f"author_info-{aid}-corresponding"] = "on"
		payload.setdefault("title", "Полная публикация")
		payload.setdefault("publication_year", 2026)
		return payload

	def add_related(self, payload, table, **data):
		index = int(payload[table + "-TOTAL_FORMS"])
		payload[table + "-TOTAL_FORMS"] = index + 1
		for name, value in data.items():
			payload[f"{table}-{index}-{name}"] = value

	def test_one_form_all_related_rows_and_edit(self):
		keyword = rows(
			(
				"INSERT INTO public.keyword(original_text,search_form,language) VALUES('Тема',"
				"'тема','ru') RETURNING keyword_id"
			)
		)[0]["keyword_id"]
		rubric = rows(
			(
				"INSERT INTO public.rubric(code,name,path) VALUES('A','Свободная тема','A') "
				"RETURNING rubric_id"
			)
		)[0]["rubric_id"]
		org = rows(
			"INSERT INTO public.organization(name) VALUES('Организация') RETURNING organization_id"
		)[0]["organization_id"]
		char = rows(
			(
				"INSERT INTO public.characteristic(name,value_type) VALUES('Количество','integer') "
				"RETURNING characteristic_id"
			)
		)[0]["characteristic_id"]
		p = self.bundle()
		p.update(
			{
				"bibliography-language": "日本語",
				"bibliography-pages": "1–12",
				f"author_info-{self.aid}-corresponding": "on",
			}
		)
		for table, data in [
			("publication_keywords", {"keyword_id": keyword}),
			(
				"publication_rubrics",
				{"rubric_id": rubric, "method": "manual", "review_state": "pending"},
			),
			("publication_affiliations", {"author_id": self.aid, "organization_id": org}),
			("publication_characteristics", {"characteristic_id": char, "value": "3"}),
			(
				"bibliography_references",
				{"position": 1, "citation": "Источник", "doi": "HTTPS://DOI.ORG/10.1234/TEST"},
			),
			("conclusion", {"kind": "OP", "document_number": "5"}),
			("publication_status", {"event_order": 1, "status_name": "Принято"}),
		]:
			self.add_related(p, table, **data)
		response = self.client.post("/tables/publication/new/", p)
		self.assertEqual(response.status_code, 302, response.content.decode()[:2000])
		pid = rows("SELECT publication_id FROM public.publication")[0]["publication_id"]
		self.assertEqual(
			rows("SELECT language FROM public.bibliographic_description")[0]["language"], "日本語"
		)
		self.assertEqual(
			rows("SELECT doi FROM public.bibliography_references")[0]["doi"], "10.1234/test"
		)
		old_link = rows("SELECT link_id FROM public.publication_keywords")[0]["link_id"]
		updated = self.bundle(pid)
		updated["title"] = "Обновлено"
		response = self.client.post(f"/tables/publication/{pid}/edit/", updated)
		self.assertEqual(response.status_code, 302, response.content.decode()[:2000])
		self.assertEqual(
			rows("SELECT link_id FROM public.publication_keywords")[0]["link_id"], old_link
		)
		self.assertTrue(
			rows("SELECT corresponding FROM public.publication_authors")[0]["corresponding"]
		)

	def test_bundle_atomic_rollback_and_conflict(self):
		pid = self.publication()
		p = self.bundle(pid)
		p["title"] = "Откатить"
		self.add_related(p, "bibliography_references", position=0, citation="Неверная позиция")
		response = self.client.post(f"/tables/publication/{pid}/edit/", p)
		self.assertEqual(response.status_code, 400)
		self.assertEqual(rows("SELECT title FROM public.publication")[0]["title"], "Исследование")
		self.assertEqual(
			rows("SELECT count(*) AS n FROM public.bibliography_references")[0]["n"], 0
		)
		p = self.bundle(pid)
		self.client.post(
			"/tables/bibliographic_description/new/", {"publication_id": pid, "language": "en"}
		)
		self.assertEqual(self.client.post(f"/tables/publication/{pid}/edit/", p).status_code, 409)
		self.assertEqual(
			rows("SELECT language FROM public.bibliographic_description")[0]["language"], "en"
		)

	def test_inline_dictionary_roles_and_duplicate_people(self):
		for _ in range(2):
			response = self.client.post(
				"/quick-create/author/",
				{"last_name": "Иванов", "first_name": "Иван", "middle_name": "Иванович"},
			)
			self.assertEqual(response.status_code, 201)
		self.assertEqual(len(rows("SELECT * FROM public.author")), 4)
		response = self.client.post(
			"/quick-create/keyword/", {"original_text": "  Новая   ТЕМА ", "language": "ru"}
		)
		self.assertEqual(response.status_code, 201, response.content.decode())
		self.assertEqual(
			rows("SELECT search_form FROM public.keyword")[0]["search_form"], "новая тема"
		)
		self.client.force_login(self.users["reader"])
		self.assertEqual(self.client.get("/quick-create/author/").status_code, 403)
		self.assertEqual(
			self.client.post("/quick-create/keyword/", {"original_text": "X"}).status_code, 403
		)

	def test_bundle_rejects_foreign_child_id_and_unselected_author(self):
		pid = self.publication()
		rows(
			(
				"INSERT INTO public.bibliography_references(publication_id,position,citation) "
				"VALUES(%s,1,'Источник')"
			),
			[pid],
		)
		p = self.bundle(pid)
		p["bibliography_references-0-row_key"] = "999999"
		response = self.client.post(f"/tables/publication/{pid}/edit/", p)
		self.assertEqual(response.status_code, 400)
		org = rows(
			"INSERT INTO public.organization(name) VALUES('Организация') RETURNING organization_id"
		)[0]["organization_id"]
		p = self.bundle(pid)
		self.add_related(p, "publication_affiliations", author_id=self.bid, organization_id=org)
		response = self.client.post(f"/tables/publication/{pid}/edit/", p)
		self.assertEqual(response.status_code, 400)
		self.assertEqual(
			rows("SELECT count(*) AS n FROM public.publication_affiliations")[0]["n"], 0
		)

	def test_admin_without_author_and_optional_patronymic(self):
		self.client.force_login(self.users["admin"])
		response = self.client.post(
			"/accounts/new/",
			{"username": "admin_only", "password": "Example-local-only-94!", "role": "admin", "active": "on"},
		)
		self.assertEqual(response.status_code, 302, response.content.decode()[:2000])
		user = User.objects.get(username="admin_only")
		self.assertIsNone(Profile.objects.get(user=user).author_id)
		self.assertEqual(len(rows("SELECT * FROM public.author")), 2)
		self.client.force_login(user)
		self.assertEqual(self.client.get("/accounts/").status_code, 200)
		self.assertEqual(self.client.get("/tables/publication/new/").status_code, 200)
		self.assertEqual(self.client.post("/role/", {"role": "author"}).status_code, 403)
		response = self.client.get(f"/accounts/{user.pk}/")
		token = response.context["form"]["version"].value()
		response = self.client.post(
			f"/accounts/{user.pk}/",
			{
				"username": "admin_only",
				"role": "admin",
				"active": "on",
				"version": token,
				"create_author": "on",
				"last_name": "Петров",
				"first_name": "Иван",
				"middle_name": "",
			},
		)
		self.assertEqual(response.status_code, 302, response.content.decode()[:2000])
		aid = Profile.objects.get(user=user).author_id
		self.assertIsNotNone(aid)
		self.assertIsNone(
			rows("SELECT middle_name FROM public.author WHERE author_id=%s", [aid])[0][
				"middle_name"
			]
		)
		self.assertEqual(self.client.post("/role/", {"role": "author"}).status_code, 302)
		self.client.force_login(self.users["admin"])
		response = self.client.post(
			"/accounts/new/",
			{
				"username": "author_without_link",
				"password": "Example-local-only-94!",
				"role": "author",
				"active": "on",
			},
		)
		self.assertEqual(response.status_code, 200)
		self.assertFalse(User.objects.filter(username="author_without_link").exists())

	def test_conflict_confirmation_saves_retained_input_and_rechecks_version(self):
		pid = self.publication()
		mine = self.bundle(pid)
		mine["title"] = "Мой вариант"
		other = self.payload(pid)
		other["title"] = "Правка коллеги"
		self.assertEqual(
			self.client.post(f"/tables/publication/{pid}/edit/", other).status_code, 302
		)
		response = self.client.post(f"/tables/publication/{pid}/edit/", mine)
		self.assertEqual(response.status_code, 409)
		self.assertContainsText(response, "Сохранить мой вариант вместо текущего")
		self.assertContainsText(response, "Правка коллеги")
		token = response.context["conflict"]["version"]
		self.assertEqual(
			self.client.post(f"/tables/publication/{pid}/edit/", mine).status_code, 409
		)
		mine.update(resolve_conflict="replace", conflict_version=token)
		self.assertEqual(
			self.client.post(f"/tables/publication/{pid}/edit/", mine).status_code, 409
		)
		other = self.payload(pid)
		other["title"] = "Ещё одна правка"
		self.client.post(f"/tables/publication/{pid}/edit/", other)
		mine["confirm_replace"] = "on"
		response = self.client.post(f"/tables/publication/{pid}/edit/", mine)
		self.assertEqual(response.status_code, 409)
		self.assertEqual(
			rows("SELECT title FROM public.publication")[0]["title"], "Ещё одна правка"
		)
		mine["conflict_version"] = response.context["conflict"]["version"]
		self.assertEqual(
			self.client.post(f"/tables/publication/{pid}/edit/", mine).status_code, 302
		)
		self.assertEqual(rows("SELECT title FROM public.publication")[0]["title"], "Мой вариант")

	def test_confirmed_conflict_handles_added_and_deleted_related_rows(self):
		pid = self.publication()
		kid = rows(
			(
				"INSERT INTO public.keyword(original_text,search_form) VALUES('Слово','слово') "
				"RETURNING keyword_id"
			)
		)[0]["keyword_id"]
		self.client.post(
			"/tables/publication_keywords/new/", {"publication_id": pid, "keyword_id": kid}
		)
		mine = self.bundle(pid)
		link_id = rows("SELECT link_id FROM public.publication_keywords")[0]["link_id"]
		link = fetch(metadata("publication_keywords"), str(link_id))
		self.client.post(
			f"/tables/publication_keywords/{link_id}/delete/",
			{"version": version(metadata("publication_keywords"), link)},
		)
		self.client.post(
			"/tables/bibliography_references/new/",
			{"publication_id": pid, "position": 1, "citation": "Новая запись коллеги"},
		)
		response = self.client.post(f"/tables/publication/{pid}/edit/", mine)
		self.assertEqual(response.status_code, 409)
		self.assertContainsText(response, "Новая запись коллеги")
		mine.update(
			resolve_conflict="replace",
			confirm_replace="on",
			conflict_version=response.context["conflict"]["version"],
		)
		response = self.client.post(f"/tables/publication/{pid}/edit/", mine)
		self.assertEqual(response.status_code, 302, response.content.decode()[:2200])
		self.assertEqual(
			rows("SELECT keyword_id FROM public.publication_keywords")[0]["keyword_id"], kid
		)
		self.assertEqual(
			rows("SELECT count(*) AS n FROM public.bibliography_references")[0]["n"], 0
		)

	def test_manager_reports_and_excel(self):
		from io import BytesIO
		from openpyxl import load_workbook
		from registry.journal26 import FORMS

		call_command("demo_reports")
		call_command("demo_reports")
		articles = rows("SELECT publication_id, title, publication_year FROM public.publication")
		self.assertEqual(len(articles), 1)
		item = articles[0]
		path = f"/reports/build/?year={item['publication_year']}"
		manager = User.objects.create_user("manager")
		Profile.objects.create(user=manager, role="manager")
		self.client.force_login(manager)
		self.assertEqual(self.client.get("/accounts/").status_code, 403)
		self.assertEqual(self.client.post("/role/", {"role": "admin"}).status_code, 403)
		self.assertEqual(set(FORMS), {"articles"})
		self.assertContainsText(self.client.get(path), item["title"])
		preview = self.client.post(path, {"publication": item["publication_id"]})
		data = preview.context["preview"]
		self.assertEqual(len(data), 1)
		self.assertIn(item["title"], data[0]["values"])
		data[0]["values"] = [str(x or "") for x in data[0]["values"]]
		data[0]["values"][2] = "Только для выгрузки"
		export = self.client.post(path, {"cells": json.dumps(data)})
		sheet = load_workbook(BytesIO(export.content)).active
		self.assertEqual(sheet.max_column, len(FORMS["articles"]["headers"]))
		self.assertEqual(sheet["C2"].value, "Только для выгрузки")
		self.assertEqual(rows("SELECT title FROM public.publication")[0]["title"], item["title"])
		self.assertEqual(self.client.post("/role/", {"role": "reader"}).status_code, 302)
		self.assertEqual(self.client.get(path).status_code, 403)

	def test_contract_templates_and_roles(self):
		for path in ("/reports/build/", "/reports/contract/"):
			for role in ("reader", "author", "admin"):
				self.client.force_login(self.users[role])
				status = 200 if role == "admin" else 403
				self.assertEqual(self.client.get(path).status_code, status)
				if role != "admin":
					self.assertEqual(self.client.post(path, {"cells": "[]"}).status_code, 403)
			self.assertEqual(self.client.post(path + "?year=2026", {"cells": "[]"}).status_code, 400)


if __name__ == "__main__":
	unittest.main(verbosity=2)
