# Copyright (c) 2026, tfss and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

from metta.sales.doctype.billing.billing import allowed_bill_types
from metta.sales.doctype.billing.billing import has_permission as billing_permission
from metta.sales.doctype.billing_settings.billing_settings import SEPARATE_COUNTERS
from metta.sales.doctype.sales_return.sales_return import has_permission as return_permission

SETTINGS = "Billing Settings"
ONE_COUNTER = "One counter for everything"
PHARMACIST = "_t_pharmacist@example.com"
BILLING_CLERK = "_t_billing_clerk@example.com"


def set_counters(value):
	frappe.db.set_single_value(SETTINGS, "billing_counters", value)
	frappe.clear_document_cache(SETTINGS, SETTINGS)


def make_user(email, role):
	if not frappe.db.exists("User", email):
		user = frappe.get_doc({"doctype": "User", "email": email, "first_name": email.split("@")[0]})
		user.insert(ignore_permissions=True)
		user.add_roles(role)
	return email


def make_bill(name, bill_type):
	# Only the columns the counter rules read.
	frappe.get_doc(
		{"doctype": "Billing", "name": name, "bill_type": bill_type, "sale_datetime": "2027-01-01 10:00:00"}
	).db_insert()
	return name


class IntegrationTestBillingCounters(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		# Runs after the base class's rollback (cleanups are last in, first
		# out), so the cached settings don't keep this test's counter choice.
		cls.addClassCleanup(frappe.clear_document_cache, SETTINGS, SETTINGS)
		super().setUpClass()
		make_user(PHARMACIST, "Pharmacy Staff")
		make_user(BILLING_CLERK, "Billing Staff")
		make_bill("_T-SB-PH", "Pharmacy")
		make_bill("_T-SB-SV", "Service")

	def test_one_counter(self):
		set_counters(ONE_COUNTER)
		# Billing Staff bill everything; the pharmacy only dispenses.
		self.assertIsNone(allowed_bill_types(BILLING_CLERK))
		self.assertEqual(allowed_bill_types(PHARMACIST), set())
		self.assertFalse(billing_permission("_T-SB-PH", "write", PHARMACIST))
		self.assertTrue(billing_permission("_T-SB-PH", "read", PHARMACIST))

	def test_separate_counters(self):
		set_counters(SEPARATE_COUNTERS)
		self.assertEqual(allowed_bill_types(PHARMACIST), {"Pharmacy"})
		self.assertEqual(allowed_bill_types(BILLING_CLERK), {"Service"})
		self.assertTrue(billing_permission("_T-SB-PH", "write", PHARMACIST))
		self.assertFalse(billing_permission("_T-SB-SV", "write", PHARMACIST))
		self.assertTrue(billing_permission("_T-SB-SV", "write", BILLING_CLERK))
		self.assertFalse(billing_permission("_T-SB-PH", "write", BILLING_CLERK))

	def test_pharmacy_returns_follow_counters(self):
		against_pharmacy = frappe._dict(against_sales_bill="_T-SB-PH")
		against_service = frappe._dict(against_sales_bill="_T-SB-SV")

		set_counters(ONE_COUNTER)
		self.assertFalse(return_permission(against_pharmacy, "create", PHARMACIST))
		self.assertTrue(return_permission(against_pharmacy, "read", PHARMACIST))

		set_counters(SEPARATE_COUNTERS)
		self.assertTrue(return_permission(against_pharmacy, "create", PHARMACIST))
		self.assertFalse(return_permission(against_service, "create", PHARMACIST))
