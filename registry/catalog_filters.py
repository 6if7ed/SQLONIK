"""Условия поиска статей. Каждый заполненный фильтр добавляет условие AND."""


def apply_filters(params, conditions, args):
	fields = []
	errors = []

	def field(key, label, hint="", kind="text", choices=(), maximum=9999):
		value = params.get(key, "").strip()[:300]
		fields.append(
			dict(
				name=key,
				label=label,
				hint=hint,
				type=kind,
				choices=choices,
				value=value,
				max=maximum,
			)
		)
		return value

	def number(key, label, expr, maximum=9999):
		value = field(key, label, "", kind="number", maximum=maximum)
		if not value:
			return
		if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= maximum:
			errors.append("Проверьте поле «" + label + "».")
			return
		conditions.append(expr + " %s")
		args.append(int(value))
		return int(value)

	def text(key, label, expr, hint=""):
		value = field(key, label, hint)
		if value:
			# Знаки % и _ в пользовательском тексте должны искаться буквально.
			conditions.append(expr)
			args.append(
				"%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
			)

	text("title", "Название статьи", "t.title ILIKE %s", "Слова из названия")
	text(
		"author",
		"Автор или соавтор",
		(
			"EXISTS (SELECT 1 FROM public.publication_authors pa JOIN public.author a "
			"USING(author_id)\n"
			"        WHERE pa.publication_id=t.publication_id AND concat_ws(' '"
			",a.last_name,a.first_name,a.middle_name,pa.credited_name) ILIKE %s)"
		),
		"Фамилия или ФИО",
	)
	text(
		"journal",
		"Журнал или издание",
		"EXISTS (SELECT 1 FROM public.venue v WHERE v.venue_id=t.venue_id AND v.title ILIKE %s)",
	)
	low = number("year_from", "Год от", "t.publication_year >=")
	high = number("year_to", "Год до", "t.publication_year <=")
	if low and high and low > high:
		errors.append("Начальный год не может быть больше конечного.")
	number("year", "Точный год", "t.publication_year =")
	text("doi", "DOI", "t.doi ILIKE %s", "10.21293")
	text(
		"keyword",
		"Ключевое слово",
		(
			"EXISTS (SELECT 1 FROM public.publication_keywords pk JOIN public.keyword k "
			"USING(keyword_id) WHERE pk.publication_id=t.publication_id AND k.original_text "
			"ILIKE %s)"
		),
	)
	text("abstract", "Аннотация", "t.abstract ILIKE %s")
	for key, label, col in [
		("language", "Язык", "language"),
		("volume", "Том", "volume"),
		("issue", "Номер выпуска", "issue"),
		("pages", "Страницы", "pages"),
		("citation", "Библиографическая ссылка", "citation"),
	]:
		if key in ("volume", "issue"):
			val = field(key, label)
			if val:
				conditions.append(
					f"EXISTS (SELECT 1 FROM public.bibliographic_description b WHERE b.publication_id=t.publication_id AND b.{col}::text = %s)"
				)
				args.append(val)
		else:
			text(
				key,
				label,
				f"EXISTS (SELECT 1 FROM public.bibliographic_description b WHERE b.publication_id=t.publication_id AND b.{col}::text ILIKE %s)",
				"ru, en" if key == "language" else "",
			)
	text(
		"org",
		"Организация в статье",
		(
			"EXISTS (SELECT 1 FROM public.publication_affiliations af "
			"JOIN public.publication_authors ap USING(participation_id) LEFT JOIN "
			"public.department d USING(department_id)\n"
			"        JOIN public.organization o ON "
			"o.organization_id=coalesce(af.organization_id,d.organization_id)\n"
			"        WHERE ap.publication_id=t.publication_id AND concat_ws(' ',o.name,CASE "
			"WHEN lower(o.name)="
			"'томский государственный университет систем управления и радиоэлектроники' THEN "
			"'ТУСУР' END) ILIKE %s)"
		),
	)
	text(
		"dept",
		"Подразделение",
		(
			"(EXISTS (SELECT 1 FROM public.publication_affiliations af "
			"JOIN public.publication_authors ap USING(participation_id) JOIN public.department "
			"d USING(department_id)\n"
			"        WHERE ap.publication_id=t.publication_id AND d.name ILIKE %s) OR EXISTS "
			"(SELECT 1 FROM public.publication_characteristics pc JOIN public.characteristic c "
			"USING(characteristic_id)\n"
			"        WHERE pc.publication_id=t.publication_id AND lower(c.name) IN ("
			"'подразд-ние','подразделение') AND pc.value ILIKE %s))"
		),
	)
	if fields[-1]["value"]:
		args.append(args[-1])
	text(
		"project",
		"Проект",
		(
			"EXISTS (SELECT 1 FROM public.project p WHERE p.project_id=t.project_id AND "
			"concat_ws(' ',p.name,p.internal_id) ILIKE %s)"
		),
	)
	text(
		"rubric",
		"Рубрика",
		(
			"EXISTS (SELECT 1 FROM public.publication_rubrics pr JOIN public.rubric r "
			"USING(rubric_id) WHERE pr.publication_id=t.publication_id AND concat_ws(' '"
			",r.code,r.name) ILIKE %s)"
		),
	)
	text(
		"status",
		"Статус в истории",
		(
			"EXISTS (SELECT 1 FROM public.publication_status ps WHERE "
			"ps.publication_id=t.publication_id AND ps.status_name ILIKE %s)"
		),
	)
	text("udc", "УДК", "t.udc ILIKE %s")
	text("url", "Ссылка на статью", "t.url ILIKE %s")
	vak = field("vak", "ВАК", choices=[("yes", "Да"), ("no", "Нет"), ("empty", "Не указано")])
	if vak in ("yes", "no", "empty"):
		conditions.append(
			{
				"yes": "lower(trim(t.vak)) IN ('да','true','1','вак','к1','к2','к3')",
				"no": "lower(trim(t.vak)) IN ('нет','false','0')",
				"empty": "coalesce(trim(t.vak),'')=''",
			}[vak]
		)
	pdf = field("pdf", "PDF на сайте", choices=[("yes", "Есть PDF"), ("no", "Без PDF")])
	if pdf in ("yes", "no"):
		conditions.append(
			("NOT " if pdf == "no" else "")
			+ "(coalesce(t.source_file,'') ~ ('^pdf/'||t.publication_id::text||'/[0-9a-f]{64}[.]pdf$'))"
		)
	number("id", "ID публикации", "t.publication_id =", 9223372036854775807)
	number(
		"author_id",
		"ID автора",
		"t.publication_id IN (SELECT publication_id FROM public.publication_authors WHERE author_id =",
		9223372036854775807,
	)
	if fields[-1]["value"] and conditions and conditions[-1].startswith("t.publication_id IN"):
		conditions[-1] += ")"
	number("venue_id", "ID издания", "t.venue_id =", 9223372036854775807)
	number("project_id", "ID проекта", "t.project_id =", 9223372036854775807)
	if errors:
		conditions.append("FALSE")
	return dict(
		catalog_fields=fields,
		applied=sum(bool(f["value"]) for f in fields),
		filter_error=" ".join(errors),
	)
