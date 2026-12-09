from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import HttpResponse
from django.shortcuts import render
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from .metadata import rows
from .views import context, role

# Порядок аргументов задан функциями PostgreSQL.
REPORTS = {
	"projects": ("Публикации по проектам", "report_project_publications", ()),
	"rcni": (
		"Публикации РЦНИ за пять лет",
		"get_rcni_articles_report",
		("organization", "department"),
	),
	"students": (
		"Публикации студентов",
		"report_student_articles",
		("organization", "categories", "department"),
	),
	"vak": (
		"Статьи студентов в журналах ВАК",
		"report_student_vak_articles",
		("organization", "categories", "department"),
	),
	"indexes": (
		"Публикации автора в WoS и Scopus",
		"report_author_wos_scopus",
		("author", "organization", "department"),
	),
}
LABELS = dict(
	publication_type="Вид публикации",
	project_name="Проект",
	article_title="Название публикации",
	rcni="Уровень РЦНИ",
	publication_year="Год",
	current_status="Статус",
	journal_name="Издание",
	doi="DOI",
	internal_authors="Авторы организации",
	external_authors="Внешние авторы",
	wos="WoS",
	scopus="Scopus",
	bibliography="Библиографическое описание",
	student_authors="Студенты",
	speciality="Специальность",
	rcni_level="Уровень РЦНИ",
	all_authors="Авторы организации",
)


class Parameters(forms.Form):
	def __init__(self, names, *args):
		super().__init__(*args)
		for name in names:
			if name == "categories":
				categories = rows(
					"SELECT DISTINCT category FROM public.author_education ORDER BY category"
				)
				self.fields[name] = forms.MultipleChoiceField(
					label="Категории обучения",
					choices=[(r["category"], r["category"]) for r in categories],
					widget=forms.CheckboxSelectMultiple,
				)
			else:
				query, label = {
					"author": (
						(
							"SELECT author_id AS id, concat_ws(' ',last_name,first_name,middle_name) AS name "
							"FROM public.author"
						),
						"Автор",
					),
					"organization": (
						"SELECT organization_id AS id, name FROM public.organization",
						"Организация",
					),
					"department": (
						(
							"SELECT d.department_id AS id, d.name || ' · ' || o.name AS name FROM "
							"public.department d JOIN public.organization o USING (organization_id)"
						),
						"Подразделение",
					),
				}[name]
				options = [
					(r["id"], f"{r['name']} · ID {r['id']}")
					for r in rows(query + " ORDER BY name, id")
				]
				self.fields[name] = forms.TypedChoiceField(
					label=label,
					required=name != "department",
					coerce=int,
					empty_value=None,
					choices=[
						("", "Все подразделения" if name == "department" else "Выберите из списка"),
						*options,
					],
				)

	def clean(self):
		values = super().clean()
		if (
			values.get("department")
			and values.get("organization")
			and not rows(
				"SELECT 1 FROM public.department WHERE department_id=%s AND organization_id=%s",
				[values["department"], values["organization"]],
			)
		):
			self.add_error("department", "Выберите подразделение указанной организации.")
		return values


@login_required
def build_report(request):
	if role(request) not in ("admin", "manager"):
		raise PermissionDenied
	kind = request.GET.get("kind", "projects")
	if kind not in REPORTS:
		return HttpResponse("Неизвестный вид отчёта", status=400)
	title, function, names = REPORTS[kind]
	run = request.GET.get("run") == "1"
	form = Parameters(names, request.GET if run else None)
	headers, records = [], []
	if run and form.is_valid():
		args = [form.cleaned_data[n] for n in names]
		with connection.cursor() as cursor:
			cursor.execute(
				f"SELECT * FROM public.{function}(" + ",".join(["%s"] * len(args)) + ")", args
			)
			headers = [LABELS[c.name] for c in cursor.description]
			records = cursor.fetchall()
		if request.GET.get("format") == "xlsx":
			book = Workbook()
			sheet = book.active
			sheet.title = "Отчёт"
			sheet.append(headers)
			for row_index, record in enumerate(records, start=2):
				sheet.append(record)
				for column_index, value in enumerate(record, start=1):
					if isinstance(value, str):
						sheet.cell(row_index, column_index).data_type = "s"
			sheet.freeze_panes = "A2"
			sheet.auto_filter.ref = sheet.dimensions
			for i, header in enumerate(headers, 1):
				sheet.column_dimensions[get_column_letter(i)].width = min(
					65, max(len(header) + 3, 22)
				)
			response = HttpResponse(
				content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
			)
			response["Content-Disposition"] = f'attachment; filename="slonik-{kind}.xlsx"'
			book.save(response)
			return response
	query = request.GET.copy()
	query["format"] = "xlsx"
	return render(
		request,
		"reports.html",
		context(
			request,
			title="Отчёты",
			choices=[(k, v[0]) for k, v in REPORTS.items()],
			kind=kind,
			report_title=title,
			params=form,
			headers=headers,
			records=records,
			export_query=query.urlencode(),
		),
	)
