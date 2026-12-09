"""Отчёт 3б. Отбираем статьи, показываем предпросмотр и заполняем копию шаблона Excel."""

import json
import re
from datetime import date
from pathlib import Path

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from openpyxl.utils import get_column_letter

from . import contract_exports
from .metadata import rows
from .reports import Parameters
from .views import context, role


from openpyxl import load_workbook
from copy import copy
from io import BytesIO
from datetime import datetime

TEMPLATE = Path(__file__).with_name("journal26.xlsx")
FORMS = {
	"articles": dict(
		headers=[c.value for c in load_workbook(TEMPLATE).active[1]],
		years=1,
		ext="xlsx",
		title="Статьи в журналах",
	)
}
MAPPING = {
	"articles": dict(
		A="department",
		B="number",
		C="title",
		D="doi",
		E="credited",
		F="authors",
		G="author_count",
		H="journal",
		I="journal_type",
		L="vak",
		Q="publisher",
		R="city",
		S="country",
		T="article_type",
		V="issn",
		W="eissn",
		X="core",
		AD="published_on",
		AE="year",
		AF="citation",
		AG="url",
		AH="indexes",
		AL="op",
		AM="kvek",
	)
}


def excel26(year, records):
	book = load_workbook(TEMPLATE)
	sheet = book.active
	sheet.title = str(year)
	# Первая строка шаблона занята заголовками.
	for n, record in enumerate(records, 2):
		sheet.row_dimensions[n].height = 110
		for j, value in enumerate(record, 1):
			cell = sheet.cell(n, j)
			cell._style = copy(sheet.cell(2, j)._style)
			if not value:
				continue
			cell.value = value
			cell.data_type = "s"
			if j in (2, 7, 11, 31) and re.fullmatch("[0-9]{1,9}", value):
				cell.value = int(value)
			if j == 30:
				for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
					try:
						cell.value = datetime.strptime(value, fmt).date()
					except ValueError:
						continue
					cell.number_format = "dd.mm.yyyy"
					break
			if j == 33 and value.startswith(("https://", "http://")):
				cell.hyperlink = value
	out = BytesIO()
	book.save(out)
	return out.getvalue()


