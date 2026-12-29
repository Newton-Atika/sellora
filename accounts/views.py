from django.shortcuts import render, redirect
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages

from .forms import RegistrationForm, EmailLoginForm


def register_view(request):

    if request.user.is_authenticated:
        return redirect('accounts:dashboard')

    if request.method == 'POST':
        form = RegistrationForm(request.POST)

        if form.is_valid():
            user = form.save()

            # Automatically log in the newly registered user
            login(request, user)

            messages.success(
                request,
                'Your Sellora account has been created successfully.'
            )

            return redirect('accounts:dashboard')

    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {
        'form': form
    })


def login_view(request):

    if request.user.is_authenticated:
        return redirect('accounts:dashboard')

    if request.method == 'POST':
        form = EmailLoginForm(
            request,
            data=request.POST
        )

        if form.is_valid():
            user = form.get_user()

            login(request, user)

            messages.success(
                request,
                f'Welcome back, {user.first_name or user.email}!'
            )

            return redirect('accounts:dashboard')

    else:
        form = EmailLoginForm(request)

    return render(request, 'accounts/login.html', {
        'form': form
    })


@login_required
def dashboard_view(request):

    return render(request, 'accounts/dashboard.html')


@login_required
def logout_view(request):

    if request.method == 'POST':
        logout(request)

        messages.success(
            request,
            'You have successfully signed out.'
        )

    return redirect('accounts:login')