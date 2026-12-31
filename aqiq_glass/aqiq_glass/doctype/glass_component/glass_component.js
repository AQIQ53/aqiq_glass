frappe.ui.form.on("Glass Component", {
	refresh: set_units,
	charge_basis: set_units,
});

function set_units(frm) {
	const units = {
		"Per Area": ["Square Meter", "Square Foot"],
		"Per Perimeter": ["Meter", "Foot"],
	}[frm.doc.charge_basis];
	if (!units) return;
	frm.set_df_property("rate_unit", "options", units);
	if (!units.includes(frm.doc.rate_unit)) {
		frm.set_value("rate_unit", units[0]);
	}
}
