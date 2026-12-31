"""Data for the glass print formats."""

import frappe
from frappe import _
from frappe.utils import flt

from aqiq_glass.glass import PER_AREA, PER_PERIMETER, SQFT, SQM, get_settings, parse_components


def get_glass_print_lines(doc, row):
	"""The glass and components of a sales row, for all its PCs and in the currency of the document."""
	if not row.get("is_glass_item"):
		return []

	lines = []
	if flt(row.glass_base_rate):
		lines.append(make_line(row.item_name or row.item_code, row.qty, row.glass_base_rate))

	per_piece = {PER_AREA: row.glass_area_per_piece, PER_PERIMETER: row.glass_perimeter_per_piece}
	for d in parse_components(row.glass_components or "[]"):
		qty = d["qty"] * flt(per_piece.get(d["charge_basis"], 1)) * row.glass_pcs
		lines.append(make_line(d["description"], qty, d["rate"] / (flt(doc.get("conversion_rate")) or 1)))

	# The lines add up to the price before discount or margin
	difference = flt(flt(row.rate) - flt(row.price_list_rate), 2)
	if difference:
		lines.append(make_line(_("Discount") if difference < 0 else _("Adjustment"), row.qty, difference))

	if get_settings().hide_component_prices or doc.get("print_without_amount"):
		lines = [d for d in lines if d.rate >= 0]
		for line in lines:
			line.hide_price = True
	return lines


def make_line(description, qty, rate):
	qty, rate = flt(qty, 3), flt(rate, 2)
	return frappe._dict(description=description, qty=qty, rate=rate, amount=flt(qty * rate, 2))


def format_glass_number(value):
	return f"{flt(value, 3):,.10g}"


def get_glass_uom_label(uom):
	return {SQM: "m²", SQFT: "ft²"}.get(uom) or _(uom or "")
