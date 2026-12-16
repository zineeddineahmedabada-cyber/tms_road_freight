from datetime import timedelta
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestTmsOrdersBilling(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Order = cls.env["tms.transport.order"]
        cls.RateCard = cls.env["tms.rate.card"]
        cls.Partner = cls.env["res.partner"]

        cls.client_a = cls.Partner.create({"name": "Client Alpha Freight"})
        cls.client_b = cls.Partner.create({"name": "Client Beta Logistics"})

        cls.now = fields.Datetime.now()
        cls.deadline = cls.now + timedelta(days=2)

    def _create_order(self, partner, origin="Oran", dest="Alger", distance=400.0, weight=10.0, rate_card=False):
        return self.Order.create({
            "partner_id": partner.id,
            "origin_city": origin,
            "dest_city": dest,
            "pickup_date": self.now,
            "delivery_deadline": self.deadline,
            "cargo_description": "General palletized freight",
            "distance_km": distance,
            "weight_tons": weight,
            "rate_card_id": rate_card.id if rate_card else False,
        })

    def test_01_rate_card_pricing_and_surcharge(self):
        card = self.RateCard.create({
            "name": "Per Ton-Km + 10% Fuel",
            "partner_id": self.client_a.id,
            "origin_zone": "Oran",
            "dest_zone": "Alger",
            "pricing_method": "per_ton_km",
            "base_rate": 2.0,
            "fuel_surcharge_pct": 10.0,
            "min_charge": 5000.0,
        })
        order = self._create_order(self.client_a, distance=400.0, weight=10.0)
        order.action_confirm()

        # subtotal = 2.0 * 10 * 400 = 8000; +10% surcharge = 8800.0
        self.assertEqual(order.state, "confirmed")
        self.assertEqual(order.rate_card_id, card)
        self.assertAlmostEqual(order.agreed_price, 8800.0, places=2)

    def test_02_min_charge_and_missing_rate_card_error(self):
        # Order with no active rate cards should raise UserError on confirm
        order_no_card = self._create_order(self.client_b, origin="Tlemcen", dest="Sidi Bel Abbes", distance=50.0, weight=1.0)
        with self.assertRaises(UserError):
            order_no_card.action_confirm()

        # Generic rate card with minimum charge floor
        self.RateCard.create({
            "name": "Generic Per Km Min 15000",
            "pricing_method": "per_km",
            "base_rate": 100.0,
            "fuel_surcharge_pct": 0.0,
            "min_charge": 15000.0,
        })
        order_min = self._create_order(self.client_b, origin="Tlemcen", dest="Sidi Bel Abbes", distance=50.0, weight=2.0)
        order_min.action_confirm()
        self.assertAlmostEqual(order_min.agreed_price, 15000.0, places=2)

    def test_03_invoicing_batch_cron_and_guards(self):
        self.RateCard.create({
            "name": "Fixed Oran-Alger",
            "origin_zone": "Oran",
            "dest_zone": "Alger",
            "pricing_method": "fixed",
            "base_rate": 65000.0,
            "fuel_surcharge_pct": 0.0,
        })

        order1 = self._create_order(self.client_a, origin="Oran", dest="Alger")
        order1.action_confirm()
        order1.write({"state": "delivered"})

        order2 = self._create_order(self.client_a, origin="Oran", dest="Alger")
        order2.action_confirm()
        order2.write({"state": "delivered"})

        # Batch invoicing should invoice both delivered orders once
        invoiced_count = self.Order.action_batch_invoice_delivered()
        self.assertEqual(invoiced_count, 2)
        self.assertEqual(order1.state, "invoiced")
        self.assertEqual(order2.state, "invoiced")
        self.assertTrue(order1.invoice_id)
        self.assertEqual(order1.invoice_id.move_type, "out_invoice")
        self.assertAlmostEqual(order1.invoice_id.amount_total, 65000.0, places=2)

        # Second batch run should not create duplicate invoices
        self.assertEqual(self.Order.action_batch_invoice_delivered(), 0)
        self.assertEqual(order1.invoice_count, 1)

        # Guard checks: duplicate invoice or cancelling an invoiced order
        with self.assertRaises(UserError):
            order1.action_create_invoice()
        with self.assertRaises(UserError):
            order1.action_cancel()