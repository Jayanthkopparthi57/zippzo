"""Replacement fulfilment and return pickup execution."""
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from bounded.catalog.models import InventoryLot, ProductReplacementOption, Sku
from bounded.delivery.models import DeliveryTask, RiderProfile
from bounded.ds_ops.models import PackTask
from bounded.iam.models import User
from bounded.inventory.models import StockMovement
from bounded.network.models import Location, Site
from bounded.orders.models import Customer, CustomerAddress, CustomerOrder
from bounded.reverse.models import CancellationPutaway, ReplacementOrder, ReturnOrder


class AfterSaleFulfilmentTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(code='DS-FUL', name='Fulfilment Store', site_type='DS')
        self.admin = User.objects.create(
            email='fulfil-admin@zippzo.in', password_hash=make_password('Admin123!'),
            role='OPS_MANAGER', status='ACTIVE')
        self.rider_user = User.objects.create(
            email='fulfil-rider@zippzo.in', password_hash=make_password('Rider123!'),
            role='RIDER', status='ACTIVE', full_name='Fulfil Rider')
        self.rider = RiderProfile.objects.create(
            user=self.rider_user, name='Fulfil Rider', phone='9000000000',
            vehicle_type='BIKE', current_site=self.site, is_online=True)
        Location.objects.create(
            location_id='FUL-BIN-1', site=self.site, location_type='STAGING',
            barcode='FUL-BIN-1', is_sellable_bin=True)
        self.sku = Sku.objects.create(sku_code='FUL-1', name='Original product')
        self.replacement = Sku.objects.create(sku_code='FUL-2', name='Replacement product')
        InventoryLot.objects.create(
            sku=self.replacement, site=self.site, batch_number='FUL-LOT-1')
        shop_user = User.objects.create(
            email='fulfil-customer@zippzo.in', password_hash=make_password('Cust123!'),
            role='CUSTOMER', status='ACTIVE')
        customer = Customer.objects.create(user=shop_user, name='Fulfil Customer')
        address = CustomerAddress.objects.create(
            customer=customer, label='Home', line1='1 Main', city='City', pincode='500001')
        self.order = CustomerOrder.objects.create(
            order_no='FUL-ORDER-1', customer=customer, site=self.site,
            address=address, payment_method='COD', subtotal=Decimal('100'),
            grand_total=Decimal('100'), status='DELIVERED')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def _replacement(self):
        ProductReplacementOption.objects.create(
            source_sku=self.sku, replacement_sku=self.replacement)
        return ReplacementOrder.objects.create(
            order=self.order, original_sku=self.sku, sku=self.replacement,
            qty=2, site=self.site, status='APPROVED', reason='Damaged')

    def test_issue_creates_order_pack_task_and_rider_job(self):
        row = self._replacement()
        r = self.client.post(f'/api/reverse/replacements/{row.replacement_id}/issue/')
        self.assertEqual(200, r.status_code, r.data)
        row.refresh_from_db()
        self.assertEqual('ISSUED', row.status)
        self.assertIsNotNone(row.fulfilment_order_id)
        self.assertIsNotNone(row.delivery_task_id)
        self.assertEqual('PACKED', row.fulfilment_order.status)
        self.assertEqual(1, row.fulfilment_order.lines.count())
        self.assertEqual(1, PackTask.objects.filter(order=row.fulfilment_order).count())
        task = DeliveryTask.objects.get(pk=row.delivery_task_id)
        self.assertIsNotNone(task.staging_bin)
        self.assertEqual(self.rider, task.rider)
        self.assertTrue(StockMovement.objects.filter(
            movement_ref='PACK', ref_id=str(row.fulfilment_order.lines.first().line_id)).exists())

    def test_cancellation_putaway_accepts_a_scanned_bin(self):
        Location.objects.create(
            location_id='RET-BIN-1', site=self.site, location_type='BIN',
            barcode='SCAN-BIN-1', is_sellable_bin=True)
        lot = InventoryLot.objects.create(
            sku=self.replacement, site=self.site, batch_number='CAN-LOT-1')
        putaway = CancellationPutaway.objects.create(
            code='CAN-1', order=self.order, site=self.site, sku=self.replacement,
            lot=lot, qty=1, status='PENDING_QC')
        r = self.client.post(
            f'/api/reverse/cancellation-putaways/{putaway.putaway_id}/complete/',
            {'destination_bin': 'SCAN-BIN-1'}, format='json')
        self.assertEqual(200, r.status_code, r.data)
        putaway.refresh_from_db()
        self.assertEqual('COMPLETED', putaway.status)
        self.assertEqual('SCAN-BIN-1', putaway.destination_bin)

    def test_return_pickup_can_be_scheduled_and_confirmed(self):
        ret = ReturnOrder.objects.create(
            order=self.order, reason='Wrong item', status='RETURN_CREATED')
        r = self.client.post(f'/api/reverse/returns/{ret.return_id}/schedule-pickup/',
                             {'rider': str(self.rider.rider_id)}, format='json')
        self.assertEqual(200, r.status_code, r.data)
        ret.refresh_from_db()
        self.assertEqual('PICKUP_SCHEDULED', ret.status)
        self.assertEqual(self.rider, ret.pickup_rider)
        self.assertIsNotNone(ret.pickup_scheduled_at)
        r = self.client.post(f'/api/reverse/returns/{ret.return_id}/mark-picked-up/')
        self.assertEqual(200, r.status_code, r.data)
        ret.refresh_from_db()
        self.assertEqual('PICKED_UP', ret.status)
        self.assertIsNotNone(ret.picked_up_at)
