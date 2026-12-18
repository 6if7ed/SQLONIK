"""Приложение 3б, пункт 1.4. Статьи в журналах за выбранный год."""

import json
import re
from copy import copy
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .metadata import rows
from .views import context, role

TEMPLATE = Path(__file__).with_name("journal26.xlsx")
HEADERS = [cell.value for cell in load_workbook(TEMPLATE).active[1]]
COLUMNS = dict(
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


class ReportForm(forms.Form):
	year = forms.IntegerField(label="Отчётный год", min_value=1, max_value=9999)
	author = forms.TypedChoiceField(label="Автор", required=False, coerce=int, empty_value=None)

	def __init__(self, data=None):
		super().__init__(data)
		self.fields["year"].initial = date.today().year
		authors = rows("""
			SELECT author_id, concat_ws(' ', last_name, first_name, middle_name) AS name
			FROM public.author
			ORDER BY name, author_id
		""")
		self.fields["author"].choices = [("", "Все авторы")] + [
			(row["author_id"], f"{row['name']} · ID {row['author_id']}") for row in authors
		]


def excel26(year, records):
	book = load_workbook(TEMPLATE)
	sheet = book.active
	sheet.title = str(year)
	for n, record in enumerate(records, 2):
		sheet.row_dimensions[n].height = 110
		for j, value in enumerate(record, 1):
			cell = sheet.cell(n, j)
			cell._style = copy(sheet.cell(2, j)._style)
			if not value:
				continue
			# Текст из формы не должен превращаться в формулу Excel.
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


def get_candidates(year, author):
	query = """
		SELECT p.publication_id, p.title, p.doi, p.url, p.vak,
		       r.journal_name AS journal, r.publication_year AS year,
		       b.citation, b.published_on, au.authors, au.credited, au.author_count,
		       aff.department, facts.characteristics, ids.issn, ids.eissn, opinions.op, opinions.kvek
		FROM public.publication p
		JOIN public.venue v ON v.venue_id = p.venue_id
		JOIN public.publication_report_data r USING (publication_id)
		LEFT JOIN public.bibliographic_description b USING (publication_id)
		LEFT JOIN LATERAL (
			SELECT string_agg(full_name, ', ' ORDER BY author_order) AS authors,
			       string_agg(coalesce(nullif(credited_name, ''), full_name), ', '
			                  ORDER BY author_order) AS credited,
			       count(*) AS author_count
			FROM (
				SELECT concat_ws(' ', a.last_name, a.first_name, a.middle_name) AS full_name,
				       pa.credited_name, pa.author_order
				FROM public.publication_authors pa
				JOIN public.author a USING (author_id)
				WHERE pa.publication_id = p.publication_id
			) names
		) au ON true
		LEFT JOIN LATERAL (
			SELECT string_agg(DISTINCT d.name, ', ' ORDER BY d.name) AS department
			FROM public.publication_affiliations f
			JOIN public.publication_authors ap USING (participation_id)
			JOIN public.department d USING (department_id)
			WHERE ap.publication_id = p.publication_id
		) aff ON true
		LEFT JOIN LATERAL (
			SELECT jsonb_object_agg(lower(trim(c.name)), pc.value) AS characteristics
			FROM public.publication_characteristics pc
			JOIN public.characteristic c USING (characteristic_id)
			WHERE pc.publication_id = p.publication_id
		) facts ON true
		LEFT JOIN LATERAL (
			SELECT string_agg(value, ', ' ORDER BY value) FILTER (WHERE scheme = 'ISSN') AS issn,
			       string_agg(value, ', ' ORDER BY value) FILTER (WHERE scheme = 'EISSN') AS eissn
			FROM public.venue_identifiers
			WHERE venue_id = p.venue_id
		) ids ON true
		LEFT JOIN LATERAL (
			SELECT string_agg(info, '; ' ORDER BY conclusion_id) FILTER (WHERE kind = 'OP') AS op,
			       string_agg(info, '; ' ORDER BY conclusion_id) FILTER (WHERE kind = 'KVEK') AS kvek
			FROM (
				SELECT kind, conclusion_id,
				       nullif(concat_ws(' ', document_number, to_char(issued_on,'DD.MM.YYYY')), '') AS info
				FROM public.conclusion
				WHERE publication_id = p.publication_id AND confirmed IS DISTINCT FROM false
			) c
		) opinions ON true
		WHERE lower(trim(v.kind)) IN ('журнал', 'научный журнал', 'journal')
		  AND r.publication_year = %s
	"""
	args = [year]
	if author:
		# Условие отбирает статьи, но в отчёте остаются все соавторы.
		query += """
			AND EXISTS (
				SELECT 1 FROM public.publication_authors
				WHERE publication_id = p.publication_id AND author_id = %s
			)
		"""
		args.append(author)
	return rows(query + " ORDER BY p.title, p.publication_id", args)


def values_for(item, number):
	facts = item["characteristics"] or {}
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

	data = dict(item, number=number, indexes=", ".join(indexes))
	published = item["published_on"]
	data["published_on"] = (
		published.strftime("%d.%m.%Y") if published else facts.get("дата электронной публикации")
	)
	vak = str(item["vak"] or "").strip().lower()
	if vak in ("true", "да", "1"):
		data["vak"] = "Да"
	elif vak in ("false", "нет", "0"):
		data["vak"] = "Нет"
	if item["issn"] == "1818-0442":
		data.update(
			city="Томск",
			country="Россия",
			publisher="Томский государственный университет систем управления и радиоэлектроники",
			journal_type="русский",
		)
	data["article_type"] = facts.get("тип статьи", "научная статья (Article)")
	data["core"] = facts.get("rinc_core")
	data["department"] = facts.get("подразд-ние") or item["department"]
	result = []
	for i, header in enumerate(HEADERS, 1):
		field = COLUMNS.get(get_column_letter(i))
		value = data.get(field) if field else None
		if value is None or value == "":
			value = facts.get(header.strip(" *").lower())
		result.append("" if value is None else str(value))
	return result


def export_rows(post, candidates):
	if post.get("cells"):
		edited = json.loads(post["cells"])
	else:
		edited = [
			{"id": int(name[4:]), "values": post.getlist(name)}
			for name in post
			if name.startswith("row-")
		]
	if not isinstance(edited, list) or not edited:
		raise ValueError
	# Принимаем только статьи из выборки по году и автору.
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
			or len(cells) != len(HEADERS)
		):
			raise ValueError
		if any(
			not isinstance(c, str)
			or len(c) > 32767
			or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", c)
			for c in cells
		):
			raise ValueError
		seen.add(key)
		records.append(cells)
	return records


