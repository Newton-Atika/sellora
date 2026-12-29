
from django import forms
from django.forms import formset_factory, inlineformset_factory

from inventory.models import Product

from .models import Service, ServiceMaterial, ServiceSale


class ServiceForm(forms.ModelForm):

    class Meta:
        model = Service
        fields = [
            'name',
            'code',
            'category',
            'description',
            'price',
            'estimated_cost',
            'is_active',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Haircut, Vehicle servicing',
            }),
            'code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional service code',
            }),
            'category': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Beauty, Repairs, Printing',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Describe this service...',
            }),
            'price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0.01',
                'step': '0.01',
            }),
            'estimated_cost': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01',
            }),
            'is_active': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
        }

    def clean_name(self):
        name = self.cleaned_data['name'].strip()

        if not name:
            raise forms.ValidationError(
                'Enter a service name.'
            )

        return name


class ServiceMaterialForm(forms.ModelForm):

    class Meta:
        model = ServiceMaterial
        fields = ['product', 'quantity', 'notes']

        widgets = {
            'product': forms.Select(attrs={
                'class': 'form-control',
            }),
            'quantity': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0.001',
                'step': '0.001',
            }),
            'notes': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional notes',
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['product'].queryset = Product.objects.none()

        if business is not None:
            self.fields['product'].queryset = Product.objects.filter(
                business=business,
                is_active=True,
                track_stock=True,
            ).order_by('name')


ServiceMaterialFormSet = inlineformset_factory(
    Service,
    ServiceMaterial,
    form=ServiceMaterialForm,
    fields=['product', 'quantity', 'notes'],
    extra=1,
    can_delete=True,
)


class ServiceSaleForm(forms.Form):

    customer_name = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Customer name (optional)',
        })
    )

    customer_phone = forms.CharField(
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Customer phone (optional)',
        })
    )

    service_date = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date',
        })
    )

    discount = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        max_digits=14,
        initial=0,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '0',
            'step': '0.01',
        })
    )

    reference = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Optional transaction reference',
        })
    )

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Additional notes',
        })
    )


class ServiceSaleItemForm(forms.Form):

    service = forms.ModelChoiceField(
        queryset=Service.objects.none(),
        widget=forms.Select(attrs={
            'class': 'form-control',
        })
    )

    quantity = forms.DecimalField(
        min_value=0.001,
        max_digits=14,
        decimal_places=3,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '0.001',
            'step': '0.001',
        })
    )

    unit_price = forms.DecimalField(
        min_value=0,
        max_digits=14,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '0',
            'step': '0.01',
        })
    )

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['service'].queryset = Service.objects.none()

        if business is not None:
            self.fields['service'].queryset = Service.objects.filter(
                business=business,
                is_active=True,
            ).order_by('name')


ServiceSaleItemFormSet = formset_factory(
    ServiceSaleItemForm,
    extra=1,
    can_delete=True,
)


class ServicePaymentForm(forms.Form):

    amount = forms.DecimalField(
        min_value=0.01,
        max_digits=14,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '0.01',
            'step': '0.01',
        })
    )

    payment_method = forms.ChoiceField(
        choices=[
            ('CASH', 'Cash'),
            ('MPESA', 'M-Pesa'),
            ('BANK', 'Bank Transfer'),
            ('CARD', 'Card'),
            ('CHEQUE', 'Cheque'),
            ('OTHER', 'Other'),
        ],
        widget=forms.Select(attrs={
            'class': 'form-control',
        })
    )

    payment_date = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date',
        })
    )

    reference = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'M-Pesa code or payment reference',
        })
    )

    notes = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Optional notes',
        })
    )
