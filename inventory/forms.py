from decimal import Decimal

from django import forms

from .models import Product, ProductCategory


class ProductCategoryForm(forms.ModelForm):
    class Meta:
        model = ProductCategory
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Beverages'
            })
        }

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business = business

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if self.business:
            duplicates = ProductCategory.objects.filter(
                business=self.business, name__iexact=name
            )
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise forms.ValidationError(
                    'A category with this name already exists in this business.'
                )
        return name


class ProductForm(forms.ModelForm):

    initial_stock = forms.DecimalField(
        required=False,
        min_value=Decimal('0'),
        decimal_places=3,
        max_digits=14,
        initial=Decimal('0.000'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control', 'step': '0.001',
            'min': '0', 'placeholder': '0'
        })
    )

    opening_unit_cost = forms.DecimalField(
        required=False,
        min_value=Decimal('0'),
        decimal_places=2,
        max_digits=14,
        widget=forms.NumberInput(attrs={
            'class': 'form-control', 'step': '0.01',
            'min': '0', 'placeholder': '0.00'
        })
    )

    class Meta:
        model = Product
        fields = [
            'name', 'sku', 'category', 'product_type', 'description',
            'unit', 'cost_price', 'selling_price', 'minimum_stock',
            'track_stock',
        ]
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Blue Ballpoint Pen'
            }),
            'sku': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'e.g. PEN-001'
            }),
            'category': forms.Select(attrs={'class': 'form-control'}),
            'product_type': forms.Select(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 3,
                'placeholder': 'Optional product description'
            }),
            'unit': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'pcs, kg, litres, boxes...'
            }),
            'cost_price': forms.NumberInput(attrs={
                'class': 'form-control', 'step': '0.01', 'min': '0'
            }),
            'selling_price': forms.NumberInput(attrs={
                'class': 'form-control', 'step': '0.01', 'min': '0'
            }),
            'minimum_stock': forms.NumberInput(attrs={
                'class': 'form-control', 'step': '0.001', 'min': '0'
            }),
            'track_stock': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business = business

        categories = ProductCategory.objects.none()
        if business:
            categories = ProductCategory.objects.filter(
                business=business, is_active=True
            )
            # Keep a product's existing inactive category selectable while
            # editing, so unrelated edits do not silently clear its category.
            if self.instance and self.instance.pk and self.instance.category_id:
                categories = ProductCategory.objects.filter(
                    business=business
                ).filter(
                    models_q_active_or_current(self.instance.category_id)
                )
        self.fields['category'].queryset = categories
        self.fields['category'].required = False
        self.fields['category'].empty_label = 'No category'

        if self.instance and self.instance.pk:
            self.fields.pop('initial_stock', None)
            self.fields.pop('opening_unit_cost', None)

    def clean_category(self):
        category = self.cleaned_data.get('category')
        if category and self.business and category.business_id != self.business.id:
            raise forms.ValidationError('Select a category belonging to this business.')
        return category

    def clean_sku(self):
        sku = self.cleaned_data.get('sku')
        if not sku:
            return sku
        sku = sku.strip()
        if self.business:
            existing = Product.objects.filter(
                business=self.business, sku__iexact=sku
            )
            if self.instance and self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                raise forms.ValidationError(
                    'This SKU is already being used by another product in this business.'
                )
        return sku

    def clean(self):
        cleaned_data = super().clean()
        track_stock = cleaned_data.get('track_stock')
        initial_stock = cleaned_data.get('initial_stock') or Decimal('0')
        if not track_stock and initial_stock > 0:
            self.add_error(
                'initial_stock',
                'Opening stock cannot be entered when stock tracking is disabled.'
            )
        if initial_stock > 0:
            opening_unit_cost = cleaned_data.get('opening_unit_cost')
            cost_price = cleaned_data.get('cost_price')
            if opening_unit_cost is None and cost_price is None:
                self.add_error(
                    'opening_unit_cost', 'Enter the opening stock unit cost.'
                )
        return cleaned_data


def models_q_active_or_current(current_category_id):
    from django.db.models import Q
    return Q(is_active=True) | Q(pk=current_category_id)


class StockAdjustmentForm(forms.Form):
    direction = forms.ChoiceField(
        choices=[('IN', 'Add Stock'), ('OUT', 'Remove Stock')],
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    quantity = forms.DecimalField(
        min_value=Decimal('0.001'), max_digits=14, decimal_places=3,
        widget=forms.NumberInput(attrs={
            'class': 'form-control', 'step': '0.001',
            'min': '0.001', 'placeholder': 'Enter quantity'
        })
    )
    unit_cost = forms.DecimalField(
        required=False, min_value=Decimal('0'),
        max_digits=14, decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class': 'form-control', 'step': '0.01',
            'min': '0', 'placeholder': '0.00'
        })
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control', 'rows': 3,
            'placeholder': 'Explain why you are adjusting stock'
        })
    )
