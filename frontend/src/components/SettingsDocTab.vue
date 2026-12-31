<template>
	<!-- One Settings tab drawn from a settings doctype's own fields (Lab
  Settings, HMIS Stock Settings, ...), so a field added to the doctype shows
  up here without screen code. Saved by the Settings page's one Save button. -->
	<div class="flex max-w-6xl flex-col">
		<p v-if="loadError" class="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">
			{{ loadError }}
		</p>
		<template v-else-if="doc">
			<!-- Settings-page layout: the section name on the left, its fields
      in a card on the right. Uses the full width and gives every group
      the same rhythm instead of bands with a couple of fields each. -->
			<section
				v-for="s in sections"
				:key="s.key"
				class="grid grid-cols-1 gap-3 border-b border-gray-200 py-6 first:pt-0 last:border-b-0 lg:grid-cols-[240px_minmax(0,1fr)] lg:gap-10"
			>
				<h3 class="text-[15px] font-semibold text-gray-900 lg:pt-4">{{ s.label }}</h3>
				<div
					class="grid grid-cols-1 gap-x-6 gap-y-4 rounded-xl border border-gray-200 bg-white p-5 sm:grid-cols-2"
				>
					<template v-for="df in s.fields" :key="df.fieldname">
						<ChildTableEditor
							v-if="isTable(df) && byName[df.options]"
							class="sm:col-span-2"
							:df="df"
							:rows="ensureRows(df)"
							:child-meta="byName[df.options]"
							:parent-doc="doc"
							:readonly="!canSave"
						/>
						<FormField
							v-else-if="!isTable(df)"
							:class="df.fieldtype === 'Check' && 'sm:pt-6'"
							:df="df.description ? { ...df, description: '' } : df"
							:doc="doc"
							:model-value="doc[df.fieldname]"
							:readonly="!canSave || !!df.read_only"
							:required="!!df.reqd"
							id-prefix="st"
							@update:model-value="(v) => (doc[df.fieldname] = v)"
						/>
					</template>
				</div>
			</section>
		</template>
		<p v-else class="text-sm text-gray-500">Loading…</p>
	</div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";
import { call } from "frappe-ui";
import FormField from "@/components/FormField.vue";
import ChildTableEditor from "@/components/ChildTableEditor.vue";
import { errorText } from "@/data/api";
import { getMeta, evalDependsOn } from "@/data/meta";
import { buildLayout, toPayload } from "@/data/formEngine";

const props = defineProps({
	doctype: { type: String, required: true },
	icon: { type: String, default: "settings" },
	canSave: Boolean,
	// Section fieldnames to show (one settings record can be split across
	// two tabs); empty shows every section.
	sections: { type: Array, default: () => [] },
});

const meta = ref(null);
const byName = ref({});
const doc = ref(null);
const snapshot = ref("");
const loadError = ref("");

const isTable = (df) => df.fieldtype === "Table" || df.fieldtype === "Table MultiSelect";

// Desk's sections, each one's fields in Desk order; hidden fields and
// fields whose depends_on is false are left out, as in Desk.
const sections = computed(() => {
	if (!meta.value || !doc.value) return [];
	return buildLayout(meta.value)
		.flatMap((t) => t.sections)
		.map((s, i) => ({
			key: s.df?.fieldname || `s${i}`,
			label: s.label,
			fields: s.columns
				.flat()
				.filter((df) => !df.hidden && evalDependsOn(df.depends_on, doc.value)),
		}))
		.filter((s) => s.fields.length)
		.filter((s) => !props.sections.length || props.sections.includes(s.key));
});

function ensureRows(df) {
	if (!Array.isArray(doc.value[df.fieldname])) doc.value[df.fieldname] = [];
	return doc.value[df.fieldname];
}

const changed = computed(
	() => !!doc.value && JSON.stringify(toPayload(doc.value)) !== snapshot.value
);

async function load() {
	loadError.value = "";
	try {
		const m = await getMeta(props.doctype);
		meta.value = m.meta;
		byName.value = m.byName;
		const d = await call("frappe.client.get", { doctype: props.doctype, name: props.doctype });
		// A never-saved settings record has no values yet: show the doctype's
		// defaults, the same values the code falls back to.
		for (const df of meta.value.fields || [])
			if ((d[df.fieldname] === undefined || d[df.fieldname] === null) && df.default != null)
				d[df.fieldname] = ["Int", "Check"].includes(df.fieldtype)
					? Number(df.default)
					: df.default;
		doc.value = d;
		snapshot.value = JSON.stringify(toPayload(d));
	} catch (err) {
		loadError.value = errorText(err) || `Could not load ${props.doctype}.`;
	}
}

async function save() {
	if (!changed.value) return;
	const saved = await call("frappe.client.save", { doc: toPayload(doc.value) });
	doc.value = saved;
	snapshot.value = JSON.stringify(toPayload(saved));
}

function undo() {
	if (snapshot.value) doc.value = JSON.parse(snapshot.value);
}

onMounted(load);
defineExpose({ changed, save, undo });
</script>
