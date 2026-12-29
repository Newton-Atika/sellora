
from django.contrib import admin

from .models import ExpenseCategory, Expense, ExpensePayment


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'business',
        'category_type',
        'is_active',
    )
    list_filter = ('category_type', 'is_active')
    search_fields = ('name', 'business__name')


class ExpensePaymentInline(admin.TabularInline):
    model = ExpensePayment
    extra = 0
    readonly_fields = ('created_at',)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'business',
        'category',
        'amount',
        'expense_date',
        'status',
    )
    list_filter = ('status', 'category__category_type', 'expense_date')
    search_fields = ('title', 'reference', 'business__name')
    inlines = [ExpensePaymentInline]


@admin.register(ExpensePayment)
class ExpensePaymentAdmin(admin.ModelAdmin):
    list_display = (
        'expense',
        'amount',
        'payment_method',
        'payment_date',
        'received_by',
    )
    list_filter = ('payment_method', 'payment_date')
    search_fields = ('expense__title', 'reference')
    readonly_fields = ('created_at',)
