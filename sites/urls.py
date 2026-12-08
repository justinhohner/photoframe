from django.urls import path
from . import views

urlpatterns = [
    path('sign-in/<int:config_id>/', views.start_sign_in, name='start_sign_in'),
    path('sign-in/<int:config_id>/finish/', views.finish_sign_in, name='finish_sign_in'),
    path('test-connection/<int:config_id>/', views.test_connection, name='test_connection'),
    path('upload-credentials/<int:config_id>/', views.upload_credentials, name='upload_credentials'),
    path('clear-token/<int:config_id>/', views.clear_token, name='clear_token'),
]