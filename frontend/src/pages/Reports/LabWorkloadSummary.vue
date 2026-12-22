<template>
	<ReportShell
		title="Lab Workload Summary"
		:roles="meta.roles"
		:loading="loading"
		:error="error"
	>
		<template #actions>
			<div class="flex items-center gap-2">
				<button
					type="button"
					:class="EXP_BTN"
					:disabled="!rows || !rows.length"
					@click="exportAs('Excel')"
				>
					Excel
				</button>
				<button
					type="button"
					:class="EXP_BTN"
					:disabled="!rows || !rows.length"
					@click="exportAs('CSV')"
				>
					CSV
				</button>
			</div>
		</template>

		<template #filters>
			<div class="flex flex-wrap items-end gap-3">
				<div class="grid flex-1 grid-cols-[repeat(auto-fit,minmax(170px,1fr))] items-end gap-3">
					<TextField id="lws-from" v-model="f.from_date" label="From Date" type="date" />
					<TextField id="lws-to" v-model="f.to_date" label="To Date" type="date" />
					<SelectField
						id="lws-group"
						v-model="f.group_by"
						label="Group By"
						:options="['Test', 'Department', 'Sample Type']"
					/>
				</div>
				<button type="button" class="shrink-0" :class="GEN_BTN" @click="generate">Generate</button>
			</div>
		</template>

		<template v-if="rows">
			<SummaryCards :cards="cards" />
			<ReportTable
				:columns="columns"
				:rows="filteredRows"
				:filter-label="FILTER_LABELS[filterKey] || ''"
				empty="Nothing to show"
				@clear-filter="filterKey = ''"
			/>
		</template>
	</ReportShell>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import ReportShell from "@/components/reports/ReportShell.vue";
import ReportTable from "@/components/reports/ReportTable.vue";
import SummaryCards from "@/components/reports/SummaryCards.vue";
import TextField from "@/components/TextField.vue";
import SelectField from "@/components/SelectField.vue";
import { useRunner } from "@/data/reports/useRunner";
import { reportByRoute, GEN_BTN } from "@/data/reports/catalog";
import { money, todayStr } from "@/data/reports/format";
import { exportQueryReport } from "@/data/reports/export";
import {
	QUERY_REPORT_RUN,
	queryReportArgs,
	normaliseColumns,
	normaliseRows,
} from "@/data/reports/queryReport";

// Desk script report: metta/laboratory/report/lab_workload_summary.
const REPORT = "Lab Workload Summary";
const meta = reportByRoute("ReportsLabWorkloadSummary");
const EXP_BTN =
	"h-9 rounded-md border border-gray-300 bg-white px-3 text-sm font-semibold hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50";

const { loading, error, run } = useRunner();
// lab_workload_summary.js: month start to today, grouped by test.
const f = reactive({
	from_date: `${todayStr().slice(0, 8)}01`,
	to_date: todayStr(),
	group_by: "Test",
});
const columns = ref([]);
const rows = ref(null);

async function generate() {
	const r = await run(QUERY_REPORT_RUN, queryReportArgs(REPORT, f));
	if (!r) return;
	columns.value = normaliseColumns(r.columns);
	rows.value = normaliseRows(r.result, columns.value);
}
generate();

function exportAs(format) {
	exportQueryReport(REPORT, f, format);
}

const filterKey = ref("");
function toggleFilter(key) {
	filterKey.value = filterKey.value === key ? "" : key;
}
const FILTER_LABELS = { late: "Has late tests only" };
const filteredRows = computed(() => {
	const r = rows.value;
	if (!r) return r;
	if (filterKey.value === "late") return r.filter((x) => Number(x.late) > 0);
	return r;
});

const cards = computed(() => {
	const r = rows.value || [];
	const sum = (k) => r.reduce((s, x) => s + Number(x[k] || 0), 0);
	const totalTests = sum("total");
	const totalLate = sum("late");
	// Weighted by each row's own test count, not a plain mean of averages.
	const weightedTat = r.reduce((s, x) => s + Number(x.avg_tat || 0) * Number(x.total || 0), 0);
	const overallAvgTat = totalTests ? weightedTat / totalTests : 0;
	return [
		{ label: "Total Tests", value: totalTests },
		{
			label: "Total Late",
			value: totalLate,
			tone: totalLate > 0 ? "bad" : undefined,
			click: () => toggleFilter("late"),
			active: filterKey.value === "late",
			clickLabel: "View departments",
		},
		{ label: "Overall Avg TAT", value: overallAvgTat.toFixed(1) },
		{ label: "Total Income", value: money(sum("income")) },
	];
});
</script>
