"""Редактор статьи. Одной отправкой сохраняем основную запись, библиографию и связанные строки."""

"""One publication form over the existing public schema; no schema changes."""

from django import forms
from django.forms import formset_factory
from django.db import transaction, DatabaseError
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.http import JsonResponse, Http404
from django.template.loader import render_to_string
from .forms import RecordForm
from .metadata import metadata, rows, ident, key, fetch, display
from .models import Ownership
from .fulltext import managed, pdf_bytes, store_pdf

DICTIONARIES = {
	"author",
	"venue",
	"project",
	"keyword",
	"rubric",
	"characteristic",
	"organization",
	"department",
	"classifier",
	"data_source",
}
SECTIONS = [
	(
		"publication_keywords",
		"Ключевые слова",
		"Выберите слова по вводу или добавьте свои. Язык указывается для каждого слова.",
	),
	(
		"publication_rubrics",
		"Рубрики / тематика",
		(
			"Тематика берётся из ваших рубрик. Новую рубрику можно добавить здесь; код и путь —"
			" поля вашей БД."
		),
	),
	(
		"publication_affiliations",
		"Организации авторов в этой публикации",
		"Укажите автора из списка выше и организацию либо подразделение.",
	),
	(
		"publication_characteristics",
		"Дополнительные характеристики",
		"Выберите характеристику и введите значение её типа.",
	),
	(
		"bibliography_references",
		"Список литературы",
		"Добавьте нужное количество источников. Позиция — порядок в списке.",
	),
	("conclusion", "Заключения ОП и КВЭК", "Заполняйте, если есть соответствующее заключение."),
	(
		"publication_status",
		"История статусов",
		"Каждая строка — отдельное событие. Название статуса можно ввести свободно.",
	),
]


def insert(table, data):
	meta = metadata(table)
	data = {
		c["name"]: data[c["name"]]
		for c in meta["columns"]
		if not c["serial"]
		and c["name"] in data
		and (data[c["name"]] is not None or not c["default"])
	}
	return rows(
		"INSERT INTO public."
		+ ident(table)
		+ " ("
		+ ",".join(map(ident, data))
		+ ") VALUES ("
		+ ",".join(["%s"] * len(data))
		+ ") RETURNING *",
		list(data.values()),
	)[0]


def update(table, data, where, args):
	meta = metadata(table)
	assignments = []
	params = []
	for c in meta["columns"]:
		n = c["name"]
		if c["serial"] or n not in data:
			continue
		if data[n] is None and c["default"]:
			assignments.append(ident(n) + "=DEFAULT")
		else:
			assignments.append(ident(n) + "=%s")
			params.append(data[n])
	if assignments:
		rows(
			"UPDATE public." + ident(table) + " SET " + ",".join(assignments) + " WHERE " + where,
			params + args,
		)


def section_meta(table):
	meta = metadata(table)
	if table != "publication_affiliations":
		return meta
	# В форме доступен автор, даже если его участие будет создано только при сохранении.
	author = next(c for c in metadata("publication_authors")["columns"] if c["name"] == "author_id")
	columns = [c for c in meta["columns"] if c["name"] != "participation_id"]
	return {**meta, "columns": [author, *columns]}


def section_rows(table, pid):
	if table == "publication_affiliations":
		return rows(
			"""SELECT af.*, pa.author_id FROM public.publication_affiliations af
			JOIN public.publication_authors pa USING (participation_id)
			WHERE pa.publication_id=%s ORDER BY af.affiliation_id""",
			[pid],
		)
	return rows(
		"SELECT * FROM public." + ident(table) + " WHERE publication_id=%s ORDER BY "
		+ ",".join(map(ident, metadata(table)["pk"])),
		[pid],
	)


