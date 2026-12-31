# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate


class BillingRefund(Document):
	def validate(self):
		if self.status == "Refunded":
			if not self.refund_reference_no:
				frappe.throw(
					_("Refund Reference No. is mandatory once Status is Refunded."),
					title=_("Refund Reference Required"),
				)
			if not self.refund_date:
				self.refund_date = nowdate()
			if not self.refunded_by:
				self.refunded_by = frappe.session.user
		else:
			self.refund_reference_no = None
			self.refund_date = None
			self.refunded_by = None


@frappe.whitelist()
def get_queue():
	"""Everything the Pending Refunds queue (Vue) needs in one call."""
	frappe.has_permission("Billing Refund", "read", throw=True)
	rows = frappe.get_all(
		"Billing Refund",
		fields=[
			"name",
			"reference_doctype",
			"reference_name",
			"patient_name",
			"overpaid_amount",
			"payment_mode",
			"received_ref",
			"status",
			"refund_reference_no",
			"refund_date",
			"creation",
		],
		order_by="status asc, creation desc",
		limit_page_length=0,
	)
	today = nowdate()
	pending = [r for r in rows if r.status == "Pending"]
	refunded_today = [r for r in rows if r.status == "Refunded" and str(r.refund_date) == today]
	return {
		"rows": rows,
		"pending_count": len(pending),
		"pending_total": flt(sum(flt(r.overpaid_amount) for r in pending), 2),
		"refunded_today_count": len(refunded_today),
	}


@frappe.whitelist()
def get_pending_count():
	"""The Pending Refunds tile's own badge - cheaper than get_queue() when
	all the Billing section needs is the number, not the full list."""
	frappe.has_permission("Billing Refund", "read", throw=True)
	return frappe.db.count("Billing Refund", {"status": "Pending"})


@frappe.whitelist()
def mark_refunded(name, refund_reference_no, refund_date=None):
	frappe.has_permission("Billing Refund", "write", throw=True)
	doc = frappe.get_doc("Billing Refund", name)
	if doc.status == "Refunded":
		frappe.throw(_("{0} is already marked as Refunded.").format(name))
	doc.status = "Refunded"
	doc.refund_reference_no = refund_reference_no
	doc.refund_date = refund_date or nowdate()
	doc.save()
	return doc.as_dict()
