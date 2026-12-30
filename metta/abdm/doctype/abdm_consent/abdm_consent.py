# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ABDMConsent(Document):
	# Rows are written by the ABDM callback handlers (consent notify),
	# never typed in; the fields are read-only for that reason.
	pass
