# Copyright (c) 2026, tfss and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

from metta.metta.doctype.patient_visit.visit_charges import (
	in_emergency_hours,
	suggest_visit_types,
	visit_fees,
)

SETTINGS = "Hospital Workflow Settings"

# 2027-01-01 is a Friday.
FRI, SAT, SUN, MON, TUE = "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04", "2027-01-05"

# The old after-hours rule as rows, the way visit_fee_settings seeds them.
WEEKLY_HOURS = [
	{"day": "Monday to Friday", "from_time": "17:30:00", "to_time": "00:00:00"},
	{"day": "Saturday", "from_time": "13:30:00", "to_time": "00:00:00"},
	{"day": "Sunday", "all_day": 1},
	{"day": "Monday", "from_time": "00:00:00", "to_time": "08:00:00"},
]
NIGHT_HOURS = [{"day": "Every day", "from_time": "18:00:00", "to_time": "09:00:00"}]


def set_settings(**values):
	doc = frappe.get_single(SETTINGS)
	rows = values.pop("emergency_hours", None)
	doc.update(values)
	if rows is not None:
		doc.set("emergency_hours", [])
		for row in rows:
			doc.append("emergency_hours", row)
	doc.save(ignore_permissions=True)
	frappe.clear_document_cache(SETTINGS, SETTINGS)


def make_master(doctype, name, **fields):
	frappe.get_doc({"doctype": doctype, "__newname": name, **fields}).insert(ignore_permissions=True)


def make_visit(name, uhin_id, registration_type, date="2026-12-01"):
	# Only the columns the fee rules read; a full Patient Visit needs a whole
	# registration behind it.
	frappe.get_doc(
		{
			"doctype": "Patient Visit",
			"name": name,
			"uhin_id": uhin_id,
			"registration_type": registration_type,
			"date": date,
		}
	).db_insert()


class IntegrationTestVisitCharges(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		# Registered before the base class adds its rollback, so it runs after
		# it (cleanups are last in, first out): the cached settings must not
		# keep this test's values once the rows are rolled back.
		cls.addClassCleanup(frappe.clear_document_cache, SETTINGS, SETTINGS)
		super().setUpClass()

	def setUp(self):
		# The site's own masters would change which type is picked.
		for doctype in ("Registration type Master", "Consultation Type"):
			frappe.db.delete(doctype)
		make_master("Registration type Master", "_T OP Registration", fee_amount=50, is_default=1)
		make_master("Registration type Master", "_T Emergency New", fee_amount=100, visit_kind="Emergency")
		make_master("Consultation Type", "_T General", fee_amount=200, is_default=1)
		make_master("Consultation Type", "_T Specialist", fee_amount=300)
		make_master("Consultation Type", "_T Emergency", fee_amount=300, visit_kind="Emergency")
		set_settings(
			registration_fee_charged="First visit only",
			collect_consultation_fee=1,
			emergency_hours=NIGHT_HOURS,
		)

	def test_night_hours_cross_midnight(self):
		self.assertTrue(in_emergency_hours(TUE, "07:00:00 PM"))
		self.assertTrue(in_emergency_hours(TUE, "08:59:00 AM"))
		self.assertFalse(in_emergency_hours(TUE, "09:00:00 AM"))
		self.assertFalse(in_emergency_hours(TUE, "05:04:00 PM"))

	def test_weekly_hours(self):
		set_settings(emergency_hours=WEEKLY_HOURS)
		self.assertTrue(in_emergency_hours(FRI, "06:00:00 PM"))
		self.assertFalse(in_emergency_hours(FRI, "05:00:00 PM"))
		self.assertTrue(in_emergency_hours(SAT, "02:00:00 PM"))
		self.assertFalse(in_emergency_hours(SAT, "01:00:00 PM"))
		self.assertTrue(in_emergency_hours(SUN, "11:00:00 AM"))
		self.assertTrue(in_emergency_hours(MON, "07:00:00 AM"))
		self.assertFalse(in_emergency_hours(TUE, "07:00:00 AM"))

	def test_no_hours_means_never_emergency(self):
		set_settings(emergency_hours=[])
		self.assertFalse(in_emergency_hours(SUN, "11:00:00 PM"))

	def test_suggestion_follows_the_clock(self):
		day = suggest_visit_types(date=TUE, time="10:00:00 AM")
		self.assertFalse(day["emergency"])
		self.assertEqual(day["consultation_type"], "_T General")

		night = suggest_visit_types(date=TUE, time="07:00:00 PM")
		self.assertTrue(night["emergency"])
		self.assertEqual(night["registration_type"], "_T Emergency New")
		self.assertEqual(night["consultation_type"], "_T Emergency")

	def test_suggestion_keeps_a_picked_type(self):
		picked = suggest_visit_types(date=TUE, time="10:00:00 AM", consultation_type="_T Specialist")
		self.assertEqual(picked["consultation_type"], "_T Specialist")

	def test_emergency_department(self):
		if not frappe.db.exists("Department", "_T Casualty"):
			make_master("Department", "_T Casualty", is_emergency=1)
		s = suggest_visit_types(date=TUE, time="10:00:00 AM", department="_T Casualty")
		self.assertTrue(s["emergency"])

	def test_registration_fee_first_visit_only(self):
		new = visit_fees("_T-UHIN-1", "_T OP Registration", "_T General")
		self.assertEqual((new["fee_amount"], new["consultation_fee"]), (50, 200))
		self.assertIsNone(new["registration_paid_in"])

		make_visit("_T-PV-1", "_T-UHIN-1", "_T OP Registration")
		again = visit_fees("_T-UHIN-1", "_T OP Registration", "_T General")
		self.assertEqual((again["fee_amount"], again["consultation_fee"]), (0, 200))
		self.assertEqual(again["registration_paid_in"]["visit"], "_T-PV-1")

	def test_registration_fee_every_visit(self):
		set_settings(registration_fee_charged="Every visit")
		make_visit("_T-PV-2", "_T-UHIN-2", "_T OP Registration")
		fees = visit_fees("_T-UHIN-2", "_T OP Registration", "_T General")
		self.assertEqual(fees["fee_amount"], 50)

	def test_consultation_fee_off(self):
		set_settings(collect_consultation_fee=0)
		self.assertEqual(visit_fees("_T-UHIN-3", "_T OP Registration", "_T General")["consultation_fee"], 0)
		self.assertEqual(suggest_visit_types(date=TUE, time="10:00:00 AM")["consultation_type"], "")
