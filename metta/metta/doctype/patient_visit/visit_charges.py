# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

"""Which registration / consultation type a visit gets, and what it costs.

Every hospital sets this up in masters and settings, not in code:
- Registration type Master: fee, Kind (General / Emergency), Use For (New / Revisit)
- Consultation Type: fee, Kind, Use Doctor's Fee
- Hospital Workflow Settings: registration fee every visit or first visit only,
  consultation fee on/off, and the hours that count as Emergency.
Desk and the Vue screens both call these functions, so the rule lives once.
"""

import calendar
import re
from datetime import timedelta

import frappe
from frappe.utils import flt, get_time, getdate

from metta.metta.doctype.hospital_workflow_settings.hospital_workflow_settings import (
	collect_consultation_fee,
	emergency_hours,
	registration_fee_first_visit_only,
)

EMERGENCY = "Emergency"
GENERAL = "General"


def _minutes(value) -> int | None:
	"""Minutes since midnight for a Time field value or the visit's 12-hour time text."""
	if value in (None, ""):
		return None
	if isinstance(value, timedelta):
		return int(value.total_seconds() // 60) % (24 * 60)
	text = str(value).strip()
	# Patient Visit's Time is a Data field holding "09:25:11 PM" (12-hour, as
	# the front desk reads it); settings rows are plain 24-hour Time values.
	match = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)$", text, re.I)
	if match:
		hours = int(match.group(1)) % 12 + (12 if match.group(3).upper() == "PM" else 0)
		return hours * 60 + int(match.group(2))
	try:
		t = get_time(text)
	except Exception:
		return None
	return t.hour * 60 + t.minute


def _day_matches(day: str, weekday: int) -> bool:
	if day == "Every day":
		return True
	if day == "Monday to Friday":
		return weekday <= 4
	if day == "Monday to Saturday":
		return weekday <= 5
	return day == calendar.day_name[weekday]


def in_emergency_hours(date=None, time=None) -> bool:
	now = _minutes(time)
	if now is None:
		return False
	weekday = getdate(date).weekday()
	yesterday = (weekday - 1) % 7
	for row in emergency_hours():
		if row.all_day:
			if _day_matches(row.day, weekday):
				return True
			continue
		start, end = _minutes(row.from_time), _minutes(row.to_time)
		if start is None or end is None:
			continue
		if start == end:
			# Same From and To = the whole day (e.g. Sunday).
			hit = _day_matches(row.day, weekday)
		elif start < end:
			hit = _day_matches(row.day, weekday) and start <= now < end
		else:
			# Runs past midnight (6 PM to 9 AM): the evening belongs to the row's
			# own day, the early morning to the day after it.
			hit = (_day_matches(row.day, weekday) and now >= start) or (
				_day_matches(row.day, yesterday) and now < end
			)
		if hit:
			return True
	return False


def _kinds(doctype: str) -> dict:
	return {r.name: r.visit_kind or GENERAL for r in frappe.get_all(doctype, fields=["name", "visit_kind"])}


def _past_registration_types(uhin_id, exclude=None) -> list:
	filters = {"uhin_id": uhin_id}
	if exclude:
		filters["name"] = ["!=", exclude]
	return frappe.get_all("Patient Visit", filters=filters, pluck="registration_type")


def _first_visit(uhin_id, exclude=None):
	filters = {"uhin_id": uhin_id}
	if exclude:
		filters["name"] = ["!=", exclude]
	rows = frappe.get_all(
		"Patient Visit", filters=filters, fields=["name", "date"], order_by="date asc, creation asc", limit=1
	)
	return {"visit": rows[0].name, "date": str(rows[0].date or "")} if rows else None


def has_prior_visit_of_kind(uhin_id, kind, exclude=None) -> bool:
	# New vs Revisit is counted per kind: a patient who has only come in as a
	# General visit is still a first-time Emergency visit the first time they
	# come in as one (the two are billed at different rates).
	if not uhin_id:
		return False
	kinds = _kinds("Registration type Master")
	return any((kinds.get(t) or GENERAL) == kind for t in _past_registration_types(uhin_id, exclude))


