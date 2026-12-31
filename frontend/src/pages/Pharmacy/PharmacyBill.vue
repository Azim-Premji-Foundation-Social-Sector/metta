<template>
	<!-- Pharmacy bill (separate billing counters). The doctor's medicines arrive filled in and
  read-only; the cursor waits on Collect & Print, so a normal bill is one
  Enter. Modify opens the rows only when something has to change. -->
	<AppLayout :title="title" :back-to="{ name: 'PharmacyCounter' }">
		<template #meta>
			<div v-if="doc" class="mt-1 flex flex-wrap items-center gap-2 text-sm text-gray-600">
				<StatusBadge v-if="status" :status="status" />
				<span v-if="!isNew" class="font-mono">{{ doc.name }}</span>
				<span v-if="patientLine">{{ patientLine }}</span>
			</div>
		</template>
		<template #actions>
			<template v-if="doc && !ro && !editing">
				<button type="button" :class="BTN_PLAIN" @click="startModify">Modify</button>
			</template>
			<template v-if="doc && doc.docstatus === 1">
				<button type="button" :class="BTN_PLAIN" @click="printBill(doc.name)">
					Reprint
				</button>
				<router-link
					:to="{ name: 'BillingForm', params: { name: doc.name } }"
					:class="BTN_PLAIN + ' inline-flex items-center'"
				>
					Full form
				</router-link>
			</template>
		</template>

		<p
			v-if="loadError"
			class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800"
			role="alert"
		>
			{{ loadError }}
		</p>
		<p
			v-if="notice"
			class="rounded-lg bg-blue-50 px-3 py-2 text-sm text-blue-900"
			role="status"
		>
			{{ notice }}
		</p>
		<div
			v-if="saveError"
			class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800"
			role="alert"
		>
			<p class="font-semibold">Not billed</p>
			<p class="whitespace-pre-line">{{ saveError }}</p>
		</div>

		<div v-if="doc" class="flex flex-wrap items-start gap-5">
			<!-- Left: medicines -->
			<section
				class="min-w-0 flex-[999_1_620px] overflow-hidden rounded-xl border border-gray-200 bg-white"
			>
				<div class="flex flex-wrap items-center gap-3 border-b border-gray-200 px-4 py-3">
					<h2 class="text-base font-semibold text-gray-900">Medicines</h2>
					<span v-if="doc.prescribed_by" class="text-sm text-gray-600">
						Prescribed by {{ doc.prescribed_by }}
					</span>
					<span
						v-if="editing"
						class="ml-auto rounded-md bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-800"
						>Modifying</span
					>
				</div>
				<div v-if="editing" class="border-b border-gray-100 px-4 py-3">
					<ItemSearch table="pharmacy_items" show-avail @add="addItem" />
				</div>
				<div class="p-3">
					<BillItemsTable
						id-prefix="ph"
						:rows="doc.pharmacy_items"
						:readonly="!editing"
						@change="onRowChange"
						@remove="removeRow"
					/>
				</div>
				<div v-if="editing" class="border-t border-gray-100 px-4 py-3">
					<button
						type="button"
						class="h-9 rounded-md border border-brand-700 px-4 text-sm font-semibold text-brand-800 hover:bg-brand-50"
						@click="doneModify"
					>
						Done
					</button>
				</div>
			</section>

			<!-- Right: amount and payment -->
			<aside
				class="flex min-w-[300px] flex-[1_1_340px] flex-col gap-4 rounded-xl border border-gray-200 bg-white p-5"
			>
				<div class="flex justify-between text-sm">
					<span class="text-gray-600">Total</span>
					<span class="tabular-nums">{{ money(doc.net_amount) }}</span>
				</div>
				<div v-if="flt(doc.charity_amount)" class="flex justify-between text-sm">
					<span class="text-gray-600">{{ labels.amount }}</span>
					<span class="tabular-nums"
						>{{ labels.section === "TDS" ? "+" : "−" }}
						{{ money(doc.charity_amount) }}</span
					>
				</div>
				<div v-if="flt(doc.advance_adjusted)" class="flex justify-between text-sm">
					<span class="text-gray-600">Advance adjusted</span>
					<span class="tabular-nums">− {{ money(doc.advance_adjusted) }}</span>
				</div>
				<div class="flex items-baseline justify-between border-t border-gray-200 pt-3">
					<span class="text-sm font-semibold text-gray-800">To pay</span>
					<span class="text-3xl font-bold tabular-nums text-brand-800">{{
						money(doc.amount_due)
					}}</span>
				</div>

				<div v-if="!splitting">
					<p id="pay-mode" class="ctl-label mb-1.5">Payment mode</p>
					<!-- Arrow keys move between modes, like any radio group. -->
					<div
						role="radiogroup"
						aria-labelledby="pay-mode"
						class="grid gap-2"
						:class="modes.length > 3 ? 'grid-cols-2' : 'grid-cols-3'"
						@keydown="onModeKey"
					>
						<button
							v-for="m in modes"
							:key="m"
							:ref="(el) => (modeEls[m] = el)"
							type="button"
							role="radio"
							:aria-checked="doc.payment_mode === m"
							:tabindex="doc.payment_mode === m ? 0 : -1"
							:disabled="ro"
							class="h-11 rounded-lg border text-sm font-semibold"
							:class="
								doc.payment_mode === m
									? 'border-accent-600 bg-accent-600 text-white'
									: 'border-gray-300 bg-white text-gray-800 hover:bg-gray-50'
							"
							@click="setMode(m)"
						>
							{{ m === "Credit - Corporate" ? "Corporate" : m }}
						</button>
					</div>
					<button
						v-if="!ro"
						type="button"
						class="mt-2 text-sm font-medium text-brand-700 hover:underline"
						@click="startSplit"
					>
						Split payment
					</button>
				</div>

				<!-- Split: one row per mode; the last row takes what's left. -->
				<div v-else>
					<p class="ctl-label mb-1.5">Payment split</p>
					<div class="flex flex-col gap-2">
						<div
							v-for="(row, i) in doc.payments"
							:key="i"
							class="flex items-center gap-2"
						>
							<select
								v-model="row.payment_mode"
								:aria-label="`Payment ${i + 1} mode`"
								:disabled="ro"
								class="ctl w-32 shrink-0"
								@change="calc()"
							>
								<option v-for="m in modes" :key="m" :value="m">
									{{ m === "Credit - Corporate" ? "Corporate" : m }}
								</option>
							</select>
							<input
								type="number"
								min="0"
								step="any"
								:aria-label="`Payment ${i + 1} amount`"
								class="ctl text-right tabular-nums"
								:value="row.amount"
								:readonly="ro"
								@change="onSplitAmount(i, $event.target.value)"
							/>
							<button
								v-if="!ro && doc.payments.length > 2"
								type="button"
								class="h-8 w-8 shrink-0 rounded-md text-gray-500 hover:bg-gray-100"
								:aria-label="`Remove payment ${i + 1}`"
								@click="removeSplitRow(i)"
							>
								×
							</button>
						</div>
					</div>
					<div v-if="!ro" class="mt-2 flex items-center gap-4 text-sm">
						<button
							type="button"
							class="font-medium text-brand-700 hover:underline"
							@click="addSplitRow"
						>
							Add another
						</button>
						<button
							type="button"
							class="font-medium text-gray-600 hover:underline"
							@click="stopSplit"
						>
							Single payment
						</button>
					</div>
					<p
						v-if="splitLeft !== 0"
						class="mt-2 text-sm font-semibold"
						:class="splitLeft > 0 ? 'text-amber-800' : 'text-red-700'"
					>
						{{ splitLeft > 0 ? "Still to collect" : "More than due by" }}
						{{ money(Math.abs(splitLeft)) }}
					</p>
				</div>

				<div v-if="!splitting">
					<label for="pb-coll" class="ctl-label mb-1 block">Amount collected</label>
					<input
						id="pb-coll"
						type="number"
						min="0"
						step="any"
						class="ctl h-11 text-right text-lg font-semibold tabular-nums"
						:value="doc.amount_collected"
						:readonly="ro"
						@change="doc.amount_collected = toNum($event.target.value)"
						@keydown.enter.prevent="collectEl?.focus()"
					/>
				</div>

				<details v-if="!ro" class="border-t border-gray-200 pt-3 text-sm">
					<summary class="cursor-pointer font-medium text-gray-700">
						{{ labels.section }} · Advance
					</summary>
					<div class="mt-3 grid grid-cols-2 gap-3">
						<div>
							<label for="pb-ch" class="ctl-label mb-1 block">{{
								labels.amount
							}}</label>
							<input
								id="pb-ch"
								type="number"
								min="0"
								step="any"
								class="ctl text-right"
								:value="doc.charity_amount"
								@change="onCharityAmount($event.target.value)"
							/>
						</div>
						<div v-if="isIP">
							<label for="pb-adv" class="ctl-label mb-1 block"
								>Advance adjusted</label
							>
							<input
								id="pb-adv"
								type="number"
								min="0"
								step="any"
								class="ctl text-right"
								:value="doc.advance_adjusted"
								@change="onAdvanceAdjusted($event.target.value)"
							/>
						</div>
					</div>
				</details>

				<button
					v-if="!ro"
					ref="collectEl"
					type="button"
					class="h-12 rounded-lg bg-brand-700 text-base font-bold text-white hover:bg-brand-800 focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-300 disabled:opacity-60"
					:disabled="busy"
					@click="collect"
				>
					{{ busy ? "Please wait…" : `Collect ${money(doc.amount_collected)} & Print` }}
				</button>
				<p v-if="!ro" class="text-center text-xs text-gray-600">
					Enter to collect · prints patient copy + office copy · Esc to go back
				</p>
			</aside>
		</div>
	</AppLayout>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { call } from "frappe-ui";
