"""Data for the glass print formats."""

import frappe
from frappe.utils import flt

from aqiq_glass.glass import SQFT, SQM, parse_components

SHORT_UNITS = {SQM: "m²", SQFT: "ft²"}


def get_glass_print_details(row):
	"""Size and components of a sales row, or None when it is not a glass row. Component prices stay internal."""
	if not row.get("is_glass_item"):
		return None
	return frappe._dict(
		height=format_number(row.glass_height),
		width=format_number(row.glass_width),
		pcs=row.glass_pcs,
		unit=row.glass_dimension_unit,
		components=[
			d["description"] if d["qty"] == 1 else f"{d['qty']:g} × {d['description']}"
			for d in parse_components(row.glass_components or "[]")
		],
	)


def get_short_unit(uom):
	return SHORT_UNITS.get(uom) or frappe._(uom or "")


def format_number(value):
	return f"{flt(value, 3):,.10g}"