def get_candidates(first_year, year, author, student_params):
	sql = (
		"\n"
		"        SELECT p.publication_id, p.title, p.doi, p.url, p.vak, p.source_file,\n"
		"               r.journal_name AS journal, r.publication_year AS year, b.citation, "
		"b.published_on,\n"
		"               b.volume, b.issue, b.pages, au.authors, au.credited, "
		"au.author_count,\n"
		"               aff.department, aff.organizations, facts.characteristics, "
		"ids.issn, ids.eissn,\n"
		"               opinions.op, opinions.kvek, {student_names} AS students\n"
		"        FROM public.publication p JOIN public.venue v ON v.venue_id=p.venue_id "
		"JOIN public.publication_report_data r USING (publication_id)\n"
		"        LEFT JOIN public.bibliographic_description b USING (publication_id)\n"
		"        LEFT JOIN LATERAL (\n"
		"            SELECT string_agg(concat_ws(' '"
		",a.last_name,a.first_name,a.middle_name), ', ' ORDER BY pa.author_order) AS "
		"authors,\n"
		"                   string_agg(coalesce(nullif(pa.credited_name,''),concat_ws(' '"
		",a.last_name,a.first_name,a.middle_name)), ', ' ORDER BY pa.author_order) AS "
		"credited,\n"
		"                   count(*) AS author_count\n"
		"            FROM public.publication_authors pa JOIN public.author a "
		"USING(author_id)\n"
		"            WHERE pa.publication_id=p.publication_id\n"
		"        ) au ON true\n"
		"        LEFT JOIN LATERAL (\n"
		"            SELECT string_agg(DISTINCT d.name, ', ' ORDER BY d.name) department,\n"
		"                   string_agg(DISTINCT o.name, ', ' ORDER BY o.name) "
		"organizations\n"
		"            FROM public.publication_affiliations f "
		"JOIN public.publication_authors ap USING(participation_id) LEFT JOIN public.department d "
		"USING(department_id)\n"
		"            JOIN public.organization o ON "
		"o.organization_id=coalesce(f.organization_id,d.organization_id)\n"
		"            WHERE ap.publication_id=p.publication_id\n"
		"        ) aff ON true\n"
		"        LEFT JOIN LATERAL (\n"
		"            SELECT jsonb_object_agg(lower(trim(c.name)), pc.value) "
		"characteristics\n"
		"            FROM public.publication_characteristics pc JOIN public.characteristic "
		"c USING(characteristic_id)\n"
		"            WHERE pc.publication_id=p.publication_id\n"
		"        ) facts ON true\n"
		"        LEFT JOIN LATERAL (\n"
		"            SELECT string_agg(value, ', ' ORDER BY value) FILTER (WHERE scheme="
		"'ISSN') issn,\n"
		"                   string_agg(value, ', ' ORDER BY value) FILTER (WHERE scheme="
		"'EISSN') eissn\n"
		"            FROM public.venue_identifiers WHERE venue_id=p.venue_id\n"
		"        ) ids ON true\n"
		"        LEFT JOIN LATERAL (\n"
		"            SELECT string_agg(info, '; ' ORDER BY conclusion_id) FILTER (WHERE "
		"kind='OP') op,\n"
		"                   string_agg(info, '; ' ORDER BY conclusion_id) FILTER (WHERE "
		"kind='KVEK') kvek\n"
		"            FROM (SELECT kind, conclusion_id, nullif(concat_ws(' ', "
		"document_number,\n"
		"                   to_char(issued_on,'DD.MM.YYYY')),'') info FROM "
		"public.conclusion\n"
		"                   WHERE publication_id=p.publication_id AND confirmed IS "
		"DISTINCT FROM false) c\n"
		"        ) opinions ON true\n"
		"        {student_join}\n"
		"        WHERE lower(trim(v.kind)) IN ('журнал','научный журнал','journal') AND "
		"r.publication_year BETWEEN %s AND %s\n"
		"    "
	)
	student_join = ""
	args = []
	if student_params:
		student_join = """JOIN public.report_author_groups(%s,NULL,%s::text[]) sg
                          ON sg.publication_id=p.publication_id AND sg.has_internal_student"""
		args.extend(student_params)
	sql = sql.format(
		student_join=student_join, student_names="sg.student_authors" if student_params else "NULL"
	)
	args.extend([first_year, year])
	if author:
		sql += (
			" AND EXISTS (SELECT 1 FROM public.publication_authors WHERE "
			"publication_id=p.publication_id AND author_id=%s)"
		)
		args.append(author)
	return rows(sql + " ORDER BY r.publication_year DESC, p.title, p.publication_id", args)


def values_for(kind, item, number):
	facts = item["characteristics"] or {}
	if isinstance(facts, str):
		facts = json.loads(facts)
	indexes = [
		label
		for key, label in [
			("wos", "Web of Science"),
			("scopus", "Scopus"),
			("rinc", "РИНЦ"),
			("rsci", "RSCI"),
		]
		if str(facts.get(key) or "").strip().lower() not in ("", "false", "0", "нет")
	]

	def join(parts, separator=", "):
		return separator.join(str(v) for v in parts if v)

	data = dict(
		item,
		number=number,
		indexes=join(indexes),
		published_on=item["published_on"].strftime("%d.%m.%Y") if item["published_on"] else "",
		issue_pages=join(
			[
				prefix + str(item[k])
				for k, prefix in [("volume", "Т. "), ("issue", "№ "), ("pages", "С. ")]
				if item[k]
			]
		),
	)
	data["citation_url"] = join(
		[
			item["citation"]
			or join([item["title"], item["journal"], data["issue_pages"], item["year"]]),
			item["url"],
		],
		" · ",
	)
	vak = str(item["vak"] or "").strip().lower()
	if vak in ("true", "да", "1"):
		data["vak"] = "Да"
	elif vak in ("false", "нет", "0"):
		data["vak"] = "Нет"
	data["student_indexes"] = join((["ВАК"] if vak and data["vak"] != "Нет" else []) + indexes)
	data["vak"] = {True: "да", False: "нет"}.get(item["vak"], data["vak"])
	if item["issn"] == "1818-0442":
		data.update(
			city="Томск",
			country="Россия",
			publisher="Томский государственный университет систем управления и радиоэлектроники",
			journal_type="русский",
		)
	data["article_type"] = facts.get("тип статьи", "научная статья (Article)")
	data["core"] = facts.get("rinc_core")
	data["published_on"] = data["published_on"] or facts.get("дата электронной публикации")
	data["department"] = facts.get("подразд-ние") or item["department"]
	mapping = MAPPING[kind]
	result = []
	for i, header in enumerate(FORMS[kind]["headers"], 1):
		field = mapping.get(get_column_letter(i))
		value = data.get(field) if field else None
		if value is None or value == "":
			value = facts.get(header.strip(" *").lower())
		result.append("" if value is None else str(value))
	return result