import AppLayout from "@/components/AppLayout.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import ItemSearch from "@/components/billing/ItemSearch.vue";
import BillItemsTable from "@/components/billing/BillItemsTable.vue";
import { api, errorText } from "@/data/api";
import { getMeta } from "@/data/meta";
import { session } from "@/data/session";
import { newDoc, fetchTargets, toPayload } from "@/data/formEngine";
import { flt } from "@/data/registrationRules";
import {
	BILLING,
	ADVANCE,
	SLE,
	money,
	isStockRow,
	adjustmentTypeOf,
	charityLabels,
	calculateTotals,
	setAdvanceFields,
	billingMissing,
	billPrintFormat,
	billPaper,
} from "@/data/billing/rules";
import { getPerms, saveDoc, submitDoc, statusOf } from "@/data/billing/docApi";

const props = defineProps({ name: { type: String, required: true } });
const route = useRoute();
const router = useRouter();

// Paper size (and so the format) comes from Billing Settings > Bill Print.
const PRINT_FORMAT = billPrintFormat("Pharmacy");
const BTN_PLAIN =
	"h-9 rounded-md border border-gray-300 bg-white px-3 text-sm font-semibold hover:bg-gray-50";

const meta = ref(null);
const doc = ref(null);
const perms = ref({});
const state = reactive({ adjustment: null, advanceBalance: null });
const loadError = ref("");
const saveError = ref("");
const notice = ref("");
const busy = ref(false);
const editing = ref(false);
const snapshot = ref("");
const collectEl = ref(null);
const modeEls = {};
// Split payment: doc.payments rows (Billing Payment), totalled into Amount
// Collected and Payment Mode ("Split") by calculateTotals, as on the full form.
const splitting = ref(false);

