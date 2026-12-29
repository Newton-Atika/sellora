
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import (
    Expense,
    ExpenseCategory,
    ExpensePayment,
)


class ExpenseCategoryForm(forms.ModelForm):

    class Meta:
        model = ExpenseCategory
        fields = [
            'name',
            'category_type',
            'description',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Rent, Transport, Salaries',
            }),
            'category_type': forms.Select(attrs={
                'class': 'form-control',
            }),
            'description': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional category description',
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

        self.fields['description'].required = False

    def clean_name(self):
        name = self.cleaned_data['name'].strip()

        qs = ExpenseCategory.objects.filter(
            business=self.business,
            name__iexact=name
        )

        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise ValidationError(
                'This category already exists for this business.'
            )

        return name


class ExpenseForm(forms.ModelForm):

    class Meta:
        model = Expense

        fields = [
            'category',
            'title',
            'description',
            'amount',
            'expense_date',
            'due_date',
            'reference',
            'notes',
        ]

        widgets = {
            'category': forms.Select(attrs={
                'class': 'form-control',
            }),

            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Monthly shop rent',
            }),

            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Describe the expense...',
            }),

            'amount': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0.01',
                'placeholder': '0.00',
            }),

            'expense_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),

            'due_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),

            'reference': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional transaction reference',
            }),

            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Additional notes...',
            }),
        }

    def __init__(self, *args, business=None, **kwargs):
        self.business = business
        super().__init__(*args, **kwargs)

        self.fields['category'].queryset = (
            ExpenseCategory.objects.filter(
                business=business,
                is_active=True
            ).order_by('name')
        )

        self.fields['due_date'].required = False
        self.fields['description'].required = False
        self.fields['reference'].required = False
        self.fields['notes'].required = False

    def clean_category(self):
        category = self.cleaned_data['category']

        if (
            self.business is None
            or category.business_id != self.business.id
        ):
            raise ValidationError(
                'Invalid expense category.'
            )

        return category

    def clean_amount(self):
        amount = self.cleaned_data['amount']

        if amount <= Decimal('0.00'):
            raise ValidationError(
                'The expense amount must be greater than zero.'
            )

        return amount


class ExpensePaymentForm(forms.Form):

    amount = forms.DecimalField(
        label='Payment Amount',
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0.01'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0.01',
            'placeholder': 'Enter payment amount',
        })
    )

    payment_method = forms.ChoiceField(
        label='Payment Method',
        choices=ExpensePayment.PAYMENT_METHODS,
        widget=forms.Select(attrs={
            'class': 'form-control',
        })
    )

    payment_date = forms.DateField(
        label='Payment Date',
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date',
        })
    )

    reference = forms.CharField(
        label='Transaction Reference',
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. M-Pesa transaction code',
        })
    )

    notes = forms.CharField(
        label='Payment Notes',
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Optional payment notes...',
        })
    )
