# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cint


class HospitalWorkflowSettings(Document):
	pass


def dependent_child_age_limit() -> int:
	"""Age at which a staff member's son/daughter stops being a Staff Dependent."""
	return cint(frappe.get_cached_doc("Hospital Workflow Settings").dependent_child_age_limit or 21)


def registration_fee_first_visit_only() -> bool:
	# Unsaved means "Every visit", the way registration fees have always worked.
	return frappe.get_cached_doc("Hospital Workflow Settings").registration_fee_charged == "First visit only"


def collect_consultation_fee() -> bool:
	return bool(cint(frappe.get_cached_doc("Hospital Workflow Settings").collect_consultation_fee))


def emergency_hours() -> list:
	return frappe.get_cached_doc("Hospital Workflow Settings").get("emergency_hours") or []


def client_settings() -> dict:
	# What the registration screens (Vue and Desk) need for their live preview.
	return {
		"dependent_child_age_limit": dependent_child_age_limit(),
		"collect_consultation_fee": collect_consultation_fee(),
	}


def boot_session(bootinfo):
	if frappe.session.user != "Guest":
		bootinfo.metta_hospital = client_settings()
