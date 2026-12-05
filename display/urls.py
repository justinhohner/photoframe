from django.urls import path
from . import views

urlpatterns = [
    path('photos/<str:name>/', views.photo_view, name='photo'),
    path('kiosk/', views.kiosk_view, name='kiosk'),
    path('', views.kiosk_view, name='home'),
]