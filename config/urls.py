"""Маршруты сайта. Django проверяет их по порядку и вызывает первый подходящий обработчик."""

from django.urls import path
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from registry import views as v
from registry.fulltext import read_pdf
from registry.reports import build_report
from registry.journal26 import contract_report
from registry.publication import quick_create

urlpatterns = [
	path("reports/build/", contract_report),
	path("", v.index),
	path("login/", v.login_view),
	path("logout/", v.logout_view),
	path("role/", v.switch),
	path("tables/", v.directory),
	path("lookup/<str:table>/", v.lookup),
	path("tables/<str:table>/", v.table_view),
	path("tables/<str:table>/new/", v.edit),
	path("tables/<str:table>/<str:value>/edit/", v.edit),
	path("tables/<str:table>/<str:value>/delete/", v.delete),
	path("tables/<str:table>/<str:value>/", v.detail),
	path("accounts/", v.accounts),
	path("accounts/new/", v.account_edit),
	path("accounts/<int:pk>/", v.account_edit),
	path("activity/", v.activity),
	path("reports/", v.reports),
]
urlpatterns += staticfiles_urlpatterns()
urlpatterns.insert(0, path("quick-create/<str:table>/", quick_create))
urlpatterns += [path("reports/contract/", contract_report, name="contract_report")]

urlpatterns.append(path("tables/publication/<int:publication_id>/pdf/", read_pdf, name="read_pdf"))
