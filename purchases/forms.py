
from decimal import Decimal

from django import forms
from django.forms import BaseFormSet, formset_factory

from inventory.models import Product

from .models import Supplier, Purchase, SupplierPayment


class SupplierForm(forms.ModelForm):

    class Meta:
        model = Supplier

        fields = [
            'name',
            'contact_person',
            'phone',
            'email',
            'location',
            'address',
            'payment_terms',
            'notes',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Supplier or company name'
            }),

            'contact_person': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Contact person'
            }),

            'phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Phone number'
            }),

            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'Email address'
            }),

            'location': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Town or location'
            }),

            'address': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Physical or postal address'
            }),

            'payment_terms': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Cash, 30 days'
            }),

            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Additional supplier information'
            }),
        }


class PurchaseForm(forms.ModelForm):

    class Meta:
        model = Purchase

        fields = [
            'supplier',
            'supplier_invoice_number',
            'purchase_date',
            'due_date',
            'notes',
        ]

        widgets = {
            'supplier': forms.Select(attrs={
                'class': 'form-control'
            }),

            'supplier_invoice_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Supplier invoice number'
            }),

            'purchase_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),

            'due_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),

            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional purchase notes'
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        if business:
            self.fields['supplier'].queryset = Supplier.objects.filter(
                business=business,
                is_active=True
            ).order_by('name')
        else:
            self.fields['supplier'].queryset = Supplier.objects.none()

    def clean(self):
        cleaned_data = super().clean()

        supplier = cleaned_data.get('supplier')
        purchase_date = cleaned_data.get('purchase_date')
        due_date = cleaned_data.get('due_date')

        if supplier and self.business:
            if supplier.business_id != self.business.id:
                self.add_error(
                    'supplier',
                    'Select a supplier belonging to this business.'
                )

        if purchase_date and due_date and due_date < purchase_date:
            self.add_error(
                'due_date',
                'The due date cannot be earlier than the purchase date.'
            )

        return cleaned_data


class PurchaseItemForm(forms.Form):

    product = forms.ModelChoiceField(
        queryset=Product.objects.none(),
        widget=forms.Select(attrs={
            'class': 'form-control'
        }),
        empty_label='Select product'
    )

    quantity = forms.DecimalField(
        min_value=Decimal('0.001'),
        max_digits=14,
        decimal_places=3,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.001',
            'min': '0.001',
            'placeholder': 'Quantity'
        })
    )

    unit_cost = forms.DecimalField(
        min_value=Decimal('0'),
        max_digits=14,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
            'placeholder': 'Unit cost'
        })
    )

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.business = business

        if business:
            self.fields['product'].queryset = Product.objects.filter(
                business=business,
                is_active=True
            ).order_by('name')


class BasePurchaseItemFormSet(BaseFormSet):

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs['business'] = self.business
        return kwargs

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        valid_items = []

        for form in self.forms:
            if not form.cleaned_data:
                continue

            if form.cleaned_data.get('DELETE'):
                continue

            product = form.cleaned_data.get('product')

            if not product:
                continue

            valid_items.append(form.cleaned_data)

        if not valid_items:
            raise forms.ValidationError(
                'Add at least one product to this purchase.'
            )

        product_ids = [
            item['product'].id
            for item in valid_items
        ]

        if len(product_ids) != len(set(product_ids)):
            raise forms.ValidationError(
                'A product appears more than once. '
                'Combine its quantities into one line.'
            )


PurchaseItemFormSet = formset_factory(
    PurchaseItemForm,
    formset=BasePurchaseItemFormSet,
    extra=3,
    can_delete=True,
    max_num=100,
    validate_max=True
)


class PurchaseReceiptForm(forms.Form):

    line_id = forms.IntegerField(
        widget=forms.HiddenInput()
    )

    quantity = forms.DecimalField(
        min_value=Decimal('0'),
        max_digits=14,
        decimal_places=3,
        initial=Decimal('0.000'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.001',
            'min': '0',
            'placeholder': 'Quantity received'
        })
    )


class BasePurchaseReceiptFormSet(BaseFormSet):

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        line_ids = [
            form.cleaned_data['line_id']
            for form in self.forms
        ]

        if len(line_ids) != len(set(line_ids)):
            raise forms.ValidationError(
                'A purchase item was submitted more than once.'
            )

        total_received = sum(
            (
                form.cleaned_data['quantity']
                for form in self.forms
            ),
            Decimal('0')
        )

        if total_received <= 0:
            raise forms.ValidationError(
                'Enter at least one quantity greater than zero.'
            )


PurchaseReceiptFormSet = formset_factory(
    PurchaseReceiptForm,
    formset=BasePurchaseReceiptFormSet,
    extra=0,
    max_num=100,
    validate_max=True
)


class SupplierPaymentForm(forms.ModelForm):

    class Meta:
        model = SupplierPayment

        fields = [
            'amount',
            'payment_date',
            'payment_method',
            'reference',
            'notes',
        ]

        widgets = {
            'amount': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0.01',
                'placeholder': 'Payment amount'
            }),

            'payment_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),

            'payment_method': forms.Select(attrs={
                'class': 'form-control'
            }),

            'reference': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Transaction reference'
            }),

            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional payment notes'
            }),
        }

    def clean_amount(self):
        amount = self.cleaned_data.get('amount')

        if amount is not None and amount <= Decimal('0'):
            raise forms.ValidationError(
                'Payment amount must be greater than zero.'
            )

        return amount