@login_required
def contract_report(request):
	if role(request) not in ("admin", "manager"):
		raise PermissionDenied
	search = ReportForm(request.GET if "year" in request.GET else None)
	candidates, preview, error = [], [], ""
	if search.is_valid():
		year = search.cleaned_data["year"]
		candidates = get_candidates(year, search.cleaned_data["author"])
		if request.method == "POST":
			if "cells" in request.POST or "export" in request.POST:
				try:
					records = export_rows(request.POST, candidates)
				except (ValueError, TypeError, KeyError):
					return HttpResponse(
						"Состав отчёта изменился или содержит недопустимые значения. Вернитесь к выбору публикаций.",
						status=400,
					)
				response = HttpResponse(
					excel26(year, records),
					content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
				)
				response["Content-Disposition"] = (
					f'attachment; filename="Prilozh_3b_1_4_{year}.xlsx"'
				)
				return response
			selected = set(request.POST.getlist("publication"))
			for item in candidates:
				if str(item["publication_id"]) in selected:
					preview.append(
						{
							"id": item["publication_id"],
							"values": values_for(item, len(preview) + 1),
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
			headers=HEADERS,
			search=search,
			candidates=candidates,
			preview=preview,
			bulk_export=len(preview) * len(HEADERS) > 900,
			error=error,
		),
	)
