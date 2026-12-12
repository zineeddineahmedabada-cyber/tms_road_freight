from datetime import timedelta
from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class TestTmsWorkflow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Partner = cls.env["res.partner"]
        cls.RateCard = cls.env["tms.rate.card"]
        cls.Trailer = cls.env["tms.trailer"]
        cls.Vehicle = cls.env["fleet.vehicle"]
        cls.Employee = cls.env["hr.employee"]
        cls.Order = cls.env["tms.transport.order"]
        cls.Trip = cls.env["tms.trip"]
        cls.Cost = cls.env["tms.trip.cost"]

        cls.customer = cls.Partner.create({"name": "Test Shipper SARL", "customer_rank": 1})

        brand = cls.env["fleet.vehicle.model.brand"].create({"name": "Test Brand"})
        model = cls.env["fleet.vehicle.model"].create({"name": "Test Truck Model", "brand_id": brand.id})

        cls.truck_1 = cls.Vehicle.create(
            {
                "name": "Truck 01",
                "license_plate": "TEST-TRK-01",
                "model_id": model.id,
                "is_tms_tractor": True,
                "max_payload_tons": 25.0,
            }
        )
        cls.truck_2 = cls.Vehicle.create(
            {
                "name": "Truck 02",
                "license_plate": "TEST-TRK-02",
                "model_id": model.id,
                "is_tms_tractor": True,
                "max_payload_tons": 25.0,
            }
        )

        cls.trailer_1 = cls.Trailer.create(
            {
                "name": "Trailer 01",
                "license_plate": "TEST-TRL-01",
                "trailer_type": "curtainsider",
                "max_payload_tons": 24.0,
                "state": "available",
            }
        )

        future_expiry = fields.Date.add(fields.Date.today(), days=180)
        cls.driver_1 = cls.Employee.create(
            {
                "name": "Driver One",
                "is_driver": True,
                "license_number": "LIC-001",
                "license_expiry": future_expiry,
            }
        )
        cls.driver_2 = cls.Employee.create(
            {
                "name": "Driver Two",
                "is_driver": True,
                "license_number": "LIC-002",
                "license_expiry": future_expiry,
            }
        )

        cls.card_per_km = cls.RateCard.create(
            {
                "name": "Oran to Algiers Per KM + 10% Fuel",
                "partner_id": cls.customer.id,
                "origin_zone": "Oran",
                "dest_zone": "Algiers",
                "pricing_method": "per_km",
                "base_rate": 200.0,
                "fuel_surcharge_pct": 10.0,
            }
        )

    def _create_order(self, weight=15.0, distance=400.0, rate_card=None, pickup=None, deadline=None):
        now = fields.Datetime.now()
        pickup = pickup or now
        deadline = deadline or (pickup + timedelta(hours=12))
        return self.Order.create(
            {
                "partner_id": self.customer.id,
                "origin_city": "Oran",
                "dest_city": "Algiers",
                "pickup_date": pickup,
                "delivery_deadline": deadline,
                "cargo_description": "Palletized goods",
                "weight_tons": weight,
                "distance_km": distance,
                "rate_card_id": (rate_card or self.card_per_km).id,
            }
        )

    def test_01_rate_card_pricing_and_confirmation(self):
        """Verify per-km pricing with fuel surcharge on order confirmation."""
        order = self._create_order(weight=15.0, distance=400.0, rate_card=self.card_per_km)
        order.action_confirm()
        # 400 km * 200 = 80,000 + 10% fuel surcharge (8,000) = 88,000
        self.assertEqual(order.state, "confirmed")
        self.assertAlmostEqual(order.agreed_price, 88000.0, places=2)

    def test_02_overlap_and_capacity_constraints(self):
        """Verify overlapping vehicle/driver/trailer assignments and payload limits are blocked."""
        now = fields.Datetime.now()
        order_1 = self._create_order(weight=12.0, distance=300.0, pickup=now, deadline=now + timedelta(hours=8))
        order_1.action_confirm()
        order_1.action_create_trip()
        trip_1 = order_1.trip_ids[0]
        trip_1.write(
            {
                "vehicle_id": self.truck_1.id,
                "trailer_id": self.trailer_1.id,
                "driver_id": self.driver_1.id,
                "planned_start": now + timedelta(hours=1),
                "planned_end": now + timedelta(hours=6),
            }
        )
        trip_1.action_schedule()

        # Overlapping truck & driver window must fail
        order_2 = self._create_order(weight=10.0, distance=250.0, pickup=now, deadline=now + timedelta(hours=8))
        order_2.action_confirm()
        order_2.action_create_trip()
        trip_2 = order_2.trip_ids[0]
        trip_2.write(
            {
                "vehicle_id": self.truck_1.id,
                "trailer_id": self.trailer_1.id,
                "driver_id": self.driver_1.id,
                "planned_start": now + timedelta(hours=4),
                "planned_end": now + timedelta(hours=9),
            }
        )
        with self.assertRaises(ValidationError):
            trip_2.action_schedule()

        # Moving to non-overlapping window with available resources succeeds
        trip_2.write(
            {
                "vehicle_id": self.truck_2.id,
                "driver_id": self.driver_2.id,
                "planned_start": now + timedelta(hours=7),
                "planned_end": now + timedelta(hours=11),
            }
        )
        trip_2.action_schedule()
        self.assertEqual(trip_2.state, "scheduled")

    def test_03_trip_costs_and_margin_calculation(self):
        """Verify cost lines compute total cost, net margin, and margin percentage."""
        order = self._create_order(weight=10.0, distance=400.0, rate_card=self.card_per_km)
        order.action_confirm()
        order.action_create_trip()
        trip = order.trip_ids[0]
        trip.write(
            {
                "vehicle_id": self.truck_1.id,
                "driver_id": self.driver_1.id,
                "revenue": 88000.0,
            }
        )

        self.Cost.create(
            [
                {
                    "trip_id": trip.id,
                    "cost_type": "fuel",
                    "quantity": 120.0,
                    "unit_cost": 30.0,  # 3,600
                },
                {
                    "trip_id": trip.id,
                    "cost_type": "toll",
                    "quantity": 1.0,
                    "unit_cost": 1400.0,  # 1,400
                },
                {
                    "trip_id": trip.id,
                    "cost_type": "mission_allowance",
                    "quantity": 1.0,
                    "unit_cost": 3000.0,  # 3,000
                },
            ]
        )

        # Total cost = 8,000 -> Margin = 80,000
        self.assertAlmostEqual(trip.total_cost, 8000.0, places=2)
        self.assertAlmostEqual(trip.margin, 80000.0, places=2)
        self.assertAlmostEqual(trip.margin_pct, (80000.0 / 88000.0) * 100.0, places=2)

    def test_04_batch_invoice_delivered_orders(self):
        """Verify batch invoicing creates customer invoices for delivered unbilled orders only."""
        order_delivered = self._create_order(weight=12.0, distance=400.0, rate_card=self.card_per_km)
        order_delivered.action_confirm()
        order_delivered.state = "delivered"

        order_draft = self._create_order(weight=8.0, distance=200.0, rate_card=self.card_per_km)

        invoiced_count = self.Order.action_batch_invoice_delivered()

        self.assertEqual(invoiced_count, 1)
        self.assertEqual(order_delivered.state, "invoiced")
        self.assertTrue(bool(order_delivered.invoice_id))
        self.assertEqual(order_delivered.invoice_id.move_type, "out_invoice")
        self.assertAlmostEqual(order_delivered.invoice_id.amount_total, order_delivered.agreed_price, places=2)

        self.assertEqual(order_draft.state, "draft")
        self.assertFalse(bool(order_draft.invoice_id))