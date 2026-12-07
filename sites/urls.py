from django.urls import path
from . import views

urlpatterns = [
    path('authenticate/<int:config_id>/', views.authenticate_google_drive, name='authenticate_google_drive'),
    path('test-connection/<int:config_id>/', views.test_connection, name='test_connection'),
    path('upload-credentials/<int:config_id>/', views.upload_credentials, name='upload_credentials'),
    path('clear-token/<int:config_id>/', views.clear_token, name='clear_token'),
]