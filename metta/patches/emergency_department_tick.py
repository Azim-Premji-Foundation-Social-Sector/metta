import frappe


def execute():
	# "Emergency" used to be matched by name; keep that department working
	# through the new "Emergency Department" tick.
	if frappe.db.exists("Department", "Emergency"):
		frappe.db.set_value("Department", "Emergency", "is_emergency", 1, update_modified=False)
