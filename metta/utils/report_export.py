import base64
import io
import json
import os
import re

import cairosvg
import frappe
import xlsxwriter
from frappe.utils import escape_html
from frappe.utils.pdf import get_pdf

HEADER_COLOR = "#1b4f8c"


def _hospital_header():
	# Read from Hospital Print Settings so every hospital's exports carry its
	# own name and contacts, the same details its printed letterhead shows.
	s = frappe.get_cached_doc("Hospital Print Settings")
	contact = ", ".join(
		part
		for part in (f"Ph: {s.phone}" if s.phone else "", f"E-mail: {s.email}" if s.email else "")
		if part
	)
	return {
		"name": s.hospital_name or "HMIS",
		"tagline": s.tagline or "",
		"address": [line.strip() for line in (s.address or "").splitlines() if line.strip()],
		"contact": contact,
		"logo": s.logo or "",
	}


def _logo_bytes(url):
	if url.startswith("/assets/"):
		app, _, rest = url[len("/assets/") :].partition("/")
		if app not in frappe.get_installed_apps():
			raise frappe.ValidationError(f"Unknown app in logo path {url}")
		# Resolved and checked so a typed-in "../" path can't read files
		# outside the app's public folder.
		public = os.path.realpath(frappe.get_app_path(app, "public"))
		path = os.path.realpath(os.path.join(public, rest))
		if not path.startswith(public + os.sep):
			raise frappe.ValidationError(f"Logo path outside assets: {url}")
		with open(path, "rb") as f:
			return f.read()
	return frappe.get_doc("File", {"file_url": url}).get_content()


def _logo_png(url, width):
	"""The uploaded logo as a PNG of the given width, or None when there is none.

	Cached per logo and width: converting the same image on every export is
	wasted work, and keying on the URL means a newly uploaded logo shows at once.
	"""
	if not url:
		return None
	cache_key = f"metta_logo_png_{width}_{url}"
	png = frappe.cache.get_value(cache_key)
	if png:
		return png
	try:
		content = _logo_bytes(url)
		if isinstance(content, str):
			content = content.encode()
		if url.lower().endswith(".svg"):
			png = cairosvg.svg2png(bytestring=content, output_width=width)
		else:
			# PNG/JPG uploads: resized and saved as PNG so the PDF and Excel
			# code below only ever handles one image type.
			from PIL import Image

			img = Image.open(io.BytesIO(content))
			img = img.resize((width, max(1, round(img.height * width / img.width))))
			out = io.BytesIO()
			img.save(out, format="PNG")
			png = out.getvalue()
	except Exception:
		# A missing or broken logo file shouldn't stop the report export.
		frappe.log_error("Report export: could not load hospital logo")
		return None
	frappe.cache.set_value(cache_key, png, expires_in_sec=3600)
	return png


def _parse_json_arg(value):
	return json.loads(value) if isinstance(value, str) else value


def _safe_filename(filename):
	filename = re.sub(r"[^A-Za-z0-9 _-]", "", filename or "report").strip() or "report"
	return filename.replace(" ", "_")


def _cell_text(value):
	return "" if value in (None, "") else str(value)


def _resolve_sections(columns, rows, sections):
	# Multi-section reports (Daily Collection Report's User Wise Details +
	# Advances + Item Type Collection, all in one export) pass `sections`
	# directly. Every other report page still passes plain columns/rows, so
	# that's wrapped into a single unheaded section - same output as before.
	if sections:
		return _parse_json_arg(sections)
	return [{"heading": None, "columns": _parse_json_arg(columns), "rows": _parse_json_arg(rows)}]


@frappe.whitelist()
def export_excel(
	title: str,
	columns: str | list | None = None,
	rows: str | list | None = None,
	filename: str | None = None,
	subtitle: str | None = None,
	sections: str | list | None = None,
):
	sections = _resolve_sections(columns, rows, sections)

	frappe.response["filename"] = f"{_safe_filename(filename or title)}.xlsx"
	frappe.response["filecontent"] = build_xlsx(title, sections, subtitle)
	frappe.response["type"] = "download"


PDF_PAGE_SIZES = {"A4", "Letter", "Legal"}
PDF_ORIENTATIONS = {"Landscape", "Portrait"}


@frappe.whitelist()
def export_pdf(
	title: str,
	columns: str | list | None = None,
	rows: str | list | None = None,
	filename: str | None = None,
	subtitle: str | None = None,
	page_size: str = "A4",
	orientation: str = "Portrait",
	sections: str | list | None = None,
):
	sections = _resolve_sections(columns, rows, sections)

	if page_size not in PDF_PAGE_SIZES:
		page_size = "A4"
	if orientation not in PDF_ORIENTATIONS:
		orientation = "Portrait"

	frappe.response["filename"] = f"{_safe_filename(filename or title)}.pdf"
	frappe.response["filecontent"] = build_pdf(title, sections, subtitle, page_size, orientation)
	frappe.response["type"] = "pdf"


