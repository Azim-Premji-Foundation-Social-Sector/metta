<template>
	<!-- Patient Visit (OP) · date/time + "Consultation Details" -->
	<div :class="cardClass">
		<div v-if="!panel" class="flex flex-wrap items-center gap-2">
			<h2 class="text-[17px] font-semibold">{{ title }}</h2>
			<span class="rounded-md bg-accent-500 px-2 py-0.5 text-xs font-bold text-white"
				>OP</span
			>
		</div>
		<FormSection title="Visit details" icon="stethoscope" :cols="cols">
			<!-- Two columns (New registration): Registration Type takes the whole
      row, then Date | Time and Department | Doctor pair up under it. -->
			<LinkField
				id="registration_type"
				v-model="visit.registration_type"
				doctype="Registration type Master"
				label="Registration Type"
				:class="cols === 2 ? 'span-row' : ''"
			/>
			<LinkField
				v-if="showConsultation"
				id="consultation_type"
				v-model="visit.consultation_type"
				doctype="Consultation Type"
				label="Consultation Type"
				:class="cols === 2 ? 'span-row' : ''"
			/>
			<TextField id="visit_date" v-model="visit.date" type="date" label="Date" />
			<TextField id="visit_time" v-model="visit.time" label="Time" />
			<LinkField
				id="department_name"
				v-model="visit.department_name"
				doctype="Department"
				label="Department Name"
			/>
			<LinkField
				id="doctor_name"
				v-model="visit.doctor_name"
				doctype="Doctor Master"
				label="Doctor name"
				:filters="visit.department_name ? { department: visit.department_name } : null"
			/>
		</FormSection>
	</div>

	<!-- Patient Visit (OP) · "Billing Category" (registration fee) -->
	<div :class="cardClass">
		<FormSection
			:title="showConsultation ? 'Fees' : 'Registration fee'"
			icon="indian-rupee"
			:cols="cols"
		>
			<TextField
				id="fee_amount"
				:model-value="money(visit.fee_amount)"
				label="Registration Fee"
				:hint="registrationPaidHint(ov.registrationPaidIn.value)"
				readonly
			/>
			<TextField
				v-if="showConsultation"
				id="consultation_fee"
				:model-value="money(visit.consultation_fee)"
				label="Consultation Fee"
				readonly
			/>
			<LinkField
				v-if="categoryEditable"
				id="visit_billing_category"
				:model-value="billingCategory"
				doctype="Category Price Adjustment"
				label="Billing Category"
				@update:model-value="$emit('update:billingCategory', $event)"
			/>
			<TextField
				v-else
				id="visit_billing_category"
				:model-value="billingCategory"
				label="Billing Category"
				readonly
			/>
			<template v-if="showCompany">
				<LinkField
					v-if="categoryEditable"
					id="company_name"
					:model-value="company"
					doctype="Corporate Customer"
					label="Company Name"
					@update:model-value="$emit('update:company', $event)"
				/>
				<TextField
					v-else
					id="company_name"
					:model-value="company"
					label="Company Name"
					readonly
				/>
			</template>
			<TextField
				id="adjustment_type"
				:model-value="visit.adjustment_type"
				label="Adjustment Type"
				readonly
			/>
			<SelectField
				id="visit_currency"
				v-model="visit.default_currency"
				label="Billing Currency"
				:options="OPTIONS.default_currency"
			/>
			<TextField
				id="visit_charity_percent"
				:model-value="visit.charity_percent"
				:label="ov.labels.value.percent"
				inputmode="decimal"
				:readonly="billingCategory !== 'General'"
				@update:model-value="ov.onCharityPercentInput"
			/>
			<TextField
				v-if="billingCategory === 'General'"
				id="charity_amount"
				:model-value="visit.charity_amount"
				:label="ov.labels.value.amount"
				inputmode="decimal"
				@update:model-value="ov.onCharityAmountInput"
			/>
			<!-- An Increase category (a company markup) adds TDS on top - not a discount. -->
			<TextField
				id="discount_amount"
				:model-value="money(ov.totals.value.discount_amount)"
				:label="
					ov.totals.value.adjustmentType === 'Increase'
						? 'TDS Amount'
						: 'Discount Amount'
				"
				readonly
			/>
			<TextField
				id="net_amount"
				:model-value="money(ov.totals.value.net_amount)"
				label="Net Amount"
				readonly
			/>
			<!-- A visit saved before Payment Breakdown existed keeps the old
			     single Payment Mode editor - never true for a brand-new visit. -->
			<SelectField
				v-if="ov.totals.value.net_amount > 0 && ov.legacySinglePayment.value"
				id="payment_mode"
				v-model="visit.payment_mode"
				label="Payment Mode"
				:options="OPTIONS.payment_mode"
			/>

			<!-- Add-Tender payment entry -->
			<div v-else-if="ov.totals.value.net_amount > 0" class="span-row flex flex-col gap-3">
				<div class="rounded-md bg-brand-50 px-3 py-2.5 text-center">
					<div class="text-[11px] font-semibold uppercase tracking-wide text-brand-700/80">
						Remaining to Collect
					</div>
					<div class="text-lg font-bold text-brand-700 tabular-nums">
						{{ money(ov.remaining.value) }}
					</div>
				</div>
				<div class="flex items-center justify-between text-sm">
					<span class="text-gray-600">Amount Collected Now</span>
					<span class="font-semibold tabular-nums">{{ money(visit.amount_collected) }}</span>
				</div>

				<div v-if="visit.payments.length" class="flex flex-col gap-1.5">
					<div
						v-for="(row, idx) in visit.payments"
						:key="idx"
						class="flex items-center justify-between rounded-md border-l-[3px] border-brand-700 bg-gray-50 px-3 py-2 text-sm"
					>
						<span>
							{{ row.payment_mode }}
							<span v-if="row.reference_no" class="text-xs text-gray-500"
								>· {{ row.reference_no }}</span
							>
						</span>
						<span class="flex items-center gap-3">
							<span class="tabular-nums">{{ money(row.amount) }}</span>
							<button
								type="button"
								class="text-xs font-semibold text-red-600 hover:underline"
								@click="ov.removeTender(idx)"
							>
								Remove
							</button>
						</span>
					</div>
				</div>

				<div
					v-if="ov.remaining.value > 0 && !ov.activeTenderMode.value"
					class="grid grid-cols-4 gap-1.5"
				>
					<button
						v-for="mode in OPTIONS.billing_payment_mode"
						:key="mode"
						type="button"
						class="rounded-md border border-gray-300 bg-white px-1 py-2 text-xs font-semibold hover:border-brand-700 hover:bg-brand-50"
						@click="ov.startTender(mode)"
					>
						{{ mode }}
					</button>
				</div>

				<div
					v-if="ov.activeTenderMode.value"
					class="flex flex-col gap-1.5 rounded-md border border-gray-200 p-2.5"
				>
					<div class="text-xs font-semibold text-gray-600">
						{{ ov.activeTenderMode.value }} amount
					</div>
					<div class="flex gap-1.5">
						<input
							type="number"
							step="any"
							min="0"
							v-model.number="ov.tenderAmount.value"
							class="ctl text-right tabular-nums"
							autofocus
							@keyup.enter="ov.addTender"
						/>
						<button
							type="button"
							class="h-9 shrink-0 rounded-md bg-brand-700 px-3 text-sm font-semibold text-white hover:bg-brand-800"
							@click="ov.addTender"
						>
							Add
						</button>
					</div>
					<input
						v-if="ov.activeTenderMode.value === 'UPI' || ov.activeTenderMode.value === 'Card'"
						type="text"
						v-model="ov.tenderRef.value"
						placeholder="Reference No. (optional)"
						class="ctl text-sm"
					/>
					<button
						type="button"
						class="self-start text-xs text-gray-500 hover:underline"
						@click="ov.cancelTender"
					>
						Cancel
					</button>
				</div>

				<div
					v-if="ov.remaining.value === 0 && !ov.overpaid.value && visit.payments.length"
					class="text-sm font-semibold text-brand-700"
				>
					✓ Fully collected — {{ money(visit.amount_collected) }}
				</div>
				<div
					v-if="ov.overpaid.value > 0"
					class="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800"
				>
					⚠ {{ money(ov.overpaid.value) }} extra received — a Billing Refund record will
					be created automatically once this is saved, so it can be sent back and
					verified later.
				</div>
			</div>

			<LinkField
				v-if="
					ov.totals.value.net_amount > 0 &&
					(visit.payment_mode === 'Credit - Corporate' ||
						(visit.payments || []).some((r) => r.payment_mode === 'Credit - Corporate'))
				"
				id="visit_corporate_customer"
				v-model="visit.corporate_customer"
				doctype="Corporate Customer"
				label="Corporate Customer"
				reqd
			/>
		</FormSection>
	</div>
