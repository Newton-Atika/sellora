import csv
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Sum, F, ExpressionWrapper, DecimalField, Count
from django.http import HttpResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from businesses.models import BusinessMembership
from sales.models import Sale, SaleItem, SalePayment
from purchases.models import Purchase, PurchaseItem, SupplierPayment
from expenses.models import Expense, ExpensePayment
from inventory.models import Product, StockMovement, StockBatch
from manufacturing.models import ProductionBatch
from services.models import ServiceSale, ServiceSaleItem, ServiceSaleMaterial, ServiceSalePayment

ZERO = Decimal('0.00')
SECTIONS = {'overview', 'sales', 'inventory', 'financial', 'production', 'services'}


def _sum(queryset, field):
    return queryset.aggregate(value=Sum(field))['value'] or ZERO


def _date_range(request):
    today = timezone.localdate()
    preset = request.GET.get('period', 'this_month')
    start = request.GET.get('start', '')
    end = request.GET.get('end', '')
    if preset == 'custom' and start and end:
        try:
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
            if start_date > end_date:
                start_date, end_date = end_date, start_date
            return start_date, end_date, 'custom'
        except ValueError:
            pass
    if preset == 'today':
        return today, today, preset
    if preset == 'yesterday':
        d = today - timedelta(days=1)
        return d, d, preset
    if preset == 'this_week':
        return today - timedelta(days=today.weekday()), today, preset
    if preset == 'this_quarter':
        month = ((today.month - 1) // 3) * 3 + 1
        return date(today.year, month, 1), today, preset
    if preset == 'this_year':
        return date(today.year, 1, 1), today, preset
    # Default: this month
    return today.replace(day=1), today, 'this_month'


def _period_label(start, end):
    return f'{start:%d %b %Y} – {end:%d %b %Y}'


@login_required
def reports_dashboard(request, business_id, section='overview'):
    if section not in SECTIONS:
        raise Http404('Report section not found.')

    membership = get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id, user=request.user, is_active=True,
        business__is_active=True,
    )
    business = membership.business
    start, end, period = _date_range(request)

    sales = Sale.objects.filter(
        business=business, status='COMPLETED', sale_date__range=(start, end)
    )
    service_sales = ServiceSale.objects.filter(
        business=business, status='COMPLETED', service_date__range=(start, end)
    )
    expenses = Expense.objects.filter(
        business=business, status='RECORDED', expense_date__range=(start, end)
    ).select_related('category')

    product_revenue = _sum(sales, 'total_amount')
    product_cogs = _sum(
        SaleItem.objects.filter(sale__in=sales),
        ExpressionWrapper(F('quantity') * F('unit_cost'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )
    service_revenue = _sum(service_sales, 'total_amount')
    service_cost = _sum(
        ServiceSaleMaterial.objects.filter(service_sale_item__service_sale__in=service_sales),
        'total_cost'
    )
    # Services without recorded material consumption use their stored unit-cost snapshot.
    service_cost += _sum(
        ServiceSaleItem.objects.filter(service_sale__in=service_sales, materials_used__isnull=True),
        ExpressionWrapper(F('quantity') * F('unit_cost'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )

    revenue = product_revenue + service_revenue
    cogs = product_cogs + service_cost
    gross_profit = revenue - cogs
    service_profit = service_revenue - service_cost
    direct_expenses = _sum(expenses.filter(category__category_type='DIRECT'), 'amount')
    operating_expenses = _sum(expenses.filter(category__category_type='OPERATING'), 'amount')
    net_operating_profit = gross_profit - direct_expenses - operating_expenses

    sale_payments = SalePayment.objects.filter(
        sale__business=business, sale__status='COMPLETED', payment_date__range=(start, end)
    )
    service_payments = ServiceSalePayment.objects.filter(
        service_sale__business=business, service_sale__status='COMPLETED', payment_date__range=(start, end)
    )
    cash_received = _sum(sale_payments, 'amount') + _sum(service_payments, 'amount')
    expense_payments = ExpensePayment.objects.filter(
        expense__business=business, expense__status='RECORDED', payment_date__range=(start, end)
    )
    supplier_payments = SupplierPayment.objects.filter(
        business=business, payment_date__range=(start, end)
    )
    cash_paid = _sum(expense_payments, 'amount') + _sum(supplier_payments, 'amount')

    all_completed_sales = Sale.objects.filter(business=business, status='COMPLETED')
    all_completed_services = ServiceSale.objects.filter(business=business, status='COMPLETED')
    customer_outstanding = sum((max(s.total_amount - s.amount_paid, ZERO) for s in all_completed_sales), ZERO)
    service_outstanding = sum((max(s.total_amount - s.amount_paid, ZERO) for s in all_completed_services), ZERO)
    purchase_outstanding = sum((p.balance_due for p in Purchase.objects.filter(business=business).exclude(status='CANCELLED')), ZERO)
    expense_outstanding = sum((e.balance_due for e in Expense.objects.filter(business=business, status='RECORDED')), ZERO)

    products = Product.objects.filter(business=business, is_active=True)
    tracked_products = products.filter(track_stock=True)
    stock_value = _sum(
        StockBatch.objects.filter(business=business, remaining_quantity__gt=0),
        ExpressionWrapper(F('remaining_quantity') * F('unit_cost'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )
    stock_movements = StockMovement.objects.filter(
        business=business, created_at__date__range=(start, end)
    )
    stock_rows = []
    low_stock_products = []
    out_of_stock_count = 0
    for product in tracked_products.select_related('category'):
        balance = product.stock_balance
        row = {'product': product, 'balance': balance, 'value': product.stock_value}
        stock_rows.append(row)
        if balance <= 0:
            out_of_stock_count += 1
        if balance <= product.minimum_stock:
            low_stock_products.append(row)

    top_products = list(
        SaleItem.objects.filter(sale__in=sales)
        .values('product_name')
        .annotate(quantity_sold=Sum('quantity'), revenue=Sum(ExpressionWrapper(F('quantity') * F('unit_price') - F('discount_amount'), output_field=DecimalField(max_digits=18, decimal_places=2))))
        .order_by('-revenue')[:8]
    )

    # Product performance includes all active saleable goods, including items
    # with no sales in the selected period. Costs come from SaleItem snapshots.
    product_sales = {
        row['product_id']: row
        for row in SaleItem.objects.filter(sale__in=sales)
        .values('product_id')
        .annotate(
            units_sold=Sum('quantity'),
            revenue=Sum(ExpressionWrapper(
                F('quantity') * F('unit_price') - F('discount_amount'),
                output_field=DecimalField(max_digits=18, decimal_places=2)
            )),
            cost_of_goods_sold=Sum(ExpressionWrapper(
                F('quantity') * F('unit_cost'),
                output_field=DecimalField(max_digits=18, decimal_places=2)
            )),
        )
    }
    product_report_rows = []
    for product in products.filter(product_type__in=['resale', 'finished_good']).select_related('category'):
        figures = product_sales.get(product.pk, {})
        units_sold = figures.get('units_sold') or Decimal('0')
        product_sales_value = figures.get('revenue') or ZERO
        product_cost_value = figures.get('cost_of_goods_sold') or ZERO
        product_report_rows.append({
            'product_name': product.name,
            'category_name': product.category.name if product.category else '',
            'units_sold': units_sold,
            'revenue': product_sales_value,
            'cost_of_goods_sold': product_cost_value,
            'gross_profit': product_sales_value - product_cost_value,
        })

    received_purchase_items = PurchaseItem.objects.filter(
        purchase__business=business,
        purchase__purchase_date__range=(start, end),
        purchase__status__in=['PARTIALLY_RECEIVED', 'RECEIVED'],
        received_quantity__gt=0,
    )
    received_value_expression = ExpressionWrapper(
        F('received_quantity') * F('unit_cost'),
        output_field=DecimalField(max_digits=18, decimal_places=2),
    )
    resale_purchases_cost = _sum(
        received_purchase_items.filter(product__product_type='resale'),
        received_value_expression,
    )
    raw_material_purchases_cost = _sum(
        received_purchase_items.filter(product__product_type__in=['raw_material', 'consumable']),
        received_value_expression,
    )
    expense_categories = list(
        expenses.values('category__name')
        .annotate(total=Sum('amount'))
        .order_by('-total')[:8]
    )

    production_batches = ProductionBatch.objects.filter(
        business=business, status='COMPLETED', production_date__range=(start, end)
    ).select_related('recipe', 'recipe__product')
    production_cost = _sum(production_batches, 'total_production_cost')
    production_output = _sum(production_batches, 'produced_quantity')
    production_wastage = _sum(production_batches, 'wastage_quantity')

    monthly_labels, monthly_revenue, monthly_expenses = [], [], []
    cursor = date(end.year, end.month, 1)
    for offset in range(5, -1, -1):
        month_index = cursor.month - offset
        year = cursor.year
        while month_index <= 0:
            month_index += 12
            year -= 1
        month_start = date(year, month_index, 1)
        if month_index == 12:
            month_end = date(year, 12, 31)
        else:
            month_end = date(year, month_index + 1, 1) - timedelta(days=1)
        month_sales = Sale.objects.filter(business=business, status='COMPLETED', sale_date__range=(month_start, month_end))
        month_services = ServiceSale.objects.filter(business=business, status='COMPLETED', service_date__range=(month_start, month_end))
        month_exp = Expense.objects.filter(business=business, status='RECORDED', expense_date__range=(month_start, month_end))
        monthly_labels.append(month_start.strftime('%b %y'))
        monthly_revenue.append(float(_sum(month_sales, 'total_amount') + _sum(month_services, 'total_amount')))
        monthly_expenses.append(float(_sum(month_exp, 'amount')))

    context = {
        'business': business, 'membership': membership, 'section': section,
        'start_date': start, 'end_date': end, 'period': period,
        'period_label': _period_label(start, end),
        'revenue': revenue, 'product_revenue': product_revenue,
        'service_revenue': service_revenue, 'service_cost': service_cost,
        'service_profit': service_profit, 'cogs': cogs,
        'gross_profit': gross_profit, 'direct_expenses': direct_expenses,
        'operating_expenses': operating_expenses,
        'net_operating_profit': net_operating_profit,
        'cash_received': cash_received, 'cash_paid': cash_paid,
        'customer_outstanding': customer_outstanding + service_outstanding,
        'supplier_outstanding': purchase_outstanding,
        'expense_outstanding': expense_outstanding,
        'stock_value': stock_value, 'product_count': products.count(),
        'tracked_product_count': tracked_products.count(),
        'low_stock_count': len(low_stock_products),
        'low_stock_products': low_stock_products[:12],
        'stock_rows': stock_rows[:20],
        'out_of_stock_count': out_of_stock_count,
        'stock_in': _sum(stock_movements.filter(direction='IN'), 'quantity'),
        'stock_out': _sum(stock_movements.filter(direction='OUT'), 'quantity'),
        'top_products': top_products, 'product_report_rows': product_report_rows,
        'resale_purchases_cost': resale_purchases_cost,
        'raw_material_purchases_cost': raw_material_purchases_cost,
        'expense_categories': expense_categories,
        'production_batches': production_batches[:10],
        'production_batch_count': production_batches.count(),
        'production_batch_count': production_batches.count(),
        'production_cost': production_cost, 'production_output': production_output,
        'production_wastage': production_wastage,
        'sales_count': sales.count(), 'service_count': service_sales.count(),
        'recent_sales': sales.select_related('customer')[:10],
        'recent_expenses': expenses[:10],
        'monthly_labels': monthly_labels, 'monthly_revenue': monthly_revenue,
        'monthly_expenses': monthly_expenses,
    }
    return render(request, 'reports/dashboard.html', context)


@login_required
def export_summary_csv(request, business_id):
    membership = get_object_or_404(
        BusinessMembership.objects.select_related('business'),
        business_id=business_id, user=request.user, is_active=True,
        business__is_active=True,
    )
    start, end, _ = _date_range(request)
    business = membership.business
    sales = Sale.objects.filter(business=business, status='COMPLETED', sale_date__range=(start, end))
    services = ServiceSale.objects.filter(business=business, status='COMPLETED', service_date__range=(start, end))
    expenses = Expense.objects.filter(business=business, status='RECORDED', expense_date__range=(start, end))
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="sellora-summary-{start}-{end}.csv"'
    writer = csv.writer(response)
    writer.writerow(['Sellora Business Summary', business.name])
    writer.writerow(['Period', start, end])
    writer.writerow([])
    writer.writerow(['Metric', f'Amount ({business.currency})'])
    product_revenue = _sum(sales, 'total_amount')
    product_cogs = _sum(
        SaleItem.objects.filter(sale__in=sales),
        ExpressionWrapper(F('quantity') * F('unit_cost'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )
    service_revenue = _sum(services, 'total_amount')
    service_material_cost = _sum(
        ServiceSaleMaterial.objects.filter(service_sale_item__service_sale__in=services),
        'total_cost'
    )
    service_material_cost += _sum(
        ServiceSaleItem.objects.filter(service_sale__in=services, materials_used__isnull=True),
        ExpressionWrapper(F('quantity') * F('unit_cost'), output_field=DecimalField(max_digits=18, decimal_places=2))
    )
    direct = _sum(expenses.filter(category__category_type='DIRECT'), 'amount')
    operating = _sum(expenses.filter(category__category_type='OPERATING'), 'amount')
    revenue = product_revenue + service_revenue
    gross_profit = revenue - product_cogs - service_material_cost
    writer.writerow(['Product sales revenue', product_revenue])
    writer.writerow(['Service revenue', service_revenue])
    writer.writerow(['Cost of goods sold', product_cogs])
    writer.writerow(['Service delivery cost', service_material_cost])
    writer.writerow(['Gross profit', gross_profit])
    writer.writerow(['Direct expenses', direct])
    writer.writerow(['Operating expenses', operating])
    writer.writerow(['Net operating profit', gross_profit - direct - operating])
    writer.writerow(['Payments received from customers', _sum(SalePayment.objects.filter(sale__business=business, sale__status='COMPLETED', payment_date__range=(start, end)), 'amount') + _sum(ServiceSalePayment.objects.filter(service_sale__business=business, service_sale__status='COMPLETED', payment_date__range=(start, end)), 'amount')])
    writer.writerow(['Expenses recorded', _sum(expenses, 'amount')])
    writer.writerow(['Completed product sales', sales.count()])
    writer.writerow(['Completed service transactions', services.count()])
    return response
