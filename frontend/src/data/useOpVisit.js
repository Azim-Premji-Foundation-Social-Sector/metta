import { computed, reactive, ref, watch } from "vue";
import { api, VISIT, VISIT_CHARGES } from "@/data/api";
import {
	istTimeNowStr,
	todayStr,
	flt,
	billingTotals,
	visitGross,
	calculatePaymentBreakdown,
	remainingToCollect,
	overpaidAmount,
	DIGITAL_PAYMENT_MODES,
} from "@/data/registrationRules";

// The OP Patient Visit rules from patient_visit.js, shared by the New
// registration screen (first visit) and the New OP visit screen (every
// visit after). One copy, so both screens always behave the same.
//
// getUhin: () => the patient's UHIN, or '' for a brand-new patient.
// getBillingCategory / getCompany: () => the visit's billing category and
// company (Desk fetches both from the patient, uhin_id.*).
export function useOpVisit({ getUhin, getBillingCategory, getCompany }) {
	function blank() {
		return {
			// Date default "Today"; Time from onload's ist_time_now_str().
			date: todayStr(),
			time: istTimeNowStr(),
			registration_type: "",
			consultation_type: "",
			department_name: "",
			doctor_name: "",
			fee_amount: 0,
			consultation_fee: 0,
			default_currency: "INR",
			charity_percent: 0,
			adjustment_type: "",
			charity_amount: 0,
			amount_collected: 0,
			payments: [],
			payment_mode: "",
			corporate_customer: "",
		};
	}

	const visit = reactive(blank());
	const categoryAdjustment = ref(null);
	// The earlier visit where a one-time registration fee was paid, if any.
	const registrationPaidIn = ref(null);

	// Add-Tender payment entry (visit.payments) - same pattern as Billing's
	// own Add-Tender screen (BillingForm.vue) and VisitEdit.vue.
	const activeTenderMode = ref("");
	const tenderAmount = ref(null);
	const tenderRef = ref("");

	// suggest_registration_type: the server picks General or Emergency
	// (emergency hours from settings, the Emergency department, never moved
	// back once Emergency) and New or Revisit, the same rule Desk uses.
	let suggestSeq = 0;
	async function suggestRegistrationType() {
		const seq = ++suggestSeq;
		let types;
		try {
			types = await api(`${VISIT_CHARGES}.suggest_visit_types`, {
				uhin_id: getUhin() || null,
				date: visit.date,
				time: visit.time,
				department: visit.department_name,
				registration_type: visit.registration_type,
				consultation_type: visit.consultation_type,
			});
		} catch {
			return;
		}
		// Only the latest call may write - an older, slower answer must not
		// overwrite a newer suggestion.
		if (seq !== suggestSeq || !types) return;
		if (types.registration_type) visit.registration_type = types.registration_type;
		visit.consultation_type = types.consultation_type || "";
	}
	watch(() => [visit.date, visit.time], suggestRegistrationType);

	// department_name: re-suggest, clear doctor, auto-pick a lone doctor
	watch(
		() => visit.department_name,
		async (dept) => {
			suggestRegistrationType();
			if (visit.doctor_name) visit.doctor_name = "";
			if (!dept) return;
			try {
				const doctors =
					(await api(`${VISIT}.get_doctors_by_department`, { department: dept })) || [];
				if (doctors.length === 1) visit.doctor_name = doctors[0];
			} catch {
				// Doctor stays blank for Front Desk to pick.
			}
		}
	);

	// Both fees come from the server (registration fee may be first visit
	// only; consultation fee may be the doctor's own). Saved again on the server.
	let feeSeq = 0;
	watch(
		() => [visit.registration_type, visit.consultation_type, visit.doctor_name, getUhin()],
		async () => {
			const seq = ++feeSeq;
			try {
				const fees = await api(`${VISIT_CHARGES}.get_visit_fees`, {
					uhin_id: getUhin() || null,
					registration_type: visit.registration_type || null,
					consultation_type: visit.consultation_type || null,
					doctor: visit.doctor_name || null,
				});
				if (seq !== feeSeq) return;
				visit.fee_amount = flt(fees?.fee_amount);
				visit.consultation_fee = flt(fees?.consultation_fee);
				registrationPaidIn.value = fees?.registration_paid_in || null;
			} catch {
				// The server sets both fees on save.
			}
		}
	);

	// Patient Visit billing_category handler. Called by the screen whenever
	// the visit's billing category changes.
	async function applyCategory(category) {
		if (category !== "General" && visit.charity_amount) visit.charity_amount = 0;
		if (!category) {
			categoryAdjustment.value = null;
			visit.charity_percent = 0;
			visit.adjustment_type = "";
			return null;
		}
		try {
			const adj =
				(await api(`${VISIT}.get_category_adjustment`, { billing_category: category })) ||
				null;
			categoryAdjustment.value = adj;
			visit.charity_percent = flt(adj?.charity_percent);
			visit.adjustment_type = adj?.adjustment_type || "";
			// charity_percent change -> sync_charity_amount_from_percent (General)
			if (category === "General")
				visit.charity_amount = (visitGross(visit) * flt(visit.charity_percent)) / 100;
			// Company patients normally go on their employer's credit account.
			if (getCompany() && !visit.payment_mode) visit.payment_mode = "Credit - Corporate";
			return adj;
		} catch {
			categoryAdjustment.value = null;
			return null;
		}
	}

	// sync_charity_amount_from_percent / sync_charity_percent_from_amount -
	// only for a General patient; other categories' percent is fixed.
	function onCharityPercentInput(value) {
		visit.charity_percent = value;
		if (getBillingCategory() === "General")
			visit.charity_amount = (visitGross(visit) * flt(value)) / 100;
	}
	function onCharityAmountInput(value) {
		visit.charity_amount = value;
		if (getBillingCategory() === "General" && visitGross(visit))
			visit.charity_percent = (flt(value) / visitGross(visit)) * 100;
	}

	// calculate_billing_totals + update_charity_field_labels
	const totals = computed(() => billingTotals(visit, categoryAdjustment.value));
	const labels = computed(() =>
		totals.value.adjustmentType === "Increase"
			? { percent: "TDS %", amount: "TDS Amount" }
			: { percent: "Charity %", amount: "Charity Amount" }
	);

	// A hidden Payment Mode / Corporate Customer is cleared, never left to
	// block the save as a hidden mandatory field. Billing's own calculate_totals
	// equivalent: with no Payment Breakdown rows, Amount Collected Now keeps
	// following Net Amount as other fields (charity, category, ...) move it -
	// without this, re-editing an already-saved visit would leave Amount
	// Collected Now stuck at its old figure once it's no longer falsy.
	watch(
		() => totals.value.net_amount,
		(net, previous) => {
			if (net <= 0 && visit.payment_mode) visit.payment_mode = "";
			if (!(visit.payments || []).length && net !== previous) visit.amount_collected = net;
		}
	);
	watch(
		() => visit.payment_mode,
		(mode) => {
			if (mode !== "Credit - Corporate" && visit.corporate_customer)
				visit.corporate_customer = "";
			// On the employer's credit account the customer is the patient's own
			// company (Company Name) - filled in, still changeable, as in Desk.
			if (mode === "Credit - Corporate" && !visit.corporate_customer && getCompany())
				visit.corporate_customer = getCompany();
		}
	);

	// remaining_to_collect / overpaid, against the live Net Amount preview.
	const remaining = computed(() =>
		remainingToCollect({ net_amount: totals.value.net_amount, payments: visit.payments })
	);
	// PatientVisit.validate_amount_collected: only UPI/Card can go over Net
	// Amount (refunded later) - Cash change is handed back on the spot.
	const overpaid = computed(() =>
		overpaidAmount({ net_amount: totals.value.net_amount, payments: visit.payments })
	);
	// Always false for a brand-new visit (nothing to be "legacy" about yet) -
	// kept for parity with VisitEdit.vue's same-named flag.
	const legacySinglePayment = computed(
		() => !(visit.payments || []).length && !!visit.payment_mode
	);

	function startTender(mode) {
		activeTenderMode.value = mode;
		tenderAmount.value = remaining.value;
		tenderRef.value = "";
	}

	function cancelTender() {
		activeTenderMode.value = "";
		tenderAmount.value = null;
		tenderRef.value = "";
	}

	function addTender() {
		const amount = flt(tenderAmount.value);
		if (!(amount > 0)) return;
		// Cash can never exceed what's left to collect - change is handed back
		// on the spot. UPI/Card can genuinely go over (the money already
		// moved); PatientVisit.validate_amount_collected is the real backstop.
		if (!DIGITAL_PAYMENT_MODES.includes(activeTenderMode.value) && amount > remaining.value + 0.01)
			return;
		visit.payments.push({
			payment_mode: activeTenderMode.value,
			amount,
			reference_no: tenderRef.value || null,
		});
		calculatePaymentBreakdown(visit);
		cancelTender();
	}

	function removeTender(idx) {
		visit.payments.splice(idx, 1);
		if (!visit.payments.length) {
			visit.amount_collected = 0;
			visit.payment_mode = "";
		} else {
			calculatePaymentBreakdown(visit);
		}
	}

	// mandatory_depends_on
	const missing = computed(() =>
		visit.payment_mode === "Credit - Corporate" ||
		(visit.payments || []).some((r) => r.payment_mode === "Credit - Corporate")
			? !visit.corporate_customer
				? ["Corporate Customer"]
				: []
			: []
	);

	function payload() {
		return {
			...visit,
			charity_percent: String(visit.charity_percent ?? ""),
			discount_amount: totals.value.discount_amount,
			net_amount: totals.value.net_amount,
		};
	}

	function reset() {
		Object.assign(visit, blank());
		categoryAdjustment.value = null;
		registrationPaidIn.value = null;
		suggestRegistrationType();
	}

	return {
		visit,
		registrationPaidIn,
		totals,
		labels,
		missing,
		applyCategory,
		suggestRegistrationType,
		onCharityPercentInput,
		onCharityAmountInput,
		payload,
		reset,
		remaining,
		overpaid,
		legacySinglePayment,
		activeTenderMode,
		tenderAmount,
		tenderRef,
		startTender,
		cancelTender,
		addTender,
		removeTender,
	};
}
