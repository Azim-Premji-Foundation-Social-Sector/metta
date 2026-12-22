<template>
	<section class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-gray-200 bg-white">
		<h2
			v-if="heading"
			class="shrink-0 border-b border-accent-100 bg-accent-50 px-4 py-2.5 text-[13px] font-extrabold uppercase tracking-wide text-accent-900"
		>
			{{ heading }}
		</h2>
		<!-- Set when a summary card above was clicked to narrow the table to
		just its rows (e.g. "Expired Batches only"); clearing it here is the
		same as clicking the card again. -->
		<div v-if="filterLabel" class="flex shrink-0 items-center gap-2 border-b border-gray-100 px-4 py-2">
			<button
				type="button"
				class="flex h-7 items-center gap-1.5 rounded-full bg-brand-50 px-2.5 text-xs font-semibold text-brand-800 ring-1 ring-brand-200 hover:bg-brand-100"
				@click="$emit('clear-filter')"
			>
				{{ filterLabel }} <span aria-hidden="true">✕</span><span class="sr-only">Clear filter</span>
			</button>
		</div>
		<p v-if="!rows.length" class="shrink-0 px-4 py-6 text-center text-sm text-gray-600">{{ empty }}</p>
		<!-- Headers stay on screen (sticky) as the rows scroll inside this box;
		when the page around it doesn't bound this box's height (ReportShell's
		fill=false pages, e.g. GrlForGst's several stacked tables), there's no
		extra space to fill or scroll here and it behaves exactly as before. -->
		<div v-else class="min-h-0 flex-1 overflow-auto">
			<table class="w-full text-sm">
				<thead
					class="sticky top-0 z-10 border-b border-accent-100 bg-accent-50 text-left text-xs uppercase text-accent-900"
				>
					<tr>
						<th
							v-for="c in columns"
							:key="c.key"
							class="whitespace-nowrap px-3 py-2 font-bold"
							:class="alignOf(c)"
						>
							{{ c.label }}
						</th>
					</tr>
				</thead>
				<tbody>
					<tr
						v-for="(r, i) in rows"
						:key="i"
						class="border-b border-gray-100 last:border-0"
						:class="rowClass && rowClass(r)"
					>
						<td
							v-for="c in columns"
							:key="c.key"
							class="whitespace-nowrap px-3 py-2"
							:class="alignOf(c)"
						>
							<slot name="cell" :col="c" :row="r" :value="r[c.key]" :index="i">{{
								show(c, r[c.key])
							}}</slot>
						</td>
					</tr>
					<tr v-if="total" class="border-t-2 border-gray-300 bg-gray-50 font-semibold">
						<td
							v-for="c in columns"
							:key="c.key"
							class="whitespace-nowrap px-3 py-2"
							:class="alignOf(c)"
						>
							{{ c.key in total ? show(c, total[c.key], true) : "" }}
						</td>
					</tr>
				</tbody>
			</table>
		</div>
	</section>
</template>

<script setup>
import { money, num, ddmmyy } from "@/data/reports/format";

// columns: [{ key, label, type?: 'currency'|'number'|'date'|'text' }]
// total: optional { key: value } shown as a highlighted last row.
// filterLabel: set by the page when a summary card narrowed `rows` - shows a
// clearable chip; clear-filter asks the page to drop that narrowing.
defineProps({
	columns: { type: Array, required: true },
	rows: { type: Array, required: true },
	total: { type: Object, default: null },
	heading: { type: String, default: "" },
	empty: { type: String, default: "No data for this period." },
	rowClass: { type: Function, default: null },
	filterLabel: { type: String, default: "" },
});
defineEmits(["clear-filter"]);

function alignOf(c) {
	return c.type === "currency" || c.type === "number"
		? "text-right tabular-nums"
		: c.type === "date"
		? "text-center"
		: "";
}
function show(c, v, isTotal) {
	if (isTotal && typeof v === "string") return v;
	if (c.type === "currency") return money(v);
	if (c.type === "number") return v === null || v === undefined || v === "" ? "" : num(v);
	if (c.type === "date") return ddmmyy(v);
	return v ?? "";
}
</script>