class RelatedForm(RecordForm):
	def __init__(self, *args, table, **kwargs):
		meta = section_meta(table)
		meta = {**meta, "columns": [c for c in meta["columns"] if c["name"] != "publication_id"]}
		super().__init__(meta, *args, **kwargs)
		self.fields.pop("version", None)
		self.fields["row_key"] = forms.CharField(required=False, widget=forms.HiddenInput())
		# Поля первичного ключа существующей записи не редактируем.
		if self.initial.get("row_key"):
			for n in meta["pk"]:
				if n in self.fields:
					self.fields[n].disabled = True

	def clean(self):
		data = super().clean()
		if self.meta["name"] == "publication_affiliations" and not self.errors:
			if bool(data.get("organization_id")) == bool(data.get("department_id")):
				raise ValidationError(
					"Укажите либо организацию, либо подразделение — одно из двух."
				)
		return data


def make_sections(request, pid, bundle):
	sections = []
	for table, title, help_text in SECTIONS:
		meta = metadata(table)
		records = section_rows(table, pid) if pid else []
		initial = [dict(r, row_key=key(r, meta)) for r in records]
		if bundle:
			by_key = {r["row_key"]: r for r in initial}
			try:
				count = max(0, min(int(request.POST.get(table + "-TOTAL_FORMS", "0")), 220))
			except ValueError:
				count = 0
			initial = [
				by_key.get(request.POST.get(f"{table}-{i}-row_key", ""), {}) for i in range(count)
			]
		factory = formset_factory(
			RelatedForm, extra=0, can_delete=True, max_num=200, validate_max=True, absolute_max=220
		)
		formset = factory(
			request.POST if bundle else None,
			initial=initial,
			prefix=table,
			form_kwargs={"table": table},
		)
		sections.append(
			{
				"table": table,
				"title": title,
				"help": help_text,
				"formset": formset,
				"records": records,
			}
		)
	return sections


def save_sections(pid, sections, replace_confirmed=False):
	for section in sections:
		table = section["table"]
		meta = metadata(table)
		original = {key(r, meta): r for r in section["records"]}
		used = set()
		pending = []
		for form in section["formset"]:
			if not form.cleaned_data:
				continue
			data = dict(form.cleaned_data)
			old_key = data.pop("row_key", "")
			delete = data.pop("DELETE", False)
			if old_key and old_key not in original and replace_confirmed:
				# После сравнения можно восстановить удалённую строку,
				# но нельзя привязать к статье чужую строку по её ключу.
				from .metadata import where_key

				where, args = where_key(meta, old_key)
				if rows("SELECT 1 FROM public." + ident(table) + " WHERE " + where, args):
					raise ValidationError("Связанная запись не относится к этой публикации.")
				old_key = ""
			if old_key and (old_key not in original or old_key in used):
				raise ValidationError("Связанная запись изменилась. Обновите форму.")
			if old_key:
				used.add(old_key)
			if delete:
				if old_key:
					old = original[old_key]
					rows(
						"DELETE FROM public."
						+ ident(table)
						+ " WHERE "
						+ " AND ".join(ident(n) + "=%s" for n in meta["pk"]),
						[old[n] for n in meta["pk"]],
					)
				continue
			if table == "publication_affiliations":
				links = rows(
					"SELECT participation_id FROM public.publication_authors "
					"WHERE publication_id=%s AND author_id=%s",
					[pid, data.pop("author_id")],
				)
				if not links:
					raise ValidationError("Выбранный автор не участвует в публикации.")
				data.update(links[0])
				if old_key and original[old_key]["participation_id"] != data["participation_id"]:
					# Удаление прежнего соавтора могло каскадно удалить его аффилиацию.
					if not rows("SELECT 1 FROM public.publication_affiliations WHERE affiliation_id=%s",
								[original[old_key]["affiliation_id"]]):
						old_key = ""
			else:
				data["publication_id"] = pid
			pending.append((old_key, data))
		# Пропущенная строка сама по себе не означает удаление.
		if used != set(original):
			if not replace_confirmed:
				raise ValidationError(
					"Не все связанные записи переданы. Обновите форму; введённые данные сохранены на странице."
				)
			for missing in set(original) - used:
				old = original[missing]
				rows(
					"DELETE FROM public."
					+ ident(table)
					+ " WHERE "
					+ " AND ".join(ident(n) + "=%s" for n in meta["pk"]),
					[old[n] for n in meta["pk"]],
				)
		order_col = {
			"bibliography_references": "position",
			"publication_status": "event_order",
		}.get(table)
		if order_col and original:
			offset = (
				max(
					[r[order_col] for r in original.values()]
					+ [d[order_col] for _, d in pending]
					+ [0]
				)
				+ len(pending)
				+ 1
			)
			rows(
				"UPDATE public."
				+ ident(table)
				+ " SET "
				+ ident(order_col)
				+ "="
				+ ident(order_col)
				+ "+%s WHERE publication_id=%s",
				[offset, pid],
			)
		for old_key, data in pending:
			if old_key:
				old = original[old_key]
				update(
					table,
					data,
					" AND ".join(ident(n) + "=%s" for n in meta["pk"]),
					[old[n] for n in meta["pk"]],
				)
			else:
				insert(table, data)


