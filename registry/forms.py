"""Поля интерфейса строятся по типам колонок. Здесь также проверяются пользовательские данные."""

from django import forms
from django.utils import timezone
from django.contrib.auth.models import User
from .metadata import rows, ident, display
from .publication_checks import configure_fields, check_article, check_bibliography


class RecordForm(forms.Form):
	def __init__(self, meta, *args, record=None, **kwargs):
		self.meta = meta
		self.record = record or {}
		super().__init__(*args, **kwargs)
		for col in meta["columns"]:
			n = col["name"]
			if col["serial"] or (record and n in meta["pk"]):
				continue
			opts = {"label": col["label"], "required": not col["nullable"] and not col["default"]}
			t = col["type"]
			if t in ("bigint", "integer", "smallint"):
				f = forms.IntegerField(**opts)
			elif t == "boolean":
				f = forms.TypedChoiceField(
					choices=[("", "Не указано"), ("true", "Да"), ("false", "Нет")],
					coerce=lambda x: x == "true",
					empty_value=None,
					**opts,
				)
			elif t == "date":
				f = forms.DateField(
					widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), **opts
				)
			elif "timestamp" in t:
				f = forms.DateTimeField(
					widget=forms.DateTimeInput(
						attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
					),
					**opts,
				)
			elif t == "jsonb":
				f = forms.JSONField(widget=forms.Textarea(attrs={"rows": 5}), **opts)
			elif t in ("numeric", "decimal", "real", "double precision"):
				f = forms.DecimalField(**opts)
			else:
				widget = (
					forms.Textarea(attrs={"rows": 4})
					if n in ("abstract", "citation", "raw_data")
					else forms.TextInput()
				)
				f = forms.CharField(widget=widget, **opts)
			if col["fk"]:
				fk = col["fk"]
				f.widget.attrs.update(
					{
						"data-lookup": fk["target"],
						"data-key": fk["target_key"],
						"class": "foreign-key",
					}
				)
				f.help_text = "Выберите запись поиском по названию, ФИО или ID."
			if col["default"] and not col["serial"]:
				f.help_text = (
					f.help_text + " " if f.help_text else ""
				) + "Если пусто — значение по умолчанию базы."
			if n == "middle_name":
				f.help_text = "Если отчества нет, оставьте пустым."
			if n == "source_file":
				f.help_text = "Ссылка на исходный документ или путь из прежней записи."
			if record:
				v = record.get(n)
				if t == "boolean":
					v = "" if v is None else str(v).lower()
				if "timestamp" in t and v:
					v = timezone.localtime(v)
				self.initial[n] = v
			self.fields[n] = f
		choices = {
			("characteristic", "value_type"): [
				("text", "Текст"),
				("integer", "Целое число"),
				("numeric", "Число"),
				("boolean", "Да / нет"),
				("date", "Дата"),
			],
			("conclusion", "kind"): [("OP", "ОП"), ("KVEK", "КВЭК")],
		}
		for (table, name), values in choices.items():
			if meta["name"] == table and name in self.fields:
				self.fields[name] = forms.ChoiceField(
					label=self.fields[name].label, choices=[("", "Выберите")] + values
				)
		if meta["name"] == "publication":
			self.fields["authors"] = forms.CharField(
				label="Авторы публикации",
				widget=forms.HiddenInput(attrs={"data-authors": "1"}),
				help_text="Найдите автора, добавьте в список. Порядок в списке — порядок авторов в публикации.",
			)
			if record:
				self.initial["authors"] = ",".join(
					str(x["author_id"])
					for x in rows(
						(
							"SELECT author_id FROM public.publication_authors WHERE publication_id=%s ORDER BY "
							"author_order"
						),
						[record["publication_id"]],
					)
				)
		self.fields["version"] = forms.CharField(required=False, widget=forms.HiddenInput())

		configure_fields(self, meta["name"])

	def clean_authors(self):
		value = self.cleaned_data["authors"]
		try:
			ids = [int(x) for x in value.split(",") if x]
		except ValueError:
			raise forms.ValidationError("Выберите авторов из результатов поиска.")
		# У тёзок разные ID. Отклоняем только повтор одного и того же человека.
		if (
			not ids
			or len(ids) != len(set(ids))
			or len(ids) > 100
			or any(n < 1 or n > 9223372036854775807 for n in ids)
		):
			raise forms.ValidationError("Укажите от 1 до 100 разных авторов.")
		count = rows("SELECT count(*) AS n FROM public.author WHERE author_id=ANY(%s)", [ids])[0][
			"n"
		]
		if count != len(ids):
			raise forms.ValidationError("Один из авторов удалён. Обновите список.")
		return ids

	def clean(self):
		data = super().clean()
		for col in self.meta["columns"]:
			n = col["name"]
			if n not in data:
				continue
			if data[n] == "":
				data[n] = None
			if col["fk"] and data[n] is not None:
				fk = col["fk"]
				if isinstance(data[n], int) and not 1 <= data[n] <= 9223372036854775807:
					self.add_error(n, "Выберите существующий ID из справочника.")
					continue
				if not rows(
					"SELECT 1 FROM public."
					+ ident(fk["target"])
					+ " WHERE "
					+ ident(fk["target_key"])
					+ "=%s",
					[data[n]],
				):
					self.add_error(n, "Такого ID нет. Выберите существующую запись.")
		if self.meta["name"] == "publication":
			check_article(self, data, self.record)
		elif self.meta["name"] == "bibliographic_description":
			check_bibliography(self, data)
		return data


class AccountForm(forms.Form):
	username = forms.CharField(
		label="Логин", max_length=150, validators=User._meta.get_field("username").validators
	)
	password = forms.CharField(
		label="Пароль", required=False, widget=forms.PasswordInput(render_value=False)
	)
	role = forms.ChoiceField(
		label="Права",
		choices=[
			("reader", "Читатель"),
			("author", "Автор"),
			("manager", "Капибарик (начальник центра)"),
			("admin", "Администратор"),
		],
	)
	author_id = forms.IntegerField(
		label="Выбрать существующего автора",
		required=False,
		help_text="Для администратора и читателя необязательно. Выбирайте по ID: одинаковые ФИО допустимы.",
		widget=forms.NumberInput(
			attrs={
				"data-lookup": "author",
				"data-key": "author_id",
				"class": "foreign-key",
				"data-no-create": "1",
			}
		),
	)
	create_author = forms.BooleanField(label="Создать автора", required=False)
	last_name = forms.CharField(label="Фамилия нового автора", required=False)
	first_name = forms.CharField(label="Имя нового автора", required=False)
	middle_name = forms.CharField(
		label="Отчество нового автора",
		required=False,
		help_text="Необязательно. Если отчества нет, оставьте пустым.",
	)
	active = forms.BooleanField(label="Учётная запись активна", required=False, initial=True)
	version = forms.CharField(required=False, widget=forms.HiddenInput())

	def clean(self):
		d = super().clean()
		if d.get("create_author"):
			if d.get("author_id"):
				self.add_error(
					"author_id", "Выберите существующего автора или создайте нового — одно из двух."
				)
			for n in ["first_name", "last_name"]:
				if not d.get(n):
					self.add_error(n, "Обязательное поле для нового автора.")
		elif d.get("role") == "author" and not d.get("author_id"):
			self.add_error("author_id", "Для режима автора нужна связь с автором по ID.")
		if d.get("author_id") and not rows(
			"SELECT 1 FROM public.author WHERE author_id=%s", [d["author_id"]]
		):
			self.add_error("author_id", "Автор не найден.")
		return d
