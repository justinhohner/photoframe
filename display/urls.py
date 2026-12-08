from django.urls import path
from . import views

urlpatterns = [
    path('prepared/<int:identity>/<slug:key>/', views.prepared_view, name='prepared'),
    path('prepared/<int:identity>/<slug:key>/hide/', views.hide_view, name='hide'),
    path('playlist/', views.playlist_view, name='playlist'),
    path('kiosk/', views.kiosk_view, name='kiosk'),
    path('', views.kiosk_view, name='home'),
]
