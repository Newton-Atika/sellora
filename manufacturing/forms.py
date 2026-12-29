
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory

from inventory.models import Product

from .models import (
    ProductionRecipe,
    RecipeMaterial,
    ProductionBatch,
    ProductionBatchMaterial,
)


class ProductionRecipeForm(forms.ModelForm):

    class Meta:
        model = ProductionRecipe
        fields = [
            'name',
            'product',
            'description',
            'output_quantity',
            'is_active',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Standard Bread Recipe',
            }),
            'product': forms.Select(attrs={
                'class': 'form-control',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Describe this production recipe...',
            }),
            'output_quantity': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'min': '0.001',
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

        if business:
            self.fields['product'].queryset = Product.objects.filter(
                business=business,
                product_type='finished_good',
                is_active=True,
                track_stock=True,
            ).order_by('name')

        self.fields['description'].required = False

    def clean_product(self):
        product = self.cleaned_data['product']

        if self.business and product.business_id != self.business.id:
            raise ValidationError(
                'Select a finished product belonging to this business.'
            )

        if product.product_type != 'finished_good':
            raise ValidationError(
                'The recipe output must be a finished good.'
            )

        if not product.track_stock:
            raise ValidationError(
                'Stock tracking must be enabled for this product.'
            )

        return product

    def clean_name(self):
        name = self.cleaned_data['name'].strip()

        if self.business:
            duplicate = ProductionRecipe.objects.filter(
                business=self.business,
                name__iexact=name,
            )

            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)

            if duplicate.exists():
                raise ValidationError(
                    'A recipe with this name already exists.'
                )

        return name

    def clean_output_quantity(self):
        quantity = self.cleaned_data['output_quantity']

        if quantity <= Decimal('0'):
            raise ValidationError(
                'Output quantity must be greater than zero.'
            )

        return quantity


class RecipeMaterialForm(forms.ModelForm):

    class Meta:
        model = RecipeMaterial
        fields = [
            'product',
            'quantity',
            'notes',
        ]

        widgets = {
            'product': forms.Select(attrs={
                'class': 'form-control',
            }),
            'quantity': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'min': '0.001',
            }),
            'notes': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional material notes',
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

        if business:
            self.fields['product'].queryset = Product.objects.filter(
                business=business,
                product_type__in=['raw_material', 'consumable'],
                is_active=True,
                track_stock=True,
            ).order_by('name')

        self.fields['notes'].required = False

    def clean_product(self):
        product = self.cleaned_data.get('product')

        if product and self.business:
            if product.business_id != self.business.id:
                raise ValidationError(
                    'This material does not belong to your business.'
                )

            if product.product_type not in [
                'raw_material',
                'consumable',
            ]:
                raise ValidationError(
                    'Select a raw material or consumable.'
                )

            if not product.track_stock:
                raise ValidationError(
                    'Stock tracking must be enabled for this material.'
                )

        return product


RecipeMaterialFormSet = inlineformset_factory(
    ProductionRecipe,
    RecipeMaterial,
    form=RecipeMaterialForm,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


class ProductionBatchForm(forms.ModelForm):

    class Meta:
        model = ProductionBatch
        fields = [
            'recipe',
            'production_date',
            'planned_quantity',
            'notes',
        ]

        widgets = {
            'recipe': forms.Select(attrs={
                'class': 'form-control',
            }),
            'production_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),
            'planned_quantity': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.001',
                'min': '0.001',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Production instructions or notes...',
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

        self.fields['recipe'].queryset = ProductionRecipe.objects.filter(
            business=business,
            is_active=True,
        ).select_related('product').order_by('name')

        self.fields['notes'].required = False

    def clean_recipe(self):
        recipe = self.cleaned_data['recipe']

        if self.business and recipe.business_id != self.business.id:
            raise ValidationError(
                'Select a recipe belonging to this business.'
            )

        return recipe

    def clean_planned_quantity(self):
        quantity = self.cleaned_data['planned_quantity']

        if quantity <= 0:
            raise ValidationError(
                'Planned quantity must be greater than zero.'
            )

        return quantity


class ProductionCompletionForm(forms.Form):
    """
    Completion form with one actual-consumption field per
    material recorded against the selected batch.
    """

    produced_quantity = forms.DecimalField(
        label='Finished quantity',
        max_digits=14,
        decimal_places=3,
        min_value=Decimal('0.001'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.001',
            'min': '0.001',
        }),
    )

    wastage_quantity = forms.DecimalField(
        label='Finished product wastage',
        max_digits=14,
        decimal_places=3,
        min_value=Decimal('0'),
        initial=Decimal('0'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.001',
            'min': '0',
        }),
    )

    other_cost = forms.DecimalField(
        label='Additional production costs',
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        initial=Decimal('0'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
        }),
        help_text='Labour, electricity, packaging and other production costs.',
    )

    def __init__(self, *args, batch=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.batch = batch
        self.material_fields = {}

        if batch:
            for item in batch.materials.select_related('product'):
                field_name = f'material_{item.product_id}'

                self.fields[field_name] = forms.DecimalField(
                    label=(
                        f'{item.product.name} '
                        f'({item.product.unit})'
                    ),
                    max_digits=14,
                    decimal_places=3,
                    min_value=Decimal('0.001'),
                    initial=item.planned_quantity,
                    widget=forms.NumberInput(attrs={
                        'class': 'form-control',
                        'step': '0.001',
                        'min': '0.001',
                    }),
                    help_text=(
                        f'Planned: {item.planned_quantity} {item.product.unit}. '
                        f'Current reference cost: '
                        f'{item.product.cost_price:,.2f} per {item.product.unit}. '
                        'Final material cost is calculated from the actual FIFO '
                        'stock batches consumed when production is completed.'
                    ),
                )

                self.material_fields[field_name] = item.product_id

    def get_materials_used(self):
        """
        Return {product_id: actual_quantity}.
        Call after the form has passed validation.
        """
        return {
            product_id: self.cleaned_data[field_name]
            for field_name, product_id in self.material_fields.items()
        }
