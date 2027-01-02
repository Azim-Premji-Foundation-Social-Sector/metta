# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from metta.metta.doctype.patient_visit.patient_visit import add_advance_tracking_entry
from metta.sales.doctype.billing_settings.billing_settings import (
	ip_admission_charge_item,
	separate_counters,
)
from metta.sales.doctype.patient_advance.patient_advance import get_advance_balance
from metta.stock.doctype.stock_ledger_entry.stock_ledger_entry import (
	create_stock_ledger_entry,
	get_available_batches,
	reverse_stock_ledger_entries,
	validate_sufficient_batch_stock,
	validate_sufficient_stock,
)

PHARMACY_ITEM_TYPES = ("Medicine", "Consumable")

# Billing Settings > Billing Counters decides who bills what:
# - One counter: Billing Staff bill everything (Mixed bills allowed); the
#   pharmacy only dispenses against the receipt and makes no bills.
# - Separate counters: the pharmacy bills medicines, Billing Staff bill
#   services (tests, charges, discharge); no new Mixed bills.
SEPARATE_COUNTER_TYPES = {"Pharmacy Staff": "Pharmacy", "Billing Staff": "Service"}
UNRESTRICTED_BILLING_ROLES = ("System Manager", "Account Staff", "Management")
READ_PTYPES = (None, "read", "print", "report", "export", "email", "share", "select")


def allowed_bill_types(user: str | None = None) -> set | None:
	"""Bill types this user may make; None means no restriction from this rule."""
	roles = frappe.get_roles(user)
	if any(r in roles for r in UNRESTRICTED_BILLING_ROLES):
		return None
	if separate_counters():
		types = {t for role, t in SEPARATE_COUNTER_TYPES.items() if role in roles}
		return types or None
	if "Billing Staff" in roles:
		return None
	# One counter: pharmacy-only staff can open bills but not make them.
	return set() if "Pharmacy Staff" in roles else None


def get_permission_query_conditions(user=None):
	# With separate counters each counter's Billing list shows its own bills
	# (old Mixed bills stay visible to both).
	if not separate_counters():
		return ""
	allowed = allowed_bill_types(user or frappe.session.user)
	if allowed is None:
		return ""
	types = sorted(allowed | {"Mixed"})
	return "`tabBilling`.bill_type in ({})".format(", ".join(frappe.db.escape(t) for t in types))


def has_permission(doc, ptype=None, user=None):
	# Reading any bill stays allowed, so links from Sales Return, Discharge
	# Bill and reports still open; making or changing one follows the rule.
	if ptype in READ_PTYPES:
		return True
	allowed = allowed_bill_types(user)
	if allowed is None:
		return True
	if not allowed:
		return False
	# Opening a form by URL can pass just the name, not the document.
	bill_type = frappe.db.get_value("Billing", doc, "bill_type") if isinstance(doc, str) else doc.bill_type
	return not bill_type or bill_type in allowed


