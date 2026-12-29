
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class ProductionRecipe(models.Model):
    """
    A recipe defines how much material is required
    to manufacture a specified quantity of a product.
    """

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='production_recipes'
    )

    product = models.ForeignKey(
        'inventory.Product',
        on_delete=models.PROTECT,
        related_name='production_recipes'
    )

    name = models.CharField(max_length=150)

    description = models.TextField(blank=True)

    output_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(0.001)],
        help_text='Quantity of finished product produced by this recipe.'
    )

    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_production_recipes'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'name'],
                name='unique_production_recipe_name_per_business'
            ),
            models.CheckConstraint(
                condition=Q(output_quantity__gt=0),
                name='recipe_output_quantity_positive'
            ),
        ]

    def __str__(self):
        return f'{self.name} - {self.product.name}'

    @property
    def total_materials(self):
        return self.materials.count()


class RecipeMaterial(models.Model):
    """
    Materials required for a production recipe.

    Quantity represents the amount needed to produce
    the recipe's defined output_quantity.
    """

    recipe = models.ForeignKey(
        ProductionRecipe,
        on_delete=models.CASCADE,
        related_name='materials'
    )

    product = models.ForeignKey(
        'inventory.Product',
        on_delete=models.PROTECT,
        related_name='production_recipe_materials'
    )

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(0.001)]
    )

    notes = models.CharField(
        max_length=255,
        blank=True
    )

    class Meta:
        ordering = ['product__name']
        constraints = [
            models.UniqueConstraint(
                fields=['recipe', 'product'],
                name='unique_material_per_recipe'
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='recipe_material_quantity_positive'
            ),
        ]

    def __str__(self):
        return f'{self.product.name} - {self.quantity}'


class ProductionBatch(models.Model):
    """
    A production batch records one manufacturing activity.

    Draft batches do not affect inventory.
    Completed batches deduct materials and add finished goods.
    """

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    business = models.ForeignKey(
        'businesses.Business',
        on_delete=models.CASCADE,
        related_name='production_batches'
    )

    recipe = models.ForeignKey(
        ProductionRecipe,
        on_delete=models.PROTECT,
        related_name='batches'
    )

    batch_number = models.CharField(
        max_length=40,
        null=True,
        blank=True
    )

    production_date = models.DateField(
        default=timezone.localdate
    )

    planned_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(0.001)]
    )

    produced_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0
    )

    wastage_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0
    )

    other_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )

    total_material_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0
    )

    total_production_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0
    )

    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0
    )

    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='DRAFT'
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_production_batches'
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-production_date', '-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'batch_number'],
                condition=Q(batch_number__isnull=False),
                name='unique_batch_number_per_business'
            ),
            models.CheckConstraint(
                condition=Q(planned_quantity__gt=0),
                name='batch_planned_quantity_positive'
            ),
            models.CheckConstraint(
                condition=Q(produced_quantity__gte=0),
                name='batch_produced_quantity_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(wastage_quantity__gte=0),
                name='batch_wastage_quantity_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(other_cost__gte=0),
                name='batch_other_cost_nonnegative'
            ),
        ]
        indexes = [
            models.Index(
                fields=['business', 'production_date']
            ),
            models.Index(
                fields=['business', 'status']
            ),
        ]

    def __str__(self):
        return self.batch_number or f'Production batch #{self.pk}'

    @property
    def product(self):
        return self.recipe.product

    @property
    def is_completed(self):
        return self.status == 'COMPLETED'


class ProductionBatchMaterial(models.Model):
    """
    Snapshot of material requirements and actual consumption
    for a particular production batch.
    """

    batch = models.ForeignKey(
        ProductionBatch,
        on_delete=models.CASCADE,
        related_name='materials'
    )

    product = models.ForeignKey(
        'inventory.Product',
        on_delete=models.PROTECT,
        related_name='production_batch_materials'
    )

    planned_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(0.001)]
    )

    actual_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0
    )

    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0
    )

    class Meta:
        ordering = ['product__name']
        constraints = [
            models.UniqueConstraint(
                fields=['batch', 'product'],
                name='unique_material_per_production_batch'
            ),
            models.CheckConstraint(
                condition=Q(planned_quantity__gt=0),
                name='batch_material_planned_quantity_positive'
            ),
            models.CheckConstraint(
                condition=Q(actual_quantity__gte=0),
                name='batch_material_actual_quantity_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name='batch_material_unit_cost_nonnegative'
            ),
        ]

    def __str__(self):
        return f'{self.product.name} - {self.batch}'
