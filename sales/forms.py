from decimal import Decimal
from django import forms
from django.forms import formset_factory
from inventory.models import Product, StockBatch
from .models import Customer, Sale, SalePayment


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'phone', 'email', 'location', 'address', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class':'form-control','placeholder':'Customer name'}),
            'phone': forms.TextInput(attrs={'class':'form-control','placeholder':'Phone number'}),
            'email': forms.EmailInput(attrs={'class':'form-control','placeholder':'Email address'}),
            'location': forms.TextInput(attrs={'class':'form-control','placeholder':'Town or location'}),
            'address': forms.Textarea(attrs={'class':'form-control','rows':2}),
            'notes': forms.Textarea(attrs={'class':'form-control','rows':3}),
        }


class SaleForm(forms.ModelForm):
    class Meta:
        model = Sale
        fields = ['customer', 'sale_date', 'notes']
        widgets = {
            'customer': forms.Select(attrs={'class':'form-control'}),
            'sale_date': forms.DateInput(attrs={'class':'form-control','type':'date'}),
            'notes': forms.Textarea(attrs={'class':'form-control','rows':3,'placeholder':'Optional sale notes'}),
        }
    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business = business
        self.fields['customer'].required = False
        self.fields['customer'].queryset = Customer.objects.filter(business=business,is_active=True).order_by('name') if business else Customer.objects.none()
    def clean_customer(self):
        customer = self.cleaned_data.get('customer')
        if customer and customer.business_id != self.business.id:
            raise forms.ValidationError('Select a customer belonging to this business.')
        return customer


class BatchSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        instance = getattr(value, 'instance', None)
        if instance is not None:
            option['attrs']['data-product-id'] = str(instance.product_id)
        return option


class SaleItemForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none(), widget=forms.Select(attrs={'class':'form-control sale-product'}))
    batch = forms.ModelChoiceField(queryset=StockBatch.objects.none(), required=False, empty_label='Select a stock batch', widget=BatchSelect(attrs={'class':'form-control sale-batch'}))
    quantity = forms.DecimalField(max_digits=14,decimal_places=3,min_value=Decimal('0.001'),widget=forms.NumberInput(attrs={'class':'form-control','step':'0.001','min':'0.001'}))
    unit_price = forms.DecimalField(max_digits=14,decimal_places=2,min_value=Decimal('0.00'),widget=forms.NumberInput(attrs={'class':'form-control','step':'0.01','min':'0'}))
    discount_amount = forms.DecimalField(max_digits=14,decimal_places=2,min_value=Decimal('0.00'),required=False,initial=Decimal('0.00'),widget=forms.NumberInput(attrs={'class':'form-control','step':'0.01','min':'0'}))

    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business = business
        self.fields['product'].queryset = Product.objects.filter(business=business,is_active=True).order_by('name') if business else Product.objects.none()
        self.fields['batch'].queryset = StockBatch.objects.filter(business=business,remaining_quantity__gt=0,product__is_active=True).select_related('product').order_by('product__name','received_at','id') if business else StockBatch.objects.none()
        self.fields['batch'].label_from_instance = lambda b: b.display_label

    def clean(self):
        data = super().clean()
        product, batch = data.get('product'), data.get('batch')
        quantity, price = data.get('quantity'), data.get('unit_price')
        discount = data.get('discount_amount') or Decimal('0.00')
        if product and product.track_stock:
            if not batch:
                self.add_error('batch','Select the batch from which these units will be sold.')
            elif batch.product_id != product.id:
                self.add_error('batch','The selected batch does not belong to this product.')
            elif quantity and quantity > batch.remaining_quantity:
                self.add_error('quantity',f'Only {batch.remaining_quantity} {product.unit} remain in this batch.')
        elif product and batch:
            self.add_error('batch','A batch should not be selected for a product without stock tracking.')
        if quantity is not None and price is not None and discount > quantity * price:
            self.add_error('discount_amount','Discount cannot exceed the line total.')
        return data


class BaseSaleItemFormSet(forms.BaseFormSet):
    def __init__(self,*args,business=None,**kwargs):
        self.business=business
        super().__init__(*args,**kwargs)
    def get_form_kwargs(self,index):
        kwargs=super().get_form_kwargs(index); kwargs['business']=self.business; return kwargs
    def clean(self):
        super().clean()
        if any(self.errors): return
        keys=[]; valid=0
        for form in self.forms:
            data=form.cleaned_data
            if not data or data.get('DELETE'): continue
            product=data.get('product')
            if not product: continue
            valid += 1
            batch=data.get('batch')
            keys.append((product.pk,batch.pk if batch else None))
        if not valid: raise forms.ValidationError('Add at least one product to the sale.')
        if len(keys)!=len(set(keys)):
            raise forms.ValidationError('The same product batch appears more than once. Combine its quantity on one line.')

SaleItemFormSet=formset_factory(SaleItemForm,formset=BaseSaleItemFormSet,extra=1,can_delete=True,max_num=100,validate_max=True)


class SalePaymentForm(forms.ModelForm):
    class Meta:
        model=SalePayment
        fields=['amount','payment_method','payment_date','reference','notes']
        widgets={
            'amount':forms.NumberInput(attrs={'class':'form-control','step':'0.01','min':'0.01'}),
            'payment_method':forms.Select(attrs={'class':'form-control'}),
            'payment_date':forms.DateInput(attrs={'class':'form-control','type':'date'}),
            'reference':forms.TextInput(attrs={'class':'form-control','placeholder':'M-Pesa code or transaction reference'}),
            'notes':forms.Textarea(attrs={'class':'form-control','rows':2}),
        }
    def clean_amount(self):
        amount=self.cleaned_data.get('amount')
        if amount is not None and amount<=0: raise forms.ValidationError('Payment amount must be greater than zero.')
        return amount
