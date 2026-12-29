from django import forms
from .models import Business


class BusinessCreationForm(forms.ModelForm):

    class Meta:
        model = Business

        fields = [
            'name',
            'category',
            'custom_category',
            'location',
            'currency',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Sunrise Bakery'
            }),

            'category': forms.Select(attrs={
                'class': 'form-control'
            }),

            'custom_category': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter your business category'
            }),

            'location': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Nairobi, Kenya'
            }),

            'currency': forms.Select(attrs={
                'class': 'form-control'
            }),
        }

    def clean(self):
        cleaned_data = super().clean()

        category = cleaned_data.get('category')
        custom_category = cleaned_data.get('custom_category')

        if category == 'other' and not custom_category:
            self.add_error(
                'custom_category',
                'Please describe your business category.'
            )

        return cleaned_data