@login_required
def publication_edit(request, value=None):
	from . import views as v

	meta = metadata("publication")
	record = fetch(meta, value) if value else None
	v.enforce(request, "publication", record)
	pid = record["publication_id"] if record else None
	initial = {}
	if not record and v.profile(request).author_id:
		initial["authors"] = str(v.profile(request).author_id)
	form = RecordForm(
		meta, request.POST if request.method == "POST" else None, record=record, initial=initial
	)
	if record and managed(record):
		form.fields.pop("source_file", None)
	form.order_fields(
		[
			"title",
			"publication_year",
			"venue_id",
			"project_id",
			"doi",
			"url",
			"source_file",
			"udc",
			"vak",
			"abstract",
			"authors",
			"version",
		]
	)
	if record and request.method != "POST":
		form.initial["version"] = v.version(meta, record)
	bundle = request.method == "POST" and request.POST.get("publication_bundle") == "1"
	sections = make_sections(request, pid, bundle)
	bib_rows = (
		rows("SELECT * FROM public.bibliographic_description WHERE publication_id=%s", [pid])
		if pid
		else []
	)
	bib_meta = metadata("bibliographic_description")
	bib_meta = {
		**bib_meta,
		"columns": [c for c in bib_meta["columns"] if c["name"] != "publication_id"],
	}
	bibliography = RecordForm(
		bib_meta,
		request.POST if bundle else None,
		prefix="bibliography",
		initial=bib_rows[0] if bib_rows else {},
	)
	bibliography.fields.pop("version", None)
	for f in bibliography.fields.values():
		f.required = False
	status = 200
	conflict = None
	replace_confirmed = (
		request.POST.get("resolve_conflict") == "replace"
		and request.POST.get("confirm_replace") == "on"
	)
	valid = form.is_valid() if request.method == "POST" else False
	if bundle:
		valid = all([bibliography.is_valid(), *[s["formset"].is_valid() for s in sections], valid])
		year = form.cleaned_data.get("publication_year")
		published = bibliography.cleaned_data.get("published_on")
		if year and published and published.year != year:
			bibliography.add_error(
				"published_on",
				f"Дата должна относиться к {year} году. Исправьте дату или год статьи.",
			)
			valid = False
	if request.method == "POST" and valid:
		try:
			# Если не сохранилась хотя бы одна часть карточки, откатываем всю запись в базе.
			with transaction.atomic():
				if record:
					current = fetch(meta, value, lock=True)
					token = (
						request.POST.get("conflict_version", "")
						if replace_confirmed
						else form.cleaned_data["version"]
					)
					v.check_version(meta, current, token)
					v.enforce(request, "publication", current)
				author_ids = form.cleaned_data["authors"]
				if v.role(request) == "author" and v.profile(request).author_id not in author_ids:
					raise ValidationError("В своей публикации оставьте себя в списке авторов.")
				data = {
					c["name"]: form.cleaned_data[c["name"]]
					for c in meta["columns"]
					if c["name"] in form.cleaned_data
				}
				if (data.get("source_file") or "").startswith("pdf/"):
					raise ValidationError("Для файла на сервере используйте поле «PDF статьи».")
				uploaded = request.FILES.get("article_pdf")
				attachment = pdf_bytes(uploaded) if uploaded is not None else None
				if pid:
					# Оба триггера сверяют год сразу. При одновременной правке даты и года
					# снимаем старую дату внутри транзакции, затем записываем новую.
					if (
						bundle
						and bib_rows
						and bib_rows[0]["published_on"]
						and bib_rows[0]["published_on"].year != data.get("publication_year")
					):
						rows(
							"UPDATE public.bibliographic_description SET published_on=NULL WHERE publication_id=%s",
							[pid],
						)
					update("publication", data, "publication_id=%s", [pid])
				else:
					pid = insert("publication", data)["publication_id"]
					Ownership.objects.create(publication_id=pid, user=request.user)
				if bundle:
					# После снятия соавтора у него не должно остаться организаций в статье.
					aff = next(s for s in sections if s["table"] == "publication_affiliations")
					for f in aff["formset"]:
						if (
							f.cleaned_data
							and not f.cleaned_data.get("DELETE")
							and f.cleaned_data.get("author_id") not in author_ids
						):
							raise ValidationError(
								(
									"В организациях указан автор, которого нет в списке авторов публикации. Уберите "
									"эту строку или верните автора."
								)
							)
				v.save_authors(pid, author_ids)
				if bundle:
					for aid in author_ids:
						if (
							f"author_info-{aid}-credited_name" not in request.POST
							and f"author_info-{aid}-corresponding" not in request.POST
						):
							continue
						rows(
							(
								"UPDATE public.publication_authors SET corresponding=%s,credited_name=%s WHERE "
								"publication_id=%s AND author_id=%s"
							),
							[
								request.POST.get(f"author_info-{aid}-corresponding") == "on",
								request.POST.get(f"author_info-{aid}-credited_name", "").strip()
								or None,
								pid,
								aid,
							],
						)
					bib_data = {**bibliography.cleaned_data, "publication_id": pid}
					if any(bibliography.cleaned_data.values()):
						if bib_rows:
							update(
								"bibliographic_description", bib_data, "publication_id=%s", [pid]
							)
						else:
							insert("bibliographic_description", bib_data)
					elif bib_rows:
						rows(
							"DELETE FROM public.bibliographic_description WHERE publication_id=%s",
							[pid],
						)
					save_sections(pid, sections, replace_confirmed=replace_confirmed)
				if attachment is not None:
					file_key = store_pdf(pid, attachment)
					rows(
						"UPDATE public.publication SET source_file=%s WHERE publication_id=%s",
						[file_key, pid],
					)
				v.event(request, "update" if record else "create", "publication " + str(pid))
			messages.success(request, "Публикация и связанные данные сохранены.")
			return redirect(f"/tables/publication/{pid}/")
		except v.Conflict:
			form.add_error(
				None,
				(
					"Изменения не записаны в базу: версия публикации изменилась. Ваш текст остался в "
					"этой форме. Сравните варианты ниже и подтвердите сохранение своего варианта."
				),
			)
			status = 409
			# Сравнение и метку версии получаем под одной блокировкой.
			# Так подтверждение относится именно к показанным данным.
			with transaction.atomic():
				latest = fetch(meta, value, lock=True)
				v.enforce(request, "publication", latest)
				comparisons = []

				def describe(data, table):
					parts = []
					for c in section_meta(table)["columns"]:
						n = c["name"]
						value = data.get(n)
						if c["serial"] or n == "publication_id" or value is None or value == "":
							continue
						if c["fk"]:
							fk = c["fk"]
							found = rows(
								"SELECT * FROM public."
								+ ident(fk["target"])
								+ " WHERE "
								+ ident(fk["target_key"])
								+ "=%s",
								[value],
							)
							if found:
								value = display(found[0]) + " · ID " + str(value)
						parts.append(c["label"] + ": " + str(value))
					return "\n".join(parts) or "Нет данных"

				comparisons.append(
					(
						"Основные сведения",
						describe(latest, "publication"),
						describe(form.cleaned_data, "publication"),
					)
				)
				current_authors = rows(
					(
						"SELECT a.* FROM public.publication_authors pa JOIN public.author a "
						"USING(author_id) WHERE pa.publication_id=%s ORDER BY pa.author_order"
					),
					[pid],
				)
				ours = [
					rows("SELECT * FROM public.author WHERE author_id=%s", [aid])[0]
					for aid in form.cleaned_data["authors"]
				]
				names = lambda values: (
					"\n".join(display(a) + " · ID " + str(a["author_id"]) for a in values)
					or "Нет авторов"
				)
				comparisons.append(("Авторы", names(current_authors), names(ours)))
				if bundle:
					latest_bib = rows(
						"SELECT * FROM public.bibliographic_description WHERE publication_id=%s",
						[pid],
					)
					comparisons.append(
						(
							"Библиографическое описание",
							describe(
								latest_bib[0] if latest_bib else {}, "bibliographic_description"
							),
							describe(bibliography.cleaned_data, "bibliographic_description"),
						)
					)
					for section in sections:
						table = section["table"]
						existing = section_rows(table, pid)
						proposed = [
							f.cleaned_data
							for f in section["formset"]
							if f.cleaned_data and not f.cleaned_data.get("DELETE")
						]
						text = lambda values: (
							"\n\n".join(describe(r, table) for r in values) or "Нет записей"
						)
						comparisons.append((section["title"], text(existing), text(proposed)))
				conflict = {"version": v.version(meta, latest), "comparisons": comparisons}
		except ValidationError as exc:
			form.add_error(None, exc)
			status = 400
		except DatabaseError as exc:
			form.add_error(None, v.error_text(exc))
			status = 400
	author_info = {}
	if bundle:
		for aid in (form["authors"].value() or "").split(","):
			if aid.isdigit():
				author_info[aid] = {
					"corresponding": request.POST.get(f"author_info-{aid}-corresponding") == "on",
					"credited_name": request.POST.get(f"author_info-{aid}-credited_name", ""),
				}
	elif record:
		author_info = {
			str(r["author_id"]): r
			for r in rows(
				(
					"SELECT author_id,corresponding,credited_name FROM public.publication_authors WHERE"
					" publication_id=%s"
				),
				[pid],
			)
		}
	return render(
		request,
		"publication.html",
		v.context(
			request,
			title="Изменить публикацию" if record else "Добавить публикацию",
			form=form,
			bibliography=bibliography,
			sections=sections,
			record_key=value,
			has_pdf=bool(record and managed(record)),
			reselect_pdf=bool(request.FILES),
			author_info=author_info,
			conflict=conflict,
		),
		status=status,
	)


