"""Manager-controlled after-sale eligibility for cancel, return, replacement."""
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from bounded.catalog.models import Sku, ProductReplacementOption
from bounded.iam.models import User
from bounded.network.models import Site
from bounded.orders.models import Customer, CustomerAddress, CustomerOrder, CustomerOrderLine
from bounded.reverse.models import ReplacementOrder


class AfterSalePolicyTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create(
            email='policy-manager@zippzo.in', password_hash=make_password('Admin123!'),
            role='OPS_MANAGER', status='ACTIVE')
        self.staff = User.objects.create(
            email='policy-staff@zippzo.in', password_hash=make_password('Staff123!'),
            role='WAREHOUSE_STAFF', status='ACTIVE')
        self.site = Site.objects.create(code='DS-POL', name='Policy Store', site_type='DS')
        self.sku = Sku.objects.create(sku_code='POL-1', name='Policy product')
        self.customer_user = User.objects.create(
            email='policy-customer@zippzo.in', password_hash=make_password('Cust123!'),
            role='CUSTOMER', status='ACTIVE')
        customer = Customer.objects.create(user=self.customer_user, name='Policy customer')
        address = CustomerAddress.objects.create(customer=customer, label='Home')
        self.order = CustomerOrder.objects.create(
            order_no='POL-ORDER-1', customer=customer, site=self.site,
            address=address, payment_method='COD', subtotal=Decimal('100'),
            grand_total=Decimal('100'))
        self.client = APIClient()
        self.client.force_authenticate(self.manager)

    def test_all_after_sale_options_default_to_no(self):
        self.assertFalse(self.sku.can_cancel)
        self.assertFalse(self.sku.can_return)
        self.assertFalse(self.sku.can_replace)

    def test_manager_can_toggle_flags_but_staff_cannot(self):
        r = self.client.patch(f'/api/catalog/skus/{self.sku.sku_id}/', {
            'can_cancel': False, 'can_return': False, 'can_replace': True,
            'policy_notes': 'Fragile item',
        }, format='json')
        self.assertEqual(200, r.status_code, r.data)
        self.sku.refresh_from_db()
        self.assertFalse(self.sku.can_cancel)
        self.assertTrue(self.sku.can_replace)
        self.client.force_authenticate(self.staff)
        denied = self.client.patch(f'/api/catalog/skus/{self.sku.sku_id}/',
                                   {'can_replace': False}, format='json')
        self.assertEqual(403, denied.status_code, denied.data)

    def test_replacement_requires_a_configured_option(self):
        replacement = Sku.objects.create(sku_code='POL-2', name='Replacement product')
        blocked = self.client.post('/api/reverse/replacements/', {
            'order': str(self.order.order_id), 'original_sku': str(self.sku.sku_id),
            'sku': str(replacement.sku_id), 'qty': 1,
        }, format='json')
        self.assertEqual(400, blocked.status_code, blocked.data)
        self.sku.can_replace = True
        self.sku.save(update_fields=['can_replace'])
        ProductReplacementOption.objects.create(
            source_sku=self.sku, replacement_sku=replacement)
        ok = self.client.post('/api/reverse/replacements/', {
            'order': str(self.order.order_id), 'original_sku': str(self.sku.sku_id),
            'sku': str(replacement.sku_id), 'qty': 1,
            'reason': 'Damaged on arrival',
        }, format='json')
        self.assertEqual(201, ok.status_code, ok.data)
        self.assertEqual(1, ReplacementOrder.objects.count())
        self.assertEqual('PENDING', ok.data['status'])

    def test_shopper_picks_from_available_replacements(self):
        replacement = Sku.objects.create(sku_code='POL-3', name='Shopper replacement')
        CustomerOrderLine.objects.create(
            order=self.order, line_no=1, sku=self.sku, qty=1,
            unit_price=Decimal('100'), line_total=Decimal('100'))
        self.sku.can_replace = True
        self.sku.save(update_fields=['can_replace'])
        ProductReplacementOption.objects.create(
            source_sku=self.sku, replacement_sku=replacement)
        self.client.force_authenticate(self.customer_user)
        options = self.client.get(
            f'/api/reverse/replacements/available/?original_sku={self.sku.sku_id}')
        self.assertEqual(200, options.status_code, options.data)
        self.assertEqual('Shopper replacement', options.data[0]['name'])
        result = self.client.post('/api/reverse/replacements/request/', {
            'order': str(self.order.order_id), 'original_sku': str(self.sku.sku_id),
            'sku': str(replacement.sku_id), 'qty': 1, 'reason': 'Wrong item',
        }, format='json')
        self.assertEqual(201, result.status_code, result.data)
        row = ReplacementOrder.objects.get()
        self.assertEqual(self.customer_user.user_id, row.requested_by)
        self.assertEqual('PENDING', row.status)
