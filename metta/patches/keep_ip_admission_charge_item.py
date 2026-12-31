import frappe

# The IP admission charge used to be a fixed item code in the code. It is
# now Settings > Billing > IP Admission Charge Item (empty = no charge), so
# a site that has that item keeps charging it exactly as before.
OLD_ITEM = "IP-ADMISSION-CHARGE"


def execute():
	frappe.reload_doc("sales", "doctype", "billing_settings")
	if frappe.db.get_single_value("Billing Settings", "ip_admission_charge_item"):
		return
	if frappe.db.exists("Item", OLD_ITEM):
		frappe.db.set_single_value("Billing Settings", "ip_admission_charge_item", OLD_ITEM)
