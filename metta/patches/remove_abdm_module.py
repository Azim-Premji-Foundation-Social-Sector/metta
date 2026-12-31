import frappe

# ABDM is put aside until the hospital connects to it; the code is removed,
# so its doctypes and module record are removed from the site too. The ABHA
# fields on Patient Registration stay (hidden) and keep their values.
ABDM_DOCTYPES = ["ABDM Care Context", "ABDM Consent", "ABDM Request Log", "ABDM Settings"]


def execute():
	for doctype in ABDM_DOCTYPES:
		frappe.delete_doc("DocType", doctype, force=True, ignore_missing=True)
	frappe.delete_doc("Module Def", "ABDM", force=True, ignore_missing=True)