class Billing(Document):
	def validate(self):
		self.validate_bill_type_for_role()
		self.clear_items_not_matching_bill_type()
		self.validate_has_items()
		self.set_pharmacy_warehouse()
		self.validate_warehouse()

		self.apply_payment_breakdown()

		# mandatory_depends_on only blocks the Save button in the browser -
		# it isn't checked by Frappe's server-side mandatory-field validation,
		# so API calls/imports could skip this without a check here.
		uses_corporate_credit = self.payment_mode == "Credit - Corporate" or any(
			row.payment_mode == "Credit - Corporate" for row in self.payments
		)
		if uses_corporate_credit and not self.corporate_customer:
			frappe.throw(
				_("Corporate Customer is mandatory when Payment Mode is Credit - Corporate."),
				title=_("Corporate Customer Required"),
			)

		# JS keeps this live while editing, but validate() is the authoritative
		# recompute, same as Purchase Bill's subtotal/gst/total.
		#
		# charity_percent is fetched straight from the Category Price
		# Adjustment record, but that record's own adjustment_type ("Charity"
		# vs "Increase") and charity_status ("Active"/"Inactive") aren't
		# fetched onto Billing anywhere - so they have to be looked up here
		# to actually be enforced, not just displayed.
		adjustment_type = None
		if self.billing_category:
			category = frappe.db.get_value(
				"Category Price Adjustment",
				self.billing_category,
				["adjustment_type", "charity_status"],
				as_dict=True,
			)
			if category and category.charity_status == "Active":
				adjustment_type = category.adjustment_type

		# Stored (not just used locally) so reports can tell an "Increase" bill
		# apart from a real "Charity" one - an Increase is the hospital
		# charging MORE for a Corporate patient, not a concession given to
		# them, and must never be counted as charity given out, even though
		# both share the same Charity Amount/% fields on this form.
		self.adjustment_type = adjustment_type or ""

		# Charity % is never forced to 0 here just because the current Billing
		# Category has no active Charity/Increase rate - staff can always
		# hand-type a Charity % on any bill, same freedom Charity Amount
		# already has. adjustment_type only decides the sign below (Increase
		# grows the bill, everything else - including no category at all -
		# shrinks it, the sensible default for a hand-typed charity).

		# Rounded to currency precision at every step - an unrounded float
		# (e.g. 0.07200000000000001) recomputed on a later re-save of an
		# already-submitted bill would otherwise differ from the originally
		# stored value at the 17th decimal place, which Frappe treats as a
		# real edit and blocks with "Cannot Update After Submit".
		pharmacy_total = 0
		service_total = 0
		for row in self.pharmacy_items + self.service_items:
			if not flt(row.qty):
				frappe.throw(
					_("Row {0} ({1}): Qty must be greater than 0.").format(
						row.idx, row.item_name or row.item
					),
					title=_("Invalid Qty"),
				)
			row.amount = flt(flt(row.qty) * flt(row.rate), 2)
			# GST is calculated on the real, full Amount - Charity never
			# touches this, so GST always reflects the real tax owed on the
			# real selling price, exactly as it would for a full-paying
			# patient. It only ever reduces what the patient actually pays,
			# applied once at the bill level, below.
			row.gst_amount = flt(row.amount * flt(row.gst_percent) / 100, 2)
			# CGST/SGST split for the printed invoice - same GST always applied
			# symmetrically both ways, matching the hospital's own real bill format.
			row.cgst_rate = flt(row.gst_percent) / 2
			row.cgst_amount = flt(row.gst_amount / 2, 2)
			row.sgst_rate = flt(row.gst_percent) / 2
			row.sgst_amount = flt(row.gst_amount / 2, 2)
			row.net_amount = flt(row.amount + row.gst_amount, 2)
			# Pharmacy/Service totals include GST - the real amount each side
			# actually comes to, not just its pre-tax selling price. GST
			# itself is only ever shown per-row (see GST/CGST/SGST above) -
			# there's no separate Subtotal/GST Amount at the bill level.
			if row.parentfield == "service_items":
				service_total += row.net_amount
			else:
				pharmacy_total += row.net_amount
		self.total_pharmacy_amount = flt(pharmacy_total, 2)
		self.total_service_amount = flt(service_total, 2)

		# Net Amount = Total Pharmacy + Total Service (both GST-inclusive) -
		# the real, full amount owed before Charity is applied, same as it
		# would be for a full-paying patient.
		self.net_amount = flt(self.total_pharmacy_amount + self.total_service_amount, 2)

		# Apply Charity To decides which total Charity %/Amount actually works
		# against - Pharmacy only, Service only, or both combined (Net Amount,
		# the default - same as this always behaved before this field existed).
		if self.charity_scope == "Pharmacy":
			charity_base = self.total_pharmacy_amount
		elif self.charity_scope == "Service":
			charity_base = self.total_service_amount
		else:
			charity_base = self.net_amount

		# Staff can hand-type a specific Charity Amount for this particular
		# bill/patient - a one-off judgment call, overriding whatever rate
		# Category Price Adjustment would otherwise apply. A hand-typed rupee
		# figure wins over the percentage-based one - never both at once, so
		# the two can't be stacked into an unintended double charity.
		#
		# charity_amount_is_manual (set by the client the moment the user
		# actually types into Charity Amount, not just whenever it happens to
		# be non-zero) is what decides this - the field also gets written by
		# the auto branch below on every save, so a plain "is it non-zero"
		# check would misread that stored auto-computed figure as a manual
		# entry on the very next save and freeze it, instead of letting it
		# keep tracking Charity % as the bill's items change.
		if self.charity_amount_is_manual:
			manual_charity_amount = flt(self.charity_amount)
			if manual_charity_amount < 0:
				frappe.throw(_("Charity Amount cannot be negative."))
			# Capped at whichever total this Charity is scoped to, so it can
			# never net that section (or the whole bill) negative.
			self.charity_amount = min(manual_charity_amount, charity_base)
			self.charity_percent = flt(self.charity_amount / charity_base * 100, 2) if charity_base else 0
		else:
			# Charity is applied only once, right here, against whichever
			# total it's scoped to - it reduces what the patient actually
			# pays, never the real selling price or the real GST owed above.
			# Always a plain non-negative magnitude - "Charity" vs "Increase"
			# is only decided below, at Payable Amount, never baked into this
			# figure itself.
			self.charity_amount = flt(charity_base * flt(self.charity_percent) / 100, 2)

		if adjustment_type == "Increase":
			self.payable_amount = flt(self.net_amount + self.charity_amount, 2)
		else:
			self.payable_amount = flt(self.net_amount - self.charity_amount, 2)

		self.validate_advance_adjustment()
		self.validate_amount_collected()

	def apply_payment_breakdown(self):
		# Payment Breakdown (the Add-Tender screen in the Vue frontend) is
		# optional - leaving it empty keeps the old single Payment Mode +
		# Amount Collected Now behaviour exactly as it was, for every existing
		# bill, test, and API caller that only ever set those two fields
		# directly. It only takes over once it actually has rows.
		if not self.payments:
			return

		for row in self.payments:
			if flt(row.amount) <= 0:
				frappe.throw(
					_("Row {0}: Payment amount must be greater than 0.").format(row.idx),
					title=_("Invalid Payment Row"),
				)

		self.amount_collected = flt(sum(flt(row.amount) for row in self.payments), 2)

		modes_used = {row.payment_mode for row in self.payments}
		self.payment_mode = modes_used.pop() if len(modes_used) == 1 else "Split"

	def validate_amount_collected(self):
		# Defaults to fully collected (today's normal case) unless someone
		# deliberately reduces it for a genuine partial payment - this is what
		# Collection Report's Cash Amt/Epay/Credit Bills actually sum, so an
		# advance-covered bill doesn't get double-counted as if it were also
		# collected via Payment Mode.
		if not self.amount_collected:
			self.amount_collected = self.amount_due
			return

		if flt(self.amount_collected) < 0:
			frappe.throw(_("Amount Collected Now cannot be negative."))

		overpaid = flt(flt(self.amount_collected) - flt(self.amount_due), 2)
		if overpaid <= 0:
			return

		# A patient can genuinely send more than what's due over UPI/Card -
		# that money has already left their account, so it can't just be
		# typed down to the right figure; it has to be sent back afterwards
		# (see create_overpayment_refund, run on submit). Cash never gets
		# this allowance - change is handed back on the spot, so a Cash-only
		# excess is still a plain mistake to fix here, not a refund to track.
		digital_total = flt(
			sum(flt(row.amount) for row in self.payments if row.payment_mode in ("UPI", "Card")), 2
		)
		if overpaid > digital_total:
			frappe.throw(
				_(
					"Amount Collected Now is {0} more than Amount Due ({1}). Only the UPI/Card"
					" portion of a payment can be over-collected and refunded later - reduce the"
					" Cash amount instead."
				).format(
					frappe.format(overpaid, {"fieldtype": "Currency"}),
					frappe.format(self.amount_due, {"fieldtype": "Currency"}),
				),
				title=_("Invalid Amount Collected"),
			)

	def validate_advance_adjustment(self):
		# Amount Collected Now defaults to the full Amount Due - remembered so
		# that if the auto-applied advance shifts below (e.g. another bill for
		# this patient was submitted meanwhile), a "fully collected" figure
		# follows the new Amount Due instead of being misread as a partial
		# payment, or exceeding it and blocking the submit.
		previous_amount_due = flt(self.amount_due)
		self.auto_apply_advance()

		if not self.advance_adjusted:
			self.amount_due = self.payable_amount
		else:
			if not self.patient:
				frappe.throw(_("Select a Patient before adjusting an advance against this bill."))

			if flt(self.advance_adjusted) > flt(self.payable_amount):
				frappe.throw(
					_("Advance Adjusted cannot exceed the Payable Amount."),
					title=_("Invalid Advance Adjustment"),
				)

			self.validate_advance_balance()
			self.amount_due = flt(flt(self.payable_amount) - flt(self.advance_adjusted), 2)

		if flt(self.amount_collected) == previous_amount_due:
			self.amount_collected = self.amount_due

	def auto_apply_advance(self):
		# IP bills use the patient's advance automatically, up to the Payable
		# Amount - Billing Staff only type a figure when the relative wants to
		# pay this bill some other way, which sets advance_adjusted_is_manual
		# and stops this from overriding it. Recomputed on submit too, so it
		# always reflects the advance actually left at that moment.
		if self.advance_adjusted_is_manual:
			return
		if self.registration_category != "IP" or not self.patient:
			# No advance account to draw from - clear any leftover auto figure.
			self.advance_adjusted = 0
			return
		available = get_advance_balance(self.patient, exclude_billing=self.name)["balance"]
		self.advance_adjusted = flt(max(min(available, flt(self.payable_amount)), 0), 2)

	def validate_advance_balance(self):
		# This bill itself is excluded from the balance - otherwise re-saving
		# an already-submitted adjustment would count its own amount as used.
		balance = get_advance_balance(self.patient, exclude_billing=self.name)["balance"]
		if flt(self.advance_adjusted) > balance:
			frappe.throw(
				_("Only {0} is available in this patient's advance balance.").format(
					frappe.format(balance, {"fieldtype": "Currency"})
				),
				title=_("Advance Balance Exceeded"),
			)

	def validate_has_items(self):
		# Pharmacy Items and Service Items are two separate tables now (each
		# individually optional, since a pure-service bill has no pharmacy
		# rows and vice versa) - but a bill with nothing in either is empty
		# and shouldn't be allowed to save at all.
		if not (self.pharmacy_items or self.service_items):
			frappe.throw(
				_("Add at least one item to Pharmacy Items or Service Items before saving."),
				title=_("No Items"),
			)

	def validate_bill_type_for_role(self):
		# Checked on the server so Desk, Vue and API saves all follow it.
		if self.bill_type == "Mixed" and separate_counters() and self.is_new():
			frappe.throw(
				_(
					"With separate billing counters, make a Pharmacy bill and a Service bill instead of Mixed."
				),
				title=_("Wrong Bill Type"),
			)
		allowed = allowed_bill_types()
		if allowed is None or self.bill_type in allowed:
			return
		if not allowed:
			frappe.throw(_("Bills are made at the billing counter."), title=_("Not Allowed"))
		frappe.throw(
			_("You can only make {0} bills.").format(" / ".join(sorted(allowed))),
			title=_("Wrong Bill Type"),
		)

	def clear_items_not_matching_bill_type(self):
		# Bill Type is what actually decides which section(s) are shown - if
		# it's narrowed after the other section already had rows in it (e.g.
		# switched from Mixed to Pharmacy-only), those hidden rows shouldn't
		# silently keep existing in the background; they're cleared here
		# rather than lingering un-shown but still billed.
		dropped = False
		if self.bill_type == "Pharmacy" and self.service_items:
			self.set("service_items", [])
			dropped = True
		elif self.bill_type == "Service" and self.pharmacy_items:
			self.set("pharmacy_items", [])
			dropped = True

		if dropped:
			# The bill just got smaller - whatever was previously typed into
			# Advance Adjusted / Amount Collected Now could easily exceed the
			# new, smaller total. Clearing them lets validate_advance_adjustment()/
			# validate_amount_collected() below recompute correct defaults for
			# the new total instead of throwing over a stale prior value.
			self.advance_adjusted = 0
			self.amount_collected = 0

	def set_pharmacy_warehouse(self):
		# Warehouse is no longer a field staff pick by hand - there's only
		# ever one real pharmacy dispensing point, so it's looked up and set
		# automatically whenever Pharmacy Items actually has something on it.
		if not self.pharmacy_items:
			self.warehouse = None
			return
		if self.warehouse:
			return
		self.warehouse = get_pharmacy_warehouse()
		if not self.warehouse:
			frappe.throw(
				_(
					"No active Pharmacy warehouse is set up - ask an admin to create one before billing medicines."
				),
				title=_("No Pharmacy Warehouse"),
			)

	def validate_warehouse(self):
		# Central Store only ever receives from suppliers and distributes to
		# sub-stores - it never dispenses directly to a patient. The client
		# hides it from the picker, but that's only a convenience this check
		# can't be bypassed by an API call or import.
		if not self.warehouse:
			return
		warehouse_type = frappe.db.get_value("Warehouse", self.warehouse, "warehouse_type")
		if warehouse_type == "Central Store":
			frappe.throw(
				_("Warehouse cannot be Central Store - Billing has to dispense from a sub-store."),
				title=_("Invalid Warehouse"),
			)

	def on_submit(self):
		# Stock moves immediately on submit - Billing Staff finalizing the
		# bill is what hands the medicine over, so this is the point stock
		# has to reflect that. Service Items never reach here at all - only
		# Pharmacy Items can hold real stock rows.
		for row in self.pharmacy_items:
			row.stock_qty = flt(row.qty) * flt(row.conversion_factor or 1)
			row.db_set("stock_qty", row.stock_qty, update_modified=False)
			validate_sufficient_stock(row.item, self.warehouse, row.stock_qty)
			# The item+warehouse total above isn't enough on its own once
			# different batches carry different prices - this stops a specific
			# batch from going negative even while other batches of the same
			# item still have stock left.
			if row.batch_no:
				validate_sufficient_batch_stock(row.item, self.warehouse, row.batch_no, row.stock_qty)
			create_stock_ledger_entry(
				item=row.item,
				warehouse=self.warehouse,
				batch_no=row.batch_no,
				posting_datetime=frappe.utils.now_datetime(),
				voucher_type="Billing",
				voucher_no=self.name,
				qty_change=-row.stock_qty,
			)

		# One passbook entry for this bill's own use of the advance - only
		# once it's actually final, not on every draft save (a draft's
		# Advance Adjusted can still change hands several times before
		# submit, and each of those must never leave its own stray entry
		# behind).
		if self.registration_category == "IP" and flt(self.advance_adjusted):
			add_advance_tracking_entry(
				self.patient, f"{self.name} · {self.bill_type}", -flt(self.advance_adjusted)
			)

		self.create_overpayment_refund()

	def create_overpayment_refund(self):
		# Only once the bill is actually final, same reasoning as the advance
		# passbook entry above - a draft can still be edited/re-saved any
		# number of times before submit, and each of those must never leave
		# its own stray Billing Refund behind.
		overpaid = flt(flt(self.amount_collected) - flt(self.amount_due), 2)
		if overpaid <= 0:
			return
		digital_rows = [row for row in self.payments if row.payment_mode in ("UPI", "Card")]
		if not digital_rows:
			# validate_amount_collected() already guarantees this can't
			# happen through the normal UI - guards only a direct API call
			# that skipped validate (same reasoning as the Credit - Corporate
			# check above).
			return
		# Whichever row most plausibly covers the excess - the exact
		# provenance only matters for the reference number shown, never for
		# the amount itself.
		row = max(digital_rows, key=lambda r: flt(r.amount))
		frappe.get_doc(
			{
				"doctype": "Billing Refund",
				"reference_doctype": "Billing",
				"reference_name": self.name,
				"patient_name": self.customer_name,
				"overpaid_amount": overpaid,
				"payment_mode": row.payment_mode,
				"received_ref": row.reference_no,
			}
		).insert(ignore_permissions=True)

	def on_cancel(self):
		reverse_stock_ledger_entries("Billing", self.name)
		# Reversed as its own new entry, not by deleting the original - same
		# reasoning as Stock Ledger's own reversal-not-deletion approach, so
		# the passbook stays a genuine, permanent record of what actually
		# happened, cancellation included.
		if self.registration_category == "IP" and flt(self.advance_adjusted):
			add_advance_tracking_entry(self.patient, f"{self.name} (Cancelled)", flt(self.advance_adjusted))

		# A still-Pending refund never actually happened - the bill that
		# justified it is void, so nothing is owed. One already marked
		# Refunded is real money that already moved; that record stays,
		# cancellation or not.
		pending = frappe.db.get_value(
			"Billing Refund",
			{"reference_doctype": "Billing", "reference_name": self.name, "status": "Pending"},
		)
		if pending:
			frappe.delete_doc("Billing Refund", pending, ignore_permissions=True)


