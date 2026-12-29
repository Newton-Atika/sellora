from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum, Q


class ProductCategory(models.Model):
    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='product_categories'
    )
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name'],
                name='unique_product_category_per_business'
            )
        ]

    def __str__(self):
        return self.name


class Product(models.Model):

    PRODUCT_TYPES = [
        ('resale', 'Purchased for Resale'),
        ('raw_material', 'Raw Material'),
        ('finished_good', 'Manufactured / Finished Good'),
        ('consumable', 'Consumable'),
    ]

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='products'
    )

    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=80, blank=True)

    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.SET_NULL,
        related_name='products',
        blank=True,
        null=True
    )

    product_type = models.CharField(
        max_length=30,
        choices=PRODUCT_TYPES,
        default='resale'
    )

    description = models.TextField(blank=True)
    unit = models.CharField(
        max_length=30,
        default='pcs',
        help_text='Examples: pcs, kg, litres, boxes, metres'
    )
    cost_price = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    selling_price = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    minimum_stock = models.DecimalField(
        max_digits=14, decimal_places=3, default=Decimal('0.000')
    )
    track_stock = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'sku'],
                condition=~Q(sku=''),
                name='unique_product_sku_per_business'
            ),
            models.CheckConstraint(
                condition=Q(cost_price__gte=0),
                name='product_cost_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(selling_price__gte=0),
                name='product_selling_price_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(minimum_stock__gte=0),
                name='product_minimum_stock_nonnegative'
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def stock_balance(self):
        if not self.track_stock:
            return None
        incoming = (
            self.stock_movements.filter(direction='IN')
            .aggregate(total=Sum('quantity'))['total'] or Decimal('0.000')
        )
        outgoing = (
            self.stock_movements.filter(direction='OUT')
            .aggregate(total=Sum('quantity'))['total'] or Decimal('0.000')
        )
        return incoming - outgoing

    @property
    def stock_value(self):
        balance = self.stock_balance
        if balance is None:
            return None
        batch_value = self.stock_batches.aggregate(
            total=Sum(models.F('remaining_quantity') * models.F('unit_cost'))
        )['total']
        if batch_value is not None:
            return batch_value
        return balance * self.cost_price

    @property
    def stock_status(self):
        if not self.track_stock:
            return 'not_tracked'
        balance = self.stock_balance
        if balance <= 0:
            return 'out_of_stock'
        if balance <= self.minimum_stock:
            return 'low_stock'
        return 'in_stock'


class StockMovement(models.Model):

    DIRECTIONS = [
        ('IN', 'Stock In'),
        ('OUT', 'Stock Out'),
    ]

    MOVEMENT_TYPES = [
        ('OPENING', 'Opening Stock'),
        ('PURCHASE', 'Purchase'),
        ('SALE', 'Sale'),
        ('PRODUCTION', 'Production'),
        ('ADJUSTMENT', 'Stock Adjustment'),
        ('RETURN', 'Return'),
        ('SERVICE', 'Service Consumption'),
        ('WASTAGE', 'Wastage'),
    ]

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='stock_movements'
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name='stock_movements'
    )
    direction = models.CharField(max_length=3, choices=DIRECTIONS)
    movement_type = models.CharField(max_length=20, choices=MOVEMENT_TYPES)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='stock_movements'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='stock_movement_quantity_positive'
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name='stock_movement_cost_nonnegative'
            ),
        ]

    def __str__(self):
        return f'{self.product.name} - {self.direction} - {self.quantity}'


class StockBatch(models.Model):
    """A traceable receipt/production layer with its own actual unit cost."""
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name='stock_batches'
    )
    business = models.ForeignKey(
        'businesses.Business', on_delete=models.CASCADE,
        related_name='stock_batches'
    )
    source_movement = models.OneToOneField(
        StockMovement, on_delete=models.PROTECT,
        related_name='created_batch', null=True, blank=True
    )
    batch_number = models.CharField(max_length=40, unique=True)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2)
    received_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    remaining_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    received_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['received_at', 'id']
        indexes = [
            models.Index(fields=['business', 'product', 'remaining_quantity'], name='inv_batch_available_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name='stock_batch_cost_nonnegative'),
            models.CheckConstraint(condition=Q(received_quantity__gt=0), name='stock_batch_received_positive'),
            models.CheckConstraint(condition=Q(remaining_quantity__gte=0), name='stock_batch_remaining_nonnegative'),
            models.CheckConstraint(condition=Q(remaining_quantity__lte=models.F('received_quantity')), name='stock_batch_remaining_lte_received'),
        ]

    def __str__(self):
        return f'{self.product.name} - KSh {self.unit_cost:.2f} ({self.remaining_quantity} available)'

    @property
    def display_label(self):
        return f'{self.product.name} – KSh {self.unit_cost:.2f} – {self.remaining_quantity} {self.product.unit} available'


class StockBatchAllocation(models.Model):
    """Records which batch quantities were consumed by a stock movement."""
    movement = models.ForeignKey(
        StockMovement, on_delete=models.PROTECT, related_name='batch_allocations'
    )
    batch = models.ForeignKey(
        StockBatch, on_delete=models.PROTECT, related_name='allocations'
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='batch_allocation_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name='batch_allocation_cost_nonnegative'),
        ]
