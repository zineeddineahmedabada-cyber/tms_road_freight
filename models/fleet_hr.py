from odoo import fields, models


class TmsTrailer(models.Model):
    _name = "tms.trailer"
    _description = "Road Freight Trailer"
    _order = "name"

    name = fields.Char(required=True)
    license_plate = fields.Char(required=True, index=True)
    trailer_type = fields.Selection(
        [
            ("flatbed", "Flatbed"),
            ("refrigerated", "Refrigerated"),
            ("curtainsider", "Curtainsider"),
            ("tanker", "Tanker"),
        ],
        default="curtainsider",
        required=True,
    )
    max_payload_tons = fields.Float(required=True)
    max_volume_m3 = fields.Float()
    state = fields.Selection(
        [
            ("available", "Available"),
            ("in_use", "In Use"),
            ("maintenance", "Maintenance"),
        ],
        default="available",
        required=True,
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("license_plate_uniq", "unique(license_plate)", "Trailer license plate must be unique."),
    ]


class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    is_tms_tractor = fields.Boolean(string="TMS Tractor", default=False)
    max_payload_tons = fields.Float(string="Max Payload (t)")
    avg_consumption_l100km = fields.Float(string="Avg Fuel (L/100km)", default=32.0)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    is_driver = fields.Boolean(string="TMS Driver", default=False)
    license_number = fields.Char(string="Driver License #")
    license_expiry = fields.Date(string="License Expiry")
    license_categories = fields.Char(string="License Categories")