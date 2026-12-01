"""Store CRM: contact details, purchase summary and recorded feedback."""
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from bounded.iam.models import User
from bounded.network.models import Site
from bounded.orders.models import Customer, CustomerAddress, CustomerFeedback, CustomerOrder


class CrmTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(code='DS-CRM', name='CRM Store', site_type='DS')
        self.admin = User.objects.create(
            email='crm-admin@zippzo.in', password_hash=make_password('Admin123!'),
            role='OPS_MANAGER', status='ACTIVE')
        self.shop_user = User.objects.create(
            email='crm-customer@zippzo.in', password_hash=make_password('Cust123!'),
            role='CUSTOMER', status='ACTIVE', phone='9876543210', full_name='CRM Customer')
        self.customer = Customer.objects.create(user=self.shop_user, name='CRM Customer')
        address = CustomerAddress.objects.create(
            customer=self.customer, label='Home', line1='1 Main St', city='City', pincode='500001')
        self.order = CustomerOrder.objects.create(
            order_no='CRM-ORDER-1', customer=self.customer, site=self.site,
            address=address, payment_method='COD', subtotal=Decimal('250'),
            grand_total=Decimal('250'), status='DELIVERED')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_crm_lists_contact_and_recent_purchase(self):
        r = self.client.get('/api/orders/ds/crm-customers?site_code=DS-CRM')
        self.assertEqual(200, r.status_code, r.data)
        row = next(x for x in r.data['results'] if x['customer_id'] == str(self.customer.customer_id))
        self.assertEqual('crm-customer@zippzo.in', row['email'])
        self.assertEqual('9876543210', row['phone'])
        self.assertEqual('CRM-ORDER-1', row['last_order_no'])
        self.assertEqual(1, row['order_count'])

    def test_clicking_a_customer_shows_exact_purchase_details(self):
        r = self.client.get(
            f'/api/orders/ds/customer-orders?customer={self.customer.customer_id}&site_code=DS-CRM')
        self.assertEqual(200, r.status_code, r.data)
        order = r.data['results'][0]
        self.assertEqual('CRM-ORDER-1', order['order_no'])
        self.assertEqual('250.00', order['grand_total'])
        self.assertIn('lines', order)
        self.assertIn('address', order)

    def test_admin_records_feedback_and_staff_cannot(self):
        r = self.client.post('/api/orders/customer-feedback/', {
            'customer': str(self.customer.customer_id), 'site': str(self.site.site_id),
            'rating': 4, 'channel': 'CALL', 'notes': 'Happy with delivery',
        }, format='json')
        self.assertEqual(201, r.status_code, r.data)
        row = CustomerFeedback.objects.get()
        self.assertEqual(self.admin.user_id, row.created_by)
        self.assertEqual(4, row.rating)
        staff = User.objects.create(
            email='crm-staff@zippzo.in', password_hash=make_password('Staff123!'),
            role='WAREHOUSE_STAFF', status='ACTIVE')
        self.client.force_authenticate(staff)
        denied = self.client.post('/api/orders/customer-feedback/', {
            'customer': str(self.customer.customer_id), 'rating': 5,
        }, format='json')
        self.assertEqual(403, denied.status_code, denied.data)
