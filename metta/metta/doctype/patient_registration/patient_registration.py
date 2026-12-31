# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import re

import frappe
import requests
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, now_datetime, today

from metta.metta.doctype.hospital_workflow_settings.hospital_workflow_settings import (
	dependent_child_age_limit,
)
from metta.metta.utils import validate_phone_number

PINCODE_API_URL = "https://api.postalpincode.in/pincode/{pincode}"

# Billing Category names this feature manages - matched exactly, so renaming
# one of these Category Price Adjustment records breaks the automatic
# assignment below until it's renamed back.
STAFF_CATEGORY = "Staff"
STAFF_DEPENDENT_CATEGORY = "Staff Dependent"
GENERAL_CATEGORY = "General"

# A Son/Daughter is the only relationship that ages out of the Staff
# Dependent charity (at Settings > Registration & Visits > age limit, 21 unless
# changed) - Husband/Wife/Father/Mother never do, since a spouse or
# parent's own age has no bearing on their dependent status.
CHILD_RELATIONSHIPS = {"Son", "Daughter"}


class PatientRegistration(Document):
	def validate(self):
		validate_phone_number(self.phone, "Phone")
		# Age is derived from Date of Birth when it's known, same as Patient
		# Visit and Nurse Interventions - but here DOB itself is optional, so
		# a manually typed Age is kept as-is when there's no DOB to compute it
		# from instead.
		if self.dob:
			self.age = calculate_age(self.dob)
		# Full Name is always derived from First/Last Name, never typed
		# separately - same reasoning as Age above.
		self.patient_name = calculate_full_name(self.first_name, self.last_name)
		self.validate_staff_dependent()
		self.validate_charity_percent()
		self.validate_abha()

	def validate_abha(self):
		self.abha_number = normalize_abha_number(self.abha_number)
		self.abha_address = normalize_abha_address(self.abha_address)
		# Only the ABDM verify/create flows may mark an ABHA Verified (they set
		# flags.abha_verified). A number typed or edited by hand could belong to
		# someone else, so any manual change drops it back to Not Verified, and
		# the status itself is never taken from the client: read_only is not
		# enforced on API saves.
		before = self.get_doc_before_save()
		changed = self.has_value_changed("abha_number") or self.has_value_changed("abha_address")
		if self.flags.abha_verified:
			self.abha_status = "Verified"
			self.abha_verified_on = now_datetime()
		elif not (self.abha_number or self.abha_address):
			self.abha_status = ""
			self.abha_verified_on = None
		elif changed or not before:
			self.abha_status = "Not Verified"
			self.abha_verified_on = None
		else:
			self.abha_status = before.abha_status
			self.abha_verified_on = before.abha_verified_on

	def validate_charity_percent(self):
		# For General, charity is a one-off judgment call made at Patient
		# Visit time (once the doctor has actually seen the patient), not
		# guessed at registration - so it's forced to 0 here regardless of
		# whatever the field held before, same as the field being read-only
		# is only a convenience in the UI, so it's enforced here too for any
		# API call/import. Every other category still gets its own standing
		# rate from Category Price Adjustment, unchanged.
		if self.billing_category == GENERAL_CATEGORY:
			self.charity_percent = 0
		elif self.billing_category:
			# Not trusted from whatever the client's own fetch_from last put
			# here - re-fetched fresh so a read-only field being bypassed via
			# the API can't smuggle in a rate that doesn't match this
			# category's own current one.
			self.charity_percent = (
				frappe.db.get_value("Category Price Adjustment", self.billing_category, "charity_percent")
				or 0
			)

	def validate_staff_dependent(self):
		# Billing Category is picked directly now (Staff/Staff Dependent/
		# General/...) - the only thing still enforced here is downgrading a
		# Staff Dependent who's aged out of it, same rule the daily
		# age_out_staff_dependents() job re-checks passively over time.
		if not is_staff_family(self.billing_category):
			return
		if not check_dependent_aged_out(self.dependent_relationship, self.age):
			return
		self.billing_category = GENERAL_CATEGORY
		# General's charity is never a standing rate - validate_charity_percent()
		# (which runs right after this) forces it back to 0 regardless, so
		# nothing needs resyncing here.
		self.charity_percent = 0


