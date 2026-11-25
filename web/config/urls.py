"""The site's URL map. Each line hands a URL prefix to one app's own urls.py."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),  # login, logout, password change
    path("circulars/", include("circulars.urls")),
    path("chat/", include("chat.urls")),
    path("", include("pages.urls")),
]
