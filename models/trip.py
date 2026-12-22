import json
import unicodedata

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

# Default points used only if the city is unknown (Oran -> Algiers)
DEFAULT_ORIGIN = (35.6971, -0.6308)
DEFAULT_DESTINATION = (36.7538, 3.0588)

# Approximate GPS coordinates (lat, lng) of Algerian cities.
# Keys are normalized: lowercase, no accents, no dashes/apostrophes.
ALGERIA_CITIES = {
    "oran": (35.6971, -0.6308),
    "alger": (36.7538, 3.0588),
    "algiers": (36.7538, 3.0588),
    "tlemcen": (34.8783, -1.3150),
    "constantine": (36.3650, 6.6147),
    "annaba": (36.9000, 7.7667),
    "sidi bel abbes": (35.1899, -0.6309),
    "mostaganem": (35.9311, 0.0892),
    "mascara": (35.3966, 0.1403),
    "relizane": (35.7373, 0.5558),
    "chlef": (36.1652, 1.3345),
    "blida": (36.4700, 2.8300),
    "tiaret": (35.3710, 1.3170),
    "saida": (34.8303, 0.1517),
    "bechar": (31.6238, -2.2160),
    "ouargla": (31.9493, 5.3250),
    "ghardaia": (32.4909, 3.6736),
    "biskra": (34.8500, 5.7333),
    "setif": (36.1911, 5.4137),
    "batna": (35.5559, 6.1741),
    "bejaia": (36.7509, 5.0567),
    "tizi ouzou": (36.7169, 4.0497),
    "skikda": (36.8762, 6.9067),
    "djelfa": (34.6704, 3.2630),
    "laghouat": (33.8000, 2.8650),
    "tebessa": (35.4042, 8.1242),
    "arzew": (35.8500, -0.3167),
    "hassi messaoud": (31.6800, 6.0700),
    "adrar": (27.8743, -0.2939),
    "tamanrasset": (22.7850, 5.5228),
    "ain temouchent": (35.2972, -1.1403),
    "boumerdes": (36.7600, 3.4700),
    "medea": (36.2640, 2.7500),
    "bouira": (36.3749, 3.9020),
    "jijel": (36.8200, 5.7667),
    "mila": (36.4500, 6.2667),
    "guelma": (36.4621, 7.4261),
    "souk ahras": (36.2864, 7.9511),
    "el oued": (33.3683, 6.8674),
    "naama": (33.2667, -0.3167),
    "el bayadh": (33.6800, 1.0200),
    "tipaza": (36.5897, 2.4470),
    "ain defla": (36.2650, 1.9680),
    "msila": (35.7058, 4.5419),
    "m sila": (35.7058, 4.5419),
}


def _norm_city(name):
    """Lowercase, remove accents, dashes and apostrophes."""
    if not name:
        return ""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower().replace("-", " ").replace("'", " ")
    return " ".join(text.split())


def _resolve_point(lat, lng, city, default):
    """City name first, then the order's GPS, then the default."""
    known = ALGERIA_CITIES.get(_norm_city(city))
    if known:
        return known
    if lat and lng:
        return lat, lng
    return default


