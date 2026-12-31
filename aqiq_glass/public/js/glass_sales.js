// Glass size and build-up on sales rows. The arithmetic is done by aqiq_glass.glass on the server.
(() => {
	if (!frappe.boot.aqiq_glass?.enabled) return;

	const HEADER_FIELDS = [
		"doctype",
		"company",
		"currency",
		"conversion_rate",
		"plc_conversion_rate",
		"selling_price_list",
		"customer",
		"quotation_to",
		"party_name",
		"transaction_date",
		"posting_date",
		"is_return",
	];
	const AREA_LABEL = { "Square Meter": __("Square Meter"), "Square Foot": __("Square Foot") };
	// This file is loaded once for each of the four forms
	const bound = (window.aqiq_glass_bound = window.aqiq_glass_bound || new Set());
	const PERIMETER_UNIT = { "Square Meter": "Meter", "Square Foot": "Foot" };
	const LENGTH_IN_M = { mm: 0.001, cm: 0.01, m: 1, inch: 0.0254, ft: 0.3048 };
	const timers = {};
	const latest = {};

	const is_draft_row = (row) => row && row.item_code && !row.docstatus && !row.is_free_item;

	function schedule(frm, cdt, cdn) {
		clearTimeout(timers[cdn]);
		// ERPNext may still be fetching the item or its price, so wait for it to finish
		timers[cdn] = setTimeout(() => frappe.after_ajax(() => recalculate(frm, cdt, cdn)), 200);
	}

	async function recalculate(frm, cdt, cdn) {
		const row = locals[cdt]?.[cdn];
		if (!is_draft_row(row)) return;

		const request = (latest[cdn] = (latest[cdn] || 0) + 1);
		const header = {};
		HEADER_FIELDS.forEach((f) => (header[f] = frm.doc[f]));
		const { message: values } = await frappe.call({
			method: "aqiq_glass.glass.calculate",
			args: { doc: header, row },
		});

		const current = locals[cdt]?.[cdn];
		if (!values || !current || request !== latest[cdn]) return;
		if (!values.is_glass_item && !current.is_glass_item) return;

		const price_changed = flt(values.price_list_rate) !== flt(current.price_list_rate);
		const changed = Object.keys(values).some((f) => (values[f] ?? "") !== (current[f] ?? ""));
		if (!changed) return;

		// Assigned directly: the qty and uom events would fetch the plain price list rate again
		Object.assign(current, values);
		frm.cscript.conversion_factor(frm.doc, cdt, cdn, true);
		if (price_changed) {
			frm.cscript.price_list_rate(frm.doc, cdt, cdn);
		} else {
			frm.cscript.calculate_taxes_and_totals();
		}
		frm.dirty();
		frm.refresh_field("items");
		const open_form = frm.fields_dict.items.grid.grid_rows_by_docname[cdn]?.grid_form;
		open_form?.layout?.refresh(current);
	}

	// ERPNext resets the rate or qty in several places. Recalculate only when it really did.
	function check(frm, cdt, cdn) {
		const row = locals[cdt]?.[cdn];
		if (!is_draft_row(row) || !row.is_glass_item) return;
		const expected_qty = flt(row.glass_area_per_piece * row.glass_pcs, precision("qty", row));
		if (
			flt(row.price_list_rate) !== flt(row.glass_computed_rate) ||
			(expected_qty && flt(row.qty) !== expected_qty) ||
			row.uom !== row.glass_area_uom
		) {
			schedule(frm, cdt, cdn);
		}
	}

	function edit_components(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const read_only = row.docstatus !== 0 || frm.is_read_only?.() ? 1 : 0;
		const currency = frappe.get_doc(":Company", frm.doc.company)?.default_currency;
		const data = JSON.parse(row.glass_components || "[]").map((d, i) => ({ ...d, idx: i + 1 }));

		const get_unit = (basis) =>
			basis === "Per Piece" ? null : basis === "Per Perimeter" ? PERIMETER_UNIT[row.uom] : row.uom;
		// Rows saved before perimeter charges existed have no stored perimeter
		const perimeter =
			flt(row.glass_perimeter_per_piece) ||
			(2 * (flt(row.glass_height) + flt(row.glass_width)) * (LENGTH_IN_M[row.glass_dimension_unit] || 0)) /
				(row.uom === "Square Foot" ? 0.3048 : 1);
		// What a component costs for one piece, and for all the pieces of this row
		const set_totals = (line) => {
			const measure = {
				"Per Area": flt(row.glass_area_per_piece),
				"Per Perimeter": perimeter,
				"Per Piece": 1,
			}[line.charge_basis || "Per Area"];
			line.one_piece = flt(flt(line.qty) * flt(line.rate) * measure, 2);
			line.all_pieces = flt(line.one_piece * cint(row.glass_pcs), 2);
		};
		data.forEach(set_totals);
		function update_total() {
			const line = this.doc || this.grid_row?.doc;
			if (!line) return;
			line[this.df.fieldname] = this.get_value();
			set_totals(line);
			this.grid_row?.refresh_field("one_piece");
			this.grid_row?.refresh_field("all_pieces");
		}

		const dialog = new frappe.ui.Dialog({
			title: __("Glass Components: {0}", [row.item_code]),
			size: "extra-large",
			fields: [
				{
					fieldtype: "HTML",
					// The desk centers the last grid column, which is meant for a button
					options: `<style>
						.glass-components .grid-row > .row .col:last-child { display: block; text-align: right; }
						.glass-components .grid-row .col:last-child .field-area .form-control:disabled { width: 100%; }
					</style><p class="text-muted">${__(
						"Enter the components of 1 PC. The app multiplies them by the {3} PCs of this row. Rates are in {0}: Per Area is per {1}, Per Perimeter is per {2}. Leave Component empty to add your own.",
						[
							currency || __("company currency"),
							AREA_LABEL[row.uom] || "",
							__(PERIMETER_UNIT[row.uom] || ""),
							cint(row.glass_pcs),
						]
					)}</p>`,
				},
				{
					fieldname: "components",
					fieldtype: "Table",
					label: __("Components"),
					cannot_add_rows: read_only,
					cannot_delete_rows: read_only,
					in_place_edit: !read_only,
					data,
					get_data: () => data,
					fields: [
						{
							fieldname: "component",
							fieldtype: "Link",
							options: "Glass Component",
							label: __("Component"),
							in_list_view: 1,
							columns: 2,
							read_only,
							only_select: 1,
							get_query: () => ({ filters: { disabled: 0 } }),
							async onchange() {
								const line = this.doc || this.grid_row?.doc;
								const name = this.get_value();
								if (!line || !name || line.loaded_component === name) return;
								line.loaded_component = name;
								const { message } = await frappe.call({
									method: "aqiq_glass.glass.get_component",
									args: { component: name, uom: row.uom },
								});
								Object.assign(line, message, { qty: line.qty || 1 });
								set_totals(line);
								dialog.fields_dict.components.grid.refresh();
							},
						},
						{
							fieldname: "description",
							fieldtype: "Data",
							label: __("Description"),
							in_list_view: 1,
							columns: 2,
							reqd: 1,
							read_only,
						},
						{
							fieldname: "charge_basis",
							fieldtype: "Select",
							options: "Per Area\nPer Perimeter\nPer Piece",
							default: "Per Area",
							label: __("Charge"),
							in_list_view: 1,
							columns: 2,
							reqd: 1,
							read_only,
							onchange: update_total,
						},
						{
							fieldname: "qty",
							fieldtype: "Float",
							default: 1,
							label: __("Qty in 1 PC"),
							in_list_view: 1,
							columns: 1,
							reqd: 1,
							read_only,
							onchange: update_total,
						},
						{
							fieldname: "rate",
							fieldtype: "Float",
							label: __("Rate"),
							in_list_view: 1,
							columns: 1,
							read_only,
							onchange: update_total,
						},
						{
							fieldname: "one_piece",
							fieldtype: "Float",
							precision: 2,
							label: __("Amount for 1 PC"),
							in_list_view: 1,
							columns: 1,
							read_only: 1,
						},
						{
							fieldname: "all_pieces",
							fieldtype: "Float",
							precision: 2,
							label: __("Total for {0} PCs", [cint(row.glass_pcs)]),
							in_list_view: 1,
							columns: 1,
							read_only: 1,
						},
					],
				},
			],
			primary_action_label: read_only ? __("Close") : __("Apply"),
			primary_action() {
				if (!read_only) {
					const lines = (dialog.fields_dict.components.grid.get_data() || []).filter(
						(d) => d.component || d.description
					);
					const bad = lines.find((d) => flt(d.qty) <= 0 || flt(d.rate) < 0);
					if (bad) {
						frappe.show_alert({
							message: __("Check the qty and rate of {0}", [
								frappe.utils.escape_html(bad.description || bad.component),
							]),
							indicator: "red",
						});
						return;
					}
					row.glass_components = JSON.stringify(
						lines.map((d) => ({
							component: d.component || null,
							description: d.description || d.component,
							charge_basis: d.charge_basis || "Per Area",
							qty: flt(d.qty),
							rate: flt(d.rate),
							unit: get_unit(d.charge_basis),
						}))
					);
					frm.dirty();
					recalculate(frm, cdt, cdn);
				}
				dialog.hide();
			},
		});
		dialog.$wrapper.addClass("glass-components");
		dialog.show();
	}

	const row_events = {
		item_code: schedule,
		glass_shape: schedule,
		glass_height: schedule,
		glass_width: schedule,
		glass_pcs: schedule,
		glass_base_rate: schedule,
		uom: schedule,
		qty: check,
		rate: check,
		price_list_rate: check,
		glass_edit_components: edit_components,
	};
	const recheck_all = (frm) =>
		(frm.doc.items || []).forEach((d) => d.is_glass_item && schedule(frm, d.doctype, d.name));

	["Quotation", "Sales Order", "Delivery Note", "Sales Invoice"].forEach((doctype) => {
		if (bound.has(doctype)) return;
		bound.add(doctype);
		frappe.ui.form.on(`${doctype} Item`, row_events);
		frappe.ui.form.on(doctype, {
			currency: recheck_all,
			selling_price_list: recheck_all,
			customer: recheck_all,
			party_name: recheck_all,
		});
	});
})();
