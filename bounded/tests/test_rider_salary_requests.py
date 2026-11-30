"""Salary is paid only on a rider-raised, DS-approved request."""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from bounded.iam.models import User
from bounded.money.models import (EmployeeBankDetail, RiderSalaryRequest,
                                  SalaryPayment)
from bounded.network.models import Site
from bounded.delivery.models import RiderProfile


@override_settings(CASHFREE_PAYOUT_APP_ID='a', CASHFREE_PAYOUT_SECRET_KEY='b',
                   CASHFREE_ENV='sandbox')
class RiderSalaryRequestTests(TestCase):
    def setUp(self):
        cache.clear()
        self.site = Site.objects.create(code='DS-SAL', name='Salary Store', site_type='DS')
        self.rider_user = User.objects.create(
            email='rider-sal@zippzo.in', password_hash=make_password('Rider123!'),
            role='RIDER', status='ACTIVE', phone='9000000000', full_name='Request Rider')
        self.rider = RiderProfile.objects.create(
            user=self.rider_user, name='Request Rider', phone='9000000000',
            vehicle_type='BIKE', current_site=self.site)
        self.admin = User.objects.create(
            email='ds-admin-sal@zippzo.in', password_hash=make_password('Admin123!'),
            role='OPS_MANAGER', status='ACTIVE')
        EmployeeBankDetail.objects.create(
            user=self.rider_user, bank_name='HDFC', bank_account_number='12345',
            ifsc='HDFC0001', account_holder_name='Request Rider')
        self.client = APIClient()

    def _login(self, user):
        self.client.force_authenticate(user)

    def test_rider_creates_request_and_duplicate_is_rejected(self):
        self._login(self.rider_user)
        r = self.client.post('/api/money/rider-salary-requests/',
                             {'amount': '2500.00', 'notes': 'November salary'}, format='json')
        self.assertEqual(201, r.status_code, r.data)
        row = RiderSalaryRequest.objects.get()
        self.assertEqual(self.rider, row.rider)
        self.assertEqual('PENDING', row.status)
        dup = self.client.post('/api/money/rider-salary-requests/',
                               {'amount': '100'}, format='json')
        self.assertEqual(400, dup.status_code, dup.data)

    def test_rider_cannot_approve_and_admin_can(self):
        req = RiderSalaryRequest.objects.create(
            rider=self.rider, site=self.site, amount=Decimal('2500'))
        self._login(self.rider_user)
        denied = self.client.post(f'/api/money/rider-salary-requests/{req.request_id}/approve/')
        self.assertEqual(403, denied.status_code, denied.data)
        self._login(self.admin)
        ok = self.client.post(f'/api/money/rider-salary-requests/{req.request_id}/approve/')
        self.assertEqual(200, ok.status_code, ok.data)
        req.refresh_from_db()
        self.assertEqual('APPROVED', req.status)
        self.assertIsNotNone(req.salary_payment_id)
        self.assertEqual(Decimal('2500'), req.salary_payment.amount)

    def test_payment_blocked_without_approved_request(self):
        payment = SalaryPayment.objects.create(
            user=self.rider_user, site=self.site, amount=Decimal('1000'))
        self._login(self.admin)
        blocked = self.client.post(f'/api/money/salary-payments/{payment.payment_id}/pay/')
        self.assertEqual(409, blocked.status_code, blocked.data)
        cash = self.client.post(f'/api/money/salary-payments/{payment.payment_id}/mark-paid/')
        self.assertEqual(409, cash.status_code, cash.data)

    def test_approved_request_can_be_paid(self):
        req = RiderSalaryRequest.objects.create(
            rider=self.rider, site=self.site, amount=Decimal('2500'))
        self._login(self.admin)
        self.client.post(f'/api/money/rider-salary-requests/{req.request_id}/approve/')
        req.refresh_from_db()
        responses = [
            {'status': 'SUCCESS', 'data': {'token': 't'}},
            {'status': 'SUCCESS', 'data': {'beneficiary_id': 'EMP_1'}},
            {'status': 'SUCCESS', 'data': {'transfer_id': 'TR_1', 'status': 'SUCCESS'}},
        ]
        with patch('bounded.money.cashfree_payouts._request',
                   side_effect=lambda *a, **kw: responses.pop(0)):
            result = self.client.post(
                f'/api/money/salary-payments/{req.salary_payment_id}/pay/')
        self.assertEqual(200, result.status_code, result.data)
        req.salary_payment.refresh_from_db()
        self.assertEqual('SUCCESS', req.salary_payment.payout_status)