const isNew = computed(() => props.name === "new" || !!doc.value?.__islocal);
const canWrite = computed(() => (isNew.value ? perms.value.create : perms.value.write));
const ro = computed(() => !doc.value || doc.value.docstatus !== 0 || !canWrite.value);
const isIP = computed(() => doc.value?.registration_category === "IP");
const status = computed(() => statusOf(doc.value));
const title = computed(
	() => doc.value?.customer_name || (isNew.value ? "Pharmacy Bill" : props.name)
);
const patientLine = computed(() => {
	const d = doc.value;
	if (!d?.patient) return "";
	return [d.ip_id || d.op_id || d.patient, d.registration_category].filter(Boolean).join(" · ");
});
const labels = computed(() =>
	charityLabels(
		doc.value?.docstatus === 0
			? adjustmentTypeOf(state.adjustment)
			: doc.value?.adjustment_type
	)
);
// Corporate credit only for a patient whose visit has an employer on it.
const modes = computed(() =>
	doc.value?.corporate_customer
		? ["Cash", "UPI", "Card", "Credit - Corporate"]
		: ["Cash", "UPI", "Card"]
);
const dirty = computed(
	() => !!doc.value && JSON.stringify(toPayload(doc.value)) !== snapshot.value
);
const splitLeft = computed(() => {
	const d = doc.value;
	if (!d || !splitting.value) return 0;
	const paid = (d.payments || []).reduce((sum, r) => sum + flt(r.amount), 0);
	return Math.round((flt(d.amount_due) - paid) * 100) / 100;
});

