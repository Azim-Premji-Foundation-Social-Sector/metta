import frappe

# The emergency hours that used to be fixed in code (patient_visit.js /
# registrationRules.js): weekdays after 5:30 PM, Saturday from 1:30 PM, all
# Sunday, and Monday until 8 AM. A site that ran that rule keeps it, now as
# settings rows it can change.
OLD_EMERGENCY_HOURS = [
	("Monday to Friday", "17:30:00", "00:00:00"),
	("Saturday", "13:30:00", "00:00:00"),
	("Sunday", None, None),
	("Monday", "00:00:00", "08:00:00"),
]


def execute():
	# Kind / Use For used to be read from the type's name ("Emergency New
	# Reg", "General Revisit"); fill the new columns the same way.
	for name in frappe.get_all("Registration type Master", pluck="name"):
		lower = name.lower()
		applies_to = "Revisit" if "revisit" in lower else "New" if "new" in lower else "New and Revisit"
		frappe.db.set_value(
			"Registration type Master",
			name,
			{
				"visit_kind": "Emergency" if lower.startswith("emergency") else "General",
				"applies_to": applies_to,
			},
			update_modified=False,
		)

	settings = frappe.get_single("Hospital Workflow Settings")
	if not settings.emergency_hours:
		for day, from_time, to_time in OLD_EMERGENCY_HOURS:
			settings.append(
				"emergency_hours",
				{"day": day, "all_day": int(not from_time), "from_time": from_time, "to_time": to_time},
			)
	# Registration fee on every visit is how it has always worked.
	if not settings.registration_fee_charged:
		settings.registration_fee_charged = "Every visit"
	# Saving the settings writes every field; a never-saved age limit would
	# be stored as 0, so keep the value the code has always used.
	if not settings.dependent_child_age_limit:
		settings.dependent_child_age_limit = 21
	settings.flags.ignore_permissions = True
	settings.save()
