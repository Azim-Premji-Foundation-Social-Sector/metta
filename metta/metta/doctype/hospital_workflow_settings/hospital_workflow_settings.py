# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe import _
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


def _permission_rows() -> list:
	return frappe.get_cached_doc("Hospital Workflow Settings").get("admission_permissions") or []


def admit_roles() -> list:
	return [r.role for r in _permission_rows() if r.action in ("Admit", "Both")]


def discharge_roles() -> list:
	return [r.role for r in _permission_rows() if r.action in ("Discharge", "Both")]


def can_admit(user: str | None = None) -> bool:
	"""Empty list (nobody configured yet) means unrestricted, so every
	check here stays open until someone actually sets the table up."""
	roles = admit_roles()
	if not roles:
		return True
	user_roles = frappe.get_roles(user)
	return "System Manager" in user_roles or any(r in user_roles for r in roles)


def can_discharge(user: str | None = None) -> bool:
	roles = discharge_roles()
	if not roles:
		return True
	user_roles = frappe.get_roles(user)
	return "System Manager" in user_roles or any(r in user_roles for r in roles)


def check_admit_permission():
	if not can_admit():
		frappe.throw(
			_("You don't have a role that's allowed to admit a patient."),
			frappe.PermissionError,
			title=_("Not Allowed"),
		)


def check_discharge_permission():
	if not can_discharge():
		frappe.throw(
			_("You don't have a role that's allowed to discharge a patient."),
			frappe.PermissionError,
			title=_("Not Allowed"),
		)


def client_settings() -> dict:
	# What the registration screens (Vue and Desk) need for their live preview.
	return {
		"dependent_child_age_limit": dependent_child_age_limit(),
		"collect_consultation_fee": collect_consultation_fee(),
		"can_admit": can_admit(),
		"can_discharge": can_discharge(),
	}


def boot_session(bootinfo):
	if frappe.session.user != "Guest":
		bootinfo.metta_hospital = client_settings()
