"""GRN management table: vendor, product count and quantities per receipt."""
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from bounded.catalog.models import Sku
from bounded.iam.models import User
from bounded.network.models import Site
from bounded.supply.models import Asn, Grn, GrnLine, Vendor


class GrnVendorTableTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create(
            email='grn-admin@zippzo.in', password_hash=make_password('Admin123!'),
            role='SUPER_ADMIN', status='ACTIVE')
        self.site = Site.objects.create(code='DS-GRN', name='GRN Store', site_type='DS')
        self.vendor = Vendor.objects.create(code='V-GRN', name='GRN Vendor')
        self.asn = Asn.objects.create(
            asn_no='ASN-GRN-1', type='VENDOR_PO',
            source_vendor=self.vendor, dest_site=self.site)
        self.grn = Grn.objects.create(asn=self.asn, grn_no='GRN-GRN-1', status='COMPLETED')
        self.sku = Sku.objects.create(sku_code='GRN-SKU-1', name='GRN product')
        GrnLine.objects.create(
            grn=self.grn, sku=self.sku, ordered_qty=10,
            received_qty=10, accepted_qty=9)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_grn_list_exposes_vendor_and_quantity_totals(self):
        response = self.client.get(f'/api/supply/grns/?asn__dest_site={self.site.site_id}')
        self.assertEqual(200, response.status_code, response.data)
        rows = response.data['results'] if 'results' in response.data else response.data
        row = next(r for r in rows if r['grn_id'] == str(self.grn.grn_id))
        self.assertEqual('GRN Vendor', row['vendor_name'])
        self.assertEqual('V-GRN', row['vendor_code'])
        self.assertEqual(1, row['product_count'])
        self.assertEqual(10, int(row['total_received']))
        self.assertEqual(9, int(row['total_accepted']))
