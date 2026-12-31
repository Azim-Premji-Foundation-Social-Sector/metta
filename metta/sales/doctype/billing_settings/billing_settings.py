# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt

SEPARATE_COUNTERS = "Pharmacy and services separately"

# Paper choice -> (print format, browser page size). "A4 - 2 copies on 1
# sheet" prints the A5 bill twice on one A4 page (patient copy on the top
# half, office copy on the bottom) to be cut apart. Copies are read by the
# format itself.
TWO_ON_ONE_SHEET = "A4 - 2 copies on 1 sheet"
PAPERS = {
	"A4": ("Billing Receipt", "A4"),
	"A5": ("Bill A5", "A5"),
	TWO_ON_ONE_SHEET: ("Bill A5", "A4"),
}


class BillingSettings(Document):
	pass


def separate_counters() -> bool:
	"""True when the pharmacy and the billing counter each make their own bills."""
	return frappe.get_cached_doc("Billing Settings").billing_counters == SEPARATE_COUNTERS


def bill_print(bill_type: str | None) -> dict:
	"""Paper size, print format and copies for a bill of this type.

	A Mixed bill (one-counter hospitals) follows the service bill settings,
	since that counter makes it.
	"""
	s = frappe.get_cached_doc("Billing Settings")
	prefix = "pharmacy" if bill_type == "Pharmacy" else "service"
	paper = s.get(f"{prefix}_bill_paper") or "A4"
	print_format, page_size = PAPERS.get(paper, PAPERS["A4"])
	return {
		"paper": page_size,
		"print_format": print_format,
		"office_copy": s.get(f"{prefix}_bill_copies") == "Patient + office copy",
	}


def ip_admission_charge_item() -> str | None:
	"""Item added once to an IP admission's first bill; empty means no charge."""
	return frappe.get_cached_doc("Billing Settings").ip_admission_charge_item or None


def advance_low_balance_percent() -> float:
	value = frappe.get_cached_doc("Billing Settings").advance_low_balance_percent
	return flt(value) if value not in (None, "") else 80


def client_settings() -> dict:
	# What the Vue app and Desk forms need, sent once at login / page load.
	return {
		"separate_counters": separate_counters(),
		"print": {kind: bill_print(kind) for kind in ("Pharmacy", "Service", "Mixed")},
	}


def boot_session(bootinfo):
	if frappe.session.user != "Guest":
		bootinfo.metta_billing = client_settings()
