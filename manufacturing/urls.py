
from django.urls import path

from . import views

app_name = 'manufacturing'

urlpatterns = [
    path(
        '',
        views.manufacturing_dashboard,
        name='dashboard',
    ),

    # Recipes
    path(
        'recipes/',
        views.recipe_list,
        name='recipe_list',
    ),
    path(
        'recipes/new/',
        views.recipe_create,
        name='recipe_create',
    ),

    # Production batches
    path(
        'batches/',
        views.production_batch_list,
        name='batch_list',
    ),
    path(
        'batches/new/',
        views.production_batch_create,
        name='batch_create',
    ),
    path(
        'batches/<int:batch_id>/',
        views.production_batch_detail,
        name='batch_detail',
    ),
    path(
        'batches/<int:batch_id>/complete/',
        views.production_batch_complete,
        name='batch_complete',
    ),
    path(
        'batches/<int:batch_id>/cancel/',
        views.production_batch_cancel,
        name='batch_cancel',
    ),
]
