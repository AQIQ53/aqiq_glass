"""Glass sizes, build-up and pricing for sales documents.

All the arithmetic lives here. The form calls `calculate` for a live result, and every save runs the same
code again, so imports, the API and the desk all give the same quantity and price.

	area per piece = height x width, in the row's area unit, each side first rounded up if the settings say so
	perimeter      = from the formula of the glass shape, 2 x (height + width) for a rectangle
	qty            = area per piece x PCs
	price          = base glass rate + components, per area unit
"""

import hashlib
import json
import math

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

from aqiq_glass.item_price import protect_glass_prices
from aqiq_glass.shapes import RECTANGLE, evaluate, get_area, get_perimeter

SQM = "Square Meter"
SQFT = "Square Foot"
AREA_IN_SQM = {SQM: 1.0, SQFT: 0.09290304}
LENGTH_IN_M = {"mm": 0.001, "cm": 0.01, "m": 1.0, "inch": 0.0254, "ft": 0.3048}
PER_AREA = "Per Area"
PER_PIECE = "Per Piece"
PER_PERIMETER = "Per Perimeter"
# Perimeter rates are per meter beside Square Meter and per foot beside Square Foot
PERIMETER_IN_M = {"Meter": 1.0, "Foot": 0.3048}
PERIMETER_UNIT = {SQM: "Meter", SQFT: "Foot"}

# Links back to the row that this row was made from. Its agreed base rate is not looked up again.
SOURCE_FIELDS = {
	"Sales Order Item": ("quotation_item",),
	"Delivery Note Item": ("so_detail", "si_detail", "dn_detail"),
	"Sales Invoice Item": ("so_detail", "dn_detail", "sales_invoice_item"),
}

GLASS_FIELDS = (
	"is_glass_item",
	"glass_height",
	"glass_width",
	"glass_pcs",
	"glass_dimension_unit",
	"glass_shape",
	"glass_size_rounding",
	"glass_size_key",
	"glass_charged_size",
	"glass_area_per_piece",
	"glass_perimeter_per_piece",
	"glass_build_up",
	"glass_base_rate",
	"glass_component_rate",
	"glass_components",
	"glass_item_code",
	"glass_area_uom",
	"glass_list_rate",
	"glass_list_key",
	"glass_price_key",
	"glass_computed_rate",
)
CALCULATED_FIELDS = (*GLASS_FIELDS, "uom", "conversion_factor", "qty", "price_list_rate")


def get_settings():
	return frappe.get_cached_doc("Glass Settings")


def is_enabled():
	return bool(cint(get_settings().enabled))


# ---------------------------------------------------------------- document events


def apply_to_document(doc, method=None):
	if not is_enabled():
		return

	protect_glass_prices()

	# Imported and API documents can arrive before ERPNext has set their exchange rates
	if not (flt(doc.get("conversion_rate")) and flt(doc.get("plc_conversion_rate"))):
		doc.set_price_list_currency("Selling")

	for row in doc.get("items") or []:
		if not row.item_code or row.get("is_free_item"):
			continue
		old_rate = flt(row.price_list_rate)
		was_priced = bool(row.get("glass_price_key"))
		if not calculate_row(doc, row):
			continue

		if not row.glass_area_per_piece or not row.glass_pcs:
			if doc.get("is_debit_note"):
				continue
			frappe.throw(
				_(
					"Row {0}: enter the height, width and PCs of {1}. The size must give an area above zero."
				).format(row.idx, frappe.bold(row.item_code)),
				title=_("Glass Size Missing"),
			)

		# A typed-in rate stands while the price behind it is unchanged
		price_changed = flt(row.price_list_rate) != old_rate
		if price_changed and (old_rate or was_priced or not flt(row.rate)):
			row.rate = get_selling_rate(row)


def sync_pieces_after_mapping(doc, method=None, source_doc=None):
	"""A partly delivered or billed row arrives with the remaining qty. Bring its PCs in line."""
	if is_enabled():
		for row in doc.get("items") or []:
			pieces = get_pieces_from_qty(row)
			if pieces is not None:
				row.glass_pcs = round(pieces)


