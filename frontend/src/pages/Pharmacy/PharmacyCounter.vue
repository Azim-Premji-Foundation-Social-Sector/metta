<template>
	<!-- Pharmacy counter (separate billing counters): the pharmacist bills the doctor's
  medicines. Keyboard first - type an ID or name, Enter opens the bill. -->
	<AppLayout title="Pharmacy Billing" fill>
		<template #actions>
			<button
				type="button"
				class="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm font-semibold hover:bg-gray-50"
				@click="showBills = !showBills"
			>
				{{ showBills ? "Waiting patients" : "Today's bills" }}
			</button>
		</template>

		<DataList
			v-if="showBills"
			fill
			doctype="Billing"
			:filters="todayBills"
			:row-route="(r) => ({ name: 'PharmacyBill', params: { name: r.name } })"
			:auto-refresh="60"
		/>

		<template v-else>
			<div class="flex shrink-0 flex-wrap items-center gap-3">
				<div class="relative min-w-0 flex-[1_1_420px]">
					<LucideIcon
						name="search"
						class="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-500"
					/>
					<input
						ref="searchEl"
						v-model="search"
						type="search"
						autocomplete="off"
						placeholder="Type UHIN, visit ID or name and press Enter"
						aria-label="Search patient"
						class="ctl h-12 pl-10 text-base"
						@keydown="onKey"
					/>
				</div>
				<div
					role="radiogroup"
					aria-label="OP or IP"
					class="flex gap-1 rounded-lg border border-gray-200 bg-white p-1"
				>
					<button
						v-for="k in KINDS"
						:key="k.key"
						type="button"
						role="radio"
						:aria-checked="kind === k.key"
						class="h-9 rounded-md px-4 text-sm font-semibold"
						:class="
							kind === k.key
								? 'bg-accent-600 text-white'
								: 'text-gray-700 hover:bg-gray-50'
						"
						@click="kind = k.key"
					>
						{{ k.label }} {{ count(k.key) }}
					</button>
				</div>
			</div>

			<p
				v-if="error"
				class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800"
				role="alert"
			>
				{{ error }}
			</p>

			<section
				class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-gray-200 bg-white"
			>
				<div v-if="!rows" class="px-4 py-10 text-center text-sm text-gray-500">
					Loading…
				</div>
				<div
					v-else-if="!shown.length"
					class="px-6 py-12 text-center text-sm font-medium text-gray-700"
				>
					{{ search ? "No patient matches" : "No medicines waiting to be billed" }}
				</div>
				<div v-else class="min-h-0 flex-1 overflow-auto">
					<table class="w-full text-sm">
						<thead
							class="sticky top-0 border-b border-gray-200 bg-gray-50 text-left text-xs uppercase text-gray-600"
						>
							<tr>
								<th class="px-4 py-2.5 font-semibold">UHIN</th>
								<th class="px-4 py-2.5 font-semibold">Patient</th>
								<th class="px-4 py-2.5 font-semibold">OP / IP</th>
								<th class="px-4 py-2.5 font-semibold">Doctor</th>
								<th class="px-4 py-2.5 font-semibold">Medicines</th>
								<th class="px-4 py-2.5 font-semibold">Waiting</th>
								<th class="w-32 px-4 py-2.5">
									<span class="sr-only">Action</span>
								</th>
							</tr>
						</thead>
						<tbody>
							<tr
								v-for="(r, i) in shown"
								:key="r.consultation"
								class="cursor-pointer border-b border-gray-100 last:border-0"
								:class="i === active ? 'bg-brand-50' : 'hover:bg-gray-50'"
								@click="open(r)"
							>
								<td class="whitespace-nowrap px-4 py-3 tabular-nums">
									{{ r.uhin }}
								</td>
								<td class="px-4 py-3 font-semibold text-gray-900">
									{{ r.patient_name }}
								</td>
								<td class="whitespace-nowrap px-4 py-3">
									{{ r.is_ip ? `IP${r.bed ? ` · ${r.bed}` : ""}` : "OP" }}
								</td>
								<td class="whitespace-nowrap px-4 py-3 text-gray-700">
									{{ r.doctor }}
								</td>
								<td class="whitespace-nowrap px-4 py-3">
									{{ r.medicines }} item{{ r.medicines === 1 ? "" : "s" }}
								</td>
								<!-- 20 minutes or more shows red, so the longest wait stands out. -->
								<td
									class="whitespace-nowrap px-4 py-3 tabular-nums"
									:class="
										r.waiting_min >= 20
											? 'font-semibold text-red-700'
											: 'text-gray-600'
									"
								>
									{{ waited(r.waiting_min) }}
								</td>
								<td class="whitespace-nowrap px-4 py-2 text-right">
									<router-link
										:to="billRoute(r)"
										class="inline-flex h-9 items-center rounded-md bg-brand-700 px-4 text-sm font-semibold text-white hover:bg-brand-800"
										@click.stop
									>
										{{ r.draft ? "Open draft" : "Bill" }}
									</router-link>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>
			<p class="shrink-0 text-xs text-gray-600">
				Oldest first · ↑ ↓ to choose, Enter to bill · refreshes every minute
			</p>
		</template>
	</AppLayout>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import AppLayout from "@/components/AppLayout.vue";
