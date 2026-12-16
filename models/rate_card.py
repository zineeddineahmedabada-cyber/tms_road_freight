from odoo import api, fields, models
from odoo.exceptions import ValidationError


class TmsRateCard(models.Model):
    _name = "tms.rate.card"
    _description = "TMS Rate Card"
    _order = "sequence, name"

    name = fields.Char(string="Rate Card Name", required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Customer",
        help="Leave empty for a generic tariff applicable to any customer.",
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Company",
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
        readonly=True,
    )
    origin_zone = fields.Char(string="Origin Zone / City")
    dest_zone = fields.Char(string="Destination Zone / City")
    pricing_method = fields.Selection(
        selection=[
            ("fixed", "Fixed Price"),
            ("per_km", "Per Kilometer"),
            ("per_ton", "Per Ton"),
            ("per_ton_km", "Per Ton-Kilometer"),
        ],
        string="Pricing Method",
        required=True,
        default="per_km",
    )
    base_rate = fields.Float(
        string="Base Rate",
        digits=(12, 2),
        required=True,
        default=0.0,
    )
    fuel_surcharge_pct = fields.Float(
        string="Fuel Surcharge (%)",
        digits=(6, 2),
        default=0.0,
    )
    min_charge = fields.Float(
        string="Minimum Charge",
        digits=(12, 2),
        default=0.0,
    )
    notes = fields.Text(string="Terms & Notes")

    @api.constrains("base_rate", "fuel_surcharge_pct", "min_charge")
    def _check_rate_values(self):
        for card in self:
            if card.base_rate < 0:
                raise ValidationError("Base rate cannot be negative.")
            if card.fuel_surcharge_pct < 0:
                raise ValidationError("Fuel surcharge percentage cannot be negative.")
            if card.min_charge < 0:
                raise ValidationError("Minimum charge cannot be negative.")

    def compute_price(self, order):
        """Compute total transport price for a tms.transport.order record."""
        self.ensure_one()
        distance = order.distance_km or 0.0
        weight = order.weight_tons or 0.0

        if self.pricing_method == "fixed":
            subtotal = self.base_rate
        elif self.pricing_method == "per_km":
            subtotal = self.base_rate * distance
        elif self.pricing_method == "per_ton":
            subtotal = self.base_rate * weight
        elif self.pricing_method == "per_ton_km":
            subtotal = self.base_rate * weight * distance
        else:
            subtotal = self.base_rate

        if self.min_charge and subtotal < self.min_charge:
            subtotal = self.min_charge

        surcharge = subtotal * ((self.fuel_surcharge_pct or 0.0) / 100.0)
        return round(subtotal + surcharge, 2)