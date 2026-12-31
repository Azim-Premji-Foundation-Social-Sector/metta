# Copyright (c) 2026, tfss and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


def make_service_item(item_name, gst_percent=0):
	if not frappe.db.exists("Item Group", "Service"):
		frappe.get_doc({"doctype": "Item Group", "group_name": "Service"}).insert()
	return frappe.get_doc(
		{
			"doctype": "Item",
			"item_name": item_name,
			"item_group": "Service",
			"gst_percent": gst_percent,
			"is_active": 1,
		}
	).insert()


def make_category(name, adjustment_type, percent):
	return frappe.get_doc(
		{
			"doctype": "Category Price Adjustment",
			"__newname": name,
			"adjustment_type": adjustment_type,
			"charity_percent": percent,
			"charity_status": "Active",
		}
	).insert()


def make_service_bill(rows, **fields):
	"""rows: list of (item, qty, rate). Returns an unsaved Billing."""
	bill = frappe.get_doc(
		{
			"doctype": "Billing",
			"bill_type": "Service",
			"payment_mode": "Cash",
			**fields,
		}
	)
	for item, qty, rate in rows:
		bill.append(
			"service_items",
			{"item": item.name, "item_name": item.item_name, "qty": qty, "rate": rate},
		)
	return bill


class IntegrationTestBilling(IntegrationTestCase):
	def setUp(self):
		self.consultation = make_service_item("_Test Consultation")
		self.xray = make_service_item("_Test X-Ray", gst_percent=18)

	def test_totals_without_gst(self):
		bill = make_service_bill([(self.consultation, 2, 100)]).insert()

		self.assertEqual(bill.service_items[0].amount, 200)
		self.assertEqual(bill.total_service_amount, 200)
		self.assertEqual(bill.net_amount, 200)
		self.assertEqual(bill.payable_amount, 200)

	def test_gst_is_added_and_split_into_cgst_sgst(self):
		bill = make_service_bill([(self.xray, 1, 500)]).insert()
		row = bill.service_items[0]

		self.assertEqual(row.gst_amount, 90)  # 18% of 500
		self.assertEqual(row.cgst_amount, 45)
		self.assertEqual(row.sgst_amount, 45)
		self.assertEqual(row.net_amount, 590)
		self.assertEqual(bill.net_amount, 590)

	def test_charity_percent_reduces_payable(self):
		bill = make_service_bill([(self.consultation, 1, 1000)], charity_percent=10).insert()

		self.assertEqual(bill.charity_amount, 100)
		self.assertEqual(bill.payable_amount, 900)
		self.assertEqual(bill.amount_due, 900)

	def test_manual_charity_is_capped_at_bill_total(self):
		bill = make_service_bill(
			[(self.consultation, 1, 300)], charity_amount=500, charity_amount_is_manual=1
		).insert()

		self.assertEqual(bill.charity_amount, 300)
		self.assertEqual(bill.payable_amount, 0)

	def test_increase_category_adds_to_payable(self):
		make_category("_Test Corporate Increase", "Increase", 20)
		bill = make_service_bill(
			[(self.consultation, 1, 1000)],
			billing_category="_Test Corporate Increase",
			charity_percent=20,
		).insert()

		self.assertEqual(bill.adjustment_type, "Increase")
		self.assertEqual(bill.payable_amount, 1200)

	def test_amount_collected_defaults_to_amount_due(self):
		bill = make_service_bill([(self.consultation, 1, 250)]).insert()

		self.assertEqual(bill.amount_collected, 250)

	def test_amount_collected_cannot_exceed_amount_due(self):
		bill = make_service_bill([(self.consultation, 1, 250)], amount_collected=300)

		with self.assertRaisesRegex(frappe.ValidationError, "more than Amount Due"):
			bill.insert()

	def test_bill_without_items_is_rejected(self):
		bill = make_service_bill([])

		with self.assertRaisesRegex(frappe.ValidationError, "Add at least one item"):
			bill.insert()

	def test_zero_qty_is_rejected(self):
		bill = make_service_bill([(self.consultation, 0, 100)])

		with self.assertRaisesRegex(frappe.ValidationError, "Qty must be greater than 0"):
			bill.insert()

	def test_credit_corporate_needs_corporate_customer(self):
		bill = make_service_bill([(self.consultation, 1, 100)], payment_mode="Credit - Corporate")

		with self.assertRaisesRegex(frappe.ValidationError, "Corporate Customer is mandatory"):
			bill.insert()

	def test_split_payment_sums_into_amount_collected(self):
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Cash", "amount": 300})
		bill.append("payments", {"payment_mode": "UPI", "amount": 200, "reference_no": "UPI/123"})
		bill.insert()

		self.assertEqual(bill.amount_collected, 500)
		self.assertEqual(bill.payment_mode, "Split")

	def test_cash_only_overpayment_is_blocked(self):
		# Cash change is handed back on the spot - a Cash-only excess is
		# never allowed through, unlike UPI/Card (see the tests below).
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Cash", "amount": 600})

		with self.assertRaisesRegex(frappe.ValidationError, "more than Amount Due"):
			bill.insert()

	def test_mixed_overpayment_blocked_when_digital_portion_is_insufficient(self):
		# Collected 600 against a 500 due (100 over) - but only 50 of that
		# came in via UPI, so 50 of the 100 excess is unaccounted-for Cash.
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Cash", "amount": 550})
		bill.append("payments", {"payment_mode": "UPI", "amount": 50})

		with self.assertRaisesRegex(frappe.ValidationError, "more than Amount Due"):
			bill.insert()

	def test_upi_overpayment_is_allowed_and_refunded_on_submit(self):
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append(
			"payments", {"payment_mode": "UPI", "amount": 600, "reference_no": "UPI/44213987"}
		)
		bill.insert()
		self.assertEqual(bill.amount_collected, 600)

		self.assertFalse(frappe.db.exists("Billing Refund", {"reference_doctype": "Billing", "reference_name": bill.name}))
		bill.submit()

		refund = frappe.get_doc("Billing Refund", {"reference_doctype": "Billing", "reference_name": bill.name})
		self.assertEqual(refund.overpaid_amount, 100)
		self.assertEqual(refund.payment_mode, "UPI")
		self.assertEqual(refund.received_ref, "UPI/44213987")
		self.assertEqual(refund.status, "Pending")

	def test_mixed_cash_and_digital_overpayment_is_allowed_when_digital_covers_it(self):
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Cash", "amount": 300})
		bill.append("payments", {"payment_mode": "UPI", "amount": 300})
		bill.insert()
		bill.submit()

		refund = frappe.get_doc("Billing Refund", {"reference_doctype": "Billing", "reference_name": bill.name})
		self.assertEqual(refund.overpaid_amount, 100)
		self.assertEqual(refund.payment_mode, "UPI")

	def test_refunded_status_requires_reference_no(self):
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Card", "amount": 550})
		bill.insert()
		bill.submit()

		refund = frappe.get_doc("Billing Refund", {"reference_doctype": "Billing", "reference_name": bill.name})
		refund.status = "Refunded"
		with self.assertRaisesRegex(frappe.ValidationError, "Refund Reference No. is mandatory"):
			refund.save()

		refund.reload()
		refund.status = "Refunded"
		refund.refund_reference_no = "CARDRET/5521"
		refund.save()
		self.assertEqual(refund.status, "Refunded")
		self.assertEqual(refund.refunded_by, frappe.session.user)
		self.assertTrue(refund.refund_date)

	def test_pending_refund_is_removed_when_bill_is_cancelled(self):
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "UPI", "amount": 600})
		bill.insert()
		bill.submit()
		self.assertTrue(frappe.db.exists("Billing Refund", {"reference_doctype": "Billing", "reference_name": bill.name}))

		bill.cancel()
		self.assertFalse(frappe.db.exists("Billing Refund", {"reference_doctype": "Billing", "reference_name": bill.name}))

	def test_single_mode_payment_breakdown_keeps_that_mode(self):
		bill = make_service_bill([(self.consultation, 1, 250)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Cash", "amount": 250})
		bill.insert()

		self.assertEqual(bill.amount_collected, 250)
		self.assertEqual(bill.payment_mode, "Cash")

	def test_split_payment_with_credit_corporate_needs_corporate_customer(self):
		bill = make_service_bill([(self.consultation, 1, 500)], payment_mode=None)
		bill.append("payments", {"payment_mode": "Cash", "amount": 300})
		bill.append("payments", {"payment_mode": "Credit - Corporate", "amount": 200})

		with self.assertRaisesRegex(frappe.ValidationError, "Corporate Customer is mandatory"):
			bill.insert()