def sync_pieces_after_submit(doc, method=None):
	"""Update Items on a submitted order changes the qty directly."""
	if not is_enabled():
		return
	for row in doc.get("items") or []:
		pieces = get_pieces_from_qty(row)
		if pieces is None or round(pieces) == row.glass_pcs and is_whole(pieces):
			continue
		if not is_whole(pieces):
			frappe.throw(
				_("Row {0}: qty {1} is not a whole number of pieces. One piece of {2} is {3} {4}.").format(
					row.idx, row.qty, frappe.bold(row.item_code), row.glass_area_per_piece, row.uom
				),
				title=_("Glass Quantity"),
			)
		row.glass_pcs = round(pieces)
		row.glass_build_up = describe(row, parse_components(row.glass_components))
		row.db_set({"glass_pcs": row.glass_pcs, "glass_build_up": row.glass_build_up}, update_modified=False)


def get_pieces_from_qty(row):
	if not row.get("is_glass_item") or not flt(row.get("glass_area_per_piece")):
		return None
	return flt(row.qty) / flt(row.glass_area_per_piece)


def is_whole(number):
	return abs(number - round(number)) < 0.001


def validate_item(doc, method=None):
	"""Glass is stocked by area. Add the other area unit so that it can be sold in either."""
	if not doc.get("is_glass_item") or not is_enabled():
		return
	if doc.stock_uom not in AREA_IN_SQM:
		frappe.throw(
			_("A glass item needs {0} or {1} as its Default Unit of Measure.").format(
				frappe.bold(_(SQM)), frappe.bold(_(SQFT))
			),
			title=_("Glass Item"),
		)
	existing = {d.uom for d in doc.get("uoms") or []}
	for uom in AREA_IN_SQM:
		if uom != doc.stock_uom and uom not in existing:
			doc.append("uoms", {"uom": uom, "conversion_factor": area_factor(uom, doc.stock_uom)})


# ---------------------------------------------------------------- calculation


def calculate_row(doc, row):
	"""Set the glass values, qty and price list rate of one row. Returns False for other items."""
	item = frappe.get_cached_value(
		"Item", row.item_code, ["is_glass_item", "stock_uom", "glass_shape"], as_dict=True
	)
	if not item or not item.is_glass_item:
		if row.get("is_glass_item"):
			row.update(dict.fromkeys(GLASS_FIELDS))
		return False

	settings = get_settings()
	first_time = not row.get("glass_item_code")
	item_changed = not first_time and row.glass_item_code != row.item_code

	row.is_glass_item = 1
	row.glass_item_code = row.item_code
	row.glass_dimension_unit = row.get("glass_dimension_unit") or settings.dimension_unit
	if first_time and not row.get("glass_size_rounding"):
		row.glass_size_rounding = get_size_rounding(settings)
	set_shape(row, item, first_time, item_changed)
	if item_changed:
		row.glass_components = None
		row.glass_base_rate = 0
		row.glass_list_key = None

	set_area_unit(row, item, settings, use_default=first_time or item_changed)
	set_quantity(doc, row)

	if row.get("glass_components") in (None, ""):
		components = get_default_components(row.item_code)
	else:
		components = parse_components(row.glass_components)
	for component in components:
		convert_component(component, row.uom)
	row.glass_components = json.dumps(components)
	row.glass_build_up = describe(row, components)

	set_base_rate(doc, row, item)
	set_price(doc, row, components)
	return True


def set_area_unit(row, item, settings, use_default):
	if item.stock_uom not in AREA_IN_SQM:
		frappe.throw(
			_("{0} is a glass item, so its Default Unit of Measure must be {1} or {2}.").format(
				frappe.bold(row.item_code), _(SQM), _(SQFT)
			)
		)
	if use_default:
		row.uom = settings.pricing_unit
	elif row.uom not in AREA_IN_SQM:
		frappe.throw(
			_("Row {0}: glass is sold per {1} or {2}, not per {3}.").format(
				row.idx, _(SQM), _(SQFT), row.uom or _("empty unit")
			)
		)
	row.stock_uom = item.stock_uom
	row.conversion_factor = area_factor(row.uom, item.stock_uom)


