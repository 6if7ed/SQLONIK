import json
from psycopg.types.json import Jsonb
from urllib.parse import urlencode
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.utils.crypto import constant_time_compare, salted_hmac
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, DatabaseError, connection
from django.http import JsonResponse, Http404
from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from .models import Profile, Ownership, Event
from .fulltext import pdf_info, managed
from .metadata import metadata, tables, rows, ident, key, where_key, fetch, display, TABLE_LABELS
from .forms import RecordForm, AccountForm

ROLES = dict(Profile._meta.get_field("role").choices)
PUBLICATION_TABLES = {
	"publication",
	"publication_authors",
	"bibliographic_description",
	"bibliography_references",
	"conclusion",
	"publication_characteristics",
	"publication_keywords",
	"publication_status",
	"publication_rubrics",
	"publication_affiliations",
}


class Conflict(Exception):
	pass


def profile(request):
	try:
		return Profile.objects.get(user=request.user)
	except Profile.DoesNotExist:
		raise PermissionDenied


def allowed_roles(p):
	modes = {
		"manager": ["manager", "author", "reader"],
		"admin": ["admin", "manager", "author", "reader"],
		"author": ["author", "reader"],
		"reader": ["reader"],
	}[p.role]
	return [mode for mode in modes if mode != "author" or p.author_id is not None]


def role(request):
	p = profile(request)
	allowed = allowed_roles(p)
	active = request.session.get("role", p.role)
	return active if active in allowed else p.role


def admin(request):
	if role(request) != "admin":
		raise PermissionDenied


def context(request, **kwargs):
	if request.user.is_authenticated:
		p = profile(request)
		active = role(request)
		allowed = allowed_roles(p)
		kwargs.update(
			active_role=active,
			video_available=(settings.STATIC_ROOT / "media/subway-portrait.mp4").is_file(),
			role_name=ROLES[active],
			profile=p,
			roles=[(x, ROLES[x]) for x in allowed],
		)
	return kwargs


def page(request, **kwargs):
	return render(request, "page.html", context(request, **kwargs))


def event(request, action, detail=""):
	Event.objects.create(
		user=request.user if request.user.is_authenticated else None,
		username=request.user.get_username(),
		action=action,
		detail=detail,
	)


def revision_tag(kind, values):
	"""Браузер получает лишь контрольную метку. Исходные поля остаются на сервере."""
	payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
	return salted_hmac("sqlonik.revision." + kind, payload, algorithm="sha256").hexdigest()


def version(meta, row):
	return revision_tag("row", [meta["name"], key(row, meta), row["_version"]])


def check_version(meta, row, token):
	# Сравниваем с версией, заново прочитанной перед записью.
	if not token or not constant_time_compare(version(meta, row), token):
		raise Conflict


def parent_id(table, data):
	if table != "publication_affiliations":
		return data.get("publication_id")
	links = rows(
		"SELECT publication_id FROM public.publication_authors WHERE participation_id=%s",
		[data.get("participation_id")],
	)
	return links[0]["publication_id"] if links else None


def can_write(request, table, record=None):
	"""Роль определяет допустимые действия. Для автора проверяем также владельца."""
	active = role(request)
	if active == "admin":
		return True
	if active == "manager":
		return table in PUBLICATION_TABLES
	if active != "author":
		return False
	aid = profile(request).author_id
	if not aid:
		return False
	if table == "author":
		return not record or record["author_id"] == aid
	if table in (
		"author_education",
		"author_identifiers",
		"author_name_variants",
		"author_affiliations",
	):
		return not record or record.get("author_id") == aid
	if table in PUBLICATION_TABLES:
		if not record:
			return True
		pid = parent_id(table, record)
		# В режиме автора массовый импорт от имени администратора не даёт прав на чужие работы.
		return bool(pid and Ownership.objects.filter(publication_id=pid, user=request.user).exists()
			and rows(
				"SELECT 1 FROM public.publication_authors WHERE publication_id=%s AND author_id=%s",
				[pid, aid],
			)
		)
	return False


