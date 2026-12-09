from copy import copy
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook
from openpyxl.worksheet.page import PageMargins


def excel(kind, form, year, records):
	template = Path(__file__).parent / "contract_forms" / (kind + ".xlsx")
	book = load_workbook(template)
	sheet = book.active
	header_row = 2 if form["caption"] else 1
	first_data_row = header_row + 1
	for row_index, record in enumerate(records, first_data_row):
		for column, value in enumerate(record, 1):
			cell = sheet.cell(row_index, column)
			if row_index != first_data_row:
				cell._style = copy(sheet.cell(first_data_row, column)._style)
			header = form["headers"][column - 1].strip(" *").lower()
			if (
				header
				in (
					"№",
					"№ п/п",
					"год",
					"год выпуска издания",
					"кол-во авторов",
					"количество авторов",
				)
				and value.isascii()
				and value.isdigit()
				and len(value) <= 9
			):
				cell.value = int(value)
			else:
				cell.value = value
				cell.data_type = "s"
	sheet.freeze_panes = f"A{header_row + 1}"
	sheet.print_title_rows = f"1:{header_row}"
	sheet.page_setup.orientation = "landscape"
	sheet.oddHeader.center.text = f"Эффективный контракт · {year}"
	sheet.page_margins = PageMargins(left=0.35, right=0.35, top=0.7, bottom=0.6)
	output = BytesIO()
	book.save(output)
	return output.getvalue()


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
ET.register_namespace("w", W)


def word(form, year, records):
	def node(parent, tag, **attrs):
		return ET.SubElement(
			parent, f"{{{W}}}{tag}", {f"{{{W}}}{k}": str(v) for k, v in attrs.items()}
		)

	def paragraph(parent, text, bold=False):
		p = node(parent, "p")
		props = node(p, "pPr")
		node(props, "spacing", after=60)
		r = node(p, "r")
		fmt = node(r, "rPr")
		if bold:
			node(fmt, "b")
		node(fmt, "sz", val=20)
		for i, line in enumerate(str(text).splitlines()):
			if i:
				node(r, "br")
			node(r, "t").text = line

	doc = ET.Element(f"{{{W}}}document")
	body = node(doc, "body")
	paragraph(body, form["title"], bold=True)
	paragraph(body, form["caption"])
	paragraph(body, f"Отчётный год — {year}")
	table = node(body, "tbl")
	props = node(table, "tblPr")
	node(props, "tblW", w=5000, type="pct")
	edges = node(props, "tblBorders")
	for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
		node(edges, edge, val="single", sz=4, color="808080")
	grid = node(table, "tblGrid")
	page = form["page"]
	usable = int(page["w"]) - 1440
	widths = [round(usable * w / sum(form["widths"])) for w in form["widths"]]
	for w in widths:
		node(grid, "gridCol", w=w)
	for i, values in enumerate([form["headers"], *records]):
		row = node(table, "tr")
		if i == 0:
			node(node(row, "trPr"), "tblHeader")
		for width, value in zip(widths, values):
			cell = node(row, "tc")
			node(node(cell, "tcPr"), "tcW", w=width, type="dxa")
			paragraph(cell, value, bold=i == 0)
	for note in form.get("notes", []):
		paragraph(body, note)
	section = node(body, "sectPr")
	node(section, "pgSz", **page)
	node(section, "pgMar", top=720, bottom=720, left=720, right=720)
	output = BytesIO()
	with ZipFile(output, "w", ZIP_DEFLATED) as archive:
		archive.writestr(
			"[Content_Types].xml",
			(
				"<Types "
				'xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default '
				'Extension="rels" '
				'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override '
				'PartName="/word/document.xml" '
				'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
			),
		)
		archive.writestr(
			"_rels/.rels",
			(
				"<Relationships "
				'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship '
				'Id="rId1" '
				'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
				'Target="word/document.xml"/></Relationships>'
			),
		)
		archive.writestr(
			"word/document.xml", ET.tostring(doc, encoding="utf-8", xml_declaration=True)
		)
	return output.getvalue()