@login_required
def contract_report(request):
	if role(request) not in ("admin", "manager"):
		raise PermissionDenied
	params = request.GET
	kind = "articles"
	if kind not in FORMS:
		return HttpResponse("Неизвестная форма", status=400)
	spec = FORMS[kind]
	fields = ["author"] + (["organization", "categories"] if kind == "students" else [])
	search = Parameters(fields, params if "year" in params else None)
	search.fields["author"].required = False
	search.fields["author"].choices = [
		("", "Все авторы"),
		*list(search.fields["author"].choices)[1:],
	]
	search.fields["year"] = forms.IntegerField(
		label="Отчётный год", initial=date.today().year, min_value=1, max_value=9999
	)
	search.order_fields(["year", *fields])
	candidates, preview, error = [], [], ""
	if search.is_valid():
		filters = search.cleaned_data
		year = filters["year"]
		student = [filters["organization"], filters["categories"]] if kind == "students" else None
		candidates = get_candidates(
			max(1, year - spec["years"] + 1), year, filters["author"], student
		)
		if request.method == "POST":
			if "cells" in request.POST or "export" in request.POST:
				try:
					if request.POST.get("cells"):
						edited = json.loads(request.POST["cells"])
					else:
						edited = [
							{"id": int(name[4:]), "values": request.POST.getlist(name)}
							for name in request.POST
							if name.startswith("row-")
						]
					if not isinstance(edited, list) or not edited:
						raise ValueError
					# Номера из браузера сверяем с выборкой за текущий год и по выбранному автору.
					available = {r["publication_id"] for r in candidates}
					seen = set()
					records = []
					for row in edited:
						key = row["id"]
						cells = row["values"]
						if (
							type(key) is not int
							or key not in available
							or key in seen
							or not isinstance(cells, list)
							or len(cells) != len(spec["headers"])
						):
							raise ValueError
						if any(
							not isinstance(c, str)
							or len(c) > 32767
							or re.search(
								r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", c
							)
							for c in cells
						):
							raise ValueError
						seen.add(key)
						records.append(cells)
				except (ValueError, TypeError, KeyError, UnicodeError):
					return HttpResponse(
						"Состав отчёта изменился или содержит недопустимые значения. Вернитесь к выбору публикаций.",
						status=400,
					)
				ext = spec["ext"]
				if ext == "xlsx":
					payload = excel26(year, records)
					mime = "spreadsheetml.sheet"
				else:
					payload = contract_exports.word(spec, year, records)
					mime = "wordprocessingml.document"
				response = HttpResponse(
					payload, content_type="application/vnd.openxmlformats-officedocument." + mime
				)
				response["Content-Disposition"] = (
					f'attachment; filename="Prilozh_3b_1_4_{year}.{ext}"'
				)
				return response
			selected = set(request.POST.getlist("publication"))
			for item in candidates:
				if str(item["publication_id"]) in selected:
					preview.append(
						{
							"id": item["publication_id"],
							"values": values_for(kind, item, len(preview) + 1),
						}
					)
			if len(selected) != len(preview) or not preview:
				preview = []
				error = "Выберите публикации из текущего списка."
	return render(
		request,
		"journal26.html",
		context(
			request,
			title="Статьи в журналах",
			kind=kind,
			spec=spec,
			choices=[(k, v["title"]) for k, v in FORMS.items()],
			search=search,
			candidates=candidates,
			preview=preview,
			bulk_export=len(preview) * len(spec["headers"]) > 900,
			error=error,
		),
	)
