
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Sum, Q
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render
)
from django.utils import timezone
from django.views.decorators.http import require_POST

from businesses.models import BusinessMembership

from .models import Expense, ExpenseCategory, ExpensePayment
from .forms import (
    ExpenseForm,
    ExpenseCategoryForm,
    ExpensePaymentForm
)
from .services import (
    create_expense,
    record_expense_payment,
    void_expense
)


def get_business(request, business_id):
    membership = get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        user=request.user,
        business_id=business_id,
        is_active=True,
        business__is_active=True
    )

    return membership.business


def get_expense_queryset(business):
    return (
        Expense.objects
        .filter(business=business)
        .select_related('category', 'created_by')
        .prefetch_related('payments')
    )


@login_required
def expenses_dashboard(request, business_id):
    business = get_business(request, business_id)

    expenses = Expense.objects.filter(
        business=business,
        status='RECORDED'
    )

    payments = ExpensePayment.objects.filter(
        expense__business=business,
        expense__status='RECORDED'
    )

    total_expenses = expenses.aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')

    total_paid = payments.aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')

    outstanding = total_expenses - total_paid

    today = timezone.localdate()

    today_expenses = expenses.filter(
        expense_date=today
    ).aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')

    recent_expenses = (
        get_expense_queryset(business)
        .filter(status='RECORDED')
        .order_by('-expense_date', '-created_at')[:8]
    )

    category_summary = (
        ExpenseCategory.objects
        .filter(
            business=business,
            is_active=True
        )
        .annotate(
            total=Sum(
                'expenses__amount',
                filter=Q(expenses__status='RECORDED')
            )
        )
        .order_by('-total', 'name')
    )

    monthly_summary = (
        expenses
        .filter(
            expense_date__year=today.year
        )
        .values('expense_date__month')
        .annotate(total=Sum('amount'))
        .order_by('expense_date__month')
    )

    context = {
        'business': business,
        'total_expenses': total_expenses,
        'total_paid': total_paid,
        'outstanding': outstanding,
        'today_expenses': today_expenses,
        'recent_expenses': recent_expenses,
        'category_summary': category_summary,
        'monthly_summary': monthly_summary,
    }

    return render(
        request,
        'expenses/dashboard.html',
        context
    )


@login_required
def expense_list(request, business_id):
    business = get_business(request, business_id)

    expenses = get_expense_queryset(business)

    search = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')

    if search:
        expenses = expenses.filter(
            Q(title__icontains=search) |
            Q(reference__icontains=search) |
            Q(category__name__icontains=search)
        )

    if status in ['RECORDED', 'VOID']:
        expenses = expenses.filter(status=status)

    context = {
        'business': business,
        'expenses': expenses,
        'search': search,
        'selected_status': status,
    }

    return render(
        request,
        'expenses/expense_list.html',
        context
    )


@login_required
def expense_create(request, business_id):
    business = get_business(request, business_id)

    if not ExpenseCategory.objects.filter(
        business=business,
        is_active=True
    ).exists():
        messages.warning(
            request,
            'Create an expense category before recording an expense.'
        )
        return redirect(
            'expenses:category_create',
            business_id=business.id
        )

    if request.method == 'POST':
        form = ExpenseForm(
            request.POST,
            business=business
        )

        if form.is_valid():
            data = form.cleaned_data

            try:
                expense = create_expense(
                    business=business,
                    category=data['category'],
                    title=data['title'],
                    amount=data['amount'],
                    expense_date=data['expense_date'],
                    user=request.user,
                    description=data['description'],
                    due_date=data['due_date'],
                    reference=data['reference'],
                    notes=data['notes']
                )

                messages.success(
                    request,
                    'Expense recorded successfully.'
                )

                return redirect(
                    'expenses:expense_detail',
                    business_id=business.id,
                    expense_id=expense.id
                )

            except ValidationError as exc:
                form.add_error(None, exc)

    else:
        form = ExpenseForm(business=business)

    return render(
        request,
        'expenses/expense_form.html',
        {
            'business': business,
            'form': form,
        }
    )


@login_required
def expense_detail(request, business_id, expense_id):
    business = get_business(request, business_id)

    expense = get_object_or_404(
        get_expense_queryset(business),
        pk=expense_id
    )

    return render(
        request,
        'expenses/expense_detail.html',
        {
            'business': business,
            'expense': expense,
            'payments': expense.payments.all(),
        }
    )


@login_required
def expense_payment(request, business_id, expense_id):
    business = get_business(request, business_id)

    expense = get_object_or_404(
        get_expense_queryset(business),
        pk=expense_id
    )

    if expense.status != 'RECORDED':
        messages.error(
            request,
            'Payments cannot be added to a voided expense.'
        )
        return redirect(
            'expenses:expense_detail',
            business_id=business.id,
            expense_id=expense.id
        )

    if expense.balance_due <= 0:
        messages.info(request, 'This expense is already fully paid.')
        return redirect(
            'expenses:expense_detail',
            business_id=business.id,
            expense_id=expense.id
        )

    if request.method == 'POST':
        form = ExpensePaymentForm(request.POST)

        if form.is_valid():
            try:
                record_expense_payment(
                    expense=expense,
                    payment_data=form.cleaned_data,
                    user=request.user
                )

                messages.success(
                    request,
                    'Expense payment recorded successfully.'
                )

                return redirect(
                    'expenses:expense_detail',
                    business_id=business.id,
                    expense_id=expense.id
                )

            except ValidationError as exc:
                form.add_error(None, exc)

    else:
        form = ExpensePaymentForm(
            initial={'payment_date': timezone.localdate()}
        )

    return render(
        request,
        'expenses/payment_form.html',
        {
            'business': business,
            'expense': expense,
            'form': form,
        }
    )


@login_required
@require_POST
def expense_void(request, business_id, expense_id):
    business = get_business(request, business_id)

    expense = get_object_or_404(
        Expense,
        pk=expense_id,
        business=business
    )

    try:
        void_expense(expense=expense)

        messages.success(
            request,
            'Expense successfully voided.'
        )

    except ValidationError as exc:
        messages.error(request, str(exc))

    return redirect(
        'expenses:expense_detail',
        business_id=business.id,
        expense_id=expense.id
    )


@login_required
def category_list(request, business_id):
    business = get_business(request, business_id)

    categories = (
        ExpenseCategory.objects
        .filter(business=business)
        .annotate(
            expense_count=Sum('expenses__amount')
        )
        .order_by('name')
    )

    return render(
        request,
        'expenses/category_list.html',
        {
            'business': business,
            'categories': categories,
        }
    )


@login_required
def category_create(request, business_id):
    business = get_business(request, business_id)

    if request.method == 'POST':
        form = ExpenseCategoryForm(
            request.POST,
            business=business
        )

        if form.is_valid():
            category = form.save(commit=False)
            category.business = business
            category.save()

            messages.success(
                request,
                'Expense category created successfully.'
            )

            return redirect(
                'expenses:category_list',
                business_id=business.id
            )

    else:
        form = ExpenseCategoryForm(business=business)

    return render(
        request,
        'expenses/category_form.html',
        {
            'business': business,
            'form': form,
        }
    )
