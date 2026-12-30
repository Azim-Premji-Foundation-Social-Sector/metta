# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ABDMRequestLog(Document):
	# Kept for debugging and for the NHA audit. Bodies are masked by the
	# logging helper before they reach here, so Aadhaar numbers, OTPs and
	# tokens are never stored.
	pass
