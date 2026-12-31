import frappe


def execute():
	# The relationship / age rules used to apply to the category named
	# "Staff Dependent" only; keep that category working through the new tick.
	if frappe.db.exists("Category Price Adjustment", "Staff Dependent"):
		frappe.db.set_value(
			"Category Price Adjustment", "Staff Dependent", "staff_family", 1, update_modified=False
		)
	frappe.db.sql(
		"""UPDATE `tabPatient Registration` pr
		JOIN `tabCategory Price Adjustment` c ON c.name = pr.billing_category
		SET pr.is_staff_family = c.staff_family"""
	)
