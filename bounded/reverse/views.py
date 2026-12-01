from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from django.db import transaction

from .models import ReturnOrder, ReplacementOrder, RTVOrder, RTSOrder, CancellationPutaway
from .serializers import (ReturnOrderSerializer, ReplacementOrderSerializer,
                          RTVOrderSerializer, RTSOrderSerializer,
                          CancellationPutawaySerializer)
from bounded.iam.permissions import IsAdminUserOrReadOnly

# A return is only worth opening once the goods have actually left the store
# for the customer, or once the order failed on the way back.
RETURNABLE_ORDER_STATES = {'DELIVERED', 'CANCELLED_PENDING_RETURN', 'FAILED'}

# The statuses a return can leave on its own. Anything else (REFUNDED, CLOSED)
# means somebody has already decided the outcome.
OPEN_RETURN_STATES = {
    'RETURN_CREATED', 'APPROVED', 'PICKUP_SCHEDULED', 'PICKED_UP',
    'RECEIVED_AT_DS', 'QC_IN_PROGRESS', 'REFUND_DECISION',
}

# States the goods can still be taken in from. Once inspection has happened
# the return is past receipt, and RECEIVED_AT_DS is where it lands after.
RECEIVABLE_STATES = {
    'RETURN_CREATED', 'APPROVED', 'PICKUP_SCHEDULED', 'PICKED_UP',
}

QC_DISPOSITIONS = {'RESTOCK', 'SCRAP', 'DAMAGED', 'RETURN_TO_VENDOR'}


def _visible_returns(user):
    """A shopper sees their own returns; the store sees its own orders'."""
    from bounded.ds_ops.access import is_superuser, operator_site_codes

    base = ReturnOrder.objects.select_related('order')
    if not user or not getattr(user, 'is_authenticated', False):
        return base.none()
    if is_superuser(user) or getattr(user, 'role', '') == 'ADMIN':
        return base.all()

    mine = base.filter(order__customer__user_id=user.user_id)
    codes = operator_site_codes(user)
    if not codes:
        # No site assignment still leaves a shopper their own returns - the
        # empty operator set must not empty the drawer.
        return mine
    return (mine | base.filter(order__site__code__in=codes)).distinct()


