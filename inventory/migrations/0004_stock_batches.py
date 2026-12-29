import uuid
from decimal import Decimal
from django.db import migrations, models
import django.db.models.deletion


def create_legacy_batches(apps, schema_editor):
    Product = apps.get_model('inventory', 'Product')
    StockMovement = apps.get_model('inventory', 'StockMovement')
    StockBatch = apps.get_model('inventory', 'StockBatch')
    alias = schema_editor.connection.alias
    for product in Product.objects.using(alias).filter(track_stock=True).iterator():
        incoming = StockMovement.objects.using(alias).filter(product_id=product.pk,direction='IN').aggregate(v=models.Sum('quantity'))['v'] or Decimal('0')
        outgoing = StockMovement.objects.using(alias).filter(product_id=product.pk,direction='OUT').aggregate(v=models.Sum('quantity'))['v'] or Decimal('0')
        remaining = incoming - outgoing
        if remaining <= 0:
            continue
        StockBatch.objects.using(alias).create(
            product_id=product.pk, business_id=product.business_id,
            batch_number=f'LEGACY-{product.pk}-{uuid.uuid4().hex[:6].upper()}',
            unit_cost=product.cost_price, received_quantity=remaining,
            remaining_quantity=remaining, notes='Opening legacy batch created during batch inventory migration.'
        )


class Migration(migrations.Migration):
    dependencies = [('inventory','0003_product_categories')]
    operations = [
        migrations.CreateModel(name='StockBatch', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('batch_number',models.CharField(max_length=40,unique=True)),
            ('unit_cost',models.DecimalField(decimal_places=2,max_digits=14)),
            ('received_quantity',models.DecimalField(decimal_places=3,max_digits=14)),
            ('remaining_quantity',models.DecimalField(decimal_places=3,max_digits=14)),
            ('received_at',models.DateTimeField(auto_now_add=True)),
            ('notes',models.CharField(blank=True,max_length=255)),
            ('business',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='stock_batches',to='businesses.business')),
            ('product',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='stock_batches',to='inventory.product')),
            ('source_movement',models.OneToOneField(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='created_batch',to='inventory.stockmovement')),
        ],options={'ordering':['received_at','id']}),
        migrations.AddIndex(model_name='stockbatch',index=models.Index(fields=['business','product','remaining_quantity'],name='inv_batch_available_idx')),
        migrations.AddConstraint(model_name='stockbatch',constraint=models.CheckConstraint(condition=models.Q(('unit_cost__gte',0)),name='stock_batch_cost_nonnegative')),
        migrations.AddConstraint(model_name='stockbatch',constraint=models.CheckConstraint(condition=models.Q(('received_quantity__gt',0)),name='stock_batch_received_positive')),
        migrations.AddConstraint(model_name='stockbatch',constraint=models.CheckConstraint(condition=models.Q(('remaining_quantity__gte',0)),name='stock_batch_remaining_nonnegative')),
        migrations.AddConstraint(model_name='stockbatch',constraint=models.CheckConstraint(condition=models.Q(('remaining_quantity__lte',models.F('received_quantity'))),name='stock_batch_remaining_lte_received')),
        migrations.CreateModel(name='StockBatchAllocation',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('quantity',models.DecimalField(decimal_places=3,max_digits=14)),
            ('unit_cost',models.DecimalField(decimal_places=2,max_digits=14)),
            ('created_at',models.DateTimeField(auto_now_add=True)),
            ('batch',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='allocations',to='inventory.stockbatch')),
            ('movement',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='batch_allocations',to='inventory.stockmovement')),
        ],options={'ordering':['id']}),
        migrations.AddConstraint(model_name='stockbatchallocation',constraint=models.CheckConstraint(condition=models.Q(('quantity__gt',0)),name='batch_allocation_quantity_positive')),
        migrations.AddConstraint(model_name='stockbatchallocation',constraint=models.CheckConstraint(condition=models.Q(('unit_cost__gte',0)),name='batch_allocation_cost_nonnegative')),
        migrations.RunPython(create_legacy_batches,migrations.RunPython.noop),
    ]