def _pick(doctype: str, kind: str, current=None, use_for=None):
	rows = frappe.get_all(doctype, fields=["*"], order_by="is_default desc, name asc")
	if use_for:
		rows = [r for r in rows if (r.get("applies_to") or "New and Revisit") in (use_for, "New and Revisit")]
	if not rows:
		return current or ""
	# Keep what is already chosen while it still fits (the front desk may have
	# picked Specialist instead of the default General).
	if current and any(r.name == current and (r.visit_kind or GENERAL) == kind for r in rows):
		return current
	same_kind = [r for r in rows if (r.visit_kind or GENERAL) == kind]
	# A hospital with one registration type for everyone has no Emergency
	# one: fall back to its default type rather than leaving the field empty.
	return (same_kind or rows)[0].name


@frappe.whitelist(methods=["GET", "POST"])
def suggest_visit_types(
	uhin_id: str | None = None,
	date: str | None = None,
	time: str | None = None,
	department: str | None = None,
	registration_type: str | None = None,
	consultation_type: str | None = None,
	visit: str | None = None,
) -> dict:
	frappe.has_permission("Patient Visit", "read", throw=True)
	# Once a visit is Emergency (picked by hand, the Emergency department, or
	# inside the emergency hours) it is never moved back to General.
	emergency = (
		(registration_type and _kinds("Registration type Master").get(registration_type) == EMERGENCY)
		or (consultation_type and _kinds("Consultation Type").get(consultation_type) == EMERGENCY)
		# A department ticked "Emergency Department" (Casualty, ER, ...).
		or (department and frappe.db.get_value("Department", department, "is_emergency"))
		or in_emergency_hours(date, time)
	)
	kind = EMERGENCY if emergency else GENERAL
	revisit = has_prior_visit_of_kind(uhin_id, kind, visit)
	return {
		"emergency": bool(emergency),
		"registration_type": _pick(
			"Registration type Master", kind, registration_type, "Revisit" if revisit else "New"
		),
		"consultation_type": _pick("Consultation Type", kind, consultation_type)
		if collect_consultation_fee()
		else "",
	}


def visit_fees(uhin_id=None, registration_type=None, consultation_type=None, doctor=None, visit=None) -> dict:
	registration_fee = 0
	paid_in = None
	if registration_type:
		registration_fee = flt(
			frappe.db.get_value("Registration type Master", registration_type, "fee_amount")
		)
		# One-time card fee: nothing to pay once the patient has any earlier
		# visit. That first visit is returned so the screen can say where the
		# fee was paid instead of showing an unexplained 0.
		if registration_fee and registration_fee_first_visit_only() and uhin_id:
			paid_in = _first_visit(uhin_id, visit)
			if paid_in:
				registration_fee = 0

	consultation_fee = 0
	if consultation_type and collect_consultation_fee():
		ct = frappe.db.get_value(
			"Consultation Type", consultation_type, ["fee_amount", "use_doctor_fee"], as_dict=True
		)
		if ct:
			consultation_fee = flt(ct.fee_amount)
			# A doctor with their own fee charges that; a doctor without one
			# falls back to the type's fee.
			if ct.use_doctor_fee and doctor:
				doctor_fee = flt(frappe.db.get_value("Doctor Master", doctor, "fee_amount"))
				if doctor_fee > 0:
					consultation_fee = doctor_fee

	return {
		"fee_amount": registration_fee,
		"consultation_fee": consultation_fee,
		"registration_paid_in": paid_in,
	}


@frappe.whitelist(methods=["GET", "POST"])
def get_visit_fees(
	uhin_id: str | None = None,
	registration_type: str | None = None,
	consultation_type: str | None = None,
	doctor: str | None = None,
	visit: str | None = None,
) -> dict:
	frappe.has_permission("Patient Visit", "read", throw=True)
	return visit_fees(uhin_id, registration_type, consultation_type, doctor, visit)
