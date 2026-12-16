import json
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class TmsTransportOrder(models.Model):
    _name = "tms.transport.order"
    _description = "TMS Transport Order"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"

    name = fields.Char(
        string="Order Reference",
        required=True,
        copy=False,
        readonly=True,
        default="New",
        tracking=True,
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Customer",
        required=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Company",
        default=lambda self: self.env.company,
        required=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
        readonly=True,
    )

    # Route & Coordinates
    origin_city = fields.Char(string="Origin City", required=True, tracking=True)
    origin_address = fields.Char(string="Origin Address")
    origin_lat = fields.Float(string="Origin Latitude", digits=(10, 6), default=35.6971)
    origin_lng = fields.Float(string="Origin Longitude", digits=(10, 6), default=-0.6308)

    dest_city = fields.Char(string="Destination City", required=True, tracking=True)
    dest_address = fields.Char(string="Destination Address")
    dest_lat = fields.Float(string="Destination Latitude", digits=(10, 6), default=36.7538)
    dest_lng = fields.Float(string="Destination Longitude", digits=(10, 6), default=3.0588)

    # Schedule & Cargo
    pickup_date = fields.Datetime(
        string="Pickup Date",
        required=True,
        default=fields.Datetime.now,
        tracking=True,
    )
    delivery_deadline = fields.Datetime(
        string="Delivery Deadline",
        required=True,
        tracking=True,
    )
    cargo_description = fields.Text(string="Cargo Description", required=True)
    weight_tons = fields.Float(
        string="Weight (Tons)",
        digits=(10, 2),
        required=True,
        default=1.0,
    )
    volume_m3 = fields.Float(string="Volume (m³)", digits=(10, 2), default=0.0)
    pallet_count = fields.Integer(string="Pallets", default=0)
    distance_km = fields.Float(
        string="Estimated Distance (km)",
        digits=(10, 2),
        required=True,
        default=0.0,
    )

    # Pricing, Trips & Billing
    rate_card_id = fields.Many2one(
        comodel_name="tms.rate.card",
        string="Rate Card",
        tracking=True,
    )
    agreed_price = fields.Monetary(
        string="Agreed Price",
        currency_field="currency_id",
        tracking=True,
    )
    trip_ids = fields.One2many(
        comodel_name="tms.trip",
        inverse_name="order_id",
        string="Trips",
    )
    trip_count = fields.Integer(
        string="Trip Count",
        compute="_compute_trip_and_invoice_counts",
    )
    invoice_id = fields.Many2one(
        comodel_name="account.move",
        string="Customer Invoice",
        readonly=True,
        copy=False,
    )
    invoice_count = fields.Integer(
        string="Invoice Count",
        compute="_compute_trip_and_invoice_counts",
    )

    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("confirmed", "Confirmed"),
            ("planned", "Planned"),
            ("in_transit", "In Transit"),
            ("delivered", "Delivered"),
            ("invoiced", "Invoiced"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
        tracking=True,
    )

    map_data = fields.Text(
        string="Map Payload",
        compute="_compute_map_data",
    )

    @api.depends("trip_ids", "invoice_id")
    def _compute_trip_and_invoice_counts(self):
        for order in self:
            order.trip_count = len(order.trip_ids)
            order.invoice_count = 1 if order.invoice_id else 0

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
                offset = idx * 0.04
                vehicles.append(
                    {
                        "name": f"{trip.vehicle_id.display_name} ({trip.name})",
                        "lat": (order.origin_lat or 0.0)
                        + ((order.dest_lat or 0.0) - (order.origin_lat or 0.0)) * 0.4
                        + offset,
                        "lng": (order.origin_lng or 0.0)
                        + ((order.dest_lng or 0.0) - (order.origin_lng or 0.0)) * 0.4,
                        "status": trip.state,
                    }
                )
            order.map_data = json.dumps(
                {
                    "origin": {
                        "label": f"Origin: {order.origin_city or 'Pickup'}",
                        "lat": order.origin_lat or 0.0,
                        "lng": order.origin_lng or 0.0,
                    },
                    "destination": {
                        "label": f"Destination: {order.dest_city or 'Delivery'}",
                        "lat": order.dest_lat or 0.0,
                        "lng": order.dest_lng or 0.0,
                    },
                    "vehicles": vehicles,
                }
            )

    @api.constrains("pickup_date", "delivery_deadline", "weight_tons", "distance_km")
    def _check_order_values(self):
        for order in self:
            if order.pickup_date and order.delivery_deadline and order.delivery_deadline < order.pickup_date:
                raise ValidationError("Delivery deadline cannot be earlier than pickup date.")
            if order.weight_tons is not None and order.weight_tons < 0:
                raise ValidationError("Cargo weight cannot be negative.")
            if order.distance_km is not None and order.distance_km < 0:
                raise ValidationError("Estimated distance cannot be negative.")

    @api.model_create_multi
    def create(self, vals_list):
        seq_model = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = seq_model.next_by_code("tms.transport.order") or "New"
        return super().create(vals_list)

    def _find_matching_rate_card(self):
        """Find best matching active rate card: customer-specific first, then generic."""
        self.ensure_one()
        RateCard = self.env["tms.rate.card"]
        base_domain = [("active", "=", True)]

        # 1. Customer + route match
        if self.origin_city and self.dest_city:
            card = RateCard.search(
                base_domain
                + [
                    ("partner_id", "=", self.partner_id.id),
                    ("origin_zone", "ilike", self.origin_city),
                    ("dest_zone", "ilike", self.dest_city),
                ],
                limit=1,
            )
            if card:
                return card

        # 2. Customer-specific rate card
        card = RateCard.search(
            base_domain + [("partner_id", "=", self.partner_id.id)],
            limit=1,
        )
        if card:
            return card

        # 3. Generic route match
        if self.origin_city and self.dest_city:
            card = RateCard.search(
                base_domain
                + [
                    ("partner_id", "=", False),
                    ("origin_zone", "ilike", self.origin_city),
                    ("dest_zone", "ilike", self.dest_city),
                ],
                limit=1,
            )
            if card:
                return card

        # 4. Any active generic rate card
        return RateCard.search(base_domain + [("partner_id", "=", False)], limit=1)

    def action_confirm(self):
        """Confirm transport order and compute agreed price from matching rate card."""
        for order in self:
            if order.state != "draft":
                raise UserError("Only draft transport orders can be confirmed.")
            card = order.rate_card_id or order._find_matching_rate_card()
            if not card:
                raise UserError(
                    "No matching active rate card found. Please assign a rate card manually."
                )
            order.rate_card_id = card.id
            order.agreed_price = card.compute_price(order)
            order.state = "confirmed"

    def action_create_trip(self):
        """Create a linked trip record pre-populated with schedule and agreed revenue."""
        Trip = self.env["tms.trip"]
        created_trips = self.env["tms.trip"]
        for order in self:
            if order.state not in ("confirmed", "planned"):
                raise UserError("Confirm the transport order before creating a trip.")
            trip = Trip.create(
                {
                    "order_id": order.id,
                    "planned_start": order.pickup_date,
                    "planned_end": order.delivery_deadline,
                    "revenue": order.agreed_price,
                }
            )
            order.state = "planned"
            created_trips |= trip
        return created_trips

    def action_create_invoice(self):
        """Create a draft customer invoice (account.move) for the transport order."""
        AccountMove = self.env["account.move"]
        created_invoices = self.env["account.move"]
        for order in self:
            if order.invoice_id:
                raise UserError(f"Order {order.name} is already linked to invoice {order.invoice_id.name}.")
            if order.state not in ("confirmed", "planned", "in_transit", "delivered"):
                raise UserError(f"Order {order.name} cannot be invoiced in state '{order.state}'.")

            price = order.agreed_price or (
                order.rate_card_id.compute_price(order) if order.rate_card_id else 0.0
            )
            label = f"Transport: {order.origin_city} -> {order.dest_city} (Ref: {order.name})"
            move_vals = {
                "move_type": "out_invoice",
                "partner_id": order.partner_id.id,
                "invoice_origin": order.name,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": label,
                            "quantity": 1.0,
                            "price_unit": price,
                        },
                    )
                ],
            }
            invoice = AccountMove.create(move_vals)
            order.invoice_id = invoice.id
            order.state = "invoiced"
            created_invoices |= invoice
        return created_invoices

    def action_cancel(self):
        for order in self:
            if order.state == "invoiced":
                raise UserError("Cannot cancel an already invoiced transport order.")
            order.state = "cancelled"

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

    def action_view_trips(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Trips",
            "res_model": "tms.trip",
            "view_mode": "tree,form",
            "domain": [("order_id", "=", self.id)],
            "context": {"default_order_id": self.id},
        }

    def action_view_invoice(self):
        self.ensure_one()
        if not self.invoice_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": "Customer Invoice",
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": self.invoice_id.id,
        }