import DataList from "@/components/DataList.vue";
import LucideIcon from "@/components/LucideIcon.vue";
import { api, errorText } from "@/data/api";

const router = useRouter();
const rows = ref(null);
const error = ref("");
const search = ref("");
const active = ref(-1);
const showBills = ref(false);
const searchEl = ref(null);

const KINDS = [
	{ key: "all", label: "All" },
	{ key: "op", label: "OP" },
	{ key: "ip", label: "IP" },
];
const kind = ref("all");
const ofKind = (list, k) => (k === "all" ? list : list.filter((r) => (k === "ip") === !!r.is_ip));
const count = (k) => (rows.value ? ofKind(rows.value, k).length : "");

const today = new Date().toISOString().slice(0, 10);
const todayBills = [
	["bill_type", "=", "Pharmacy"],
	["sale_datetime", ">=", `${today} 00:00:00`],
];

const shown = computed(() => {
	const q = search.value.trim().toLowerCase();
	const list = ofKind(rows.value || [], kind.value);
	if (!q) return list;
	return list.filter((r) =>
		`${r.uhin || ""} ${r.visit || ""} ${r.patient_name || ""}`.toLowerCase().includes(q)
	);
});
// Typing narrows the list; the first match is ready for Enter.
watch(shown, (list) => {
	active.value =
		search.value.trim() && list.length ? 0 : Math.min(active.value, list.length - 1);
});

const waited = (min) => (min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`);
const billRoute = (r) =>
	r.draft
		? { name: "PharmacyBill", params: { name: r.draft } }
		: {
				name: "PharmacyBill",
				params: { name: "new" },
				query: { doctor_consultation: r.consultation },
		  };
const open = (r) => router.push(billRoute(r));

function onKey(e) {
	const list = shown.value;
	if (e.key === "ArrowDown") {
		e.preventDefault();
		active.value = Math.min(active.value + 1, list.length - 1);
	} else if (e.key === "ArrowUp") {
		e.preventDefault();
		active.value = Math.max(active.value - 1, 0);
	} else if (e.key === "Enter") {
		e.preventDefault();
		const r = list[active.value] || (list.length === 1 ? list[0] : null);
		if (r) open(r);
	} else if (e.key === "Escape") {
		search.value = "";
		active.value = -1;
	}
}

async function load() {
	try {
		const data = await api("metta.vue.billing.get_billing_queue");
		rows.value = data.medicines || [];
		error.value = "";
	} catch (err) {
		rows.value = rows.value || [];
		error.value = errorText(err) || "Could not load the waiting list.";
	}
}

// The cursor always starts in the search box, so the next patient is one
// typed ID away - also after coming back from a bill.
watch(showBills, (v) => !v && nextTick(() => searchEl.value?.focus()));
let timer;
onMounted(() => {
	load();
	timer = setInterval(load, 60000);
	nextTick(() => searchEl.value?.focus());
});
onUnmounted(() => clearInterval(timer));
</script>
