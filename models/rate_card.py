from odoo import fields, models


class TmsRateCard(models.Model):
    _name = "tms.rate.card"
    _description = "TMS Rate Card"
    _order = "partner_id, name"

    name = fields.Char(required=True)
    partner_id = fields.Many2one("res.partner", string="Customer (Optional)")
    origin_zone = fields.Char(required=True)
    dest_zone = fields.Char(required=True)
    pricing_method = fields.Selection(
        [
            ("fixed", "Fixed Trip Rate"),
            ("per_km", "Per Kilometer"),
            ("per_ton", "Per Ton"),
            ("per_ton_km", "Per Ton-Kilometer"),
        ],
        default="fixed",
        required=True,
    )
    base_rate = fields.Monetary(string="Rate", currency_field="currency_id", required=True)
    fuel_surcharge_pct = fields.Float(string="Fuel Surcharge (%)", default=0.0)
    currency_id = fields.Many2one(
        "res.currency",
        default=lambda self: self.env.company.currency_id.id,
        required=True,
    )
    active = fields.Boolean(default=True)

    def compute_price(self, order):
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
            subtotal = 0.0

        surcharge = subtotal * (self.fuel_surcharge_pct / 100.0)
        return round(subtotal + surcharge, 2)