const toNum = (v) => (v === "" ? null : parseFloat(v));
const newRow = (data) => ({ qty: 1, conversion_factor: 1, ...data });
const takeSnapshot = () => (snapshot.value = JSON.stringify(toPayload(doc.value)));
const calc = () => doc.value && calculateTotals(doc.value, state);
const focusCollect = () => nextTick(() => collectEl.value?.focus());

// ---------- load ----------
async function load() {
	loadError.value = saveError.value = notice.value = "";
	editing.value = false;
	state.adjustment = null;
	state.advanceBalance = null;
	try {
		meta.value = (await getMeta("Billing")).meta;
		if (props.name === "new") {
			perms.value = await getPerms("Billing");
			doc.value = newDoc(meta.value, session.user);
			doc.value.bill_type = "Pharmacy";
			doc.value.payment_mode = "Cash";
			if (route.query.doctor_consultation)
				await fromConsultation(route.query.doctor_consultation);
		} else {
			doc.value = await call("frappe.client.get", { doctype: "Billing", name: props.name });
			perms.value = await getPerms("Billing", props.name);
			if (doc.value.docstatus === 0 && !doc.value.payment_mode)
				doc.value.payment_mode = "Cash";
		}
		splitting.value = !!(doc.value.payments || []).length;
		await refreshLookups();
		calc();
		takeSnapshot();
		focusCollect();
	} catch (err) {
		loadError.value = errorText(err) || `Bill ${props.name} could not be opened.`;
	}
}

// The doctor's medicines for this consultation, already priced and batched.
async function fromConsultation(consultation) {
	const d = doc.value;
	const data = await api(`${BILLING}.get_billing_items_for_consultation`, {
		consultation,
		bill_type: "Pharmacy",
	});
	d.doctor_consultation = consultation;
	await setPatient(data.patient);
	d.prescribed_by = data.doctor || d.prescribed_by;
	if (data.billing_category) d.billing_category = data.billing_category;
	d.pharmacy_items = data.pharmacy_items.map((i) =>
		newRow({
			item: i.item,
			item_name: i.item_name,
			item_type: i.item_type,
			qty: i.qty,
			uom: i.uom,
			rate: i.rate,
			gst_percent: i.gst_percent,
			amount: i.amount,
			batch_no: i.batch_no,
		})
	);
	d.service_items = [];
}

// fetch_from patient.* plus the patient's name and suggested charity -
// the same lookups the full Billing form makes when a patient is picked.
async function setPatient(visit) {
	const d = doc.value;
	d.patient = visit;
	const targets = fetchTargets(meta.value, "patient");
	const vals = await call("frappe.client.get_value", {
		doctype: "Patient Visit",
		filters: visit,
		fieldname: targets.map((t) => t.source),
	}).catch(() => null);
	for (const t of targets) {
		if (t.df.fetch_if_empty && d[t.df.fieldname]) continue;
		d[t.df.fieldname] = vals?.[t.source] ?? null;
	}
	if (d.registration_category === "IP") d.ip_id = visit;
	else d.op_id = visit;
	d.customer_name = (await api(`${BILLING}.get_patient_name`, { patient: visit })) || "";
	if (d.corporate_customer) d.payment_mode = "Credit - Corporate";
	const suggested = flt(
		await api(`${BILLING}.get_registration_charity_amount`, { patient: visit }).catch(() => 0)
	);
	if (suggested && !flt(d.charity_amount)) {
		d.charity_amount = suggested;
		d.charity_amount_is_manual = 1;
	}
}

