from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [
        ('sales','0001_initial'),
        ('inventory','0004_stock_batches'),
    ]
    operations = [
        migrations.AddField(
            model_name='saleitem', name='batch',
            field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='sale_items',to='inventory.stockbatch'),
        ),
    ]
