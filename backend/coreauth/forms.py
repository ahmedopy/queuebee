from django.contrib.auth.forms import UserCreationForm, UserChangeForm
from .models import User


class QueueBeeUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "first_name", "last_name")


class QueueBeeUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = ("email", "first_name", "last_name", "must_change_password")
