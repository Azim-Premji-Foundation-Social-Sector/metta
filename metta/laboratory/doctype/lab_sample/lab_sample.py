# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import now_datetime

DEFAULT_SAMPLE_ID_FORMAT = "LS-.YYYY.-.#####"


class LabSample(Document):
	# One tube / container taken from a patient. Made by collect_samples() in
	# diagnostic_test.py - one per sample type - and every Diagnostic Test it
	# serves links back through its lab_sample field. Its name is the ID
	# written on the tube.
	def autoname(self):
		sample_id_format = DEFAULT_SAMPLE_ID_FORMAT
		if self.sample_type:
			sample_id_format = (
				frappe.db.get_value("Lab Sample Type", self.sample_type, "sample_id_format")
				or DEFAULT_SAMPLE_ID_FORMAT
			)
		# Each distinct format string gets its own running counter, so Blood's
		# numbering never interferes with Urine's, Stool's, etc.
		self.name = make_autoname(sample_id_format, doc=self)

	def validate(self):
		if not self.collected_by:
			self.collected_by = frappe.session.user
			self.collected_on = now_datetime()
