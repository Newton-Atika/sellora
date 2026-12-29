SELLORA REPORTS & ANALYTICS

Integration:
1. Copy the reports/ folder into the Django project root.
2. Add 'reports' to INSTALLED_APPS in sellora/settings.py.
3. Add this URL route to sellora/urls.py:
   path('business/<int:business_id>/reports/', include('reports.urls')),
4. Ensure businesses/templates/businesses/workspace.html contains the Reports & Analytics card linking to:
   {% url 'reports:overview' business.id %}
5. Run:
   python manage.py check
   python manage.py runserver

No database model or migration is introduced by this first reports implementation.

Report calculations:
- Revenue includes completed product sales and completed service transactions by transaction date.
- Product COGS uses SaleItem quantity multiplied by its saved unit_cost snapshot.
- Service delivery cost uses recorded ServiceSaleMaterial total_cost; service items without material rows use their stored item unit_cost snapshot.
- Gross profit is revenue less product COGS and service delivery cost.
- Net operating profit subtracts recorded DIRECT and OPERATING expense categories from gross profit.
- Cash received is based on payment dates, not sale dates.
- Inventory valuation uses remaining StockBatch quantity multiplied by batch unit cost.
- Customer/supplier/expense balances are current balances, not restricted to the selected period.

Chart.js is loaded from jsDelivr. If the browser cannot access the CDN, the rest of the report pages remain usable but the trend chart will not render.
