from django.urls import path

from registry import views as v
from registry.fulltext import read_pdf
from registry.journal26 import contract_report
from registry.publication import quick_create

urlpatterns = [
	path("", v.index),
	path("login/", v.login_view),
	path("logout/", v.logout_view),
	path("role/", v.switch),
	path("tables/", v.directory),
	path("quick-create/<str:table>/", quick_create),
	path("lookup/<str:table>/", v.lookup),
	path("tables/publication/<int:publication_id>/pdf/", read_pdf, name="read_pdf"),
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
	path("reports/build/", contract_report),
	path("reports/contract/", contract_report, name="contract_report"),
]
