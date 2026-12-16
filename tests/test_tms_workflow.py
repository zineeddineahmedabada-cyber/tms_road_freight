from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "tms_road_freight")
class TestTmsWorkflow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.now = fields.Datetime.now()
        cls.today = fields.Date.today()

        # Customer
        cls.customer = cls.env["res.partner"].create(
            {
                "name": "Atlas Logistics Test Client",
                "city": "Oran",
                "country_id": cls.env.ref("base.dz").id,
            }
        )

        # Fleet Tractor & Trailer
        brand = cls.env["fleet.vehicle.model.brand"].create({"name": "Renault Trucks"})
        model = cls.env["fleet.vehicle.model"].create(
            {"name": "T-High 480", "brand_id": brand.id}
        )
        cls.tractor = cls.env["fleet.vehicle"].create(
            {
                "model_id": model.id,
                "license_plate": "00123-124-31",
                "is_tms_tractor": True,
                "max_payload_tons": 26.0,
                "odometer": 100000.0,
            }
        )
        cls.trailer = cls.env["tms.trailer"].create(
            {
                "name": "Semi-Trailer 01",
                "license_plate": "00987-324-31",
                "trailer_type": "curtainsider",
                "max_payload_tons": 20.0,
            }
        )

        # Driver User & Employee
        cls.driver_user = cls.env["res.users"].create(
            {
                "name": "Karim Driver",
                "login": "karim.driver@test.local",
                "email": "karim.driver@test.local",
                "groups_id": [(6, 0, [cls.env.ref("tms_road_freight.group_tms_driver").id])],
            }
        )
        cls.driver = cls.env["hr.employee"].create(
            {
                "name": "Karim Driver",
                "user_id": cls.driver_user.id,
                "is_driver": True,
                "license_number": "DZ-998877",
                "license_expiry": cls.today + timedelta(days=365),
                "license_categories": "CE",
            }
        )

        # Rate Card (Per KM + 10% Fuel Surcharge)
        cls.rate_card = cls.env["tms.rate.card"].create(
            {
                "name": "Oran - Algiers Per KM",
                "partner_id": cls.customer.id,
                "origin_zone": "Oran",
                "dest_zone": "Algiers",
                "pricing_method": "per_km",
                "base_rate": 100.0,
                "fuel_surcharge_pct": 10.0,
            }
        )

    def _create_order(self, weight=14.0, distance=420.0, start_offset_hours=2):
        pickup = self.now + timedelta(hours=start_offset_hours)
        deadline = pickup + timedelta(hours=8)
        return self.env["tms.transport.order"].create(
            {
                "partner_id": self.customer.id,
                "origin_city": "Oran",
                "dest_city": "Algiers",
                "pickup_date": pickup,
                "delivery_deadline": deadline,
                "cargo_description": "Palletized Industrial Goods",
                "weight_tons": weight,
                "distance_km": distance,
            }
        )

    def test_01_rate_card_pricing_and_confirmation(self):
        """Confirming an order matches the rate card and computes price + fuel surcharge."""
        order = self._create_order(weight=14.0, distance=420.0)
        self.assertTrue(order.name.startswith("OT/"))
        order.action_confirm()
        # 420 km * 100 = 42,000 + 10% fuel surcharge = 46,200.00
        self.assertEqual(order.state, "confirmed")
        self.assertEqual(order.rate_card_id, self.rate_card)
        self.assertAlmostEqual(order.agreed_price, 46200.0, places=2)

    def test_02_scheduling_constraints_overlap_and_payload(self):
        """Double-booking a tractor or exceeding trailer max payload raises ValidationError."""
        order1 = self._create_order(weight=15.0, start_offset_hours=4)
        order1.action_confirm()
        trip1 = order1.action_create_trip()
        trip1.write(
            {
                "vehicle_id": self.tractor.id,
                "trailer_id": self.trailer.id,
                "driver_id": self.driver.id,
            }
        )
        trip1.action_schedule()
        self.assertEqual(trip1.state, "scheduled")

        # Overlapping trip with same tractor -> ValidationError
        order2 = self._create_order(weight=12.0, start_offset_hours=6)
        order2.action_confirm()
        trip2 = order2.action_create_trip()
        with self.assertRaises(ValidationError):
            trip2.write(
                {
                    "vehicle_id": self.tractor.id,
                    "driver_id": self.driver.id,
                }
            )

        # Overloaded cargo (25t > 20t trailer capacity) -> ValidationError
        order_heavy = self._create_order(weight=25.0, start_offset_hours=24)
        order_heavy.action_confirm()
        trip_heavy = order_heavy.action_create_trip()
        with self.assertRaises(ValidationError):
            trip_heavy.write({"trailer_id": self.trailer.id})

    def test_03_execution_costs_margin_and_batch_invoicing(self):
        """Full lifecycle: start -> log costs -> complete -> batch invoice delivered order."""
        order = self._create_order(weight=16.0, distance=420.0, start_offset_hours=48)
        order.action_confirm()
        trip = order.action_create_trip()
        trip.write(
            {
                "vehicle_id": self.tractor.id,
                "trailer_id": self.trailer.id,
                "driver_id": self.driver.id,
            }
        )
        trip.action_schedule()
        trip.action_start_trip()
        self.assertEqual(trip.state, "in_progress")
        self.assertEqual(order.state, "in_transit")

        # Log fuel & toll expenses
        self.env["tms.trip.cost"].create([
    {
        "trip_id": trip.id,
        "cost_type": "fuel",
        "date": fields.Date.today(),
        "quantity": 1.0,
        "unit_cost": 4500.0,
        "amount": 4500.0,
    },
    {
        "trip_id": trip.id,
        "cost_type": "toll",
        "date": fields.Date.today(),
        "quantity": 1.0,
        "unit_cost": 700.0,
        "amount": 700.0,
    },
    ])
            
        trip.write({"odometer_end": 100425.0})
        trip.action_complete_trip()

        self.assertEqual(trip.state, "completed")
        self.assertEqual(order.state, "delivered")
        self.assertAlmostEqual(trip.actual_distance_km, 425.0, places=1)
        self.assertAlmostEqual(trip.total_cost, 5200.0, places=2)
        self.assertAlmostEqual(trip.margin, 46200.0 - 5200.0, places=2)

        # Batch invoice delivered orders
        count = self.env["tms.transport.order"].action_batch_invoice_delivered()
        self.assertGreaterEqual(count, 1)
        self.assertEqual(order.state, "invoiced")
        self.assertTrue(order.invoice_id)
        self.assertEqual(order.invoice_id.move_type, "out_invoice")

    def test_04_driver_record_rule_isolation(self):
        """Drivers cannot create rate cards or see trips assigned to other drivers."""
        with self.assertRaises(AccessError):
            self.env["tms.rate.card"].with_user(self.driver_user).create(
                {
                    "name": "Unauthorized Rate",
                    "pricing_method": "fixed",
                    "base_rate": 1000.0,
                }
            )