@frappe.whitelist()
def get_category_adjustment(billing_category):
	# JS needs the same adjustment_type/charity_status check validate() does,
	# so the live total preview matches what actually gets saved.
	frappe.has_permission("Billing", "read", throw=True)
	if not billing_category:
		return {"adjustment_type": None, "charity_status": None}
	category = frappe.db.get_value(
		"Category Price Adjustment", billing_category, ["adjustment_type", "charity_status"], as_dict=True
	)
	return category or {"adjustment_type": None, "charity_status": None}


@frappe.whitelist()
def get_registration_charity_amount(patient: str | None):
	# A charity amount can be hand-typed for a General patient who plainly
	# can't afford full price at either of two earlier points - once, at
	# Patient Registration, or again at this particular Patient Visit -
	# offered here as this bill's starting Charity Amount so Billing Staff
	# don't have to already know it or go look either record up themselves.
	# Still just a suggestion, same as any other Charity Amount entry - stays
	# fully editable/removable, never forced.
	frappe.has_permission("Billing", "read", throw=True)
	if not patient:
		return 0
	visit = frappe.db.get_value(
		"Patient Visit", patient, ["uhin_id", "billing_category", "charity_amount"], as_dict=True
	)
	if not visit:
		return 0

	registration = (
		frappe.db.get_value(
			"Patient Registration", visit.uhin_id, ["billing_category", "charity_amount"], as_dict=True
		)
		if visit.uhin_id
		else None
	)
	# Only for General - Staff/Staff Dependent/Corporate already get their
	# adjustment automatically from Billing Category, so this would otherwise
	# be a second, conflicting one stacked on top. Registration's own figure
	# wins when both exist - it's the earlier, more considered one; Visit's
	# is only a fallback for whenever Registration never got one.
	if registration and registration.billing_category == "General" and flt(registration.charity_amount):
		return flt(registration.charity_amount)
	if visit.billing_category == "General" and flt(visit.charity_amount):
		return flt(visit.charity_amount)
	return 0