async function refreshLookups() {
	const d = doc.value;
	if (d.docstatus !== 0) return;
	if (d.billing_category)
		state.adjustment =
			(await api(`${BILLING}.get_category_adjustment`, {
				billing_category: d.billing_category,
			}).catch(() => null)) || null;
	if (d.patient)
		state.advanceBalance =
			(await api(`${ADVANCE}.get_advance_balance`, {
				patient_visit: d.patient,
				exclude_billing: isNew.value ? null : d.name,
			}).catch(() => null)) || null;
	setAdvanceFields(d, state);
}

// ---------- modify ----------
function startModify() {
	editing.value = true;
	nextTick(() => document.getElementById("pharmacy_items-search")?.focus());
}
function doneModify() {
	editing.value = false;
	focusCollect();
}
async function addItem(data) {
	const row = newRow(data);
	doc.value.pharmacy_items.push(row);
	calc();
	// FEFO across batches, as the full form does for an added item.
	if (isStockRow(row)) {
		row.batch_no = "";
		await allocateBatches(row);
	}
}
function removeRow(i) {
	doc.value.pharmacy_items.splice(i, 1);
	calc();
}
async function onRowChange(row, field) {
	if (field === "qty") {
		// Qty 0 removes the medicine - quicker than reaching for the × button.
		if (!flt(row.qty)) {
			removeRow(doc.value.pharmacy_items.indexOf(row));
			return;
		}
		calc();
		await allocateBatches(row);
	} else if (field === "rate") {
		calc();
	} else if (field === "batch_no" && row.batch_no) {
		const r = await call("frappe.client.get_value", {
			doctype: "Batch",
			filters: row.batch_no,
			fieldname: "selling_rate",
		}).catch(() => null);
		row.rate = flt(r?.selling_rate);
		calc();
	}
}
// maybe_allocate_batches: earliest expiry first, split over batches if one
// isn't enough.
async function allocateBatches(row) {
	if (!row.item || !flt(row.qty) || row.batch_no) return;
	const warehouse =
		doc.value.warehouse ||
		(
			await call("frappe.client.get_list", {
				doctype: "Warehouse",
				filters: { warehouse_type: "Pharmacy", is_active: 1 },
				fields: ["name"],
				limit_page_length: 1,
			}).catch(() => [])
		)?.[0]?.name;
	if (!warehouse) return;
	let allocations = [];
	try {
		allocations =
			(await api(`${SLE}.allocate_batches_for_qty`, {
				item: row.item,
				warehouse,
				qty_needed: row.qty,
			})) || [];
	} catch (err) {
		saveError.value = errorText(err);
		return;
	}
	if (!allocations.length) return;
	const [first, ...rest] = allocations;
	Object.assign(row, { batch_no: first.batch, qty: first.qty, rate: first.rate });
	for (const a of rest)
		doc.value.pharmacy_items.push(
			newRow({
				item: row.item,
				item_name: row.item_name,
				item_type: row.item_type,
				uom: row.uom,
				gst_percent: row.gst_percent,
				batch_no: a.batch,
				qty: a.qty,
				rate: a.rate,
			})
		);
	if (rest.length)
		notice.value = `${row.item_name || row.item} split across ${allocations.length} batches.`;
	calc();
}
function onCharityAmount(v) {
	doc.value.charity_amount = toNum(v);
	doc.value.charity_amount_is_manual = flt(doc.value.charity_amount) ? 1 : 0;
	calc();
}
function onAdvanceAdjusted(v) {
	doc.value.advance_adjusted = toNum(v);
	doc.value.advance_adjusted_is_manual = 1;
	calc();
}

// ---------- payment mode ----------
function setMode(m) {
	doc.value.payment_mode = m;
}
function onModeKey(e) {
	const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
	if (!(e.key in keys)) return;
	e.preventDefault();
	const list = modes.value;
	const i = list.indexOf(doc.value.payment_mode);
	const next = list[(i + keys[e.key] + list.length) % list.length];
	setMode(next);
	nextTick(() => modeEls[next]?.focus());
}