def build_xlsx(title, sections, subtitle=None):
	output = io.BytesIO()
	workbook = xlsxwriter.Workbook(output, {"in_memory": True})
	sheet = workbook.add_worksheet((title or "Report")[:31])

	name_fmt = workbook.add_format({"bold": True, "font_size": 14, "font_color": "#000000"})
	subtitle_hdr_fmt = workbook.add_format({"italic": True, "font_size": 9, "font_color": "#000000"})
	address_fmt = workbook.add_format({"bold": True, "font_size": 9, "font_color": "#000000"})
	contact_fmt = workbook.add_format({"bold": True, "font_size": 8, "font_color": "#000000"})
	title_fmt = workbook.add_format({"bold": True, "font_size": 12, "align": "center", "valign": "vcenter"})
	subtitle_fmt = workbook.add_format(
		{"font_size": 9, "italic": True, "align": "center", "font_color": "#555555"}
	)
	section_fmt = workbook.add_format({"bold": True, "font_size": 11, "font_color": "#0b4a86"})
	header_fmt = workbook.add_format(
		{"bold": True, "bg_color": HEADER_COLOR, "font_color": "#ffffff", "border": 1}
	)
	cell_fmt = workbook.add_format({"border": 1})

	# One shared column width across every section - a narrow section (e.g.
	# a 4-column Item Type table) shouldn't force the wide User Wise Details
	# table's columns down to it, so the letterhead spans the widest section.
	last_col = max((len(s["columns"]) - 1 for s in sections if s["columns"]), default=2)
	last_col = max(last_col, 2)

	hospital = _hospital_header()
	header_lines = [
		(hospital["name"], name_fmt),
		(hospital["tagline"], subtitle_hdr_fmt),
		*((line, address_fmt) for line in hospital["address"]),
		(hospital["contact"], contact_fmt),
	]
	row = 0
	# Lines the hospital left blank in Settings are skipped, not left as gaps.
	for text, fmt in header_lines:
		if text:
			sheet.merge_range(row, 0, row, last_col, text, fmt)
			row += 1

	# Logo sits to the right of the hospital name/address block, top-right of
	# the whole sheet - anchored on the same first row the hospital name is on.
	logo = _logo_png(hospital["logo"], 90)
	if logo:
		sheet.insert_image(0, last_col + 1, "logo.png", {"image_data": io.BytesIO(logo)})

	row += 1
	sheet.merge_range(row, 0, row, last_col, title, title_fmt)
	row += 1
	if subtitle:
		sheet.merge_range(row, 0, row, last_col, subtitle, subtitle_fmt)
		row += 1
	row += 1

	widest_columns = []
	first_header_row = None
	for section in sections:
		columns = section["columns"] or []
		rows = section["rows"] or []
		if not columns:
			continue

		if section.get("heading"):
			sheet.merge_range(row, 0, row, last_col, section["heading"], section_fmt)
			row += 1

		header_row = row
		if first_header_row is None:
			first_header_row = header_row
		for c, col in enumerate(columns):
			sheet.write(header_row, c, col, header_fmt)

		for r, data_row in enumerate(rows):
			for c, value in enumerate(data_row):
				sheet.write(header_row + 1 + r, c, _cell_text(value), cell_fmt)

		row = header_row + 1 + len(rows) + 2  # blank rows before the next section

		if len(columns) > len(widest_columns):
			widest_columns = columns

	for c, col in enumerate(widest_columns):
		sheet.set_column(c, c, max(12, min(40, len(str(col)) + 4)))

	# A single-section export (every report besides Daily Collection Report)
	# keeps its sticky header exactly as before - with more than one section
	# there's no single header row left to freeze at.
	if len(sections) == 1 and first_header_row is not None:
		sheet.freeze_panes(first_header_row + 1, 0)

	workbook.close()
	return output.getvalue()


