// Ports of the Desk client rules for Patient Registration and Patient Visit.
// Each function names the Desk function it mirrors - change both together.
// The server's validate() stays authoritative; these are live previews.
import { session } from "@/data/session";

// patient_registration.js FIXED_BILLING_CATEGORIES
export const FIXED_BILLING_CATEGORIES = ["General", "Staff", "Staff Dependent"];

// patient_registration.js CHILD_RELATIONSHIPS / dependent_child_age_limit
// (the age comes from Settings > Registration & Visits, sent with the session).
export const CHILD_RELATIONSHIPS = ["Son", "Daughter"];

// patient_registration.js CHW_GENDER_TO_SEX
export const CHW_GENDER_TO_SEX = { Male: "Male", Female: "Female" };

// Select options, copied from the doctype JSON.
export const OPTIONS = {
	blood_group: [
		"",
		"A Positive",
		"A Negative",
		"AB Positive",
		"AB Negative",
		"B Positive",
		"B Negative",
		"O Positive",
		"O Negative",
	],
	sex: ["", "Male", "Female", "Others"],
	marital_status: ["", "Single", "Married", "Divorced", "Widow"],
	relationship_to_the_patient: [
		"",
		"Husband",
		"Wife",
		"Mother",
		"Father",
		"Son",
		"Daughter",
		"Brother",
		"Sister",
		"Guardian",
		"Friend",
		"Other",
	],
	dependent_relationship: ["", "Husband", "Wife", "Son", "Daughter", "Father", "Mother"],
	default_currency: ["", "INR", "USD", "AED"],
	payment_mode: ["", "Cash", "UPI", "Card", "Credit - Corporate"],
};

// phone / emergency_phone_number handlers: digits only, first 10.
export function cleanPhone(value) {
	return String(value || "")
		.replace(/\D/g, "")
		.slice(0, 10);
}

// update_patient_name_preview / calculate_full_name
export function fullName(first, last) {
	return [first, last].filter(Boolean).join(" ");
}

// update_age_preview / calculate_age. dob is "YYYY-MM-DD".
export function ageFromDob(dob) {
	if (!dob) return null;
	const [y, m, d] = dob.split("-").map(Number);
	const today = new Date();
	let age = today.getFullYear() - y;
	const month = today.getMonth() + 1;
	const birthdayPassed = month > m || (month === m && today.getDate() >= d);
	if (!birthdayPassed) age -= 1;
	return age;
}

// check_dependent_aged_out_preview / check_dependent_aged_out
export function dependentAgedOut(relationship, age) {
	return (
		CHILD_RELATIONSHIPS.includes(relationship) &&
		age !== null &&
		age !== "" &&
		age !== undefined &&
		Number(age) >= (session.hospital?.dependent_child_age_limit ?? 21)
	);
}

// ist_time_now_str - pinned to Asia/Kolkata for the same reason as Desk:
// a user profile's own timezone must never shift the emergency hours.
export function istTimeNowStr() {
	const parts = new Intl.DateTimeFormat("en-US", {
		timeZone: "Asia/Kolkata",
		hour: "2-digit",
		minute: "2-digit",
		second: "2-digit",
		hour12: true,
	}).formatToParts(new Date());
	const get = (type) => parts.find((p) => p.type === type).value;
	return `${get("hour").padStart(2, "0")}:${get("minute")}:${get("second")} ${get(
		"dayPeriod"
	).toUpperCase()}`;
}

// Date field default "Today", in India.
export function todayStr() {
	const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(
		new Date()
	);
	return parts;
}

export function flt(v) {
	const n = parseFloat(v);
	return Number.isFinite(n) ? n : 0;
}

// calculate_billing_totals (patient_visit.js) - same formula as the server.
export function billingTotals(
	{ fee_amount, consultation_fee, charity_percent, charity_amount },
	adjustment
) {
	const adjustmentType =
		adjustment && adjustment.charity_status === "Active" ? adjustment.adjustment_type : null;
	const rawPercent = ["Charity", "Increase"].includes(adjustmentType) ? flt(charity_percent) : 0;
	// Charity / discount applies to registration fee + consultation fee together.
	const fee = visitGross({ fee_amount, consultation_fee });
	const discount =
		flt(charity_amount) > 0 ? Math.min(flt(charity_amount), fee) : (fee * rawPercent) / 100;
	const net = adjustmentType === "Increase" ? fee + discount : fee - discount;
	return { adjustmentType, discount_amount: discount, net_amount: net };
}

// ABHA entry is hidden on the registration screens until ABDM is connected.
// The ABHA fields and saved values stay; set true to show again.
export const SHOW_ABHA = false;

// Under a 0 registration fee: where the one-time fee was paid.
export function registrationPaidHint(paidIn) {
	if (!paidIn?.visit) return "";
	const [y, m, d] = (paidIn.date || "").split("-");
	return `Paid on first visit · ${paidIn.visit}${y ? ` (${d}-${m}-${y})` : ""}`;
}

// Registration fee + consultation fee: what charity / discount applies to.
export function visitGross({ fee_amount, consultation_fee }) {
	return flt(fee_amount) + flt(consultation_fee);
}
