frappe.ui.form.on("Glass Shape", {
	refresh: show_example,
	perimeter_formula: show_example,
	area_formula: show_example,
	example_height: show_example,
	example_width: show_example,
});

function show_example(frm) {
	const { perimeter_formula, area_formula, example_height, example_width } = frm.doc;
	if (!perimeter_formula || !example_height || !example_width) return;
	frappe.call({
		method: "aqiq_glass.glass.get_shape_example",
		args: { perimeter_formula, area_formula, height: example_height, width: example_width },
		callback: ({ message }) => {
			if (!message) return;
			frm.get_field("example_result").html(
				`<p>${__("Perimeter: {0} mm ({1} m). Charged area: {2} m².", [
					`<b>${message.perimeter_mm}</b>`,
					message.perimeter_m,
					message.area_sqm,
				])}</p>`
			);
		},
	});
}
