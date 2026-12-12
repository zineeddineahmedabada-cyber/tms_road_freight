from odoo import api, fields, models
from odoo.exceptions import UserError


class TmsTransportOrder(models.Model):
    _name = "tms.transport.order"
    _description = "Transport Order"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "pickup_date desc, id desc"

    name = fields.Char(
        string="Order Reference",
        required=True,
        copy=False,
        readonly=True,
        default="New",
    )
    partner_id = fields.Many2one("res.partner", string="Customer", required=True, tracking=True)
    origin_city = fields.Char(required=True)
    origin_address = fields.Char()
    dest_city = fields.Char(required=True)
    dest_address = fields.Char()

    pickup_date = fields.Datetime(required=True, default=fields.Datetime.now, tracking=True)
    delivery_deadline = fields.Datetime(tracking=True)

    cargo_description = fields.Char()
    weight_tons = fields.Float(string="Weight (t)", default=1.0)
    volume_m3 = fields.Float(string="Volume (m3)")
    pallet_count = fields.Integer(string="Pallets")
    distance_km = fields.Float(string="Estimated Distance (km)")

    rate_card_id = fields.Many2one("tms.rate.card", string="Rate Card")
    currency_id = fields.Many2one(
        "res.currency",
        related="partner_id.property_product_pricelist.currency_id",
        store=True,
        readonly=False,
    )
    agreed_price = fields.Monetary(
        string="Agreed Price",
        currency_field="currency_id",
        compute="_compute_agreed_price",
        store=True,
        readonly=False,
        tracking=True,
    )

    trip_ids = fields.One2many("tms.trip", "order_id", string="Trips")
    trip_count = fields.Integer(compute="_compute_trip_count")
    invoice_id = fields.Many2one("account.move", string="Invoice", readonly=True, copy=False)

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
            ("planned", "Planned"),
            ("in_transit", "In Transit"),
            ("delivered", "Delivered"),
            ("invoiced", "Invoiced"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("tms.transport.order") or "New"
        return super().create(vals_list)

    @api.depends("trip_ids")
    def _compute_trip_count(self):
        for order in self:
            order.trip_count = len(order.trip_ids)

    @api.depends("rate_card_id", "distance_km", "weight_tons")
    def _compute_agreed_price(self):
        for order in self:
            if order.rate_card_id:
                order.agreed_price = order.rate_card_id.compute_price(order)

    def _find_matching_rate_card(self):
        self.ensure_one()
        RateCard = self.env["tms.rate.card"]
        domain_base = [
            ("active", "=", True),
            ("origin_zone", "ilike", self.origin_city),
            ("dest_zone", "ilike", self.dest_city),
        ]
        card = RateCard.search(domain_base + [("partner_id", "=", self.partner_id.id)], limit=1)
        if not card:
            card = RateCard.search(domain_base + [("partner_id", "=", False)], limit=1)
        return card

    def action_confirm(self):
        for order in self:
            if not order.rate_card_id:
                order.rate_card_id = order._find_matching_rate_card()
            if order.rate_card_id and not order.agreed_price:
                order.agreed_price = order.rate_card_id.compute_price(order)
            order.state = "confirmed"

    def action_create_trip(self):
        self.ensure_one()
        trip = self.env["tms.trip"].create(
            {
                "order_id": self.id,
                "planned_start": self.pickup_date,
                "planned_end": self.delivery_deadline or self.pickup_date,
                "revenue": self.agreed_price,
            }
        )
        self.state = "planned"
        return {
            "type": "ir.actions.act_window",
            "res_model": "tms.trip",
            "res_id": trip.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_create_invoice(self):
        self.ensure_one()
        if self.invoice_id:
            raise UserError("An invoice is already linked to this transport order.")
        if self.state not in ("delivered", "confirmed", "planned", "in_transit"):
            raise UserError("Order cannot be invoiced in its current state.")

        label = f"Transport {self.name}: {self.origin_city} -> {self.dest_city}"
        move = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner_id.id,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": label,
                            "quantity": 1.0,
                            "price_unit": self.agreed_price,
                        },
                    )
                ],
            }
        )
        self.invoice_id = move.id
        self.state = "invoiced"
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_cancel(self):
        for order in self:
            if order.invoice_id and order.invoice_id.state == "posted":
                raise UserError("Cannot cancel an order with a posted invoice.")
            order.state = "cancelled"
    import json

# Inside TmsTransportOrder:
origin_lat = fields.Float(string="Origin Latitude", digits=(10, 6), default=35.6971)
origin_lng = fields.Float(string="Origin Longitude", digits=(10, 6), default=-0.6308)
dest_lat = fields.Float(string="Destination Latitude", digits=(10, 6), default=36.7538)
dest_lng = fields.Float(string="Destination Longitude", digits=(10, 6), default=3.0588)

map_data = fields.Text(compute="_compute_map_data")

@api.depends(
    "origin_city",
    "origin_lat",
    "origin_lng",
    "dest_city",
    "dest_lat",
    "dest_lng",
    "trip_ids.vehicle_id",
    "trip_ids.state",
)
def _compute_map_data(self):
    for order in self:
        vehicles = []
        for idx, trip in enumerate(order.trip_ids.filtered(lambda t: t.vehicle_id)):
            # Slight offset when multiple trips share an order so pins remain distinct
            offset = idx * 0.04
            vehicles.append(
                {
                    "name": f"{trip.vehicle_id.display_name} ({trip.name})",
                    "lat": (order.origin_lat or 0.0) + (order.dest_lat - order.origin_lat) * 0.4 + offset,
                    "lng": (order.origin_lng or 0.0) + (order.dest_lng - order.origin_lng) * 0.4,
                    "status": trip.state,
                }
            )
        order.map_data = json.dumps(
            {
                "origin": {
                    "label": f"Origin: {order.origin_city or 'Pickup'}",
                    "lat": order.origin_lat,
                    "lng": order.origin_lng,
                },
                "destination": {
                    "label": f"Destination: {order.dest_city or 'Delivery'}",
                    "lat": order.dest_lat,
                    "lng": order.dest_lng,
                },
                "vehicles": vehicles,
            }
        )
# Inside TmsTransportOrder (models/transport_order.py):

    @api.model
    def action_batch_invoice_delivered(self):
        """Scheduled action to invoice all delivered transport orders without an invoice."""
        orders_to_invoice = self.search(
            [
                ("state", "=", "delivered"),
                ("invoice_id", "=", False),
            ]
        )
        invoiced_count = 0
        for order in orders_to_invoice:
            try:
                order.action_create_invoice()
                invoiced_count += 1
            except UserError as exc:
                order.message_post(body=f"Batch invoicing skipped: {exc}")
        return invoiced_count