def set_quantity(doc, row):
	unit = LENGTH_IN_M[row.glass_dimension_unit]
	height, width = flt(row.get("glass_height")) * unit, flt(row.get("glass_width")) * unit
	key = make_key(row.glass_shape, height, width, row.get("glass_size_rounding"), row.uom)
	# A formula that is changed in the master does not change the rows that were priced with the old one
	if key != row.get("glass_size_key"):
		measure_piece(doc, row, height, width)
		row.glass_size_key = key

	pieces = cint(row.get("glass_pcs"))
	row.glass_pcs = -abs(pieces) if doc.get("is_return") else abs(pieces)
	if row.glass_area_per_piece and row.glass_pcs:
		row.qty = flt(row.glass_area_per_piece * row.glass_pcs, get_precision(doc, row, "qty"))


def measure_piece(doc, row, height, width):
	step = get_step_in_m(row.get("glass_size_rounding"))
	charged_height, charged_width = round_up(height, step), round_up(width, step)
	row.glass_charged_size = describe_charged_size(row, charged_height, charged_width) if step else None
	area = 0
	perimeter = 0
	if height and width:
		area = get_area(row.glass_shape, charged_height, charged_width) / AREA_IN_SQM[row.uom]
		perimeter = get_perimeter(row.glass_shape, height, width) / PERIMETER_IN_M[PERIMETER_UNIT[row.uom]]
	row.glass_perimeter_per_piece = flt(perimeter, get_precision(doc, row, "glass_perimeter_per_piece"))
	# Rounded per piece, so that part deliveries always add up to the ordered qty
	row.glass_area_per_piece = flt(area, get_precision(doc, row, "qty"))


def set_shape(row, item, first_time, item_changed):
	if item_changed or (first_time and not row.get("glass_shape")):
		row.glass_shape = item.glass_shape
	if not row.get("glass_shape") and frappe.db.exists("Glass Shape", RECTANGLE, cache=True):
		row.glass_shape = RECTANGLE


def get_size_rounding(settings):
	step = flt(settings.rounding_step)
	return f"{step:.10g} {settings.rounding_unit or 'mm'}" if step > 0 else None


def get_step_in_m(rounding):
	"""The row keeps its rounding as text, such as 152.4 mm."""
	step, _separator, unit = cstr(rounding).partition(" ")
	return flt(step) * LENGTH_IN_M.get(unit, 0)


def round_up(length, step):
	"""The next full step. A length that is already on a step, give or take a rounding error, stays."""
	return math.ceil(length / step - 0.0001) * step if step else length


def describe_charged_size(row, height, width):
	unit = "ft" if row.glass_size_rounding.endswith("inch") else "mm"
	return f"{height / LENGTH_IN_M[unit]:.10g} x {width / LENGTH_IN_M[unit]:.10g} {unit}"


def set_base_rate(doc, row, item):
	"""Take the base rate from the price list, and keep a rate that the user typed over it."""
	old_uom = row.get("glass_area_uom")
	uom_changed = bool(old_uom and old_uom != row.uom)
	is_overridden = flt(row.get("glass_base_rate")) != flt(row.get("glass_list_rate"))
	is_mapped = any(row.get(f) for f in SOURCE_FIELDS.get(row.get("doctype"), ()))
	key = make_key(row.item_code, get_price_list(doc), doc.get("currency"), get_customer(doc))
	key_changed = key != row.get("glass_list_key")

	if uom_changed:
		row.glass_base_rate = convert_rate(row.glass_base_rate, old_uom, row.uom)

	if (key_changed and not is_mapped) or uom_changed:
		is_new = not row.get("glass_list_key")
		list_rate = get_list_rate(doc, row, item)
		row.glass_list_rate = flt(list_rate)
		keep_typed_rate = is_overridden and (is_new or not key_changed) and flt(row.get("glass_base_rate"))
		if list_rate is not None and not keep_typed_rate and not (is_mapped and uom_changed):
			row.glass_base_rate = list_rate

	row.glass_base_rate = flt(row.get("glass_base_rate"), get_precision(doc, row, "price_list_rate"))
	row.glass_list_rate = flt(row.get("glass_list_rate"), get_precision(doc, row, "price_list_rate"))
	row.glass_list_key = key
	row.glass_area_uom = row.uom