@frappe.whitelist()
def get_admission_charge_row(patient: str | None):
	# Mirrors the legacy system: converting OP to IP brings a flat admission
	# charge onto the bill automatically the moment the IP visit is entered
	# here - not something Billing Staff has to remember to add by hand.
	# Which item (or none) is Settings > Billing > IP Admission Charge Item.
	# Checked against every non-cancelled bill already raised for this same
	# visit so re-opening/re-billing the same admission never double-charges it.
	frappe.has_permission("Billing", "read", throw=True)
	charge_item = ip_admission_charge_item()
	if not patient or not charge_item:
		return None
	registration_category = frappe.db.get_value("Patient Visit", patient, "registration_category")
	if registration_category != "IP":
		return None

	already_charged = frappe.db.exists(
		"Sales Bill Item",
		{
			"item": charge_item,
			"parenttype": "Billing",
			"parent": [
				"in",
				frappe.get_all("Billing", filters={"patient": patient, "docstatus": ["!=", 2]}, pluck="name"),
			],
		},
	)
	if already_charged:
		return None

	item_name = frappe.db.get_value("Item", charge_item, "item_name") or charge_item
	return _billing_row(charge_item, item_name, 1)


def get_pharmacy_warehouse():
	# There's only ever one real pharmacy dispensing point in this hospital -
	# shared by the auto-warehouse logic and the FEFO batch lookup below,
	# both of which need to know which warehouse's stock actually applies.
	return frappe.db.get_value(
		"Warehouse", {"warehouse_type": "Pharmacy", "is_active": 1}, "name", order_by="name"
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def pharmacy_item_query(doctype, txt, searchfield, start, page_len, filters):
	# What actually matters for dispensing is real stock on hand right now,
	# not just an item's Group/Category tagging - an item correctly tagged
	# "Pharmacy Store" with nothing left in stock has nothing to offer here,
	# so this joins against the Pharmacy warehouse's own Stock Balance
	# instead of trusting the item's classification alone.
	frappe.has_permission("Billing", "read", throw=True)
	warehouse = get_pharmacy_warehouse()
	if not warehouse:
		return []

	return frappe.db.sql(
		"""
		SELECT DISTINCT i.name, i.item_name
		FROM `tabItem` i
		INNER JOIN `tabStock Balance` sb ON sb.item = i.name AND sb.warehouse = %(warehouse)s AND sb.actual_qty > 0
		LEFT JOIN `tabChemical Composition` cc ON cc.name = i.chemical_composition
		LEFT JOIN `tabChemical Composition Term` cct ON cct.parent = cc.name
		LEFT JOIN `tabChemical Term` ct ON ct.name = cct.chemical_term
		WHERE i.item_type IN %(item_types)s AND i.is_active = 1
			AND (i.item_name LIKE %(txt)s OR cc.name LIKE %(txt)s OR ct.name LIKE %(txt)s)
		ORDER BY i.item_name
		LIMIT %(page_len)s OFFSET %(start)s
		""",
		{
			"warehouse": warehouse,
			"item_types": list(PHARMACY_ITEM_TYPES),
			"txt": f"%{txt}%",
			"start": start,
			"page_len": page_len,
		},
	)


@frappe.whitelist()
def get_fefo_batch(item_code):
	# First-Expiry-First-Out - standard pharmacy dispensing practice, and
	# not something a busy front desk should have to remember to apply by
	# hand every time; still just a starting point, the field stays editable
	# if a specific batch genuinely needs to be picked instead.
	#
	# b.expiry_date >= CURDATE(): a batch already past its own expiry date
	# must never be picked, even if it's the soonest-expiring one with stock
	# left - FEFO only ever orders among batches that are still valid to
	# dispense today, it doesn't override that check.
	frappe.has_permission("Billing", "read", throw=True)
	if not item_code or not frappe.db.get_value("Item", item_code, "has_batch"):
		return None
	warehouse = get_pharmacy_warehouse()
	if not warehouse:
		return None
	rows = frappe.db.sql(
		"""
		select sle.batch_no
		from `tabStock Ledger Entry` sle
		inner join `tabBatch` b on b.name = sle.batch_no
		where sle.item = %(item)s and sle.warehouse = %(warehouse)s
			and sle.batch_no is not null and sle.batch_no != '' and b.disabled = 0
			and b.expiry_date >= CURDATE()
		group by sle.batch_no
		having sum(sle.qty_change) > 0
		order by b.expiry_date asc
		limit 1
		""",
		{"item": item_code, "warehouse": warehouse},
		as_dict=True,
	)
	return rows[0].batch_no if rows else None


def _billing_row(item_code, item_name, qty):
	item_details = (
		frappe.db.get_value(
			"Item",
			item_code,
			["unit_of_measure", "standard_selling_rate", "gst_percent", "has_batch", "item_type"],
			as_dict=True,
		)
		or frappe._dict()
	)
	# Medicine/Consumable pricing lives on the Batch, not the Item - resolved
	# right here from whichever batch was just allocated below, the same
	# lookup batch_no's own change-handler does for a manually-picked batch
	# in billing.js. Service items aren't batch-tracked, so Service Rate
	# still applies directly, same as before.
	is_batched = item_details.item_type in ("Medicine", "Consumable")
	batch_no = get_fefo_batch(item_code) if item_details.has_batch else None
	if is_batched and batch_no:
		rate = flt(frappe.db.get_value("Batch", batch_no, "selling_rate"))
	elif is_batched:
		rate = 0
	else:
		rate = flt(item_details.standard_selling_rate)
	return {
		"item": item_code,
		"item_name": item_name,
		"item_type": item_details.item_type,
		"qty": flt(qty),
		"uom": item_details.unit_of_measure or "",
		"rate": rate,
		"gst_percent": flt(item_details.gst_percent),
		"amount": rate * flt(qty),
		"batch_no": batch_no,
	}


@frappe.whitelist()
def search_items_for_billing(search_term: str = "", table: str = "pharmacy_items"):
	# Powers the quick-add widget above each Items table - Pharmacy Items
	# only ever searches Medicine/Consumable, Service Items only ever
	# searches Service, same split the two tables themselves enforce.
	#
	# Also matches the item's linked Chemical Composition and the Chemical
	# Terms inside it - staff often know a drug by its salt/generic name
	# ("para") rather than the specific brand actually stocked ("Dolo 650").
	frappe.has_permission("Billing", "read", throw=True)
	item_types = list(PHARMACY_ITEM_TYPES) if table == "pharmacy_items" else ["Service"]

	values = {"item_types": item_types, "limit": 20}
	search_condition = ""
	if search_term:
		search_condition = """
			AND (i.item_name LIKE %(search_term)s
				OR cc.name LIKE %(search_term)s OR ct.name LIKE %(search_term)s)
		"""
		values["search_term"] = f"%{search_term}%"

	items = frappe.db.sql(
		f"""
		SELECT DISTINCT i.name AS item_code, i.item_name, i.standard_selling_rate, i.has_batch, i.gst_percent
		FROM `tabItem` i
		LEFT JOIN `tabChemical Composition` cc ON cc.name = i.chemical_composition
		LEFT JOIN `tabChemical Composition Term` cct ON cct.parent = cc.name
		LEFT JOIN `tabChemical Term` ct ON ct.name = cct.chemical_term
		WHERE i.item_type IN %(item_types)s AND i.is_active = 1
		{search_condition}
		ORDER BY i.item_name
		LIMIT %(limit)s
		""",
		values,
		as_dict=True,
	)

	pharmacy_warehouse = None
	if table == "pharmacy_items":
		pharmacy_warehouse = frappe.db.get_value(
			"Warehouse", {"warehouse_type": "Pharmacy", "is_active": 1}, "name"
		)

	result = []
	for it in items:
		avail_qty = None
		# Batched items are priced per-batch, never off the Item's own static
		# Standard Selling Rate - show the same FEFO batch rate that Add will
		# actually apply, so this preview never disagrees with the real row.
		rate = flt(it.standard_selling_rate)
		if pharmacy_warehouse:
			if it.has_batch:
				# Stock Balance is item-wide and doesn't know a batch has
				# expired - an item whose only remaining stock is an expired
				# batch must show as unavailable here, not just skip that
				# batch during FEFO selection below.
				avail_qty = sum(
					flt(b.available_qty) for b in get_available_batches(it.item_code, pharmacy_warehouse)
				)
			else:
				avail_qty = (
					frappe.db.get_value(
						"Stock Balance", {"item": it.item_code, "warehouse": pharmacy_warehouse}, "actual_qty"
					)
					or 0
				)
			# Nothing to dispense if there's really none left - same rule
			# pharmacy_item_query enforces for the Items table's own Link field.
			if avail_qty <= 0:
				continue
			if it.has_batch:
				fefo_batch = get_fefo_batch(it.item_code)
				rate = flt(frappe.db.get_value("Batch", fefo_batch, "selling_rate")) if fefo_batch else 0
		result.append(
			{
				"item_code": it.item_code,
				"name": it.item_name,
				"rate": flt(rate, 2),
				"avail_qty": avail_qty,
			}
		)
	return result


@frappe.whitelist()
def get_billing_item_row(item_code, qty=1):
	# Same shape _billing_row() already builds for the auto-added admission
	# charge - reused here so the quick-add widget's "Add" button fills in
	# uom/rate/gst_percent/amount exactly the same way.
	frappe.has_permission("Billing", "read", throw=True)
	item_name = frappe.db.get_value("Item", item_code, "item_name") or item_code
	return _billing_row(item_code, item_name, qty)


def counter_bill_type(bill_type: str | None) -> str | None:
	"""The bill type to split by, or None when one bill covers everything.

	Only separate counters split a consultation into a Pharmacy bill and a
	Service bill; with one counter the type sent by a form is ignored.
	"""
	if not bill_type or not separate_counters():
		return None
	if bill_type not in ("Pharmacy", "Service"):
		frappe.throw(_("Bill Type must be Pharmacy or Service."))
	return bill_type


def billed_consultations(bill_type: str | None = None, consultations: list | None = None) -> set:
	"""Consultations that already have a live bill of this type (any bill if no type).

	An old Mixed bill covered both medicines and tests, so it counts as either.
	"""
	filters = {"doctor_consultation": ["is", "set"], "docstatus": ["!=", 2]}
	if consultations is not None:
		filters["doctor_consultation"] = ["in", consultations or [""]]
	if bill_type:
		filters["bill_type"] = ["in", [bill_type, "Mixed"]]
	return set(frappe.get_all("Billing", filters=filters, pluck="doctor_consultation"))


@frappe.whitelist()
def get_unbilled_consultations_for_patient(patient: str | None, bill_type: str | None = None):
	# Billing starts from the patient, not from hunting down the right
	# Doctor Consultation first - this is what lets the form offer "load
	# what was prescribed" the moment a patient is picked.
	frappe.has_permission("Billing", "read", throw=True)
	if not patient:
		return []

	bill_type = counter_bill_type(bill_type)
	already_billed = billed_consultations(bill_type)

	consultations = frappe.get_all(
		"Doctor Consultation",
		filters={"patient_consultation": patient},
		fields=["name", "doctor", "consultation_datetime"],
		order_by="consultation_datetime desc",
	)

	result = []
	for row in consultations:
		if row.name in already_billed:
			continue
		has_medicines = bill_type != "Service" and frappe.db.exists("Prescription Item", {"parent": row.name})
		has_tests = bill_type != "Pharmacy" and frappe.db.exists("Suggested Test", {"parent": row.name})
		if has_medicines or has_tests:
			result.append(row)
	return result


@frappe.whitelist()
def get_billing_items_for_consultation(consultation: str, bill_type: str | None = None):
	# With one counter, ONE consolidated bill covers everything prescribed for
	# this consultation (medicines and tests). With separate counters the
	# pharmacy bills the medicines and the service counter the tests, so only
	# that counter's items come back.
	frappe.has_permission("Doctor Consultation", "read", throw=True)
	bill_type = counter_bill_type(bill_type)

	existing_filters = {"doctor_consultation": consultation, "docstatus": ["!=", 2]}
	if bill_type:
		existing_filters["bill_type"] = ["in", [bill_type, "Mixed"]]
	existing = frappe.db.get_value("Billing", existing_filters, "name")
	if existing:
		frappe.throw(
			_("This consultation has already been billed - see {0}.").format(existing),
			title=_("Already Billed"),
		)

	consult = frappe.db.get_value(
		"Doctor Consultation", consultation, ["patient_consultation", "doctor"], as_dict=True
	)
	if not consult:
		frappe.throw(_("Doctor Consultation {0} not found.").format(consultation))

	billing_category = frappe.db.get_value("Patient Visit", consult.patient_consultation, "billing_category")

	medicines = [
		_billing_row(row.item, row.item_name, row.qty)
		for row in frappe.get_all(
			"Prescription Item",
			filters={"parent": consultation},
			fields=["item", "item_name", "qty"],
			order_by="idx",
		)
	]
	tests = [
		# A test is never billed by quantity - one line per test suggested.
		_billing_row(row.item, row.item_name, 1)
		for row in frappe.get_all(
			"Suggested Test", filters={"parent": consultation}, fields=["item", "item_name"], order_by="idx"
		)
	]

	if bill_type == "Pharmacy":
		tests = []
	elif bill_type == "Service":
		medicines = []

	if not medicines and not tests:
		frappe.throw(_("This consultation has nothing to bill here."))

	# Medicines go to Pharmacy Items, tests go to Service Items - known from
	# which list each came from (prescribed_items is always Medicine,
	# suggested_tests is always Service, per Doctor Consultation's own query
	# filters) rather than re-checking each item's own type here.
	return {
		"patient": consult.patient_consultation,
		"doctor": consult.doctor,
		"billing_category": billing_category,
		"pharmacy_items": medicines,
		"service_items": tests,
	}


@frappe.whitelist()
def is_ip_discharged(patient_visit):
	# The Discharge Bill button only ever needs the admission itself marked
	# Discharged now - Discharge Bill comes first in this workflow, before
	# the Discharge Summary, not after it (see Discharge Bill's own
	# validate_ip_discharged() and Discharge Summary's
	# validate_billing_is_completed(), which now runs the other way around).
	frappe.has_permission("Billing", "read", throw=True)
	if not patient_visit:
		return False
	return frappe.db.get_value("Patient Visit", patient_visit, "admission_status") == "Discharged"


def _visit_id_query(registration_category, txt, start, page_len):
	# Patient Visit's own title (patient name) would otherwise be the only
	# thing shown while searching, making same-named patients indistinguishable -
	# returning the name as a second column shows it as a small line under
	# the actual ID, without changing what ends up in the field once picked.
	frappe.has_permission("Billing", "read", throw=True)
	return frappe.db.sql(
		"""
		select pv.name, pr.patient_name
		from `tabPatient Visit` pv
		left join `tabPatient Registration` pr on pr.name = pv.uhin_id
		where pv.registration_category = %(registration_category)s
			and (pv.name like %(txt)s or pr.patient_name like %(txt)s)
		order by pv.name desc
		limit %(page_len)s offset %(start)s
		""",
		{
			"registration_category": registration_category,
			"txt": f"%{txt}%",
			"start": start,
			"page_len": page_len,
		},
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def op_id_query(doctype, txt, searchfield, start, page_len, filters):
	return _visit_id_query("OP", txt, start, page_len)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def ip_id_query(doctype, txt, searchfield, start, page_len, filters):
	return _visit_id_query("IP", txt, start, page_len)


@frappe.whitelist()
def get_ip_id_for_op(op_id):
	# Typing the OP ID should surface the IP admission on its own once that
	# OP visit has actually been converted - staff shouldn't have to already
	# know the IP number by heart to look it up. Only ever reads Patient
	# Visit, not Billing - so that's the permission that actually applies
	# (this is also called from the Visit page, not just from Billing).
	frappe.has_permission("Patient Visit", "read", throw=True)
	if not op_id:
		return None
	return frappe.db.get_value("Patient Visit", {"converted_from_registration": op_id}, "name")


@frappe.whitelist()
def get_op_id_for_ip(ip_id):
	# Mirrors get_ip_id_for_op() in reverse - typing the IP ID directly
	# (the common case for IP billing) still surfaces the OP visit it came
	# from, for reference, without staff having to go find it themselves.
	frappe.has_permission("Patient Visit", "read", throw=True)
	if not ip_id:
		return None
	return frappe.db.get_value("Patient Visit", ip_id, "converted_from_registration")


@frappe.whitelist()
def get_patient_name(patient):
	# Patient Visit doesn't carry the patient's actual name itself -
	# only a link (uhin_id) to the demographics record that does.
	frappe.has_permission("Billing", "read", throw=True)
	if not patient:
		return ""
	uhin_id = frappe.db.get_value("Patient Visit", patient, "uhin_id")
	if not uhin_id:
		return ""
	registration = frappe.db.get_value(
		"Patient Registration", uhin_id, ["patient_name", "first_name", "last_name"], as_dict=True
	)
	if not registration:
		return ""
	if registration.patient_name:
		return registration.patient_name
	# Full Name is always derived from First/Last Name on save, but an older
	# record saved before that rule existed could still have it blank - fall
	# back to building it from those rather than surfacing a name that's
	# technically on file but just wasn't copied into this one field.
	return " ".join(filter(None, [registration.first_name, registration.last_name]))
