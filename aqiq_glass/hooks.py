app_name = "aqiq_glass"
app_title = "Aqiq Glass"
app_publisher = "AQIQ"
app_description = "Glass build-up, sizes and area pricing for ERPNext"
app_email = "info@aqiq.net"
app_license = "mit"
required_apps = ["erpnext"]

after_install = "aqiq_glass.setup.after_install"
after_migrate = "aqiq_glass.setup.after_migrate"
before_uninstall = "aqiq_glass.setup.before_uninstall"

before_request = ["aqiq_glass.item_price.protect_glass_prices"]
before_job = ["aqiq_glass.item_price.protect_glass_prices"]

extend_bootinfo = "aqiq_glass.setup.extend_bootinfo"

jinja = {
	"methods": [
		"aqiq_glass.printing.get_glass_print_lines",
		"aqiq_glass.printing.format_glass_number",
		"aqiq_glass.printing.get_glass_uom_label",
	]
}

_sales_form = "public/js/glass_sales.js"
doctype_js = {
	"Quotation": _sales_form,
	"Sales Order": _sales_form,
	"Delivery Note": _sales_form,
	"Sales Invoice": _sales_form,
}

_sales_events = {
	"before_validate": "aqiq_glass.glass.apply_to_document",
	"after_mapping": "aqiq_glass.glass.sync_pieces_after_mapping",
	"before_update_after_submit": "aqiq_glass.glass.sync_pieces_after_submit",
}
doc_events = {
	"Quotation": _sales_events,
	"Sales Order": _sales_events,
	"Delivery Note": _sales_events,
	"Sales Invoice": _sales_events,
	"Item": {"before_validate": "aqiq_glass.glass.validate_item"},
}
