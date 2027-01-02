<template>
	<AppLayout title="Pending Refunds" back-to="/section/billing" show-back>
		<p v-if="error" class="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">
			{{ error }}
		</p>
		<p v-else-if="loading" class="text-gray-600">Loading…</p>
		<template v-else>
			<div class="mb-4 grid grid-cols-3 gap-3">
				<div class="rounded-lg border border-gray-200 bg-white p-4 text-center">
					<div class="text-xl font-extrabold text-brand-700">{{ data.pending_count }}</div>
					<div class="mt-0.5 text-[11px] font-bold uppercase tracking-wide text-gray-500">
						Pending Refunds
					</div>
				</div>
				<div class="rounded-lg border border-gray-200 bg-white p-4 text-center">
					<div class="text-xl font-extrabold text-brand-700">
						{{ money(data.pending_total) }}
					</div>
					<div class="mt-0.5 text-[11px] font-bold uppercase tracking-wide text-gray-500">
						Total Owed Back
					</div>
				</div>
				<div class="rounded-lg border border-gray-200 bg-white p-4 text-center">
					<div class="text-xl font-extrabold text-brand-700">
						{{ data.refunded_today_count }}
					</div>
					<div class="mt-0.5 text-[11px] font-bold uppercase tracking-wide text-gray-500">
						Refunded Today
					</div>
				</div>
			</div>

			<p v-if="!data.rows.length" class="text-gray-600">
				No overpaid UPI/Card bills yet - nothing to refund.
			</p>

			<div
				v-for="row in data.rows"
				:key="row.name"
				class="mb-2.5 flex items-center justify-between rounded-lg border-l-4 bg-white p-3.5 shadow-sm"
				:class="row.status === 'Pending' ? 'border-l-amber-400' : 'border-l-brand-500 opacity-70'"
			>
				<div>
					<div class="text-sm font-bold">
						<router-link
							:to="referenceRoute(row)"
							class="hover:underline"
							>{{ row.reference_name }}</router-link
						>
						<span class="font-normal text-gray-500">({{ row.reference_doctype }})</span>
						— {{ row.patient_name }}
					</div>
					<div class="mt-0.5 text-xs text-gray-500">
						{{ row.payment_mode }} overpaid
						<span v-if="row.received_ref">· {{ row.received_ref }}</span>
					</div>
				</div>
				<div class="flex items-center gap-3">
					<div class="text-base font-extrabold">{{ money(row.overpaid_amount) }}</div>
					<StatusBadge v-if="row.status === 'Refunded'" status="Refunded" />
					<template v-else-if="resolvingId === row.name">
						<input
							v-model="refundRef"
							placeholder="Refund ref no."
							class="h-9 w-36 rounded-md border border-gray-300 px-2 text-sm"
						/>
						<input v-model="refundDate" type="date" class="h-9 rounded-md border border-gray-300 px-2 text-sm" />
						<button
							type="button"
							class="h-9 rounded-md bg-brand-700 px-3 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50"
							:disabled="!refundRef || saving"
							@click="confirmResolve(row)"
						>
							{{ saving ? "Saving…" : "Confirm" }}
						</button>
						<button
							type="button"
							class="text-xs text-gray-500 hover:underline"
							@click="resolvingId = null"
						>
							Cancel
						</button>
					</template>
					<button
						v-else
						type="button"
						class="h-9 rounded-md bg-brand-700 px-3 text-sm font-semibold text-white hover:bg-brand-800"
						@click="startResolve(row)"
					>
						Refund now
					</button>
				</div>
			</div>
		</template>
	</AppLayout>
</template>

<script setup>
import { ref, onMounted } from "vue";
import AppLayout from "@/components/AppLayout.vue";
import StatusBadge from "@/components/StatusBadge.vue";
import { api, errorText } from "@/data/api";
import { money } from "@/data/billing/rules";

const REFUND = "metta.sales.doctype.billing_refund.billing_refund";

const loading = ref(true);
const error = ref("");
const data = ref({ rows: [], pending_count: 0, pending_total: 0, refunded_today_count: 0 });
const resolvingId = ref(null);
const refundRef = ref("");
const refundDate = ref(new Date().toISOString().slice(0, 10));
const saving = ref(false);

async function load() {
	loading.value = true;
	error.value = "";
	try {
		data.value = await api(`${REFUND}.get_queue`);
	} catch (err) {
		error.value = errorText(err) || "Could not load Pending Refunds.";
	} finally {
		loading.value = false;
	}
}

const REFERENCE_ROUTES = {
	Billing: "BillingForm",
	"Patient Visit": "WardVisitEdit",
};

function referenceRoute(row) {
	const name = REFERENCE_ROUTES[row.reference_doctype] || "BillingForm";
	return { name, params: { name: row.reference_name } };
}

function startResolve(row) {
	resolvingId.value = row.name;
	refundRef.value = "";
	refundDate.value = new Date().toISOString().slice(0, 10);
}

async function confirmResolve(row) {
	saving.value = true;
	try {
		await api(`${REFUND}.mark_refunded`, {
			name: row.name,
			refund_reference_no: refundRef.value,
			refund_date: refundDate.value,
		});
		resolvingId.value = null;
		await load();
	} catch (err) {
		error.value = errorText(err) || "Could not save this refund.";
	} finally {
		saving.value = false;
	}
}

onMounted(load);
</script>