class TmsTrip(models.Model):
    _name = "tms.trip"
    _description = "TMS Trip"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "planned_start desc, id desc"

    name = fields.Char(
        string="Trip Reference",
        required=True,
        copy=False,
        readonly=True,
        default="New",
    )
    order_id = fields.Many2one("tms.transport.order", string="Transport Order", ondelete="cascade")
    partner_id = fields.Many2one(related="order_id.partner_id", store=True, readonly=True)
    origin_city = fields.Char(related="order_id.origin_city", store=True, readonly=False)
    dest_city = fields.Char(related="order_id.dest_city", store=True, readonly=False)

    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        string="Tractor / Truck",
        domain="[('is_tms_tractor', '=', True)]",
        tracking=True,
    )
    trailer_id = fields.Many2one("tms.trailer", string="Trailer", tracking=True)
    driver_id = fields.Many2one(
        "hr.employee",
        string="Driver",
        domain="[('is_driver', '=', True)]",
        tracking=True,
    )

    planned_start = fields.Datetime(required=True, default=fields.Datetime.now, tracking=True)
    planned_end = fields.Datetime(required=True, tracking=True)
    actual_start = fields.Datetime(readonly=True)
    actual_end = fields.Datetime(readonly=True)

    odometer_start = fields.Float(string="Start Odometer (km)")
    odometer_end = fields.Float(string="End Odometer (km)")
    actual_distance_km = fields.Float(
        string="Actual Distance (km)",
        compute="_compute_actual_distance",
        store=True,
    )

    cost_line_ids = fields.One2many("tms.trip.cost", "trip_id", string="Cost Lines")
    incident_ids = fields.One2many("tms.trip.incident", "trip_id", string="Incidents")
    board_doc_ids = fields.Many2many("ir.attachment", string="Board Documents")

    currency_id = fields.Many2one(
        "res.currency",
        default=lambda self: self.env.company.currency_id.id,
        required=True,
    )
    revenue = fields.Monetary(string="Revenue", currency_field="currency_id")
    total_cost = fields.Monetary(
        string="Total Cost",
        currency_field="currency_id",
        compute="_compute_financials",
        store=True,
    )
    margin = fields.Monetary(
        string="Margin",
        currency_field="currency_id",
        compute="_compute_financials",
        store=True,
    )
    margin_pct = fields.Float(
        string="Margin (%)",
        compute="_compute_financials",
        store=True,
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("scheduled", "Scheduled"),
            ("in_progress", "In Progress"),
            ("incident", "Incident"),
            ("completed", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
    )

    # --- Route map (used by the tms_route_map widget) ---
    current_lat = fields.Float(string="Current Latitude", digits=(10, 6))
    current_lng = fields.Float(string="Current Longitude", digits=(10, 6))
    map_data = fields.Text(compute="_compute_map_data")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("tms.trip") or "New"
        return super().create(vals_list)

    @api.depends("odometer_start", "odometer_end")
    def _compute_actual_distance(self):
        for trip in self:
            if trip.odometer_end and trip.odometer_end >= trip.odometer_start:
                trip.actual_distance_km = trip.odometer_end - trip.odometer_start
            else:
                trip.actual_distance_km = 0.0

    @api.depends("revenue", "cost_line_ids.amount")
    def _compute_financials(self):
        for trip in self:
            cost = sum(trip.cost_line_ids.mapped("amount"))
            trip.total_cost = cost
            trip.margin = (trip.revenue or 0.0) - cost
            trip.margin_pct = (trip.margin / trip.revenue * 100.0) if trip.revenue else 0.0

    @api.depends(
        "order_id.origin_city",
        "order_id.origin_lat",
        "order_id.origin_lng",
        "order_id.dest_city",
        "order_id.dest_lat",
        "order_id.dest_lng",
        "origin_city",
        "dest_city",
        "current_lat",
        "current_lng",
        "vehicle_id",
        "driver_id",
        "state",
    )
    def _compute_map_data(self):
        for trip in self:
            origin_city = trip.origin_city or trip.order_id.origin_city
            dest_city = trip.dest_city or trip.order_id.dest_city

            # 1) GPS stored on the order, 2) otherwise lookup by city name, 3) default
            orig_lat, orig_lng = _resolve_point(
                trip.order_id.origin_lat, trip.order_id.origin_lng, origin_city, DEFAULT_ORIGIN
            )
            dest_lat, dest_lng = _resolve_point(
                trip.order_id.dest_lat, trip.order_id.dest_lng, dest_city, DEFAULT_DESTINATION
            )

            # Truck position
            if trip.current_lat and trip.current_lng:
                veh_lat, veh_lng = trip.current_lat, trip.current_lng
            elif trip.state in ("draft", "scheduled", "cancelled"):
                veh_lat, veh_lng = orig_lat, orig_lng
            elif trip.state == "completed":
                veh_lat, veh_lng = dest_lat, dest_lng
            else:  # in_progress / incident: halfway (placeholder, no real GPS)
                veh_lat = (orig_lat + dest_lat) / 2.0
                veh_lng = (orig_lng + dest_lng) / 2.0

            vehicles = []
            if trip.vehicle_id:
                vehicles.append(
                    {
                        "name": f"{trip.vehicle_id.display_name} ({trip.driver_id.name or 'No Driver'})",
                        "lat": veh_lat,
                        "lng": veh_lng,
                        "status": trip.state,
                    }
                )

            trip.map_data = json.dumps(
                {
                    "origin": {
                        "label": f"Origin: {origin_city or 'Pickup'}",
                        "lat": orig_lat,
                        "lng": orig_lng,
                    },
                    "destination": {
                        "label": f"Destination: {dest_city or 'Delivery'}",
                        "lat": dest_lat,
                        "lng": dest_lng,
                    },
                    "vehicles": vehicles,
                }
            )

    @api.constrains("planned_start", "planned_end", "vehicle_id", "trailer_id", "driver_id", "state")
    def _check_schedule_and_availability(self):
        for trip in self:
            if trip.planned_end and trip.planned_start and trip.planned_end < trip.planned_start:
                raise ValidationError("Planned end must be after planned start.")
            if trip.state == "cancelled":
                continue

            overlap_domain = [
                ("id", "!=", trip.id),
                ("state", "not in", ["completed", "cancelled"]),
                ("planned_start", "<", trip.planned_end),
                ("planned_end", ">", trip.planned_start),
            ]

            if trip.vehicle_id:
                conflict = self.search(overlap_domain + [("vehicle_id", "=", trip.vehicle_id.id)], limit=1)
                if conflict:
                    raise ValidationError(
                        f"Truck {trip.vehicle_id.display_name} is already assigned to trip {conflict.name}."
                    )

            if trip.trailer_id:
                conflict = self.search(overlap_domain + [("trailer_id", "=", trip.trailer_id.id)], limit=1)
                if conflict:
                    raise ValidationError(
                        f"Trailer {trip.trailer_id.name} is already assigned to trip {conflict.name}."
                    )
                if trip.order_id and trip.order_id.weight_tons > trip.trailer_id.max_payload_tons:
                    raise ValidationError(
                        f"Cargo weight ({trip.order_id.weight_tons}t) exceeds trailer capacity ({trip.trailer_id.max_payload_tons}t)."
                    )

            if trip.driver_id:
                conflict = self.search(overlap_domain + [("driver_id", "=", trip.driver_id.id)], limit=1)
                if conflict:
                    raise ValidationError(
                        f"Driver {trip.driver_id.name} is already assigned to trip {conflict.name}."
                    )
                if trip.driver_id.license_expiry and trip.planned_end:
                    if trip.driver_id.license_expiry < trip.planned_end.date():
                        raise ValidationError(f"Driver {trip.driver_id.name}'s license expires before trip end.")

    def action_schedule(self):
        for trip in self:
            if not trip.vehicle_id or not trip.driver_id:
                raise UserError("Assign both a truck and a driver before scheduling.")
            trip.state = "scheduled"

    def action_start_trip(self):
        for trip in self:
            trip.write(
                {
                    "state": "in_progress",
                    "actual_start": fields.Datetime.now(),
                    "odometer_start": trip.odometer_start or (trip.vehicle_id.odometer if trip.vehicle_id else 0.0),
                }
            )
            if trip.order_id and trip.order_id.state in ("draft", "confirmed", "planned"):
                trip.order_id.state = "in_transit"

    def action_complete_trip(self):
        for trip in self:
            end_odo = trip.odometer_end or trip.odometer_start
            trip.write(
                {
                    "state": "completed",
                    "actual_end": fields.Datetime.now(),
                    "odometer_end": end_odo,
                }
            )
            if trip.vehicle_id and end_odo:
                self.env["fleet.vehicle.odometer"].create(
                    {
                        "vehicle_id": trip.vehicle_id.id,
                        "value": end_odo,
                        "date": fields.Date.context_today(trip),
                    }
                )
            if trip.order_id and all(t.state == "completed" for t in trip.order_id.trip_ids):
                trip.order_id.state = "delivered"


class TmsTripCost(models.Model):
    _name = "tms.trip.cost"
    _description = "Trip Cost Line"

    trip_id = fields.Many2one("tms.trip", required=True, ondelete="cascade")
    currency_id = fields.Many2one(related="trip_id.currency_id", store=True)
    cost_type = fields.Selection(
        [
            ("fuel", "Fuel"),
            ("toll", "Toll"),
            ("mission_allowance", "Mission Allowance"),
            ("maintenance", "Maintenance"),
            ("other", "Other"),
        ],
        default="fuel",
        required=True,
    )
    date = fields.Date(default=fields.Date.context_today, required=True)
    quantity = fields.Float(default=1.0)
    unit_cost = fields.Monetary(currency_field="currency_id", required=True)
    amount = fields.Monetary(
        currency_field="currency_id",
        compute="_compute_amount",
        store=True,
        readonly=False,
    )
    notes = fields.Char()

    @api.depends("quantity", "unit_cost")
    def _compute_amount(self):
        for line in self:
            line.amount = round((line.quantity or 0.0) * (line.unit_cost or 0.0), 2)


class TmsTripIncident(models.Model):
    _name = "tms.trip.incident"
    _description = "Trip Incident"

    trip_id = fields.Many2one("tms.trip", required=True, ondelete="cascade")
    timestamp = fields.Datetime(default=fields.Datetime.now, required=True)
    incident_type = fields.Selection(
        [
            ("delay", "Delay"),
            ("breakdown", "Breakdown"),
            ("cargo_damage", "Cargo Damage"),
            ("accident", "Accident"),
            ("route_change", "Route Change"),
        ],
        default="delay",
        required=True,
    )
    delay_hours = fields.Float(string="Delay (h)")
    description = fields.Text(required=True)
    resolved = fields.Boolean(default=False)