// ---------- split payment ----------
function startSplit() {
	const d = doc.value;
	const first = d.payment_mode && d.payment_mode !== "Split" ? d.payment_mode : "Cash";
	const second = modes.value.find((m) => m !== first);
	d.payments = [
		{ payment_mode: first, amount: null },
		{ payment_mode: second, amount: flt(d.amount_due) || null },
	];
	splitting.value = true;
	calc();
}
function stopSplit() {
	const d = doc.value;
	const mode = d.payments?.[0]?.payment_mode || "Cash";
	d.payments = [];
	d.payment_mode = mode;
	d.amount_collected = flt(d.amount_due);
	splitting.value = false;
	calc();
	focusCollect();
}
function addSplitRow() {
	const used = new Set(doc.value.payments.map((r) => r.payment_mode));
	const mode = modes.value.find((m) => !used.has(m)) || "Cash";
	doc.value.payments.push({ payment_mode: mode, amount: Math.max(splitLeft.value, 0) || null });
	calc();
}
function removeSplitRow(i) {
	doc.value.payments.splice(i, 1);
	calc();
}
// Typing an amount refills the last row with what's left, so a usual
// "part cash, rest UPI" needs one number.
function onSplitAmount(i, v) {
	const rows = doc.value.payments;
	rows[i].amount = toNum(v);
	const last = rows.length - 1;
	if (i !== last) {
		const others = rows.reduce((sum, r, j) => (j === last ? sum : sum + flt(r.amount)), 0);
		rows[last].amount =
			Math.max(Math.round((flt(doc.value.amount_due) - others) * 100) / 100, 0) || null;
	}
	calc();
}

// ---------- collect & print ----------
function printBill(name, win) {
	const q = new URLSearchParams({
		doctype: "Billing",
		name,
		format: PRINT_FORMAT,
		no_letterhead: "1",
		trigger_print: "1",
		// Without this Frappe's print page sets an A4 page, whatever the format says.
		settings: JSON.stringify({ pdf_page_size: billPaper("Pharmacy") }),
	});
	const url = `/printview?${q}`;
	if (win) win.location = url;
	else window.open(url, "_blank");
}

async function collect() {
	// A second Enter while the first is still saving must not bill twice.
	if (busy.value || ro.value) return;
	saveError.value = "";
	if (splitting.value) {
		// The server refuses ₹0 rows; an empty row is just unused.
		doc.value.payments = doc.value.payments.filter((r) => flt(r.amount) > 0);
		if (!doc.value.payments.length) splitting.value = false;
		calc();
		if (splitLeft.value < 0) {
			saveError.value = "The split adds up to more than the amount to pay.";
			return;
		}
	}
	const missing = billingMissing(doc.value);
	if (!doc.value.payment_mode) missing.push("Payment Mode");
	if (missing.length) {
		saveError.value = `Please fill: ${missing.join(", ")}`;
		return;
	}
	busy.value = true;
	// Opened now, while the click still counts as the user's, or the browser
	// blocks it as a pop-up; it gets the print once the bill is submitted.
	const win = window.open("", "_blank");
	try {
		if (isNew.value || dirty.value) {
			doc.value = await saveDoc(doc.value);
			takeSnapshot();
		}
		doc.value = await submitDoc(doc.value);
		takeSnapshot();
		printBill(doc.value.name, win);
		router.push({ name: "PharmacyCounter" });
	} catch (err) {
		win?.close();
		saveError.value = errorText(err) || "Could not save the bill.";
		// A new bill that saved but didn't submit is now a draft - show it by
		// its name, so the next Enter submits it instead of making another.
		if (props.name === "new" && doc.value?.name && !doc.value.__islocal)
			router.replace({ name: "PharmacyBill", params: { name: doc.value.name } });
	} finally {
		busy.value = false;
	}
}

// Esc goes back to the queue; the browser asks first if something changed.
function onKey(e) {
	if (e.key !== "Escape" || e.defaultPrevented) return;
	if (document.querySelector("[role=dialog]")) return;
	if (editing.value) {
		doneModify();
		return;
	}
	if (dirty.value && !ro.value && !window.confirm("Leave this bill without collecting?")) return;
	snapshot.value = doc.value ? JSON.stringify(toPayload(doc.value)) : "";
	router.push({ name: "PharmacyCounter" });
}
onMounted(() => window.addEventListener("keydown", onKey));
onBeforeUnmount(() => window.removeEventListener("keydown", onKey));

watch(
	() => props.name,
	() => {
		if (props.name !== "new" && doc.value?.name === props.name) return;
		load();
	},
	{ immediate: true }
);
</script>
