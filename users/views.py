from django.shortcuts import render, redirect
from django.views.generic import CreateView
from django.contrib.auth.models import User
from django.urls import reverse_lazy
from django.contrib import messages
from .forms import CustomUserCreationForm


class RegisterView(CreateView):
    model = User
    form_class = CustomUserCreationForm
    template_name = 'users/register.html'
    success_url = reverse_lazy('users:login')
    
    def form_valid(self, form):
        messages.success(self.request, 'Registration successful! Please log in.')
        return super().form_valid(form)
    
    def dispatch(self, request, *args, **kwargs):
        # Redirect authenticated users to problems page
        if request.user.is_authenticated:
            return redirect('problems:list')
        return super().dispatch(request, *args, **kwargs)

