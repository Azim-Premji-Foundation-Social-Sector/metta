import os

import frappe

# The app used to ship one hospital's logo (/assets/metta/images/lch.svg) and
# fall back to it on prints and screens. That built-in logo is going away so
# a new hospital never shows another hospital's logo. A site that was using
# it gets the same image saved as its own uploaded file first, so its prints
# and screens look exactly as before.
OLD_LOGO_URL = "/assets/metta/images/lch.svg"


def execute():
	print_logo = frappe.db.get_single_value("Hospital Print Settings", "logo")
	letter_heads = frappe.get_all(
		"Letter Head", filters={"content": ["like", f"%{OLD_LOGO_URL}%"]}, pluck="name"
	)
	# Only sites that actually used the built-in logo; any other hospital
	# (or one that already uploaded its own) is left alone.
	used_old_logo = print_logo == OLD_LOGO_URL or (not print_logo and letter_heads)
	if not used_old_logo:
		return

	old_file = frappe.get_app_path("metta", "public", "images", "lch.svg")
	if not os.path.exists(old_file):
		return
	with open(old_file, "rb") as f:
		content = f.read()

	new_url = (
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "hospital-logo.svg",
				"content": content,
				"is_private": 0,
				"attached_to_doctype": "Hospital Print Settings",
				"attached_to_name": "Hospital Print Settings",
				"attached_to_field": "logo",
			}
		)
		.insert(ignore_permissions=True)
		.file_url
	)

	frappe.db.set_single_value("Hospital Print Settings", "logo", new_url)
	for name in letter_heads:
		content_html = frappe.db.get_value("Letter Head", name, "content")
		frappe.db.set_value("Letter Head", name, "content", content_html.replace(OLD_LOGO_URL, new_url))
	# The Vue screens showed the built-in logo when no theme logo was set.
	if not frappe.db.get_default("hmis_theme_logo"):
		frappe.db.set_default("hmis_theme_logo", new_url)
