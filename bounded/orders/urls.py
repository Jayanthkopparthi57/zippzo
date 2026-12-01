from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (CustomerViewSet, CustomerAddressViewSet, CartViewSet,
                    CartLineViewSet, CustomerOrderViewSet,
                    CustomerOrderLineViewSet, CustomerFeedbackViewSet,
                    OrderStatusHistoryViewSet, DSCustomerCrmView, DSCustomerOrdersView,
                    CheckoutView, StorefrontView, OrderCancelView,
                    CashfreePaymentStatusView, CashfreeWebhookView,
                    CashfreeAbandonView,
                    ShopperProfileView)
router = DefaultRouter()
router.register(r'customers', CustomerViewSet)
router.register(r'addresses', CustomerAddressViewSet)
router.register(r'carts', CartViewSet)
router.register(r'cart-lines', CartLineViewSet)
router.register(r'orders', CustomerOrderViewSet)
router.register(r'order-lines', CustomerOrderLineViewSet)
router.register(r'order-history', OrderStatusHistoryViewSet)
router.register(r'customer-feedback', CustomerFeedbackViewSet)

# Explicit paths, declared before the router's `orders` prefix so they are not
# swallowed by the viewset route.
urlpatterns = [
    path('checkout', CheckoutView.as_view(), name='orders-checkout'),
    path('storefront', StorefrontView.as_view(), name='orders-storefront'),
    path('payments/cashfree/webhook', CashfreeWebhookView.as_view(), name='cashfree-webhook'),
    path('payments/<uuid:order_id>/status', CashfreePaymentStatusView.as_view(), name='cashfree-payment-status'),
    path('payments/<uuid:order_id>/abandon/', CashfreeAbandonView.as_view(), name='cashfree-payment-abandon'),
    path('shopper-profile', ShopperProfileView.as_view(), name='shopper-profile'),
    path('ds/crm-customers', DSCustomerCrmView.as_view(), name='ds-crm-customers'),
    path('ds/customer-orders', DSCustomerOrdersView.as_view(), name='ds-customer-orders'),
    path('orders/<uuid:order_id>/cancel/', OrderCancelView.as_view(), name='order-cancel'),
    path('', include(router.urls)),
]