@login_required
def quick_create(request, table):
	from . import views as v

	if table not in DICTIONARIES:
		raise Http404
	if v.role(request) not in ("admin", "manager", "author"):
		raise PermissionDenied
	data = request.POST.copy() if request.method == "POST" else None
	if data is not None and table == "keyword" and not data.get("search_form"):
		data["search_form"] = " ".join(data.get("original_text", "").lower().split())
	form = RecordForm(metadata(table), data)
	form.fields.pop("version", None)
	if table == "keyword":
		form.fields["search_form"].required = False
		form.fields[
			"search_form"
		].help_text = (
			"Если пусто, заполняется из исходного написания: нижний регистр, без лишних пробелов."
		)
	status = 200
	if request.method == "POST" and form.is_valid():
		try:
			with transaction.atomic():
				record = insert(table, form.cleaned_data)
				v.event(request, "create", table + " " + key(record, metadata(table)))
			return JsonResponse(
				{
					"result": {
						"id": record[metadata(table)["pk"][0]],
						"text": display(record) + " · ID " + key(record, metadata(table)),
					}
				},
				status=201,
			)
		except DatabaseError as exc:
			form.add_error(None, v.error_text(exc))
			status = 400
	elif request.method == "POST":
		status = 400
	return JsonResponse(
		{
			"html": render_to_string(
				"quick_create.html",
				{"form": form, "table": table, "title": metadata(table)["title"]},
				request=request,
			)
		},
		status=status,
	)
