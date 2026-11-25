from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect, render


def signup(request):
    """Create an account, log the new user in, and send them to the chat."""
    if request.user.is_authenticated:
        return redirect("chat:new")
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("chat:new")
    return render(request, "registration/signup.html", {"form": form})
