// Pharmacy Staff make returns only with separate counters
// (sales_return.has_permission); with one counter the button can only fail.
frappe.listview_settings["Sales Return"] = {
	onload(listview) {
		const roles = frappe.user_roles || [];
		if (
			!frappe.boot.metta_billing?.separate_counters &&
			roles.includes("Pharmacy Staff") &&
			!roles.includes("System Manager")
		) {
			// can_create too, or ticking and unticking rows brings it back.
			listview.can_create = false;
			listview.page.clear_primary_action();
		}
	},
};
