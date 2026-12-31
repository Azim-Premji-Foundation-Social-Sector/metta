# Copyright (c) 2026, tfss and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import escape_html, flt

from metta.stock.doctype.hmis_stock_settings.hmis_stock_settings import (
	expiry_alert_days,
	expiry_alert_recipients,
)
from metta.stock.page.outletwise_expiry_report.outletwise_expiry_report import get_data

# The alert window and who gets the email are per hospital: Settings > Stock
# (HMIS Stock Settings). The window is kept separate from the report's
# "Expiring Soon" days - two different decisions.


def send_expiry_alerts():
	# Reuses the Outlet-wise Expiry Report's own query rather than
	# duplicating it - "still has stock on hand" and "expiry-dated batch"
	# are exactly what that report already computes.
	window = expiry_alert_days()
	rows = [r for r in get_data() if r["days_to_expiry"] is not None and r["days_to_expiry"] <= window]
	recipients = expiry_alert_recipients()
	if not rows or not recipients:
		return

	rows.sort(key=lambda r: r["days_to_expiry"])
	frappe.sendmail(
		recipients=recipients,
		subject=f"Stock Expiry Alert - {len(rows)} batch(es) need attention",
		message=_build_email_html(rows, window),
	)


def _build_email_html(rows, window):
	body_rows = "".join(
		f"""
		<tr>
			<td>{escape_html(row["item"] or "")}</td>
			<td>{escape_html(row["item_name"] or "")}</td>
			<td>{escape_html(row["warehouse"] or "")}</td>
			<td>{escape_html(row["batch_no"] or "")}</td>
			<td>{escape_html(row["rack_location"] or "")}</td>
			<td style="text-align: center;">{flt(row["qty_after_transaction"])}</td>
			<td style="text-align: center;">{row["expiry_date"]}</td>
			<td style="text-align: center; color: {"#a3341f" if row["days_to_expiry"] < 0 else "#a3701f"};">
				{row["days_to_expiry"]}
			</td>
		</tr>"""
		for row in rows
	)

	return f"""
	<p>The following batches are expired or expiring within {window} days and still have stock on hand.
	Please prioritize using, transferring, or returning them.</p>
	<table style="border-collapse: collapse; width: 100%; font-size: 13px;">
		<thead>
			<tr style="background: #1b4f8c; color: #fff;">
				<th style="padding: 6px 10px; text-align: left;">Item</th>
				<th style="padding: 6px 10px; text-align: left;">Item Name</th>
				<th style="padding: 6px 10px; text-align: left;">Warehouse</th>
				<th style="padding: 6px 10px; text-align: left;">Batch No</th>
				<th style="padding: 6px 10px; text-align: left;">Shelf</th>
				<th style="padding: 6px 10px;">Qty</th>
				<th style="padding: 6px 10px;">Expiry Date</th>
				<th style="padding: 6px 10px;">Days to Expiry</th>
			</tr>
		</thead>
		<tbody>{body_rows}</tbody>
	</table>
	"""