class ReturnOrderViewSet(viewsets.ModelViewSet):
    queryset = ReturnOrder.objects.select_related('order').all()
    serializer_class = ReturnOrderSerializer
    filterset_fields = ['status', 'fault']
    # A return is an append-only record: it is opened, received, inspected and
    # closed, and none of those steps is an edit of an earlier one. Leaving the
    # default ModelViewSet verbs in place meant DELETE was routed against the
    # visible queryset, so a shopper could delete their *own* settled return and
    # the one-open-per-order guard would then let them file a second one against
    # the same delivered order - restocking the same units again. No field here
    # is writable either, so PUT/PATCH could only ever have been confusing.
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        return _visible_returns(self.request.user)

    def create(self, request, *args, **kwargs):
        """Open a return against the caller's own order.

        The serializer is fully read-only, so this builds the row itself and
        fixes every field a client is not entitled to choose: no status, no
        fault, no refund. The order must be theirs *and* already delivered -
        the previous open serializer accepted any order id, which is how one
        account could file a return against somebody else's purchase.
        """
        from bounded.orders.models import CustomerOrder

        order_id = request.data.get('order')
        if not order_id:
            return Response({'error': 'order is required'}, status=400)
        order = CustomerOrder.objects.filter(pk=order_id).select_related(
            'customer').first()
        if order is None:
            return Response({'error': 'Order not found.'}, status=404)

        owns = (order.customer_id is not None
                and order.customer.user_id == request.user.user_id)
        if not owns:
            # 404 rather than 403: a foreign order id must not be confirmable.
            return Response({'error': 'Order not found.'}, status=404)

        if order.status not in RETURNABLE_ORDER_STATES:
            return Response({
                'error': f'{order.order_no} is {order.status}; a return can '
                         f'only be opened for '
                         f'{", ".join(sorted(RETURNABLE_ORDER_STATES))}.'
            }, status=409)

        # One return per order, and it covers the whole order - a return has no
        # lines of its own. Opening a second one after the first was closed put
        # the same units back on the shelf a second time and asked for a second
        # refund on goods the customer already sent back, which is how a store's
        # stock quietly grew every time somebody ran the returns screen. Only a
        # denial leaves the order open to another attempt.
        already = ReturnOrder.objects.filter(order=order).exclude(
            status='RETURN_DENIED').order_by('-created_at').first()
        if already is not None:
            if already.status in OPEN_RETURN_STATES:
                error = f'A return is already open for {order.order_no}.'
            else:
                error = (f'{order.order_no} has already been returned and '
                         f'settled; the goods are back with us.')
            return Response({
                'error': error,
                'return_id': str(already.return_id),
            }, status=409)

        blocked = list(order.lines.exclude(sku__can_return=True)
                       .values_list('sku__name', flat=True)[:5])
        if blocked:
            return Response(
                {'error': 'Returns are disabled for: ' + ', '.join(blocked)},
                status=409)

        reason = str(request.data.get('reason') or '').strip()
        if not reason:
            return Response({'error': 'Tell us what went wrong.'}, status=400)

        ret = ReturnOrder.objects.create(order=order, reason=reason,
                                         fault='NONE', status='RETURN_CREATED')
        return Response(ReturnOrderSerializer(ret).data, status=201)

    @action(detail=True, methods=['post'], url_path='schedule-pickup')
    def schedule_pickup(self, request, pk=None):
        """DS assigns a rider to collect the returned goods."""
        from django.utils import timezone
        from bounded.ds_ops.access import is_superuser
        user = request.user
        if not is_superuser(user) and getattr(user, 'role', '') not in ('OPS_MANAGER', 'ADMIN'):
            raise PermissionDenied('Only DS staff can schedule a return pickup.')
        row = self.get_object()
        if row.status not in ('RETURN_CREATED', 'APPROVED'):
            return Response({'error': 'This return cannot be scheduled for pickup.'},
                            status=status.HTTP_409_CONFLICT)
        rider_id = request.data.get('rider')
        if not rider_id:
            return Response({'error': 'rider is required.'}, status=400)
        from bounded.delivery.models import RiderProfile
        rider = RiderProfile.objects.filter(pk=rider_id).first()
        if rider is None:
            return Response({'error': 'No such rider.'}, status=404)
        row.status = 'PICKUP_SCHEDULED'
        row.pickup_scheduled_at = timezone.now()
        row.pickup_rider = rider
        row.pickup_notes = str(request.data.get('notes') or '')[:240]
        row.save(update_fields=['status', 'pickup_scheduled_at', 'pickup_rider', 'pickup_notes'])
        return Response(self.get_serializer(row).data)

    @action(detail=True, methods=['post'], url_path='mark-picked-up')
    def mark_picked_up(self, request, pk=None):
        """DS records that the assigned rider collected the goods."""
        from django.utils import timezone
        from bounded.ds_ops.access import is_superuser
        user = request.user
        if not is_superuser(user) and getattr(user, 'role', '') not in ('OPS_MANAGER', 'ADMIN'):
            raise PermissionDenied('Only DS staff can confirm a return pickup.')
        row = self.get_object()
        if row.status != 'PICKUP_SCHEDULED':
            return Response({'error': 'Schedule the pickup first.'}, status=status.HTTP_409_CONFLICT)
        row.status = 'PICKED_UP'
        row.picked_up_at = timezone.now()
        row.save(update_fields=['status', 'picked_up_at'])
        return Response(self.get_serializer(row).data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def receive(self, request, pk=None):
        """The store takes physical custody of goods coming back.

        This is the missing first step of the console, and the reason the
        whole flow was unreachable: `received_at_ds` had no setter anywhere,
        `qc` refused without it, and `restock` refused without the disposition
        `qc` is the only thing that writes. Each gate blocked the other, so no
        return opened through the API could ever be inspected or put back on
        sale. Receipt is now its own action, in the order the goods actually
        move: receive, inspect, restock.
        """
        from django.utils import timezone

        from bounded.ds_ops.access import require_site_access

        ret = ReturnOrder.objects.select_related('order').filter(pk=pk).first()
        if ret is None:
            return Response({'success': False, 'error': 'Return not found'},
                            status=404)
        if ret.order.site_id is None:
            return Response({'success': False,
                             'error': 'This order has no store against it.'},
                            status=409)
        site = ret.order.site
        try:
            require_site_access(request.user, site.code)
        except Exception as exc:  # PermissionDenied carries the reason
            return Response({'success': False, 'error': str(exc)}, status=403)

        # A caller may name the store it thinks it is working at. If it does,
        # it has to be the store the order was delivered from, or a picker
        # could file somebody else's goods against their own shelves.
        code = request.data.get('site_code') or request.data.get('store_code')
        if code and code != site.code:
            return Response({
                'success': False,
                'error': f'{code} did not deliver this order; it belongs to '
                         f'{site.code}.',
            }, status=400)

        if ret.received_at_ds:
            return Response({'success': True, 'already_received': True,
                             'return_id': str(ret.return_id),
                             'received_at_ds': str(ret.received_at_ds),
                             'site': site.code})

        if ret.status not in RECEIVABLE_STATES:
            return Response({
                'success': False,
                'error': f'{ret.order.order_no} is {ret.status}; there is '
                         f'nothing left to receive.',
            }, status=409)

        ret.received_at_ds = timezone.now()
        ret.status = 'RECEIVED_AT_DS'
        ret.save(update_fields=['received_at_ds', 'status'])
        return Response({'success': True, 'return_id': str(ret.return_id),
                         'site': site.code,
                         'received_at_ds': str(ret.received_at_ds)})

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def qc(self, request, pk=None):
        """Record what inspection found - the store's decision, not the shopper's."""
        from bounded.ds_ops.access import require_site_access

        ret = self.get_object()
        order = ret.order
        if order.site_id is None:
            return Response({'error': 'This order has no store against it.'},
                            status=409)
        try:
            require_site_access(request.user, order.site.code)
        except Exception as exc:  # PermissionDenied carries the reason
            return Response({'error': str(exc)}, status=403)

        if ret.received_at_ds is None:
            return Response({
                'error': 'Goods have not been received back at the store yet. '
                         'Receive the return first, then inspect it.'
            }, status=409)
        if ret.status == 'CLOSED':
            return Response({
                'error': 'These goods are already back on the shelf, so the '
                         'inspection cannot be changed now.'
            }, status=409)
        if ret.status == 'RETURN_DENIED':
            # A declined return is settled. Without this the inspection could
            # be run again with RESTOCK, which overwrites the disposition while
            # the status stays RETURN_DENIED - so restock would book the units
            # for an order that has since had a *second* return opened against
            # it, and both would be restocked.
            return Response({
                'error': 'This return was declined, so the inspection is '
                         'settled and cannot be run again.'
            }, status=409)

        disposition = str(request.data.get('qc_disposition') or '').upper()
        if disposition not in QC_DISPOSITIONS:
            return Response({
                'error': f'qc_disposition must be one of '
                         f'{", ".join(sorted(QC_DISPOSITIONS))}.'
            }, status=400)

        # The refund is validated before anything is written. This action runs
        # in a transaction, but returning a Response from inside @atomic exits
        # it *normally* - so a 400 on the amount used to commit the disposition
        # it was meant to reject, leaving a return half-inspected.
        refund = None
        if request.data.get('refund_amount') is not None and disposition == 'RESTOCK':
            from decimal import Decimal, InvalidOperation
            try:
                amount = Decimal(str(request.data['refund_amount'])).quantize(
                    Decimal('0.01'))
            except (InvalidOperation, ValueError, ArithmeticError):
                return Response({'error': 'refund_amount is not an amount.'},
                                status=400)
            if not amount.is_finite() or amount < 0:
                return Response({'error': 'refund_amount must be a non-negative amount.'},
                                status=400)
            if amount > order.grand_total:
                return Response({
                    'error': f'A refund cannot exceed the {order.grand_total} '
                             f'paid for {order.order_no}.'
                }, status=400)
            refund = amount

        ret.qc_disposition = disposition
        if ret.status in OPEN_RETURN_STATES:
            ret.status = 'REFUND_DECISION' if disposition == 'RESTOCK' else 'RETURN_DENIED'
        fields = ['qc_disposition', 'status']
        if refund is not None:
            ret.refund_amount = refund
            fields.append('refund_amount')
        ret.save(update_fields=fields)

        return Response(ReturnOrderSerializer(ret).data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def restock(self, request, pk=None):
        """Put received goods back into sellable stock at the given site.

        RESTOCK disposition -> balance increases and a RETURN movement is
        written. Idempotent: a second call is a no-op.

        The no-op holds for two independent reasons, because the ledger alone
        is not enough. `apply_stock` keys each movement on (type, ref, sku,
        lot, site, direction, container, container_ref), so replaying with the
        *same* bin is already swallowed by the idempotency check. Restocking
        the same return into a *different* bin is a different key and would
        add the units a second time, so the return's own state is checked up
        front under select_for_update: either it is already closed off, or a
        RETURN movement for it exists at this store - whichever bin that
        movement landed in.
        """
        from bounded.catalog.models import InventoryLot, Sku
        from bounded.ds_ops.access import require_site_access
        from bounded.inventory.models import StockMovement
        from bounded.inventory.stock import apply_stock
        from bounded.network.models import Site, Location

        # get_object() only proves the return is *visible* to this caller, and
        # a shopper's own return is visible to them. Restocking writes stock, so
        # it additionally requires being on the store's roster.
        peek = ReturnOrder.objects.select_related('order').filter(pk=pk).first()
        if peek is None:
            return Response({'success': False, 'error': 'Return not found'}, status=404)
        if peek.order.site_id is None:
            return Response({'success': False,
                             'error': 'This order has no store against it.'},
                            status=409)
        try:
            require_site_access(request.user, peek.order.site.code)
        except Exception as exc:  # PermissionDenied carries the reason
            return Response({'success': False, 'error': str(exc)}, status=403)

        ret = ReturnOrder.objects.select_for_update().filter(pk=pk).first()
        if ret is None:
            return Response({'success': False, 'error': 'Return not found'}, status=404)

        # The store named in the body has to be the store that delivered the
        # order. Without that, an operator holding two sites could restock
        # store A's goods onto store B's shelves and the ledger would record
        # them as B's.
        code = request.data.get('site_code') or request.data.get('store_code')
        if not code:
            return Response({'success': False, 'error': 'site_code is required'}, status=400)
        try:
            site = Site.objects.get(code=code)
        except Site.DoesNotExist:
            return Response({'success': False, 'error': 'Site not found'}, status=404)
        if site.pk != ret.order.site_id:
            return Response({
                'success': False,
                'error': f'{site.code} did not deliver this order; it belongs '
                         f'to {ret.order.site.code}.',
            }, status=400)

        already = ret.status == 'CLOSED' or StockMovement.objects.filter(
            movement_ref='RETURN', ref_id=str(ret.return_id), site=site).exists()
        if already:
            return Response({'success': True, 'already_restocked': True,
                             'return_id': str(ret.return_id),
                             'received_at_ds': str(ret.received_at_ds),
                             'site': site.code,
                             'restocked': []})

        if ret.received_at_ds is None:
            return Response({
                'success': False,
                'error': 'Goods have not been received back at the store yet. '
                         'Receive the return first, then inspect it.',
            }, status=409)

        if ret.qc_disposition != 'RESTOCK':
            return Response({
                'success': False,
                'error': f'QC disposition is {ret.qc_disposition or "unset"}; only RESTOCK puts goods back into stock.',
            }, status=400)

        if ret.status == 'RETURN_DENIED':
            # Defence in depth for rows written before `qc` refused to re-open
            # a declined return: disposition RESTOCK on a RETURN_DENIED return
            # is exactly the combination that would book units for an order
            # that has since had another return opened against it.
            return Response({
                'success': False,
                'error': 'This return was declined; declined goods are not '
                         'put back into stock.',
            }, status=409)

        bin_code = request.data.get('bin') or ''
        if bin_code:
            loc = Location.objects.filter(location_id=bin_code).first()
            if loc is None:
                return Response({'success': False,
                                 'error': f'Location {bin_code} not found'}, status=400)
            if loc.site_id != site.pk:
                return Response({'success': False,
                                 'error': f'Bin {bin_code} does not belong to {site.code}'},
                                status=400)
            container_ref = loc.location_id
        else:
            container_ref = ''

        lines = [l for l in ret.order.lines.all() if l.shipped_qty > 0]
        if not lines:
            return Response({'success': False,
                             'error': 'no shipped order lines to restock'}, status=400)
        missing_lot = [l.line_id for l in lines if l.lot_id is None]
        if missing_lot:
            return Response({
                'success': False,
                'error': 'order lines are missing a lot; stock cannot be attributed',
                'lines': [str(x) for x in missing_lot],
            }, status=400)

        moved = []
        for line in lines:
            sku = Sku.objects.filter(sku_id=line.sku_id).first()
            if sku is None:
                return Response({'success': False,
                                 'error': f'SKU for line {line.line_id} not found'},
                                status=400)
            lot = InventoryLot.objects.filter(lot_id=line.lot_id).first()
            if lot is None:
                return Response({'success': False,
                                 'error': f'Lot for line {line.line_id} not found'},
                                status=400)
            ok = apply_stock(
                site=site, sku=sku, lot=lot,
                qty=line.shipped_qty, direction='IN',
                movement_type='RETURN', ref_type='RETURN', ref_id=ret.return_id,
                # Stamp the operator from the token. A body-supplied actor_id
                # let the caller name somebody else on a stock movement.
                actor_id=str(getattr(request.user, 'user_id', '') or ''),
                actor_type=getattr(request.user, 'role', 'STAFF') or 'STAFF',
                container='BIN' if container_ref else 'SITE',
                container_ref=container_ref,
            )
            if ok:
                moved.append({'sku': sku.sku_code, 'lot': str(lot.lot_id),
                              'qty': line.shipped_qty})

        # Receipt and inspection both happened before this point; restock is
        # the store's last step, and closing the return is what the console
        # reads as "settled".
        ret.status = 'CLOSED'
        ret.save(update_fields=['status'])

        return Response({'success': True, 'return_id': str(ret.return_id),
                         'site': site.code, 'status': ret.status,
                         'restocked': moved})


def _scoped_orders(user, model):
    """RTV / RTS rows for orders this caller may see.

    Both viewsets were bare ModelViewsets over the whole table, so any
    authenticated account could create, edit or delete the logistics record
    behind somebody else's return-to-vendor shipment.
    """
    from bounded.ds_ops.access import is_superuser, operator_site_codes

    base = model.objects.select_related('order')
    if not user or not getattr(user, 'is_authenticated', False):
        return base.none()
    if is_superuser(user) or getattr(user, 'role', '') == 'ADMIN':
        return base.all()
    mine = base.filter(order__customer__user_id=user.user_id)
    codes = operator_site_codes(user)
    if not codes:
        return mine
    return (mine | base.filter(order__site__code__in=codes)).distinct()


class RTVOrderViewSet(viewsets.ModelViewSet):
    queryset = RTVOrder.objects.all()
    serializer_class = RTVOrderSerializer

    def get_queryset(self):
        return _scoped_orders(self.request.user, RTVOrder)


class RTSOrderViewSet(viewsets.ModelViewSet):
    queryset = RTSOrder.objects.all()
    serializer_class = RTSOrderSerializer

    def get_queryset(self):
        return _scoped_orders(self.request.user, RTSOrder)


class CancellationPutawayViewSet(viewsets.ModelViewSet):
    queryset = CancellationPutaway.objects.select_related(
        'order', 'site', 'sku', 'lot', 'created_by', 'completed_by').all()
    serializer_class = CancellationPutawaySerializer
    filterset_fields = {'status': ['exact'], 'site': ['exact'], 'order': ['exact'], 'sku': ['exact']}
    search_fields = ['code', 'order__order_no', 'sku__sku_code', 'destination_bin', 'reason_code']
    ordering_fields = ['created_at', 'qty', 'status']

    def get_permissions(self):
        from rest_framework.permissions import IsAuthenticated, SAFE_METHODS
        from bounded.iam.permissions import IsFieldSurface
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsFieldSurface()]

    def get_queryset(self):
        from bounded.ds_ops.access import is_superuser, operator_site_codes

        user = self.request.user
        if is_superuser(user):
            return self.queryset
        codes = operator_site_codes(user)
        return self.queryset.filter(site__code__in=codes)

    def perform_create(self, serializer):
        from bounded.ds_ops.access import require_site_access, require_session_facility
        site = serializer.validated_data['site']
        require_site_access(self.request.user, site.code)
        require_session_facility(self.request.user, site.code)
        serializer.save(created_by=self.request.user if getattr(self.request.user, 'is_authenticated', False) else None)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def complete(self, request, pk=None):
        from django.utils import timezone
        from bounded.ds_ops.access import require_site_access, require_session_facility
        from bounded.iam.names import acting_user_id
        from bounded.inventory.stock import apply_stock

        putaway = self.get_object()
        if putaway.status == 'COMPLETED':
            return Response({'success': True, 'already_completed': True, 'putaway_id': str(putaway.putaway_id), 'status': putaway.status})
        if putaway.status in ('REJECTED', 'CANCELLED'):
            return Response({'error': f'Putaway is {putaway.status} and cannot be completed.'}, status=400)
        require_site_access(request.user, putaway.site.code)
        require_session_facility(request.user, putaway.site.code)

        # The operator scans a product/bin; resolve it to a real location here
        # rather than trusting free text from the browser.
        scanned = str(request.data.get('destination_bin') or '').strip()
        if scanned:
            from bounded.network.models import Location
            location = Location.objects.filter(
                site=putaway.site, is_active=True, barcode__iexact=scanned).first()
            if location is None:
                location = Location.objects.filter(
                    site=putaway.site, is_active=True, location_id__iexact=scanned).first()
            if location is None:
                return Response({'error': 'No active bin matches that scan at this store.'}, status=400)
            putaway.destination_bin = location.barcode or location.location_id
            putaway.save(update_fields=['destination_bin'])
        if not putaway.destination_bin:
            return Response({'error': 'Scan a bin before completing putaway.'}, status=400)

        apply_stock(
            site=putaway.site, sku=putaway.sku, lot=putaway.lot, qty=putaway.qty,
            direction='IN', movement_type='CANCEL_PUTAWAY',
            ref_type='CANCELLATION_PUTAWAY', ref_id=str(putaway.putaway_id),
            actor_id=acting_user_id(request) or '',
            actor_type=getattr(request.user, 'role', 'STAFF') or 'STAFF',
            container='BIN', container_ref=putaway.destination_bin,
            supply_from='CUSTODY', supply_from_ref=str(putaway.order_id),
        )
        now = timezone.now()
        putaway.status = 'COMPLETED'
        putaway.completed_at = now
        putaway.completed_by = request.user if getattr(request.user, 'is_authenticated', False) else None
        putaway.save(update_fields=['status', 'completed_at', 'completed_by', 'updated_at'])
        return Response({'success': True, 'putaway_id': str(putaway.putaway_id), 'status': putaway.status})


def _issue_replacement(row, actor):
    """Turn an approved replacement into a real pick/pack/rider job."""
    import uuid
    from django.utils import timezone
    from bounded.catalog.models import InventoryLot
    from bounded.delivery.dispatch import auto_assign_task
    from bounded.delivery.models import DeliveryTask
    from bounded.ds_ops.models import PackTask
    from bounded.inventory.stock import already_applied, apply_stock
    from bounded.network.models import Location
    from bounded.orders.models import CustomerOrder, CustomerOrderLine

    source = row.order
    site = row.site or source.site
    lot = InventoryLot.objects.filter(sku=row.sku, site=site).order_by('-created_at').first()
    location = Location.objects.filter(site=site).first()
    staging_bin = getattr(location, 'code', None) or 'DS-STAGE'

    order = CustomerOrder.objects.create(
        order_no=f'REP-{uuid.uuid4().hex[:12].upper()}',
        customer=source.customer, site=site, address=source.address,
        status='PACKED', payment_method='COD', payment_status='PENDING',
        subtotal=0, delivery_fee=0, grand_total=0)
    line = CustomerOrderLine.objects.create(
        order=order, line_no=1, sku=row.sku, lot=lot, qty=row.qty,
        picked_qty=row.qty, packed_qty=row.qty, shipped_qty=0,
        unit_price=0, line_total=0, status='PICKED')

    if lot is not None:
        key = dict(site=site, sku=row.sku, lot=lot,
                   movement_type='PACK', ref_type='ORDERLINE',
                   ref_id=line.line_id, direction='IN',
                   container='CUSTODY', container_ref=str(line.line_id))
        if not already_applied(**key):
            apply_stock(
                **key, qty=row.qty, actor_id=str(getattr(actor, 'user_id', '') or ''),
                actor_type=getattr(actor, 'role', 'SYSTEM'), sellable=False,
                supply_from='CUSTODY', supply_from_ref=str(line.line_id))

    PackTask.objects.create(
        packlist_id=order.order_id, order=order, sku=row.sku_id,
        qty=row.qty, packed_qty=row.qty, staging_bin=staging_bin,
        status='COMPLETED', assigned_to=str(getattr(actor, 'user_id', '') or ''),
        completed_by=getattr(actor, 'user_id', None))
    task = DeliveryTask.objects.create(
        order=order, site=site, bin=None, status='UNASSIGNED',
        staging_bin=staging_bin, packed_at=timezone.now())
    auto_assign_task(task, actor)
    return order, task


class ReplacementOrderViewSet(viewsets.ModelViewSet):
    """Manager-controlled replacements; only eligible products can be used."""
    queryset = ReplacementOrder.objects.select_related(
        'order', 'sku', 'site').all()
    serializer_class = ReplacementOrderSerializer
    permission_classes = [IsAdminUserOrReadOnly]
    filterset_fields = ['status', 'order', 'sku', 'site']
    search_fields = ['order__order_no', 'sku__name', 'sku__sku_code']

    def get_permissions(self):
        if self.action == 'request':
            from rest_framework.permissions import IsAuthenticated
            return [IsAuthenticated()]
        if self.action == 'available':
            from rest_framework.permissions import IsAuthenticated
            return [IsAuthenticated()]
        return super().get_permissions()

    def perform_create(self, serializer):
        from rest_framework.exceptions import ValidationError
        from bounded.catalog.models import ProductReplacementOption
        order = serializer.validated_data['order']
        sku = serializer.validated_data['sku']
        original = serializer.validated_data.get('original_sku')
        if original is None:
            first_line = order.lines.select_related('sku').first()
            original = first_line.sku if first_line else None
        if original is None or not ProductReplacementOption.objects.filter(
                source_sku=original, replacement_sku=sku).exists():
            raise ValidationError(
                {'sku': 'This replacement product is not offered for that product. '
                        'Configure it in Product policies first.'})
        uid = getattr(self.request.user, 'user_id', None)
        serializer.save(
            created_by=uid, original_sku=original,
            site=getattr(order, 'site', None), status='PENDING')

    @action(detail=False, methods=['get'], url_path='available')
    def available(self, request):
        """Products a shopper may choose as a replacement for a given SKU."""
        from bounded.catalog.models import ProductReplacementOption
        source = request.query_params.get('original_sku') or request.query_params.get('sku')
        if not source:
            return Response({'error': 'original_sku is required.'}, status=status.HTTP_400_BAD_REQUEST)
        options = ProductReplacementOption.objects.filter(
            source_sku_id=source).select_related('replacement_sku')
        return Response([{
            'sku_id': str(o.replacement_sku_id),
            'sku_code': o.replacement_sku.sku_code,
            'name': o.replacement_sku.name,
            'mrp': str(o.replacement_sku.mrp),
        } for o in options])

    @action(detail=False, methods=['post'], url_path='request')
    def request(self, request):
        """Shopper raises a replacement, choosing from the manager's options."""
        from rest_framework.exceptions import ValidationError
        from bounded.catalog.models import ProductReplacementOption, Sku
        from bounded.orders.models import CustomerOrder
        order = CustomerOrder.objects.filter(
            order_id=request.data.get('order'),
            customer__user_id=request.user.user_id).first()
        if order is None:
            return Response({'error': 'Order not found.'}, status=404)
        original_id = request.data.get('original_sku')
        replacement_id = request.data.get('sku')
        try:
            original = Sku.objects.get(pk=original_id)
            replacement = Sku.objects.get(pk=replacement_id)
        except (Sku.DoesNotExist, ValueError, TypeError):
            raise ValidationError('Choose a valid product.')
        if not order.lines.filter(sku=original).exists():
            raise ValidationError('That product is not in this order.')
        if not original.can_replace:
            return Response({'error': 'Replacements are not available for this product.'},
                            status=status.HTTP_409_CONFLICT)
        if not ProductReplacementOption.objects.filter(
                source_sku=original, replacement_sku=replacement).exists():
            raise ValidationError('That replacement is not offered for this product.')
        qty = int(request.data.get('qty') or 1)
        if qty < 1:
            raise ValidationError({'qty': 'Quantity must be at least one.'})
        row = ReplacementOrder.objects.create(
            order=order, original_sku=original, sku=replacement, qty=qty,
            reason=str(request.data.get('reason') or '')[:500],
            status='PENDING', site=getattr(order, 'site', None),
            requested_by=request.user.user_id)
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        row = self.get_object()
        if row.status != 'PENDING':
            return Response({'error': 'Only a pending replacement can be approved.'},
                            status=status.HTTP_409_CONFLICT)
        row.status = 'APPROVED'
        row.decided_by = getattr(request.user, 'user_id', None)
        row.save(update_fields=['status', 'decided_by'])
        return Response(self.get_serializer(row).data)

    @action(detail=True, methods=['post'], url_path='issue')
    def issue(self, request, pk=None):
        from django.utils import timezone
        row = self.get_object()
        if row.status != 'APPROVED':
            return Response({'error': 'Approve the replacement before issuing it.'},
                            status=status.HTTP_409_CONFLICT)
        order, task = _issue_replacement(row, request.user)
        row.status = 'ISSUED'
        row.issued_at = timezone.now()
        row.fulfilment_order = order
        row.delivery_task = task
        row.save(update_fields=['status', 'issued_at', 'fulfilment_order', 'delivery_task'])
        data = self.get_serializer(row).data
        data['fulfilment_order_no'] = order.order_no
        data['rider_name'] = task.rider.name if task.rider_id else None
        return Response(data)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        row = self.get_object()
        if row.status in ('ISSUED', 'CANCELLED'):
            return Response({'error': 'This replacement is already settled.'},
                            status=status.HTTP_409_CONFLICT)
        row.status = 'CANCELLED'
        row.save(update_fields=['status'])
        return Response(self.get_serializer(row).data)
