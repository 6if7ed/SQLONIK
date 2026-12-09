from django.core.management.base import BaseCommand
from django.db import connection, transaction


class Command(BaseCommand):
	help = "Добавляет учебный пример для пяти отчётов. Все сведения в примере вымышлены."

	@transaction.atomic
	def handle(self, **options):
		with connection.cursor() as cursor:
			cursor.execute("SELECT pg_advisory_xact_lock(hashtext('slonik.demo_reports'))")
			cursor.execute("SELECT 1 FROM public.project WHERE internal_id='SLONIK-REPORT-DEMO-1'")
			if cursor.fetchone():
				self.stdout.write("Учебный проект уже существует.")
				return

			def insert_id(query, params=()):
				cursor.execute(query, params)
				return cursor.fetchone()[0]

			project = insert_id("""INSERT INTO public.project(name,internal_id)
                VALUES ('Учебный пример · Каталог научных данных','SLONIK-REPORT-DEMO-1') RETURNING project_id""")
			org = insert_id("""INSERT INTO public.organization(name)
                VALUES ('Учебный центр научных данных (пример)') RETURNING organization_id""")
			dept = insert_id(
				"""INSERT INTO public.department(organization_id,name)
                VALUES (%s,'Лаборатория информационного поиска') RETURNING department_id""",
				[org],
			)
			author = insert_id("""INSERT INTO public.author(last_name,first_name,middle_name)
                VALUES ('Примерова','Анна','Ильинична') RETURNING author_id""")
			cursor.execute(
				"""INSERT INTO public.author_affiliations(author_id,department_id,valid_from)
                VALUES (%s,%s,make_date(extract(year from current_date)::int-1,1,1))""",
				[author, dept],
			)
			cursor.execute(
				"""INSERT INTO public.author_education(author_id,category,valid_from)
                VALUES (%s,'Магистратура',make_date(extract(year from current_date)::int-1,1,1))""",
				[author],
			)
			venue = insert_id("""INSERT INTO public.venue(title,kind)
                VALUES ('Вестник учебной лаборатории (пример)','Журнал') RETURNING venue_id""")
			source = insert_id("""INSERT INTO public.data_source(name,url)
                VALUES ('Вымышленные показатели для демонстрации','local:report-demo') RETURNING source_id""")
			cursor.execute(
				"""INSERT INTO public.venue_metrics(venue_id,source_id,kind,value,rating_system,confirmed)
                VALUES (%s,%s,'УБС','УБС2','РЦНИ',false)""",
				[venue, source],
			)
			title = "Поиск дубликатов в университетском каталоге публикаций (учебный пример)"
			publication = insert_id(
				"""INSERT INTO public.publication(project_id,venue_id,title,publication_year,vak)
                VALUES (%s,%s,%s,extract(year from current_date),'Да')
                RETURNING publication_id""",
				[project, venue, title],
			)
			cursor.execute(
				(
					"INSERT INTO public.publication_authors(publication_id,author_id,author_order) "
					"VALUES (%s,%s,1)"
				),
				[publication, author],
			)
			cursor.execute(
				"""INSERT INTO public.bibliographic_description(publication_id,published_on,pages,citation,language)
                VALUES (%s,current_date,'12–18',%s,'ru')""",
				[publication, f"Примерова А. И. {title} // Вестник учебной лаборатории. С. 12–18."],
			)
			cursor.execute("""INSERT INTO public.characteristic(name,value_type)
                VALUES ('Scopus','boolean') ON CONFLICT DO NOTHING""")
			cursor.execute("""SELECT characteristic_id, value_type FROM public.characteristic
                WHERE lower(btrim(name))='scopus'""")
			scopus, value_type = cursor.fetchone()
			marker = {
				"boolean": "true",
				"text": "Демонстрационная отметка",
				"integer": "1",
				"numeric": "1",
				"date": "2026-01-01",
			}[value_type]
			cursor.execute(
				"""INSERT INTO public.publication_characteristics(publication_id,characteristic_id,value)
                VALUES (%s,%s,%s)""",
				[publication, scopus, marker],
			)
			cursor.execute(
				"""INSERT INTO public.publication_status(publication_id,status_name,event_order)
                VALUES (%s,'Опубликована',1)""",
				[publication],
			)
		self.stdout.write(
			f"Учебная публикация ID {publication}, автор ID {author}, организация ID {org}."
		)
