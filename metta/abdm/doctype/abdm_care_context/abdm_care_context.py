# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ABDMCareContext(Document):
	def validate(self):
		# One visit must map to exactly one care context: ABDM treats the
		# reference as the record's identity, so a duplicate would be linked
		# twice and its records shared twice.
		duplicate = frappe.db.exists(
			"ABDM Care Context",
			{
				"reference_doctype": self.reference_doctype,
				"reference_name": self.reference_name,
				"name": ("!=", self.name),
			},
		)
		if duplicate:
			frappe.throw(
				_("{0} {1} already has care context {2}").format(
					self.reference_doctype, self.reference_name, duplicate
				)
			)
