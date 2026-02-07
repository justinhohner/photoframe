from django.urls import path
from . import views

urlpatterns = [
    path('authenticate/', views.authenticate_google_drive, name='authenticate_google_drive'),
    path('test-connection/', views.test_connection, name='test_connection'),
    path('upload-credentials/', views.upload_credentials, name='upload_credentials'),
    path('clear-token/', views.clear_token, name='clear_token'),
]