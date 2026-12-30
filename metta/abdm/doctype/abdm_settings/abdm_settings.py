# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document


class ABDMSettings(Document):
	def validate(self):
		# Trailing slashes make every later f"{base}/path" call produce "//path",
		# which the ABDM gateway rejects, so they are stripped once here.
		for field in ("gateway_base_url", "abha_base_url", "callback_base_url"):
			if self.get(field):
				self.set(field, self.get(field).strip().rstrip("/"))
		# ABDM only calls back over public HTTPS; a plain http URL would pass
		# registration here and then silently never receive a callback.
		if self.callback_base_url and not re.match(r"^https://", self.callback_base_url):
			frappe.throw(_("Callback Base URL must start with https://"))
		if self.environment == "Production" and self.use_mock:
			frappe.throw(_("Turn off Use Mock Server before switching to Production"))