</template>

<script setup>
import { computed } from "vue";
import FormSection from "@/components/FormSection.vue";
import TextField from "@/components/TextField.vue";
import SelectField from "@/components/SelectField.vue";
import LinkField from "@/components/LinkField.vue";
import {
	OPTIONS,
	FIXED_BILLING_CATEGORIES,
	flt,
	registrationPaidHint,
} from "@/data/registrationRules";
import { session } from "@/data/session";

const props = defineProps({
	// the object returned by useOpVisit()
	ov: { type: Object, required: true },
	title: { type: String, default: "Today's visit" },
	billingCategory: { type: String, default: "" },
	company: { type: String, default: "" },
	// New OP visit: the visit's own Billing Category / Company Name are
	// editable Links, as in Desk. New registration: they mirror the patient.
	categoryEditable: Boolean,
	// Inside New registration's single "Today's OP Visit" section: no card
	// of its own, just small sub-headings.
	panel: Boolean,
	// With panel, in a wider column (New OP visit): three per row instead of two.
	wide: Boolean,
});
defineEmits(["update:billingCategory", "update:company"]);

const visit = props.ov.visit;
// Two equal columns in New registration's narrow panel, three elsewhere.
const cols = computed(() => (props.panel && !props.wide ? 2 : 3));
const cardClass = computed(() =>
	props.panel
		? "flex flex-col gap-3"
		: "flex flex-col gap-4 rounded-xl border border-gray-200 bg-white p-5"
);
// Desk depends_on for consultation_type / consultation_fee: only for a
// hospital that collects the consultation fee at registration.
const showConsultation = computed(
	() => !!session.hospital?.collect_consultation_fee || !!visit.consultation_type
);
// Desk depends_on for company_name
const showCompany = computed(
	() => !!props.billingCategory && !FIXED_BILLING_CATEGORIES.includes(props.billingCategory)
);

function money(v) {
	return `₹${flt(v).toFixed(2)}`;
}
</script>
