from datetime import date
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class TmsTrailer(models.Model):
    _name = "tms.trailer"
    _description = "Road Freight Trailer"
    _order = "name"

    name = fields.Char(string="Trailer Reference", required=True)
    license_plate = fields.Char(string="License Plate", required=True, copy=False)
    trailer_type = fields.Selection(
        selection=[
            ("flatbed", "Flatbed"),
            ("box", "Box / Dry Van"),
            ("curtainsider", "Curtainsider"),
            ("reefer", "Refrigerated"),
            ("tanker", "Tanker"),
        ],
        string="Trailer Type",
        default="curtainsider",
        required=True,
    )
    max_payload_tons = fields.Float(
        string="Max Payload (t)",
        digits=(10, 2),
        required=True,
        default=24.0,
    )
    max_volume_m3 = fields.Float(
        string="Max Volume (m³)",
        digits=(10, 2),
        default=85.0,
    )
    state = fields.Selection(
        selection=[
            ("available", "Available"),
            ("active", "In Service"),
            ("maintenance", "Maintenance"),
        ],
        string="Status",
        default="available",
        required=True,
    )
    active = fields.Boolean(default=True)
    notes = fields.Text(string="Notes")

    _sql_constraints = [
        (
            "unique_trailer_plate",
            "unique(license_plate)",
            "Trailer license plate must be unique!",
        ),
    ]

    @api.constrains("max_payload_tons", "max_volume_m3")
    def _check_positive_capacities(self):
        for trailer in self:
            if trailer.max_payload_tons <= 0:
                raise ValidationError("Trailer max payload must be greater than zero.")
            if trailer.max_volume_m3 and trailer.max_volume_m3 < 0:
                raise ValidationError("Trailer max volume cannot be negative.")


class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    is_tms_tractor = fields.Boolean(string="TMS Tractor", default=False)
    max_payload_tons = fields.Float(
        string="Max Payload (t)",
        digits=(10, 2),
        default=25.0,
    )
    avg_consumption_l100km = fields.Float(
        string="Avg Fuel Consumption (L/100km)",
        digits=(6, 2),
        default=32.0,
    )


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    is_driver = fields.Boolean(string="TMS Driver", default=False)
    license_number = fields.Char(string="Driving License Number", copy=False)
    license_expiry = fields.Date(string="License Expiry Date")
    license_categories = fields.Char(string="License Categories", help="e.g., C, CE, C1E")

    @api.constrains("is_driver", "license_expiry")
    def _check_driver_license_date(self):
        today = date.today()
        for emp in self:
            if emp.is_driver and emp.license_expiry and emp.license_expiry < today:
                # Allowed to store historical records, but warn/flag when used in dispatch
                continue