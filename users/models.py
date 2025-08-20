from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

class UserProfile(models.Model):
    """Extended user profile to store additional information"""
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    solved_problems_count = models.IntegerField(default=0)
    total_submissions = models.IntegerField(default=0)
    bio = models.TextField(blank=True, max_length=500, help_text="User bio")
    location = models.CharField(max_length=100, blank=True, help_text="User location")
    website = models.URLField(blank=True, help_text="User website")
    github_username = models.CharField(max_length=50, blank=True, help_text="GitHub username")
    preferred_language = models.CharField(max_length=20, blank=True, help_text="Preferred programming language")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.user.username}'s Profile"
    
    def update_stats(self):
        """
        Update user statistics.
        - Total submissions is the count of all submissions.
        - Solved problems is the count of UNIQUE problems with an 'Accepted' status.
        """
        from submissions.models import Submission
        
        self.total_submissions = Submission.objects.filter(user=self.user).count()
        
        # THIS IS THE CORRECTED LOGIC:
        # It gets all 'Accepted' submissions for the user,
        # then counts the number of unique 'problem' IDs among them.
        self.solved_problems_count = Submission.objects.filter(
            user=self.user, 
            status='Accepted'
        ).values('problem').distinct().count()
        
        self.save()
    
    def get_unique_problems_solved(self):
        """Get the actual count of unique problems solved (for verification)"""
        from submissions.models import Submission
        return Submission.objects.filter(
            user=self.user, 
            status='Accepted'
        ).values('problem').distinct().count()


# Signal to create/save UserProfile when a User is created/saved
@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)
    instance.userprofile.save()