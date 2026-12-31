# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

# Name used only when a site has no default Letter Head yet (a new
# hospital). Every print format reads the default one, whatever its name.
NEW_LETTER_HEAD = "Hospital Letter Head"


class HospitalPrintSettings(Document):
	def validate(self):
		self.sync_letter_head()

	def sync_letter_head(self):
		# Single source of truth stays Letter Head - every Print Format reads
		# the site's default one, so this form is just a friendlier editor for
		# the same content, not a parallel mechanism.
		letter_head = ensure_default_letter_head()
		frappe.db.set_value(
			"Letter Head",
			letter_head,
			{"content": letter_head_content(self), "footer": letter_head_footer(self)},
		)


def letter_head_content(settings) -> str:
	esc = frappe.utils.escape_html
	# No built-in logo: each hospital uploads its own, so a new site never
	# prints another hospital's logo.
	logo = f'<img src="{esc(settings.logo)}" style="height: 80px;">' if settings.logo else ""
	contact = ", ".join(
		part
		for part in (
			f"Ph: {esc(settings.phone)}" if settings.phone else "",
			f"E-mail: {esc(settings.email)}" if settings.email else "",
		)
		if part
	)
	return f"""<div style="display: flex; align-items: center; justify-content: center; gap: 20px; border-bottom: 2px solid #000000; padding-bottom: 10px; margin-bottom: 6px;">
	{logo}
	<div style="text-align: center;">
		<div style="font-size: 22px; font-weight: 700; font-family: Arial, Helvetica, sans-serif;">{esc(settings.hospital_name or "HMIS")}</div>
		<div style="font-size: 13px; font-style: italic; font-family: Arial, Helvetica, sans-serif;">{esc(settings.tagline or "")}</div>
		<div style="font-size: 14px; font-weight: 700; font-family: Arial, Helvetica, sans-serif; margin-top: 4px;">{esc(settings.address or "")}</div>
		<div style="font-size: 13px; font-weight: 700; font-family: Arial, Helvetica, sans-serif;">{contact}</div>
	</div>
</div>"""


def letter_head_footer(settings) -> str | None:
	if not settings.footer_note:
		return None
	return f'<div style="text-align:center;font-size:11px;color:#556;">{frappe.utils.escape_html(settings.footer_note)}</div>'


def ensure_default_letter_head() -> str:
	"""Name of the site's default Letter Head, creating one if there is none.

	Runs after every migrate too, so a new hospital's prints have a header
	record from day one; it fills in once Hospital Print Settings is saved.
	"""
	name = frappe.db.get_value("Letter Head", {"is_default": 1}, "name")
	if name:
		return name
	settings = frappe.get_single("Hospital Print Settings")
	if frappe.db.exists("Letter Head", NEW_LETTER_HEAD):
		frappe.db.set_value("Letter Head", NEW_LETTER_HEAD, "is_default", 1)
		return NEW_LETTER_HEAD
	doc = frappe.get_doc(
		{
			"doctype": "Letter Head",
			"letter_head_name": NEW_LETTER_HEAD,
			"source": "HTML",
			"is_default": 1,
			"content": letter_head_content(settings),
			"footer": letter_head_footer(settings),
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name