def build_pdf(title, sections, subtitle=None, page_size="A4", orientation="Portrait"):
	hospital = _hospital_header()
	address_html = "".join(f"<div>{escape_html(line)}</div>" for line in hospital["address"])
	logo = _logo_png(hospital["logo"], 240)
	logo_html = (
		f'<img class="logo" src="data:image/png;base64,{base64.b64encode(logo).decode()}">' if logo else ""
	)
	subtitle_html = f'<div class="report-subtitle">{escape_html(subtitle)}</div>' if subtitle else ""

	# Portrait has roughly two-thirds the usable width of Landscape, so the
	# same column count needs a smaller font there to stay legible once
	# table-layout: fixed starts splitting that width between more columns.
	# Sized off the widest section - a narrow section just gets some unused
	# padding rather than every section fighting over its own font size.
	column_count = max((len(s["columns"] or []) for s in sections), default=0)
	if orientation == "Landscape":
		table_font_size = 9 if column_count <= 10 else 8
	else:
		table_font_size = 9 if column_count <= 6 else 8 if column_count <= 9 else 7

	def section_html(section):
		columns = section["columns"] or []
		rows = section["rows"] or []
		if not columns:
			return ""
		heading_html = (
			f'<div class="section-heading">{escape_html(section["heading"])}</div>'
			if section.get("heading")
			else ""
		)
		header_html = "".join(f"<th>{escape_html(str(c))}</th>" for c in columns)
		body_html = "".join(
			"<tr>" + "".join(f"<td>{escape_html(_cell_text(v))}</td>" for v in data_row) + "</tr>"
			for data_row in rows
		)
		return f"""
	{heading_html}
	<table class="data">
		<thead><tr>{header_html}</tr></thead>
		<tbody>{body_html}</tbody>
	</table>"""

	sections_html = "".join(section_html(section) for section in sections)

	html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
	body {{ font-family: Arial, Helvetica, sans-serif; color: #1a1a1a; margin: 0; }}
	/* wkhtmltopdf's bundled QtWebKit doesn't support flexbox, so the
	   letterhead layout has to fall back to an old-school table. */
	.header {{
		width: 100%;
		border-collapse: collapse;
		border-bottom: 2px solid #000000;
		padding-bottom: 8px;
		margin-bottom: 10px;
	}}
	.header td {{ padding: 0; vertical-align: middle; border: none; }}
	.hospital-name {{ font-size: 18px; font-weight: 700; color: #000000; }}
	.hospital-subtitle {{ font-size: 11px; font-style: italic; color: #000000; }}
	.hospital-address {{ font-size: 11px; font-weight: 700; color: #000000; margin-top: 3px; }}
	.hospital-contact {{ font-size: 10px; font-weight: 700; color: #000000; }}
	.header-text-cell {{ text-align: center; }}
	.logo-cell {{ text-align: left; width: 90px; }}
	.logo {{ height: 60px; }}
	.report-title {{
		text-align: center;
		font-size: 14px;
		font-weight: 700;
		margin: 4px 0 4px;
		text-transform: uppercase;
		letter-spacing: 0.04em;
	}}
	.report-subtitle {{ text-align: center; font-size: 10px; color: #555555; margin-bottom: 10px; }}
	.section-heading {{
		font-size: 12px;
		font-weight: 700;
		color: {HEADER_COLOR};
		margin: 14px 0 4px;
		text-transform: uppercase;
		letter-spacing: 0.03em;
	}}
	/* table-layout: fixed caps the table at the page's printable width no
	   matter how much text is in a cell - without it, a header like
	   "Voucher Type" refusing to wrap pushes the table wider than the page,
	   and wkhtmltopdf (unlike a browser) has no scrollbar to fall back on:
	   it just silently clips whatever falls past the right margin. */
	table.data {{ width: 100%; table-layout: fixed; border-collapse: collapse; font-size: {table_font_size}px; }}
	table.data th, table.data td {{
		border: 1px solid #999999;
		word-wrap: break-word;
		overflow-wrap: break-word;
	}}
	/* Every table leads with a narrow Sl No column, then the actual label
	   (User Name, Item Type, Particulars, Category, Patient...) - the one
	   column whose content actually varies in length, while every other
	   column is a short, evenly-sized currency figure. Giving Sl No a
	   sliver and the label a fixed head start, then letting table-layout:
	   fixed split the rest evenly, reads far better than dividing every
	   column the same width regardless of what's in it. */
	table.data th:first-child, table.data td:first-child {{ width: 6%; }}
	table.data td:first-child {{ text-align: center; }}
	table.data th:nth-child(2), table.data td:nth-child(2) {{ width: 22%; }}
	table.data th {{
		background: #f0f0f0;
		color: #000000;
		font-weight: 700;
		padding: 4px 5px;
		text-align: left;
		text-transform: uppercase;
	}}
	table.data td {{ padding: 3px 5px; }}
	table.data tbody tr:nth-child(even) td {{ background: #f9f9f9; }}
</style>
</head>
<body>
	<table class="header">
		<tr>
			<td class="logo-cell">{logo_html}</td>
			<td class="header-text-cell">
				<div class="hospital-name">{escape_html(hospital["name"])}</div>
				<div class="hospital-subtitle">{escape_html(hospital["tagline"])}</div>
				<div class="hospital-address">{address_html}</div>
				<div class="hospital-contact">{escape_html(hospital["contact"])}</div>
			</td>
		</tr>
	</table>
	<div class="report-title">{escape_html(str(title))}</div>
	{subtitle_html}
	{sections_html}
</body>
</html>"""

	return get_pdf(html, {"orientation": orientation, "page-size": page_size, "margin-top": "10mm"})
