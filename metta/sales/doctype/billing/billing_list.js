// With one counter for everything the pharmacy only dispenses against the
// receipt (billing.allowed_bill_types refuses its bills on save), so pharmacy
// staff shouldn't see an "Add Billing" button that can only fail.
frappe.listview_settings["Billing"] = {
	onload(listview) {
		const roles = frappe.user_roles || [];
		const bills_anything = [
			"Billing Staff",
			"System Manager",
			"Account Staff",
			"Management",
		].some((r) => roles.includes(r));
		if (
			!frappe.boot.metta_billing?.separate_counters &&
			roles.includes("Pharmacy Staff") &&
			!bills_anything
		) {
			// can_create too, or ticking and unticking rows brings it back.
			listview.can_create = false;
			listview.page.clear_primary_action();
		}
	},
};
