"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from accounts.views import role_redirect
from visits.views import display_board
from lab.views import report_download

urlpatterns = [
    path('admin/', admin.site.urls),
    path('reception/', include('reception.urls')),
   path("accounts/", include("django.contrib.auth.urls")),
       path('home/', role_redirect, name='home'),
    path('doctor/consultation/', include('consultations.urls')),
    path('doctor/', include('visits.urls')),
        path('patient/', include('portal.urls')),
   path('notifications/', include('notifications.urls')),
       path('board/', display_board, name='board'),
           path('lab/', include('lab.urls')),
    path('reports/<int:order_pk>/', report_download, name='report_download'),
        path('pharmacy/', include('pharmacy.urls')),
            path('hospital-admin/', include('adminpanel.urls')),
]
