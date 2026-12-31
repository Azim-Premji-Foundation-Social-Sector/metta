import frappe

# Settings were renamed so anyone can read them. Two saved values changed
# with them: the billing counter choice, and "whole day" emergency rows that
# were written as the same start and end time (now an All Day tick).
OLD_COUNTERS = {
	"One counter": "One counter for everything",
	"Separate counters": "Pharmacy and services separately",
}


def execute():
	current = frappe.db.get_single_value("Billing Settings", "billing_counters")
	if current in OLD_COUNTERS:
		frappe.db.set_single_value("Billing Settings", "billing_counters", OLD_COUNTERS[current])

	for row in frappe.get_all(
		"Emergency Hours",
		filters={"parenttype": "Hospital Workflow Settings"},
		fields=["name", "from_time", "to_time"],
	):
		if row.from_time is not None and row.from_time == row.to_time:
			frappe.db.set_value(
				"Emergency Hours",
				row.name,
				{"all_day": 1, "from_time": None, "to_time": None},
				update_modified=False,
			)
	frappe.clear_cache(doctype="Billing Settings")
	frappe.clear_cache(doctype="Hospital Workflow Settings")