def set_price(doc, row, components):
	inputs = [
		row.item_code,
		row.uom,
		doc.get("currency"),
		row.glass_area_per_piece,
		flt(row.glass_base_rate),
		[(c["charge_basis"], c["qty"], c["rate"]) for c in components],
	]
	# Only added when used, so that rows priced before perimeter charges existed keep their key
	if any(c["charge_basis"] == PER_PERIMETER for c in components):
		inputs.append(row.glass_perimeter_per_piece)
	key = make_key(*inputs)
	# Nothing that sets the price has changed, so an exchange rate update leaves it alone
	if key != row.get("glass_price_key"):
		precision = get_precision(doc, row, "price_list_rate")
		company_rate = sum(component_rate(c, row) for c in components)
		row.glass_component_rate = flt(company_rate / (flt(doc.get("conversion_rate")) or 1), precision)
		row.glass_computed_rate = flt(row.glass_base_rate + row.glass_component_rate, precision)
		row.glass_price_key = key
	row.price_list_rate = flt(row.glass_computed_rate)


def component_rate(component, row):
	"""Charge of a component per area unit, in company currency."""
	charge = flt(component["qty"]) * flt(component["rate"])
	if component["charge_basis"] == PER_AREA:
		return charge
	if component["charge_basis"] == PER_PERIMETER:
		charge *= flt(row.glass_perimeter_per_piece)
	# Charged on every piece: divided by the area here, it is multiplied back by area x PCs in the qty
	return charge / flt(row.glass_area_per_piece) if flt(row.glass_area_per_piece) else 0


def get_selling_rate(row):
	"""Apply the row's margin and discount to its new price, as ERPNext does."""
	rate = flt(row.price_list_rate)
	margin = flt(row.get("margin_rate_or_amount"))
	if margin and row.get("margin_type") == "Percentage":
		rate += rate * margin / 100
	elif row.get("margin_type") == "Amount":
		rate += margin
	if flt(row.get("discount_percentage")):
		rate -= rate * flt(row.discount_percentage) / 100
	else:
		rate -= flt(row.get("discount_amount"))
	return flt(max(rate, 0), row.precision("rate"))


# ---------------------------------------------------------------- components


def get_default_components(item_code):
	components = []
	for d in frappe.get_cached_doc("Item", item_code).get("glass_components") or []:
		component = get_component_values(d.component)
		component["qty"] = flt(d.qty) or 1
		components.append(component)
	return components


def get_component_values(name):
	doc = frappe.get_cached_doc("Glass Component", name)
	return {
		"component": doc.name,
		"description": doc.component_name,
		"charge_basis": doc.charge_basis,
		"qty": 1.0,
		"rate": flt(doc.rate),
		"unit": doc.rate_unit if doc.rate_unit in get_rate_units(doc.charge_basis) else None,
	}


def parse_components(value):
	rows = frappe.parse_json(value) or []
	if not isinstance(rows, list):
		frappe.throw(_("Glass components must be a list."))

	components = []
	for d in rows:
		description = cstr(d.get("description") or d.get("component")).strip()
		basis = d.get("charge_basis") or PER_AREA
		if not description:
			frappe.throw(_("Enter a description for every glass component."))
		if basis not in (PER_AREA, PER_PERIMETER, PER_PIECE):
			frappe.throw(
				_("{0}: charge must be Per Area, Per Perimeter or Per Piece.").format(
					frappe.bold(description)
				)
			)
		if flt(d.get("qty")) <= 0 or flt(d.get("rate")) < 0:
			frappe.throw(
				_("{0}: qty must be above zero and the rate cannot be negative.").format(
					frappe.bold(description)
				)
			)
		components.append(
			{
				"component": d.get("component") or None,
				"description": description,
				"charge_basis": basis,
				"qty": flt(d.get("qty")),
				"rate": flt(d.get("rate")),
				"unit": d.get("unit") if d.get("unit") in get_rate_units(basis) else None,
			}
		)
	return components


def convert_component(component, uom):
	units = get_rate_units(component["charge_basis"])
	if units:
		target = PERIMETER_UNIT[uom] if component["charge_basis"] == PER_PERIMETER else uom
		component["rate"] = convert_rate(component["rate"], component["unit"] or target, target, units)
		component["unit"] = target


def describe(row, components):
	"""One line for the form and the printed document, e.g. 2000 x 1000 mm, 5 pcs: Tempering + 4 x Hole"""
	build_up = " + ".join(
		c["description"] if c["qty"] == 1 else f"{c['qty']:g} x {c['description']}" for c in components
	)
	if not row.glass_area_per_piece or not row.glass_pcs:
		return build_up
	size = _("{0} x {1} {2}, {3} pcs").format(
		f"{flt(row.glass_height):.10g}",
		f"{flt(row.glass_width):.10g}",
		row.glass_dimension_unit,
		row.glass_pcs,
	)
	return f"{size}: {build_up}" if build_up else size


