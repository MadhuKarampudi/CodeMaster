from django.shortcuts import render, get_object_or_404
from django.views.generic import ListView, DetailView
from django.contrib.auth.mixins import LoginRequiredMixin
from submissions.models import Submission
from .models import Problem
import json

class ProblemListView(LoginRequiredMixin, ListView):
    model = Problem
    template_name = 'problems/list.html'
    context_object_name = 'problems'
    
    def get_queryset(self):
        queryset = super().get_queryset()
        
        # Filter by search query
        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(title__icontains=search_query)
            
        # Filter by difficulty
        difficulty = self.request.GET.get('difficulty')
        if difficulty:
            queryset = queryset.filter(difficulty=difficulty)
            
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        solved_submissions = Submission.objects.filter(
            user=self.request.user, 
            status='Accepted'
        ).values_list('problem_id', flat=True)
        context['solved_problems'] = set(solved_submissions)
        return context

class ProblemDetailView(LoginRequiredMixin, DetailView):
    model = Problem
    template_name = 'problems/detail.html'
    context_object_name = 'problem'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        problem = self.get_object()
        context['user_solved'] = Submission.objects.filter(
            user=self.request.user, 
            problem=problem, 
            status='Accepted'
        ).exists()
        context['recent_submissions'] = Submission.objects.filter(
            user=self.request.user, 
            problem=problem
        ).order_by('-submitted_at')[:5]
        context['sample_test_cases'] = problem.testcase_set.filter(is_sample=True)
        return context

class ProblemSolveView(LoginRequiredMixin, DetailView):
    model = Problem
    template_name = 'problems/solve.html'
    context_object_name = 'problem'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        problem = self.get_object()
        # Generate the templates as a dictionary
        template_dict = problem.get_template_dict()
        # Provide both raw dict and a specifically named key used by the template json_script
        context['code_templates'] = template_dict
        context['code_templates_json'] = template_dict
        # Provide sample test cases for the template (visibility on solve page)
        context['sample_test_cases'] = problem.testcase_set.filter(is_sample=True)
        return context

