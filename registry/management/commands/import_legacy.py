"""Explicit, one-time import. The legacy database is read-only and retained."""

import json
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from django.db import transaction
from django.contrib.auth.models import User
from registry.models import Profile, Ownership
from registry.metadata import rows, ident


class Command(BaseCommand):
	help = (
		"Import the previous Slonik data into an empty registry, preserving original "
		"records as raw import data."
	)

	def add_arguments(self, p):
		p.add_argument("--database", default="slonik")

	def handle(self, **o):
		cfg = settings.DATABASES["default"]
		if o["database"] == cfg["NAME"]:
			raise CommandError("Источник и назначение должны различаться.")
		if User.objects.exists() or rows("SELECT 1 FROM public.publication LIMIT 1"):
			raise CommandError("Перенос допускается только в пустое приложение.")
		with psycopg.connect(
			host=cfg["HOST"],
			port=cfg["PORT"],
			user=cfg["USER"],
			password=cfg["PASSWORD"],
			dbname=o["database"],
			row_factory=dict_row,
		) as old:
			old.execute("SET TRANSACTION READ ONLY")
			names = [
				r["tablename"]
				for r in old.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
			]
			needed = [
				"auth_user",
				"internal_author",
				"external_author",
				"app_profile",
				"app_article_state",
				"article",
				"publication",
				"characteristic",
				"article_characteristic",
				"article_internal_author",
				"article_external_author",
				"keyword",
				"article_keyword",
				"project",
				"article_status",
				"conclusion_op",
				"conclusion_kvek",
			]
			data = {
				t: old.execute("SELECT * FROM " + ident(t)).fetchall() if t in names else []
				for t in needed
			}

		def insert(table, **values):
			return rows(
				"INSERT INTO public."
				+ ident(table)
				+ "("
				+ ",".join(ident(k) for k in values)
				+ ") VALUES("
				+ ",".join(["%s"] * len(values))
				+ ") RETURNING *",
				list(values.values()),
			)[0]

		with transaction.atomic():
			authors = {}
			for kind in ["internal", "external"]:
				for a in data[kind + "_author"]:
					row = insert(
						"author",
						last_name=a["last_name"],
						first_name=a["first_name"],
						middle_name=a["middle_name"] or None,
					)
					authors[(kind, a["id"])] = row["author_id"]
					if a["alternative_names"].strip():
						insert(
							"author_name_variants",
							author_id=row["author_id"],
							spelling=a["alternative_names"],
						)
			profiles = {x["user_id"]: x for x in data["app_profile"]}
			for u in data["auth_user"]:
				user = User.objects.create(
					id=u["id"],
					username=u["username"],
					password=u["password"],
					first_name=u["first_name"],
					last_name=u["last_name"],
					email=u["email"],
					is_active=u["is_active"],
					date_joined=u["date_joined"],
				)
				p = profiles.get(u["id"], {})
				aid = authors.get(("internal", p.get("internal_author_id")))
				r = p.get("role", "reader")
				if r in ("admin", "author") and not aid:
					aid = insert(
						"author",
						last_name=u["last_name"] or u["username"],
						first_name=u["first_name"] or u["username"],
						middle_name=p.get("middle_name") or None,
					)["author_id"]
				Profile.objects.create(user=user, role=r, author_id=aid)
			rows(
				(
					"SELECT setval(pg_get_serial_sequence('app.auth_user','id'),coalesce((SELECT "
					"max(id) FROM app.auth_user),1),true)"
				)
			)
			projects = {
				p["id"]: insert("project", name=p["name"])["project_id"] for p in data["project"]
			}
			keywords = {
				p["id"]: insert(
					"keyword", original_text=p["name"], search_form=p["name"].strip().lower()
				)["keyword_id"]
				for p in data["keyword"]
			}
			characteristics = {}
			for c in data["characteristic"]:
				existing = rows(
					(
						"SELECT characteristic_id FROM public.characteristic WHERE "
						"lower(btrim(name))=lower(btrim(%s))"
					),
					[c["publication_characteristic"]],
				)
				characteristics[c["id"]] = (
					existing[0]["characteristic_id"]
					if existing
					else insert(
						"characteristic", name=c["publication_characteristic"], value_type="text"
					)["characteristic_id"]
				)
			source = insert(
				"data_source", name="Перенос из предыдущей версии СЛОНИК", url="local:legacy"
			)["source_id"]
			raw = json.loads(
				json.dumps({k: v for k, v in data.items() if k != "auth_user"}, default=str)
			)
			parser = insert(
				"parser",
				source_id=source,
				raw_data=Jsonb(raw),
				value="Архив исходных записей. Даты аффилиаций и язык не выдумываются.",
			)["parser_id"]
			states = {x["article_id"]: x for x in data["app_article_state"]}
			for a in data["article"]:
				chars = [c for c in data["article_characteristic"] if c["article_id"] == a["id"]]
				pid = insert(
					"publication",
					publication_id=a["id"],
					title=a["title"],
					publication_year=a["year"],
					url=a["resource_url"] or None,
					source_file=a["source_file"] or None,
					vak="true" if a["vak"] else "false",
					project_id=projects.get(a["project_id"]),
				)["publication_id"]
				state = states.get(a["id"])
				if state:
					Ownership.objects.create(publication_id=pid, user_id=state["owner_id"])
				ordered = []
				for kind in ["internal", "external"]:
					for link in data["article_" + kind + "_author"]:
						if link["article_id"] == a["id"]:
							ordered.append(authors[(kind, link[kind + "_author_id"])])
				for order, aid in enumerate(dict.fromkeys(ordered), 1):
					insert(
						"publication_authors", publication_id=pid, author_id=aid, author_order=order
					)
				for link in data["article_keyword"]:
					if link["article_id"] == a["id"]:
						insert(
							"publication_keywords",
							publication_id=pid,
							keyword_id=keywords[link["keyword_id"]],
						)
				used = set()
				for ch in chars:
					cid = characteristics[ch["characteristic_id"]]
					if cid not in used:
						insert(
							"publication_characteristics",
							publication_id=pid,
							characteristic_id=cid,
							value=ch["value"],
						)
						used.add(cid)
				for flag in ["rinc", "rinc_core", "rcni", "wos", "scopus"]:
					name = {"wos": "WoS", "scopus": "Scopus"}.get(flag, flag.upper())
					existing = rows(
						"SELECT characteristic_id FROM public.characteristic WHERE lower(name)=lower(%s)",
						[name],
					)
					cid = (
						existing[0]["characteristic_id"]
						if existing
						else insert("characteristic", name=name, value_type="boolean")[
							"characteristic_id"
						]
					)
					if cid not in used:
						insert(
							"publication_characteristics",
							publication_id=pid,
							characteristic_id=cid,
							value=str(a[flag]).lower(),
						)
				statuses = sorted(
					[s for s in data["article_status"] if s["article_id"] == a["id"]],
					key=lambda s: (s["date"], s["id"]),
				)
				for order, s in enumerate(statuses, 1):
					insert(
						"publication_status",
						publication_id=pid,
						status_name=s["status"],
						changed_at=s["date"],
						event_order=order,
					)
				for kind in ["op", "kvek"]:
					original = next(
						(
							c
							for c in data["conclusion_" + kind]
							if c["id"] == a["conclusion_" + kind + "_id"]
						),
						None,
					)
					if original:
						insert(
							"conclusion",
							publication_id=pid,
							kind=kind.upper(),
							document_number=original["reference"] or None,
							source_file=original["source_file"] or None,
						)
				for pos, line in enumerate(
					[x.strip() for x in a["references"].splitlines() if x.strip()], 1
				):
					insert(
						"bibliography_references", publication_id=pid, position=pos, citation=line
					)
				insert("import_record", parser_id=parser, publication_id=pid)
			rows(
				(
					"SELECT setval(pg_get_serial_sequence('public.publication','publication_id'"
					"),coalesce((SELECT max(publication_id) FROM public.publication),1),true)"
				)
			)
		self.stdout.write(
			f"Перенесено пользователей: {len(data['auth_user'])}; публикаций: {len(data['article'])}. Исходная база не изменена."
		)
