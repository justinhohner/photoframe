from django.urls import path
from . import views

urlpatterns = [
    path('photos/<str:name>/', views.photo_view, name='photo'),
    path('prepared/<int:identity>/<slug:key>/', views.prepared_view, name='prepared'),
    path('playlist/', views.playlist_view, name='playlist'),
    path('kiosk/', views.kiosk_view, name='kiosk'),
    path('', views.kiosk_view, name='home'),
]
