import uuid
from django.db import models

class Customer(models.Model):
    STATUS_CHOICES = [('T0','T0'),('T1','T1'),('T2','T2'),('T3','T3'),('T_FLAGGED','T_FLAGGED')]
    customer_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField('iam.User', on_delete=models.CASCADE, related_name='customer_profile')
    name = models.CharField(max_length=80, blank=True)
    trust_tier = models.CharField(max_length=20, choices=STATUS_CHOICES, default='T0')
    default_address_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table = 'customers'
        ordering = ['-created_at']
    def __str__(self):
        return self.name or str(self.user_id)[:8]

class CustomerAddress(models.Model):
    address_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey('Customer', on_delete=models.CASCADE, related_name='addresses')
    label = models.CharField(max_length=20, blank=True)
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True)
    landmark = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=6)
    city = models.CharField(max_length=40, blank=True)
    geo_lat = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    geo_lng = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    geocode_confidence = models.CharField(max_length=10, null=True, blank=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table = 'customer_addresses'
        ordering = ['-created_at']
    def __str__(self):
        return f"{self.label} - {self.customer.name}"

class Cart(models.Model):
    STATUS_CHOICES = [('ACTIVE','Active'),('CONVERTED','Converted'),('ABANDONED','Abandoned')]
    cart_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey('Customer', on_delete=models.CASCADE, related_name='carts')
    site = models.ForeignKey('network.Site', null=True, on_delete=models.CASCADE, related_name='carts')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    updated_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table = 'carts'
    def __str__(self):
        return f"Cart {self.cart_id} - {self.customer.name}"

class CartLine(models.Model):
    cart = models.ForeignKey('Cart', on_delete=models.CASCADE, related_name='lines')
    line_no = models.PositiveSmallIntegerField()
    sku = models.ForeignKey('catalog.Sku', on_delete=models.CASCADE, related_name='cart_lines')
    qty = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    class Meta:
        db_table = 'cart_lines'
        unique_together = [('cart', 'line_no')]

class CustomerOrder(models.Model):
    STATUS_CHOICES = [('PLACED','Placed'),('PAYMENT_PENDING','Payment Pending'),('PAYMENT_FAILED','Payment Failed'),('CONFIRMED','Confirmed'),('PICKING','Picking'),('INTERRUPTED','Interrupted'),('PICKED','Picked'),('RACK_DROPPED','Rack Dropped'),('PARTIALLY_FULFILLED','Partially Fulfilled'),('PACKED','Packed'),('PRICE_FINALIZED','Price Finalized'),('STAGED','Staged'),('RIDER_ASSIGNED','Rider Assigned'),('PICKED_UP','Picked Up'),('OUT_FOR_DELIVERY','Out for Delivery'),('ARRIVED','Arrived'),('DELIVERED','Delivered'),('CANCELLED','Cancelled'),('CANCELLED_PENDING_RETURN','Cancelled Pending Return'),('EXPIRED','Expired'),('FAILED','Failed'),('CLOSED_RTO','Closed RTO'),('REFUNDED','Refunded')]
    PAYMENT_METHODS = [('COD','Cash on Delivery'),('CASHFREE','Cashfree (UPI/Card)')]
    PAYMENT_STATUS = [('PENDING','Pending'),('CAPTURED','Captured'),('FAILED','Failed'),('REFUNDED','Refunded')]
    order_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_no = models.CharField(max_length=20, unique=True)
    customer = models.ForeignKey('Customer', on_delete=models.CASCADE, related_name='orders')
    site = models.ForeignKey('network.Site', on_delete=models.CASCADE, related_name='orders')
    address = models.ForeignKey('CustomerAddress', on_delete=models.CASCADE, related_name='orders')
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='PLACED')
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default='PENDING')
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    coupon_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    combo_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    combo_offer_details = models.JSONField(default=list, blank=True)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=10, decimal_places=2)
    short_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    cancel_reason = models.TextField(blank=True)
    cancel_actor = models.CharField(max_length=64, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    # Rack Drop is the store-floor hand-off: a picker has carried the picked
    # units to the packing rack and confirmed the drop. It is deliberately
    # distinct from PACKED, which means the bag is packed and staged with a slot and
    # waiting at a staging slot for a rider.
    rack_location = models.CharField(max_length=50, null=True, blank=True)
    rack_dropped_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    # Pickup code for proof of delivery. Only the hash is kept: the plain value is
    # handed to the customer once over the outbox event and never stored, so a
    # database leak does not hand over the ability to close somebody's delivery.
    # Cleared on use, which makes the code single-use rather than a standing
    # permission to close the order again.
    pod_otp_hash = models.CharField(max_length=64, null=True, blank=True)
    pod_issued_at = models.DateTimeField(null=True, blank=True)
    delivery_slot = models.CharField(max_length=60, blank=True)
    coupon_code = models.CharField(max_length=30, blank=True)
    placed_at = models.DateTimeField(auto_now_add=True)
    promise_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        db_table = 'customer_orders'
        ordering = ['-placed_at']
    def __str__(self):
        return self.order_no


class PaymentAttempt(models.Model):
    """Server-owned Cashfree attempt linked to one shopper order."""
    STATUS_CHOICES = [
        ('CREATED', 'Created'), ('PENDING', 'Pending'),
        ('PAID', 'Paid'), ('FAILED', 'Failed'), ('EXPIRED', 'Expired'),
    ]
    attempt_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(CustomerOrder, on_delete=models.CASCADE,
                              related_name='payment_attempts')
    provider_order_id = models.CharField(max_length=64, unique=True)
    payment_session_id = models.TextField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='CREATED')
    provider_payment_id = models.CharField(max_length=80, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payment_attempts'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['order', 'status'], name='ix_payattempt_order_status')]

class CustomerOrderLine(models.Model):
    STATUS_CHOICES = [('PENDING','Pending'),('PICKED','Picked'),('SHORT','Short'),('CANCELLED','Cancelled')]
    order = models.ForeignKey('CustomerOrder', on_delete=models.CASCADE, related_name='lines')
    line_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    line_no = models.PositiveSmallIntegerField()
    sku = models.ForeignKey('catalog.Sku', on_delete=models.CASCADE, related_name='order_lines')
    lot = models.ForeignKey('catalog.InventoryLot', null=True, on_delete=models.SET_NULL, related_name='order_lots')
    qty = models.PositiveIntegerField()
    picked_qty = models.PositiveIntegerField(default=0)
    packed_qty = models.PositiveIntegerField(default=0)
    shipped_qty = models.PositiveIntegerField(default=0)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    class Meta:
        db_table = 'customer_order_lines'
        unique_together = [('order', 'line_no')]

class CustomerFeedback(models.Model):
    """Store-recorded customer feedback, linked to a customer and optionally an order."""
    CHANNEL_CHOICES = [('CALL', 'Call'), ('WHATSAPP', 'WhatsApp'), ('EMAIL', 'Email'),
                       ('IN_PERSON', 'In person'), ('OTHER', 'Other')]
    STATUS_CHOICES = [('OPEN', 'Open'), ('RESOLVED', 'Resolved')]
    feedback_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='feedback')
    order = models.ForeignKey(CustomerOrder, on_delete=models.SET_NULL,
                              null=True, blank=True, related_name='feedback')
    site = models.ForeignKey('network.Site', on_delete=models.SET_NULL,
                             null=True, blank=True, related_name='customer_feedback')
    rating = models.PositiveSmallIntegerField(default=0)
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default='CALL')
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='OPEN')
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'customer_feedback'
        ordering = ['-created_at']


class OrderStatusHistory(models.Model):
    history_id = models.BigAutoField(primary_key=True)
    order = models.ForeignKey('CustomerOrder', on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(max_length=30, null=True, blank=True)
    to_status = models.CharField(max_length=30)
    actor_type = models.CharField(max_length=20)
    actor_id = models.UUIDField(null=True, blank=True)
    remark = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table = 'order_status_history'
        ordering = ['-created_at']