def enforce(request, table, record=None):
	if not can_write(request, table, record):
		raise PermissionDenied


def parent_lock(table, data):
	pid = parent_id(table, data)
	if table != "publication" and pid:
		rows(
			"SELECT publication_id FROM public.publication WHERE publication_id=%s FOR UPDATE",
			[pid],
		)


# При правке связей обновляем xmin самой статьи, чтобы открытая форма заметила изменения.
def bump_parent(table, data):
	pid = parent_id(table, data)
	if table != "publication" and pid:
		rows(
			"UPDATE public.publication SET title=title WHERE publication_id=%s",
			[pid],
		)


def error_text(exc):
	cause = exc.__cause__
	code = getattr(cause, "sqlstate", "")
	if code == "23505":
		return "Такая запись или связь уже существует. Проверьте уникальные поля и порядок записей."
	if code == "23503":
		return "Запись связана с другими данными или выбранный ID уже удалён. Проверьте связи."
	if code == "23514":
		return "Проверьте даты, типы значений и обязательные связи."
	if code in ("55P03", "40P01", "40001"):
		return "Запись сейчас изменяется другим пользователем. Повторите сохранение."
	return "База отклонила изменение. Проверьте значения полей; данные не сохранены."


class LoginForm(forms.Form):
	username = forms.CharField(label="Логин", max_length=150)
	password = forms.CharField(label="Пароль", widget=forms.PasswordInput)


def login_view(request):
	if request.user.is_authenticated:
		return redirect("/")
	form = LoginForm(request.POST or None)
	if request.method == "POST" and form.is_valid():
		from django.utils import timezone
		from datetime import timedelta

		name = form.cleaned_data["username"]
		attempts = Event.objects.filter(
			username=name,
			action="login_failed",
			created_at__gte=timezone.now() - timedelta(minutes=5),
		).count()
		user = (
			authenticate(request, username=name, password=form.cleaned_data["password"])
			if attempts < 10
			else None
		)
		if user and Profile.objects.filter(user=user).exists():
			login(request, user)
			event(request, "login")
			return redirect("/")
		Event.objects.create(username=name, action="login_failed")
		form.add_error(
			None,
			"Не удалось войти. Проверьте логин и пароль; после 10 ошибок повторите через 5 минут.",
		)
	return page(request, title="Вход", form=form, mode="login")


@require_POST
@login_required
def logout_view(request):
	event(request, "logout")
	logout(request)
	return redirect("/login/")


@require_POST
@login_required
def switch(request):
	desired = request.POST.get("role")
	p = profile(request)
	if desired not in allowed_roles(p):
		raise PermissionDenied
	request.session["role"] = desired
	event(request, "role", desired)
	return redirect("/")


@login_required
def index(request):
	return redirect("/tables/publication/")


@login_required
def directory(request):
	if role(request) not in ("admin", "manager"):
		raise PermissionDenied
	return page(
		request,
		title="Таблицы базы",
		mode="directory",
		table_list=[
			(t, TABLE_LABELS.get(t, t))
			for t in tables()
			if role(request) == "admin" or t not in ("parser", "import_record")
		],
	)