@frappe.whitelist()
def find_possible_duplicates(phone: str | None, exclude: str | None = None):
	# phone isn't unique (uid is) - this only warns Front Desk so they can
	# decide whether it's genuinely the same returning patient before a
	# second record splits their history across two UIDs; it never blocks
	# the save, since two people can legitimately share one phone number.
	frappe.has_permission("Patient Registration", "read", throw=True)
	if not phone:
		return []
	filters = {"phone": phone}
	if exclude:
		filters["name"] = ["!=", exclude]
	return frappe.get_all("Patient Registration", filters=filters, fields=["name", "patient_name", "uid"])


@frappe.whitelist()
def get_category_adjustment(billing_category: str | None):
	# A dedicated copy rather than reusing Billing's version of this same
	# lookup - that one gates on Billing read permission, which Front Desk
	# (who registers the patient here, not the bill) was never granted.
	frappe.has_permission("Patient Registration", "read", throw=True)
	if not billing_category:
		return {}
	return (
		frappe.db.get_value(
			"Category Price Adjustment", billing_category, ["adjustment_type", "charity_status"], as_dict=True
		)
		or {}
	)


# CHW's own Select options for gender don't line up one-to-one with Patient
# Registration's (Male/Female/Others) - Transgender and "Not to specify" both
# fall back to Others rather than being left blank, since sex is mandatory
# on Patient Registration.
CHW_GENDER_TO_SEX = {"Male": "Male", "Female": "Female"}


@frappe.whitelist()
def find_chw_field_matches(phone):
	# "Family members" belongs to the chw app, not this one - queried directly
	# since both apps share the same site database. Only unlinked rows are
	# offered here - one already linked to a HIN means that person's already
	# been through this flow once, so it's excluded rather than offered again.
	frappe.has_permission("Patient Registration", "read", throw=True)
	if not phone:
		return []

	rows = frappe.get_all(
		"Family members",
		filters={"phone_number": phone, "hmis_patient_registration": ["in", ["", None]]},
		fields=["name", "family_member", "gender", "date_of_birth", "village", "relationship"],
	)
	for row in rows:
		row["age"] = calculate_age(row.date_of_birth)
	return rows


@frappe.whitelist()
def link_chw_field_record(patient_registration: str, family_member: str):
	# Called only after the new Patient Registration is actually saved (never
	# against an unsaved doc's temporary name) - Front Desk confirmed the
	# match themselves in a picker dialog before this runs, so this is purely
	# the write-back, not a fresh identity guess.
	frappe.has_permission("Patient Registration", "write", throw=True)
	already_linked = frappe.db.get_value("Family members", family_member, "hmis_patient_registration")
	if already_linked:
		frappe.throw(
			frappe._("This Community Health record is already linked to {0}.").format(already_linked)
		)
	frappe.db.set_value(
		"Family members",
		family_member,
		"hmis_patient_registration",
		patient_registration,
		update_modified=False,
	)


@frappe.whitelist()
def get_location_by_pincode(pincode: str | int | None):
	# India Post's own official lookup - one pincode commonly covers several
	# villages/post offices (confirmed true for this hospital's own 248179),
	# so State/District are safe to fill in directly but the village list is
	# handed back for the client to let the user pick the right one.
	frappe.has_permission("Patient Registration", "read", throw=True)
	pincode = str(pincode or "").strip()
	if not pincode.isdigit() or len(pincode) != 6:
		frappe.throw(frappe._("Enter a valid 6-digit Pin Code."))

	try:
		# The API's own edge protection silently resets connections that carry
		# python-requests' default User-Agent - a browser-like one is needed
		# just to get past that, nothing about the request itself changes.
		response = requests.get(
			PINCODE_API_URL.format(pincode=pincode),
			timeout=5,
			headers={"User-Agent": "Mozilla/5.0 (compatible; MettaHMIS/1.0)"},
		)
		response.raise_for_status()
		result = response.json()
	except requests.RequestException:
		frappe.throw(
			frappe._("Could not reach the Pin Code lookup service - check your internet connection.")
		)

	entry = result[0] if result else {}
	if entry.get("Status") != "Success" or not entry.get("PostOffice"):
		frappe.throw(frappe._("No location found for Pin Code {0}.").format(pincode))

	post_offices = entry["PostOffice"]
	return {
		"state": post_offices[0].get("State"),
		"district": post_offices[0].get("District"),
		"villages": [po.get("Name") for po in post_offices if po.get("Name")],
	}


