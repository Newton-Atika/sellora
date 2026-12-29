import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('businesses', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name='businessmembership',
            name='role',
            field=models.CharField(default='staff', max_length=20, choices=[
                ('owner', 'Owner'), ('admin', 'Administrator'), ('manager', 'Manager'),
                ('cashier', 'Cashier'), ('inventory', 'Inventory Clerk'),
                ('accountant', 'Accountant'), ('staff', 'Staff'), ('custom', 'Custom permissions')
            ]),
        ),
        migrations.CreateModel(
            name='BusinessModulePermission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('module', models.CharField(max_length=30, choices=[
                    ('dashboard', 'Dashboard'), ('sales', 'Sales & Customers'), ('inventory', 'Inventory'),
                    ('purchases', 'Purchases & Suppliers'), ('expenses', 'Expenses'),
                    ('manufacturing', 'Manufacturing'), ('services', 'Services'),
                    ('reports', 'Reports & Analytics'), ('team', 'Team & Access'), ('settings', 'Business Settings')
                ])),
                ('can_view', models.BooleanField(default=False)),
                ('can_create', models.BooleanField(default=False)),
                ('can_edit', models.BooleanField(default=False)),
                ('can_delete', models.BooleanField(default=False)),
                ('can_process', models.BooleanField(default=False)),
                ('can_view_financials', models.BooleanField(default=False)),
                ('membership', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='module_permissions', to='businesses.businessmembership')),
            ],
            options={'ordering': ['module']},
        ),
        migrations.AddConstraint(
            model_name='businessmodulepermission',
            constraint=models.UniqueConstraint(fields=('membership', 'module'), name='unique_membership_module_permission'),
        ),
        migrations.CreateModel(
            name='TeamActivityLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('action', models.CharField(max_length=30, choices=[
                    ('created', 'Created account / membership'), ('permissions', 'Changed permissions'),
                    ('suspended', 'Suspended access'), ('activated', 'Activated access'),
                    ('password_reset', 'Reset password'), ('removed', 'Removed from business')
                ])),
                ('description', models.CharField(blank=True, max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='team_actions_performed', to=settings.AUTH_USER_MODEL)),
                ('business', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='team_activity', to='businesses.business')),
                ('target_user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='team_actions_received', to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering': ['-created_at']},
        ),
    ]
