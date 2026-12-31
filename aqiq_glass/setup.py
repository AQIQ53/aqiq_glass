import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from aqiq_glass.shapes import add_default_shapes

SALES_ITEM_DOCTYPES = ("Quotation Item", "Sales Order Item", "Delivery Note Item", "Sales Invoice Item")

IS_GLASS = "eval:doc.is_glass_item"


def _item_fields():
	return [
		{
			"fieldname": "glass_tab",
			"label": "Glass",
			"fieldtype": "Tab Break",
			"insert_after": "allowed_companies",
		},
		{
			"fieldname": "is_glass_item",
			"label": "Is Glass Item",
			"fieldtype": "Check",
			"insert_after": "glass_tab",
			"description": "Sold by area. Height, width and pieces are entered on each sales row.",
		},
		{
			"fieldname": "glass_shape",
			"label": "Default Shape",
			"fieldtype": "Link",
			"options": "Glass Shape",
			"insert_after": "is_glass_item",
			"depends_on": IS_GLASS,
			"description": "Sets how the perimeter is calculated. Can be changed on each sales row. Empty means Rectangle.",
		},
		{
			"fieldname": "glass_components",
			"label": "Default Build-Up",
			"fieldtype": "Table",
			"options": "Glass Item Component",
			"insert_after": "glass_shape",
			"depends_on": IS_GLASS,
			"description": "Copied to each new sales row, where it can be changed.",
		},
	]


def _sales_item_fields(doctype):
	def hidden(fieldname, fieldtype, **kwargs):
		return {
			"fieldname": fieldname,
			"label": fieldname.replace("_", " ").title(),
			"fieldtype": fieldtype,
			"hidden": 1,
			"read_only": 1,
			"print_hide": 1,
			"report_hide": 1,
			**kwargs,
		}

	fields = [
		{
			"fieldname": "glass_section",
			"label": "Glass Size and Build-Up",
			"fieldtype": "Section Break",
			"depends_on": IS_GLASS,
		},
		{
			"fieldname": "glass_shape",
			"label": "Shape",
			"fieldtype": "Link",
			"options": "Glass Shape",
			"link_filters": '[["Glass Shape","disabled","=",0]]',
			"depends_on": IS_GLASS,
			"print_hide": 1,
		},
		{
			"fieldname": "glass_height",
			"label": "Height",
			"fieldtype": "Float",
			"in_list_view": 1,
			"columns": 1,
			"depends_on": IS_GLASS,
			"non_negative": 1,
			"print_hide": 1,
		},
		{
			"fieldname": "glass_width",
			"label": "Width",
			"fieldtype": "Float",
			"in_list_view": 1,
			"columns": 1,
			"depends_on": IS_GLASS,
			"non_negative": 1,
			"print_hide": 1,
		},
		{
			"fieldname": "glass_pcs",
			"label": "PCs",
			"fieldtype": "Int",
			"in_list_view": 1,
			"columns": 1,
			"depends_on": IS_GLASS,
			"print_hide": 1,
		},
		{
			"fieldname": "glass_dimension_unit",
			"label": "Size Unit",
			"fieldtype": "Data",
			"read_only": 1,
			"depends_on": IS_GLASS,
			"print_hide": 1,
		},
		{
			"fieldname": "glass_charged_size",
			"label": "Charged Size",
			"fieldtype": "Data",
			"read_only": 1,
			"depends_on": "eval:doc.is_glass_item && doc.glass_charged_size",
			"print_hide": 1,
			"description": "Height x width, each rounded up as set in Glass Settings.",
		},
		{
			"fieldname": "glass_area_per_piece",
			"label": "Area per Piece",
			"fieldtype": "Float",
			"read_only": 1,
			"depends_on": IS_GLASS,
			"print_hide": 1,
		},
		{
			"fieldname": "glass_perimeter_per_piece",
			"label": "Perimeter per Piece",
			"fieldtype": "Float",
			"read_only": 1,
			"depends_on": IS_GLASS,
			"print_hide": 1,
			"description": "Calculated from the shape, in meters, or in feet when priced per Square Foot.",
		},
		{"fieldname": "glass_column_break", "fieldtype": "Column Break"},
		{
			"fieldname": "glass_edit_components",
			"label": "Edit Components",
			"fieldtype": "Button",
			"depends_on": IS_GLASS,
		},
		{
			"fieldname": "glass_build_up",
			"label": "Size and Build-Up",
			"fieldtype": "Small Text",
			"read_only": 1,
			"depends_on": IS_GLASS,
			"print_hide_if_no_value": 1,
		},
		{
			"fieldname": "glass_base_rate",
			"label": "Base Glass Rate (per area unit)",
			"fieldtype": "Currency",
			"options": "currency",
			"depends_on": IS_GLASS,
			"print_hide": 1,
			"description": "From the price list. Can be changed for this row.",
		},
		{
			"fieldname": "glass_component_rate",
			"label": "Components Rate (per area unit)",
			"fieldtype": "Currency",
			"options": "currency",
			"read_only": 1,
			"depends_on": IS_GLASS,
			"print_hide": 1,
		},
		hidden("is_glass_item", "Check"),
		hidden("glass_components", "Long Text"),
		hidden("glass_size_rounding", "Data"),
		hidden("glass_size_key", "Data"),
		hidden("glass_item_code", "Data"),
		hidden("glass_area_uom", "Data"),
		hidden("glass_list_rate", "Currency", options="currency"),
		hidden("glass_list_key", "Data"),
		hidden("glass_price_key", "Data"),
		hidden("glass_computed_rate", "Currency", options="currency"),
	]
	# the last field before the Quantity and Rate section
	previous = "image" if doctype == "Sales Invoice Item" else "image_view"
	for field in fields:
		field["insert_after"] = previous
		previous = field["fieldname"]
	return fields


