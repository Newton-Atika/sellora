from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .models import BusinessMembership
from .team_permissions import MODULES, RIGHTS, permissions_for_role

User = get_user_model()


class TeamMemberCreateForm(forms.Form):
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First name'}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last name'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com'}))
    role = forms.ChoiceField(choices=[c for c in BusinessMembership.ROLE_CHOICES if c[0] != 'owner'], widget=forms.Select(attrs={'class': 'form-control'}))
    password = forms.CharField(required=False, min_length=8, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Initial password (new accounts only)'}))
    confirm_password = forms.CharField(required=False, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm initial password'}))

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(username__iexact=email).exclude(email__iexact=email).exists():
            raise forms.ValidationError('This email is already used as another Sellora username.')
        return email

    def clean(self):
        cleaned = super().clean()
        email = cleaned.get('email')
        password = cleaned.get('password')
        confirm = cleaned.get('confirm_password')
        if email:
            existing = User.objects.filter(email__iexact=email).first()
            if existing and not existing.is_active:
                self.add_error('email', 'This Sellora account is inactive and cannot be added.')
            if not existing:
                if not password:
                    self.add_error('password', 'Set an initial password for this new account.')
                if password and password != confirm:
                    self.add_error('confirm_password', 'The passwords do not match.')
                if password and password == confirm:
                    candidate = User(username=email, email=email, first_name=cleaned.get('first_name', ''), last_name=cleaned.get('last_name', ''))
                    try:
                        validate_password(password, candidate)
                    except ValidationError as exc:
                        self.add_error('password', exc)
        return cleaned


class OwnerPasswordResetForm(forms.Form):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    password = forms.CharField(min_length=8, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'New password'}))
    confirm_password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm new password'}))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password') != cleaned.get('confirm_password'):
            self.add_error('confirm_password', 'The passwords do not match.')
        elif cleaned.get('password') and self.user:
            try:
                validate_password(cleaned['password'], self.user)
            except ValidationError as exc:
                self.add_error('password', exc)
        return cleaned


class TeamPermissionsForm(forms.Form):
    def __init__(self, *args, membership=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.membership = membership
        existing = {}
        if membership:
            existing = {p.module: p for p in membership.module_permissions.all()}
        preset = permissions_for_role(membership.role) if membership else {}
        for module, module_label in MODULES:
            for right, right_label in RIGHTS:
                key = f'{module}_{right}'
                self.fields[key] = forms.BooleanField(
                    required=False,
                    label=right_label,
                    widget=forms.CheckboxInput(attrs={'class': 'permission-checkbox'})
                )
                row = existing.get(module)
                self.initial[key] = (
                    bool(getattr(row, f'can_{right}', False))
                    if row else right in preset.get(module, set())
                )
