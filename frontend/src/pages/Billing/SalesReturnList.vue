<template>
	<AppLayout title="Sales Return">
		<template #actions>
			<router-link
				v-if="canCreate"
				:to="{ name: 'BillingSalesReturnForm', params: { name: 'new' } }"
				class="flex h-9 items-center rounded-md bg-brand-700 px-4 text-sm font-semibold text-white hover:bg-brand-800"
				>New Return</router-link
			>
		</template>
		<DataList
			doctype="Sales Return"
			:tabs="TABS"
			:row-route="(r) => ({ name: 'BillingSalesReturnForm', params: { name: r.name } })"
		/>
	</AppLayout>
</template>

<script setup>
import { onMounted, ref } from "vue";
import AppLayout from "@/components/AppLayout.vue";
import DataList from "@/components/DataList.vue";
import { getPerms } from "@/data/billing/docApi";
import { session } from "@/data/session";

const TABS = [
	{ label: "Draft", filters: [["docstatus", "=", 0]] },
	{ label: "Submitted", filters: [["docstatus", "=", 1]] },
	{ label: "Cancelled", filters: [["docstatus", "=", 2]] },
	{ label: "All", filters: [] },
];

// Only roles with create on Sales Return see New. Pharmacy Staff have it for
// separate counters only (sales_return.has_permission refuses it otherwise).
const canCreate = ref(false);
onMounted(async () => {
	const create = !!(await getPerms("Sales Return").catch(() => ({}))).create;
	const pharmacyOnly =
		session.roles.includes("Pharmacy Staff") && !session.roles.includes("System Manager");
	canCreate.value = create && (!pharmacyOnly || !!session.billing?.separate_counters);
});
</script>