def get_custom_fields():
	fields = {"Item": _item_fields()}
	for doctype in SALES_ITEM_DOCTYPES:
		fields[doctype] = _sales_item_fields(doctype)
	return fields


def after_install():
	add_default_shapes()
	sync_custom_fields()
	settings = frappe.get_single("Glass Settings")
	settings.enabled = 1
	settings.pricing_unit = settings.pricing_unit or "Square Meter"
	settings.dimension_unit = settings.dimension_unit or "mm"
	settings.save(ignore_permissions=True)


def after_migrate():
	add_default_shapes()
	# a setting added by an update has no value on sites that already had the app
	if not frappe.db.get_single_value("Glass Settings", "rounding_unit"):
		frappe.db.set_single_value("Glass Settings", "rounding_unit", "mm")
	sync_custom_fields()


def before_uninstall():
	for doctype, fields in get_custom_fields().items():
		frappe.db.delete(
			"Custom Field", {"dt": doctype, "fieldname": ("in", [f["fieldname"] for f in fields])}
		)
		frappe.clear_cache(doctype=doctype)


def sync_custom_fields():
	create_custom_fields(get_custom_fields(), ignore_validate=True)
	set_fields_visibility(is_enabled())


def set_fields_visibility(enabled):
	"""Show the glass fields when the app is active and hide them when it is not. Data is kept."""
	for doctype, fields in get_custom_fields().items():
		for field in fields:
			if field.get("hidden"):
				continue
			frappe.db.set_value(
				"Custom Field",
				{"dt": doctype, "fieldname": field["fieldname"]},
				"hidden",
				0 if enabled else 1,
				update_modified=False,
			)
		frappe.clear_cache(doctype=doctype)


def is_enabled():
	return bool(frappe.db.get_single_value("Glass Settings", "enabled"))


def extend_bootinfo(bootinfo):
	bootinfo.aqiq_glass = {"enabled": is_enabled()}