ABHA_ADDRESS_RE = re.compile(r"^[a-z0-9][a-z0-9._]{2,31}@(sbx|abdm)$")


def normalize_abha_number(value: str | None) -> str | None:
	# Staff type the 14 digits with or without hyphens or spaces; one stored
	# form (91-1234-5678-9012, as printed on the ABHA card) keeps the unique
	# check and searches working.
	if not value or not value.strip():
		return None
	digits = re.sub(r"[\s-]", "", value)
	if not re.fullmatch(r"\d{14}", digits):
		frappe.throw(_("ABHA Number must be 14 digits"))
	return f"{digits[:2]}-{digits[2:6]}-{digits[6:10]}-{digits[10:]}"


def normalize_abha_address(value: str | None) -> str | None:
	if not value or not value.strip():
		return None
	address = value.strip().lower()
	if not ABHA_ADDRESS_RE.match(address):
		frappe.throw(_("ABHA Address must look like name@abdm (or name@sbx in sandbox)"))
	return address


def calculate_full_name(first_name, last_name):
	# Only First Name is mandatory - Last Name is optional, so a patient with
	# just a first name still gets a Full Name instead of a blank field.
	return " ".join(part for part in (first_name, last_name) if part)


def calculate_age(dob):
	# Shared by Patient Visit and Nurse Interventions - Age is always
	# derived from Date of Birth, never entered or fetched directly, so it
	# can't silently go stale like a plain fetch_from would.
	if not dob:
		return None
	dob = getdate(dob)
	current = getdate(today())
	return current.year - dob.year - ((current.month, current.day) < (dob.month, dob.day))


def check_dependent_aged_out(dependent_relationship, age):
	# Only a Son/Daughter ages out - Husband/Wife/Father/Mother never do,
	# since a spouse or parent's own age has no bearing on their dependent
	# status (see CHILD_RELATIONSHIPS above).
	return (
		dependent_relationship in CHILD_RELATIONSHIPS
		and age is not None
		and age >= dependent_child_age_limit()
	)


def staff_family_categories() -> list:
	# Categories ticked "For Staff Family" get the relationship field and the
	# son/daughter age check, whatever the hospital named them.
	return frappe.get_all("Category Price Adjustment", filters={"staff_family": 1}, pluck="name") or [""]


def is_staff_family(category) -> bool:
	return bool(category) and bool(frappe.db.get_value("Category Price Adjustment", category, "staff_family"))


def ensure_default_billing_categories():
	# Called once per migrate (see hooks.py's after_migrate) - creates the
	# three Billing Categories this feature depends on if the hospital
	# hasn't already set them up by hand, so Staff/Dependent auto-assignment
	# never fails with "Category Price Adjustment not found" on a fresh site.
	defaults = {
		STAFF_CATEGORY: 100,
		STAFF_DEPENDENT_CATEGORY: 60,
		GENERAL_CATEGORY: 0,
	}
	for category_name, charity_percent in defaults.items():
		if frappe.db.exists("Category Price Adjustment", category_name):
			continue
		frappe.get_doc(
			{
				"doctype": "Category Price Adjustment",
				"name": category_name,
				"adjustment_type": "Charity",
				"charity_percent": charity_percent,
				"charity_status": "Active",
				"staff_family": int(category_name == STAFF_DEPENDENT_CATEGORY),
			}
		).insert(ignore_permissions=True)


def age_out_staff_dependents():
	# Daily scheduled task (see hooks.py) - a dependent child crossing 21
	# happens passively with no one editing their record, so nothing would
	# otherwise trigger validate() to notice and switch them off the Staff
	# Dependent charity. Re-saving every dependent lets validate_staff_dependent()
	# recompute the same rule it already applies on every manual save.
	names = frappe.get_all(
		"Patient Registration", filters={"billing_category": ["in", staff_family_categories()]}, pluck="name"
	)
	for name in names:
		doc = frappe.get_doc("Patient Registration", name)
		before = doc.billing_category
		doc.save(ignore_permissions=True)
		if doc.billing_category != before:
			frappe.logger().info(
				f"Patient Registration {name}: Billing Category aged out from {before!r} to {doc.billing_category!r}"
			)
	frappe.db.commit()