@login_required
def table_view(request, table):
	"""Собираем фильтры, считаем результаты и передаём в HTML одну страницу."""
	meta = metadata(table)
	if table in ("parser", "import_record"):
		admin(request)
	conditions = []
	args = []
	q = request.GET.get("q", "").strip()[:300]
	if q:
		cols = meta["columns"]
		expressions = ["t." + ident(c["name"]) + "::text ILIKE %s" for c in cols]
		args += ["%" + q + "%"] * len(cols)
		if table == "publication":
			expressions.append(
				(
					"EXISTS (SELECT 1 FROM public.publication_authors pa JOIN public.author a "
					"USING(author_id) WHERE pa.publication_id=t.publication_id AND (concat_ws(' '"
					",a.last_name,a.first_name,a.middle_name) ILIKE %s OR pa.credited_name ILIKE %s))"
				)
			)
			expressions.append(
				(
					"EXISTS (SELECT 1 FROM public.bibliographic_description b WHERE "
					"b.publication_id=t.publication_id AND b.language ILIKE %s)"
				)
			)
			args += ["%" + q + "%"] * 3
		conditions.append("(" + " OR ".join(expressions) + ")")
	# Авторство определяется участием в работе. Загрузить запись мог другой человек.
	if request.GET.get("mine") == "1" and table == "publication":
		conditions.append(
			"EXISTS (SELECT 1 FROM public.publication_authors pa "
			"WHERE pa.publication_id=t.publication_id AND pa.author_id=%s)"
		)
		args.append(profile(request).author_id)
	filter_col = request.GET.get("field")
	filter_value = request.GET.get("value")
	if table == "publication_affiliations" and filter_col == "publication_id" and filter_value:
		conditions.append(
			"t.participation_id IN (SELECT participation_id FROM public.publication_authors "
			"WHERE publication_id::text=%s)"
		)
		args.append(filter_value)
	elif filter_col in [c["name"] for c in meta["columns"]] and filter_value:
		conditions.append("t." + ident(filter_col) + "::text=%s")
		args.append(filter_value)
	joins = extra = ""
	author_scope = request.GET.get("scope", "all")
	if table == "author":
		joins = """
        LEFT JOIN LATERAL (
            WITH employers AS (
                SELECT organization_id,department_id FROM public.author_affiliations
                WHERE author_id=t.author_id AND valid_from<=current_date
                    AND (valid_to IS NULL OR valid_to>current_date)
            ), affiliations AS (
                SELECT * FROM employers UNION ALL
                SELECT af.organization_id,af.department_id FROM public.publication_affiliations af
                JOIN public.publication_authors ap USING (participation_id)
                WHERE ap.author_id=t.author_id AND NOT EXISTS (SELECT 1 FROM employers)
            )
            SELECT CASE WHEN bool_or(lower(trim(o.name)) IN
                 ('тусур','томский государственный университет систем управления и радиоэлектроники',
                 'tomsk state university of control systems and radioelectronics'))
                 THEN 'internal' WHEN count(*)>0 THEN 'external' ELSE 'unknown' END AS scope
            FROM affiliations f LEFT JOIN public.department d USING(department_id)
            JOIN public.organization o ON o.organization_id=coalesce(f.organization_id,d.organization_id)
        ) membership ON true"""
		extra = ", membership.scope AS author_group"
		if author_scope in ("internal", "external", "unknown"):
			conditions.append("membership.scope=%s")
			args.append(author_scope)
	if table == "publication":
		from .catalog_filters import apply_filters

		filters = apply_filters(request.GET, conditions, args)
	suffix = " WHERE " + " AND ".join(conditions) if conditions else ""
	count = rows("SELECT count(*) AS n FROM public." + ident(table) + " t" + joins + suffix, args)[
		0
	]["n"]
	try:
		p = max(1, min(int(request.GET.get("page", "1")), max(1, (count + 29) // 30)))
	except ValueError:
		p = 1
	data = rows(
		"SELECT t.*"
		+ extra
		+ " FROM public."
		+ ident(table)
		+ " t"
		+ joins
		+ suffix
		+ " ORDER BY "
		+ ",".join("t." + ident(n) + " DESC" for n in meta["pk"])
		+ " LIMIT 30 OFFSET %s",
		args + [(p - 1) * 30],
	)
	for row in data:
		row["_key"] = key(row, meta)
		row["_cells"] = [
			str(row[c["name"]])[:180] if row[c["name"]] is not None else "—"
			for c in meta["columns"]
		]
	if table == "author":
		groups = {"internal": "Внутренний", "external": "Внешний", "unknown": "Не указано"}
		meta["columns"].append({"label": "Принадлежность", "name": "author_group"})
		for item in data:
			item["_cells"].append(groups[item["author_group"]])
	query = request.GET.copy()
	query.pop("page", None)
	if table == "publication":
		names = rows(
			"""SELECT pa.publication_id,
                   string_agg(concat_ws(' ', a.last_name, a.first_name, a.middle_name),
                              ', ' ORDER BY pa.author_order) AS authors
            FROM public.publication_authors pa JOIN public.author a USING(author_id)
            WHERE pa.publication_id = ANY(%s) GROUP BY pa.publication_id""",
			[[item["publication_id"] for item in data]],
		)
		authors_by_id = {item["publication_id"]: item["authors"] for item in names}
		for item in data:
			item["has_pdf"] = managed(item)
			item["authors"] = authors_by_id.get(item["publication_id"], "")
		mine = request.GET.get("mine") == "1"
		return page(
			request,
			title="Мои публикации" if mine else "Каталог публикаций",
			mode="catalog",
			**filters,
			meta=meta,
			records=data,
			count=count,
			q=q,
			mine=mine,
			can_add=can_write(request, table),
			previous=p - 1 if p > 1 else None,
			next_page=p + 1 if p * 30 < count else None,
			page_number=p,
			query=query.urlencode(),
		)
	return page(
		request,
		title=meta["title"],
		mode="table",
		author_scope=author_scope,
		meta=meta,
		data=[{"key": r["_key"], "cells": r["_cells"]} for r in data],
		count=count,
		q=q,
		can_add=can_write(request, table),
		previous=p - 1 if p > 1 else None,
		next_page=p + 1 if p * 30 < count else None,
		page_number=p,
		query=query.urlencode(),
	)


@login_required
def lookup(request, table):
	meta = metadata(table)
	if table in ("parser", "import_record"):
		admin(request)
	target = request.GET.get("key", meta["pk"][0])
	if target not in meta["pk"]:
		raise Http404
	q = request.GET.get("q", "")[:200].strip()
	specific = request.GET.get("id")
	if table == "publication_authors":
		# Участие однозначно задаёт и автора, и статью. Показываем оба ID для тёзок.
		data = rows(
			"""SELECT pa.participation_id AS id,
			concat_ws(' ', a.last_name, a.first_name, a.middle_name,
				'№', a.author_id, '·', p.title, '№', p.publication_id) AS text
			FROM public.publication_authors pa
			JOIN public.author a USING(author_id) JOIN public.publication p USING(publication_id)
			WHERE """ + (
				"pa.participation_id::text=%s" if specific else
				"concat_ws(' ',a.last_name,a.first_name,a.middle_name,p.title,pa.participation_id) ILIKE %s"
			) + " ORDER BY pa.participation_id DESC LIMIT 25",
			[specific or "%" + q + "%"],
		)
		return JsonResponse({"results": data})
	if specific:
		if not specific.isdigit():
			return JsonResponse({"results": []})
		data = rows(
			"SELECT * FROM public." + ident(table) + " WHERE " + ident(target) + "=%s",
			[int(specific)],
		)
	else:
		search = [c["name"] for c in meta["columns"] if c["type"] == "text"] + [target]
		expression = "concat_ws(' '," + ",".join(ident(c) + "::text" for c in search) + ")"
		data = rows(
			"SELECT * FROM public."
			+ ident(table)
			+ " WHERE "
			+ expression
			+ " ILIKE %s ORDER BY "
			+ ident(target)
			+ " LIMIT 25",
			["%" + q + "%"],
		)
	result = []
	for row in data:
		text = display(row) + " · ID " + str(row[target])
		if table == "author":
			aff = rows(
				(
					"SELECT DISTINCT o.name FROM public.author_affiliations a LEFT JOIN "
					"public.department d ON d.department_id=a.department_id JOIN public.organization o "
					"ON o.organization_id=coalesce(a.organization_id,d.organization_id) WHERE "
					"a.author_id=%s ORDER BY o.name LIMIT 3"
				),
				[row["author_id"]],
			)
			text += " · " + (", ".join(a["name"] for a in aff) or "Организация не указана")
		result.append({"id": row[target], "text": text})
	return JsonResponse({"results": result})


@login_required
def detail(request, table, value):
	meta = metadata(table)
	if table in ("parser", "import_record"):
		admin(request)
	row = fetch(meta, value)
	links = []
	if table == "publication":
		for t in tables():
			if (
				t != "publication"
				and (t == "publication_affiliations" or any(c["name"] == "publication_id" for c in metadata(t)["columns"]))
				and (role(request) == "admin" or t != "import_record")
			):
				links.append(
					(
						t,
						TABLE_LABELS.get(t, t),
						urlencode({"field": "publication_id", "value": row["publication_id"]}),
					)
				)
	if table == "author":
		for t in [
			"author_affiliations",
			"author_education",
			"author_identifiers",
			"author_name_variants",
			"publication_authors",
		]:
			links.append(
				(t, TABLE_LABELS[t], urlencode({"field": "author_id", "value": row["author_id"]}))
			)
	fields = []
	for c in meta["columns"]:
		# Документ открывается по ID статьи. Путь на диске не нужен в карточке.
		if table == "publication" and c["name"] == "source_file":
			continue
		v = row[c["name"]]
		text = v
		if c["fk"] and v is not None:
			fk = c["fk"]
			found = rows(
				"SELECT * FROM public."
				+ ident(fk["target"])
				+ " WHERE "
				+ ident(fk["target_key"])
				+ "=%s",
				[v],
			)
			if found:
				text = display(found[0]) + " · ID " + str(v)
		fields.append((c["label"], text if text is not None else "—"))
	authors = []
	if table == "publication":
		authors = rows(
			(
				"SELECT a.*,pa.author_order,pa.corresponding FROM public.publication_authors pa "
				"JOIN public.author a USING(author_id) WHERE pa.publication_id=%s ORDER BY "
				"pa.author_order"
			),
			[row["publication_id"]],
		)
	return page(
		request,
		title=row["title"] if table == "publication" else meta["title"] + " · " + value,
		mode="detail",
		meta=meta,
		record_key=value,
		fields=fields,
		links=links,
		authors=authors,
		fulltext=pdf_info(row) if table == "publication" else None,
		editable=can_write(request, table, row),
	)


def save_authors(pid, ids):
	"""Синхронизируем связи статьи с авторами, сохраняя выбранный порядок."""
	old = rows(
		"SELECT author_id,author_order FROM public.publication_authors WHERE publication_id=%s",
		[pid],
	)
	old_ids = {r["author_id"] for r in old}
	rows(
		"DELETE FROM public.publication_authors WHERE publication_id=%s AND NOT (author_id=ANY(%s))",
		[pid, ids],
	)
	# Освобождаем позиции 1, 2, …, чтобы при перестановке не нарушить уникальность.
	offset = max([r["author_order"] for r in old] + [0]) + len(ids) + 1
	rows(
		"UPDATE public.publication_authors SET author_order=author_order+%s WHERE publication_id=%s",
		[offset, pid],
	)
	for order, aid in enumerate(ids, 1):
		if aid in old_ids:
			rows(
				(
					"UPDATE public.publication_authors SET author_order=%s WHERE publication_id=%s AND "
					"author_id=%s"
				),
				[order, pid, aid],
			)
		else:
			rows(
				(
					"INSERT INTO public.publication_authors(publication_id,author_id,author_order) "
					"VALUES (%s,%s,%s)"
				),
				[pid, aid, order],
			)


@login_required
def edit(request, table, value=None):
	if table == "publication":
		from .publication import publication_edit

		return publication_edit(request, value)
	meta = metadata(table)
	row = fetch(meta, value) if value else None
	enforce(request, table, row)
	initial = {}
	if not row:
		if request.GET.get("publication_id", "").isdigit():
			initial["publication_id"] = int(request.GET["publication_id"])
		if role(request) == "author":
			initial["author_id"] = profile(request).author_id
			if table == "publication":
				initial["authors"] = str(profile(request).author_id)
	form = RecordForm(meta, request.POST or None, record=row, initial=initial)
	if row and request.method != "POST":
		form.initial["version"] = version(meta, row)
	status = 200
	if request.method == "POST" and form.is_valid():
		try:
			with transaction.atomic():
				data = {
					c["name"]: form.cleaned_data[c["name"]]
					for c in meta["columns"]
					if c["name"] in form.cleaned_data
				}
				for c in meta["columns"]:
					if c["type"] == "jsonb" and data.get(c["name"]) is not None:
						data[c["name"]] = Jsonb(data[c["name"]])
				if row:
					parent_lock(table, row)
					row = fetch(meta, value, lock=True)
					check_version(meta, row, form.cleaned_data["version"])
					enforce(request, table, row)
				# Смена родителя позволила бы перенести чужую запись к себе.
				if row:
					for c in meta["columns"]:
						if (
							c["fk"]
							and c["name"] in data
							and data[c["name"]] != row[c["name"]]
							and c["name"] in ("publication_id", "author_id", "participation_id")
						):
							raise ValidationError(
								"Чтобы изменить автора или публикацию связи, удалите старую связь и добавьте новую."
							)
				parent_lock(table, data)
				candidate = {**(row or {}), **data}
				enforce(
					request,
					table,
					candidate if table not in ("publication", "author") or row else None,
				)
				if (
					table == "publication"
					and role(request) == "author"
					and profile(request).author_id not in form.cleaned_data["authors"]
				):
					raise ValidationError("В своей публикации оставьте себя в списке авторов.")
				if row:
					w, args = where_key(meta, value)
					defaults = {c["name"] for c in meta["columns"] if c["default"]}
					assignments = []
					params = []
					for n, v in data.items():
						if v is None and n in defaults:
							assignments.append(ident(n) + "=DEFAULT")
						else:
							assignments.append(ident(n) + "=%s")
							params.append(v)
					if data:
						result = rows(
							"UPDATE public."
							+ ident(table)
							+ " SET "
							+ ",".join(assignments)
							+ " WHERE "
							+ w
							+ " RETURNING *,xmin::text AS _version",
							params + args,
						)[0]
					else:
						result = row
				else:
					data = {
						n: v
						for n, v in data.items()
						if v is not None
						or not next(c for c in meta["columns"] if c["name"] == n)["default"]
					}
					if data:
						result = rows(
							"INSERT INTO public."
							+ ident(table)
							+ " ("
							+ ",".join(ident(n) for n in data)
							+ ") VALUES ("
							+ ",".join(["%s"] * len(data))
							+ ") RETURNING *,xmin::text AS _version",
							list(data.values()),
						)[0]
					else:
						result = rows(
							"INSERT INTO public."
							+ ident(table)
							+ " DEFAULT VALUES RETURNING *,xmin::text AS _version"
						)[0]
					if table == "publication":
						Ownership.objects.create(
							publication_id=result["publication_id"], user=request.user
						)
				if table == "publication":
					save_authors(result["publication_id"], form.cleaned_data["authors"])
				bump_parent(table, result)
				event(request, "update" if row else "create", table + " " + key(result, meta))
			messages.success(request, "Запись сохранена.")
			return redirect("/tables/" + table + "/" + key(result, meta) + "/")
		except Conflict:
			form.add_error(
				None,
				(
					"Запись уже изменил другой пользователь. Ваш ввод сохранён в форме. Откройте "
					"актуальную запись в новой вкладке и перенесите нужные изменения."
				),
			)
			status = 409
		except ValidationError as e:
			form.add_error(None, e)
		except DatabaseError as e:
			form.add_error(None, error_text(e))
			status = 400
	return render(
		request,
		"page.html",
		context(
			request,
			title=("Изменить: " if row else "Добавить: ") + meta["title"],
			mode="edit",
			form=form,
			meta=meta,
			record_key=value,
		),
		status=status,
	)


@login_required
def delete(request, table, value):
	meta = metadata(table)
	row = fetch(meta, value)
	enforce(request, table, row)
	error = None
	status = 200
	if request.method == "POST":
		try:
			with transaction.atomic():
				parent_lock(table, row)
				row = fetch(meta, value, lock=True)
				enforce(request, table, row)
				check_version(meta, row, request.POST.get("version", ""))
				w, args = where_key(meta, value)
				rows("DELETE FROM public." + ident(table) + " WHERE " + w, args)
				bump_parent(table, row)
				if table == "publication":
					Ownership.objects.filter(publication_id=row["publication_id"]).delete()
				event(request, "delete", table + " " + value)
			messages.success(request, "Запись удалена.")
			return redirect("/tables/" + table + "/")
		except Conflict:
			error = "Запись изменилась. Обновите страницу перед удалением."
			status = 409
		except DatabaseError as e:
			error = error_text(e)
			status = 400
	return render(
		request,
		"page.html",
		context(
			request,
			title="Удалить запись",
			mode="delete",
			error=error,
			meta=meta,
			record_key=value,
			record_label=display(row),
			version=version(meta, row),
		),
		status=status,
	)


@login_required
def accounts(request):
	admin(request)
	data = Profile.objects.select_related("user").order_by("user_id")
	return page(request, title="Пользователи", mode="accounts", accounts=data)


@login_required
def account_edit(request, pk=None):
	admin(request)
	user = User.objects.filter(pk=pk).first() if pk else None
	if pk and not user:
		raise Http404
	prof = Profile.objects.get(user=user) if user else None

	def stamp(u, p):
		# Смена пароля тоже делает старую форму неактуальной.
		return revision_tag(
			"account", [u.pk, u.username, u.is_active, u.password, p.role, p.author_id]
		)

	initial = (
		{
			"username": user.username,
			"role": prof.role,
			"author_id": prof.author_id,
			"active": user.is_active,
			"version": stamp(user, prof),
		}
		if user
		else {}
	)
	form = AccountForm(request.POST or None, initial=initial)
	if request.method == "POST" and form.is_valid():
		d = form.cleaned_data
		try:
			with transaction.atomic():
				if user:
					user = User.objects.select_for_update().get(pk=user.pk)
					prof = Profile.objects.select_for_update().get(user=user)
					if not constant_time_compare(stamp(user, prof), d["version"]):
						raise Conflict
				if not user and not d["password"]:
					raise ValidationError("Задайте пароль новой учётной записи.")
				if (
					user
					and user.pk == request.user.pk
					and (d["role"] != "admin" or not d["active"])
				):
					raise ValidationError(
						"Нельзя отключить или понизить собственную учётную запись администратора."
					)
				if d["password"]:
					validate_password(d["password"], user=user or User(username=d["username"]))
				aid = d["author_id"]
				if d["create_author"]:
					aid = rows(
						(
							"INSERT INTO public.author(last_name,first_name,middle_name) VALUES(%s,%s,%s) "
							"RETURNING author_id"
						),
						[d["last_name"], d["first_name"], d["middle_name"] or None],
					)[0]["author_id"]
				user = user or User()
				user.username = d["username"]
				user.is_active = d["active"]
				if d["password"]:
					user.set_password(d["password"])
				user.save()
				Profile.objects.update_or_create(
					user=user, defaults={"role": d["role"], "author_id": aid}
				)
				event(request, "account", "ID " + str(user.pk))
			messages.success(request, "Учётная запись сохранена. ID пользователя: " + str(user.pk))
			return redirect("/accounts/")
		except Conflict:
			form.add_error(
				None, "Учётная запись уже изменена другим администратором. Обновите форму."
			)
		except ValidationError as e:
			form.add_error(None, e)
		except DatabaseError as e:
			form.add_error(None, error_text(e))
	return page(
		request,
		title="Учётная запись" + (" · ID " + str(pk) if pk else ""),
		mode="account_edit",
		form=form,
	)


@login_required
def activity(request):
	admin(request)
	return page(
		request,
		title="Журнал входов и действий",
		mode="activity",
		events=Event.objects.select_related("user")[:300],
	)


@login_required
def reports(request):
	if role(request) not in ("admin", "manager"):
		raise PermissionDenied
	data = rows(
		"SELECT * FROM public.publication_report_data ORDER BY publication_id DESC LIMIT 200"
	)
	return page(
		request,
		title="Сводка публикаций",
		mode="report",
		report=data,
		headers=list(data[0]) if data else [],
		report_rows=[list(r.values()) for r in data],
	)
