from django.db import migrations, models
import django.db.models.deletion


def migrate_existing_categories(apps, schema_editor):
    Product = apps.get_model('inventory', 'Product')
    ProductCategory = apps.get_model('inventory', 'ProductCategory')
    db_alias = schema_editor.connection.alias

    products = Product.objects.using(db_alias).all().only(
        'id', 'business_id', 'category'
    )
    category_cache = {}

    for product in products.iterator():
        old_name = (product.category or '').strip()
        if not old_name:
            continue

        key = (product.business_id, old_name.casefold())
        category = category_cache.get(key)
        if category is None:
            category = (
                ProductCategory.objects.using(db_alias)
                .filter(business_id=product.business_id, name__iexact=old_name)
                .first()
            )
            if category is None:
                category = ProductCategory.objects.using(db_alias).create(
                    business_id=product.business_id,
                    name=old_name,
                    is_active=True
                )
            category_cache[key] = category

        product.category_new_id = category.pk
        product.save(using=db_alias, update_fields=['category_new'])


class Migration(migrations.Migration):
    dependencies = [
        ('inventory', '0002_alter_stockmovement_movement_type'),
    ]

    operations = [
        migrations.CreateModel(
            name='ProductCategory',
            fields=[
                ('id', models.BigAutoField(
                    auto_created=True, primary_key=True,
                    serialize=False, verbose_name='ID'
                )),
                ('name', models.CharField(max_length=100)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('business', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='product_categories',
                    to='businesses.business'
                )),
            ],
            options={'ordering': ['name']},
        ),
        migrations.AddConstraint(
            model_name='productcategory',
            constraint=models.UniqueConstraint(
                fields=('business', 'name'),
                name='unique_product_category_per_business'
            ),
        ),
        migrations.AddField(
            model_name='product',
            name='category_new',
            field=models.ForeignKey(
                to='inventory.productcategory',
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='products',
                blank=True, null=True
            ),
        ),
        migrations.RunPython(
            migrate_existing_categories,
            migrations.RunPython.noop
        ),
        migrations.RemoveField(
            model_name='product',
            name='category',
        ),
        migrations.RenameField(
            model_name='product',
            old_name='category_new',
            new_name='category',
        ),
    ]
