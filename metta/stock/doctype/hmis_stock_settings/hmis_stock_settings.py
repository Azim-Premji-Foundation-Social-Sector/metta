# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cint


class HMISStockSettings(Document):
	pass


def expiry_alert_days() -> int:
	return cint(frappe.get_cached_doc("HMIS Stock Settings").expiry_alert_days or 15)


def expiring_soon_days() -> int:
	return cint(frappe.get_cached_doc("HMIS Stock Settings").expiring_soon_days or 90)


def expiry_alert_recipients() -> list[str]:
	"""Emails of enabled users holding any of the chosen roles.

	With no roles chosen, System Managers get the alert, so a new site never
	sends it nowhere.
	"""
	roles = [r.role for r in frappe.get_cached_doc("HMIS Stock Settings").expiry_alert_roles] or [
		"System Manager"
	]
	users = {
		u
		for u in frappe.get_all(
			"Has Role", filters={"role": ["in", roles], "parenttype": "User"}, pluck="parent"
		)
		if u not in ("Administrator", "Guest")
	}
	emails = frappe.get_all(
		"User", filters={"name": ["in", list(users) or [""]], "enabled": 1}, pluck="email"
	)
	return [e for e in emails if e]