# ---------------------------------------------------------------- helpers


def area_factor(from_uom, to_uom):
	return 1.0 if from_uom == to_uom else flt(AREA_IN_SQM[from_uom] / AREA_IN_SQM[to_uom], 9)


def get_rate_units(charge_basis):
	return {PER_AREA: AREA_IN_SQM, PER_PERIMETER: PERIMETER_IN_M}.get(charge_basis, {})


def convert_rate(rate, from_uom, to_uom, units=AREA_IN_SQM):
	"""A rate per from_uom, expressed per to_uom."""
	if from_uom == to_uom:
		return flt(rate)
	return flt(flt(rate) * units[to_uom] / units[from_uom], 6)


def make_key(*values):
	return hashlib.sha1(json.dumps(values, default=str).encode()).hexdigest()[:16]


def get_precision(doc, row, fieldname):
	field = frappe.get_meta(row.doctype).get_field(fieldname)
	return frappe.get_precision(row.doctype, fieldname, currency=doc.get("currency")) if field else None


def get_price_list(doc):
	return doc.get("selling_price_list") or frappe.get_cached_value(
		"Selling Settings", "Selling Settings", "selling_price_list"
	)


def get_customer(doc):
	if doc.get("customer"):
		return doc.customer
	return doc.get("party_name") if doc.get("quotation_to") == "Customer" else None


def get_list_rate(doc, row, item):
	from erpnext.stock.get_item_details import get_price_list_rate_for

	price_list = get_price_list(doc)
	if not price_list:
		return None
	ctx = frappe._dict(
		item_code=row.item_code,
		price_list=price_list,
		customer=get_customer(doc),
		uom=row.uom,
		stock_uom=item.stock_uom,
		conversion_factor=row.conversion_factor,
		qty=abs(flt(row.get("qty"))) or 1,
		transaction_date=doc.get("transaction_date") or doc.get("posting_date"),
		price_list_uom_dependant=frappe.get_cached_value("Price List", price_list, "price_not_uom_dependent"),
	)
	rate = get_price_list_rate_for(ctx, row.item_code)
	if rate is None:
		template = frappe.get_cached_value("Item", row.item_code, "variant_of")
		rate = get_price_list_rate_for(ctx, template) if template else None
	if rate is None:
		return None
	return flt(rate) * (flt(doc.get("plc_conversion_rate")) or 1) / (flt(doc.get("conversion_rate")) or 1)


# ---------------------------------------------------------------- called by the form


@frappe.whitelist()
def calculate(doc: str | dict, row: str | dict):
	"""Live result for one row of an unsaved form. Nothing is saved."""
	doc = frappe._dict(frappe.parse_json(doc))
	row = frappe._dict(frappe.parse_json(row))
	if not is_enabled() or not row.get("item_code"):
		return None
	frappe.has_permission(doc.doctype, "read", throw=True)
	frappe.has_permission("Item", "read", doc=row.item_code, throw=True)
	calculate_row(doc, row)
	return {field: row.get(field) for field in CALCULATED_FIELDS}


@frappe.whitelist()
def get_shape_example(perimeter_formula: str, height: float, width: float, area_formula: str | None = None):
	"""Result of the formulas in an unsaved Glass Shape, for a size in mm."""
	frappe.has_permission("Glass Shape", "write", throw=True)
	height, width = flt(height) / 1000, flt(width) / 1000
	perimeter = evaluate(perimeter_formula, height, width)
	area = evaluate(area_formula, height, width) if area_formula else height * width
	return {
		"perimeter_mm": flt(perimeter * 1000, 1),
		"perimeter_m": flt(perimeter, 3),
		"area_sqm": flt(area, 3),
	}


@frappe.whitelist()
def get_component(component: str, uom: str):
	"""A predefined component with its rate in the row's area unit."""
	frappe.has_permission("Glass Component", "read", doc=component, throw=True)
	values = get_component_values(component)
	convert_component(values, uom if uom in AREA_IN_SQM else get_settings().pricing_unit)
	return values
