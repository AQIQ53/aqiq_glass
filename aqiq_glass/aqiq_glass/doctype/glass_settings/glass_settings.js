frappe.ui.form.on("Glass Settings", {
	refresh(frm) {
		frm.saved_enabled = frm.doc.enabled;
	},
	after_save(frm) {
		if (frm.saved_enabled !== frm.doc.enabled) {
			frappe.ui.toolbar.clear_cache();
		}
	},
});
