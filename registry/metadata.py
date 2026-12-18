"""Чтение структуры таблиц PostgreSQL и общие операции с ключами и строками."""

import json
import re

from django.db import connection
from django.http import Http404

TABLE_LABELS = {
	"author": "Авторы",
	"characteristic": "Характеристики",
	"classifier": "Классификаторы",
	"data_source": "Источники данных",
	"keyword": "Ключевые слова",
	"organization": "Организации",
	"project": "Проекты",
	"rubric": "Рубрики",
	"venue": "Издания",
	"author_education": "Обучение авторов",
	"author_identifiers": "Идентификаторы авторов",
	"author_name_variants": "Варианты имён",
	"classifier_rubrics": "Состав классификаторов",
	"department": "Подразделения",
	"parser": "Данные парсеров",
	"publication": "Публикации",
	"venue_identifiers": "Идентификаторы изданий",
	"venue_metrics": "Показатели изданий",
	"author_affiliations": "Принадлежность авторов",
	"publication_authors": "Авторы публикаций",
	"bibliographic_description": "Библиографическое описание",
	"bibliography_references": "Список литературы",
	"conclusion": "Заключения ОП и КВЭК",
	"publication_characteristics": "Характеристики публикаций",
	"publication_keywords": "Ключевые слова публикаций",
	"publication_status": "История статусов",
	"import_record": "Полученные записи",
	"publication_rubrics": "Рубрики публикаций",
	"publication_affiliations": "Аффилиации в публикациях",
}
LABELS = dict(
	x.split("=", 1)
	for x in """last_name=Фамилия
first_name=Имя
middle_name=Отчество
name=Название
title=Название
code=Код
version=Версия
value_type=Тип значения
url=Ссылка
original_text=Исходное написание
search_form=Форма для поиска
language=Язык
internal_id=Внутренний номер
path=Путь рубрики
kind=Вид
category=Категория обучения
valid_from=Начало периода
valid_to=Конец периода (не включительно)
scheme=Система идентификатора
value=Значение
spelling=Вариант имени
raw_data=Исходные данные JSON
publication_year=Год публикации
doi=DOI
source_file=Путь или ссылка на исходный файл
udc=УДК
vak=ВАК
abstract=Аннотация
rating_system=Система рейтинга
subject_category=Предметная категория
confirmed=Подтверждено
received_at=Получено
rating_url=Ссылка на рейтинг
rating_updated_on=Дата обновления рейтинга
position=Должность / позиция
author_order=Порядок автора
corresponding=Ответственный автор
credited_name=Имя в публикации
published_on=Дата публикации
volume=Том
issue=Выпуск
pages=Страницы
citation=Библиографическая запись
document_number=Номер документа
issued_on=Дата выдачи
status_name=Статус
changed_at=Дата изменения
event_order=Порядок события
method=Метод назначения
assigned_at=Дата назначения
review_state=Состояние проверки""".splitlines()
)
ID_LABELS = {
	"participation_id": "Автор в публикации",
	"author_id": "Автор",
	"publication_id": "Публикация",
	"project_id": "Проект",
	"venue_id": "Издание",
	"organization_id": "Организация",
	"department_id": "Подразделение",
	"characteristic_id": "Характеристика",
	"keyword_id": "Ключевое слово",
	"source_id": "Источник данных",
	"parser_id": "Парсер",
	"rubric_id": "Рубрика",
	"classifier_id": "Классификатор",
}


def label(name):
	return LABELS.get(name, ID_LABELS.get(name, name))


def ident(name):
	if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
		raise ValueError("Недопустимый SQL-идентификатор")
	return '"' + name + '"'


def rows(sql, args=()):
	with connection.cursor() as c:
		c.execute(sql, args)
		if not c.description:
			return []
		names = [x[0] for x in c.description]
		json_columns = {x[0] for x in c.description if x.type_code in (114, 3802)}
		return [
			{
				n: json.loads(v) if n in json_columns and isinstance(v, str) else v
				for n, v in zip(names, r)
			}
			for r in c.fetchall()
		]


def tables():
	return [
		x["tablename"]
		for x in rows(
			"SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
		)
	]


def metadata(table):
	if table not in tables():
		raise Http404
	columns = rows(
		"""SELECT column_name AS name, data_type AS type, is_nullable='YES' AS nullable,
        column_default AS default FROM information_schema.columns
        WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position""",
		[table],
	)
	pk = [
		x["name"]
		for x in rows(
			"""SELECT a.attname AS name FROM pg_index i
        CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(num,ord)
        JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.num
        WHERE i.indrelid=%s::regclass AND i.indisprimary ORDER BY k.ord""",
			["public." + table],
		)
	]
	fks = rows(
		"""SELECT a.attname AS name, ft.relname AS target, fa.attname AS target_key
        FROM pg_constraint co JOIN pg_class ft ON ft.oid=co.confrelid
        CROSS JOIN LATERAL unnest(co.conkey,co.confkey) k(localnum,foreignnum)
        JOIN pg_attribute a ON a.attrelid=co.conrelid AND a.attnum=k.localnum
        JOIN pg_attribute fa ON fa.attrelid=co.confrelid AND fa.attnum=k.foreignnum
        WHERE co.contype='f' AND co.conrelid=%s::regclass""",
		["public." + table],
	)
	links = {x["name"]: x for x in fks}
	for col in columns:
		col.update(
			label=label(col["name"]),
			serial=bool(col["default"] and col["default"].startswith("nextval(")),
			fk=links.get(col["name"]),
		)
	return {"name": table, "title": TABLE_LABELS.get(table, table), "columns": columns, "pk": pk}


def key(row, meta):
	return ",".join(str(row[n]) for n in meta["pk"])


def where_key(meta, value):
	parts = value.split(",")
	if len(parts) != len(meta["pk"]) or not all(re.fullmatch(r"\d+", p) for p in parts):
		raise Http404
	return " AND ".join(ident(n) + "=%s" for n in meta["pk"]), [int(p) for p in parts]


def fetch(meta, value, lock=False):
	w, args = where_key(meta, value)
	result = rows(
		"SELECT *, xmin::text AS _version FROM public."
		+ ident(meta["name"])
		+ " WHERE "
		+ w
		+ (" FOR UPDATE" if lock else ""),
		args,
	)
	if not result:
		raise Http404
	return result[0]


def display(row):
	if "last_name" in row:
		return " ".join(
			str(row.get(k) or "") for k in ["last_name", "first_name", "middle_name"]
		).strip()
	if "original_text" in row:
		return str(row["original_text"]) + " · " + str(row.get("language") or "язык не указан")
	if "path" in row and "code" in row:
		return (
			str(row.get("code", "")) + " · " + str(row.get("name", "")) + " · " + str(row["path"])
		)
	if "kind" in row and "title" in row:
		return str(row["title"]) + " · " + str(row["kind"])
	if "value_type" in row and "name" in row:
		return str(row["name"]) + " · " + str(row["value_type"])
	for n in [
		"title",
		"name",
		"original_text",
		"spelling",
		"citation",
		"status_name",
		"code",
		"value",
	]:
		if row.get(n):
			return str(row[n])[:180]
	return " / ".join(str(v) for k, v in row.items() if not k.startswith("_"))[:180]
