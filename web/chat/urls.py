from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.chat, name="new"),
    path("ask/", views.ask, name="ask"),
    path("<int:pk>/", views.chat, name="conversation"),
    path("<int:pk>/delete/", views.delete, name="delete"),
]
