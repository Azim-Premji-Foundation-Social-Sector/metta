<template>
	<!-- A logo chosen from Frappe's File list (public images), so the same
  file is used for everyone. A new image can still be added from the
  dialog; it goes into the File list first. -->
	<div class="flex items-center gap-3">
		<span
			class="flex h-14 w-14 shrink-0 items-center justify-center rounded-lg border border-dashed border-gray-300 bg-gray-50 p-1"
		>
			<img
				v-if="modelValue || defaultSrc"
				:src="modelValue || defaultSrc"
				alt=""
				class="h-full w-full object-contain"
			/>
			<LucideIcon v-else name="building-2" class="h-5 w-5 text-gray-300" />
		</span>
		<div class="flex flex-col gap-1.5">
			<button
				type="button"
				class="flex h-8 items-center gap-1.5 rounded-md bg-gray-100 px-3 text-sm font-medium hover:bg-gray-200 disabled:opacity-60"
				:disabled="!canSave"
				@click="openPicker"
			>
				<LucideIcon name="images" class="h-4 w-4" />Choose logo
			</button>
			<button
				v-if="modelValue"
				type="button"
				class="text-left text-xs text-gray-600 hover:underline"
				:disabled="!canSave"
				@click="$emit('update:modelValue', '')"
			>
				Use default logo
			</button>
		</div>
	</div>

	<AppDialog v-model="open" title="Choose a logo" size="lg">
		<div class="flex flex-col gap-3">
			<TextField id="logo_search" v-model="search" label="Search files" />
			<p v-if="loadError" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
				{{ loadError }}
			</p>
			<p v-else-if="loading" class="text-sm text-gray-600">Loading…</p>
			<p v-else-if="!shown.length" class="text-sm text-gray-600">
				No images in the File list yet. Use "Upload new image".
			</p>
			<div v-else class="grid grid-cols-3 gap-3 sm:grid-cols-4">
				<button
					v-for="f in shown"
					:key="f.name"
					type="button"
					class="flex flex-col items-center gap-1.5 rounded-lg border p-2 text-xs hover:border-brand-500"
					:class="
						f.file_url === modelValue
							? 'border-brand-700 ring-2 ring-brand-200'
							: 'border-gray-200'
					"
					@click="pick(f.file_url)"
				>
					<span class="flex h-16 w-full items-center justify-center bg-gray-50">
						<img :src="f.file_url" alt="" class="max-h-16 max-w-full object-contain" />
					</span>
					<span class="w-full truncate text-gray-700" :title="f.file_name">{{
						f.file_name
					}}</span>
				</button>
			</div>
		</div>
		<template #footer>
			<label
				class="flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-gray-300 px-3 text-sm font-medium hover:bg-gray-50"
				:class="uploading && 'pointer-events-none opacity-60'"
			>
				<LucideIcon name="upload" class="h-4 w-4" />{{
					uploading ? "Uploading…" : "Upload new image"
				}}
				<input
					type="file"
					accept="image/*"
					class="sr-only"
					:disabled="uploading"
					@change="upload($event.target.files[0])"
				/>
			</label>
		</template>
	</AppDialog>
</template>

<script setup>
import { computed, ref } from "vue";
import { call } from "frappe-ui";
import AppDialog from "@/components/AppDialog.vue";
import LucideIcon from "@/components/LucideIcon.vue";
import TextField from "@/components/TextField.vue";
import { errorText } from "@/data/api";

defineProps({
	modelValue: { type: String, default: "" },
	// Shown when no logo is chosen (the app's own logo), else an icon.
	defaultSrc: { type: String, default: "" },
	canSave: Boolean,
});
const emit = defineEmits(["update:modelValue"]);

const IMAGE = /\.(png|jpe?g|svg|webp|gif)$/i;
const open = ref(false);
const files = ref([]);
const search = ref("");
const loading = ref(false);
const loadError = ref("");
const uploading = ref(false);

const shown = computed(() => {
	const q = search.value.trim().toLowerCase();
	return files.value.filter((f) => !q || (f.file_name || "").toLowerCase().includes(q));
});

async function openPicker() {
	open.value = true;
	search.value = "";
	loading.value = true;
	loadError.value = "";
	try {
		// Public files only: a private file would not show on the login page
		// or to other users.
		const rows = await call("frappe.client.get_list", {
			doctype: "File",
			filters: { is_private: 0, is_folder: 0 },
			fields: ["name", "file_name", "file_url"],
			order_by: "creation desc",
			limit_page_length: 300,
		});
		files.value = (rows || []).filter((f) => IMAGE.test(f.file_url || ""));
	} catch (err) {
		loadError.value = errorText(err) || "Could not load the File list.";
	} finally {
		loading.value = false;
	}
}

function pick(url) {
	emit("update:modelValue", url);
	open.value = false;
}

// Frappe's own upload endpoint, as a public file, so it joins the File list.
async function upload(file) {
	if (!file) return;
	uploading.value = true;
	loadError.value = "";
	try {
		const fd = new FormData();
		fd.append("file", file, file.name);
		fd.append("is_private", "0");
		const res = await fetch("/api/method/upload_file", {
			method: "POST",
			headers: window.csrf_token ? { "X-Frappe-CSRF-Token": window.csrf_token } : {},
			body: fd,
		});
		const data = await res.json();
		if (!res.ok) throw new Error(data?._server_messages || data?.exception || "Upload failed");
		pick(data.message.file_url);
	} catch (err) {
		loadError.value = errorText(err) || "Upload failed.";
	} finally {
		uploading.value = false;
	}
}
</script>
