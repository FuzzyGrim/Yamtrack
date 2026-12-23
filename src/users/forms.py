import apprise
from allauth.account.forms import LoginForm, SignupForm
from django import forms
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.utils.dates import WEEKDAYS
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from catalog.models import Kind

from . import stylesheet
from .models import User


class CustomLoginForm(LoginForm):
    """Custom login form for django-allauth."""

    def __init__(self, *args, **kwargs):
        """Remove email field and change password2 label."""
        super().__init__(*args, **kwargs)

        self.fields["login"].widget.attrs["placeholder"] = _("Enter your username")

        self.fields["password"].widget.attrs["placeholder"] = _("Enter your password")


class CustomSignupForm(SignupForm):
    """Custom signup form for django-allauth."""

    def __init__(self, *args, **kwargs):
        """Remove email field and change password2 label."""
        super().__init__(*args, **kwargs)

        del self.fields["email"]

        # Change label and placeholder for password2 field
        self.fields["password2"].label = _("Confirm Password")
        self.fields["password2"].widget.attrs["placeholder"] = _(
            "Confirm your password"
        )


class UserUpdateForm(forms.ModelForm):
    """Custom form for updating username."""

    def clean(self):
        """Check if the user is demo before changing the password."""
        cleaned_data = super().clean()
        if self.instance.is_demo:
            msg = _("Changing the username is not allowed for the demo account.")
            self.add_error("username", msg)
        return cleaned_data

    def clean_public_css(self):
        """Refuse a stylesheet that the public pages would not render."""
        css = self.cleaned_data["public_css"]
        try:
            stylesheet.scope(css)
        except ValueError as e:
            raise ValidationError(str(e)) from e
        return css

    def __init__(self, *args, **kwargs):
        """Add crispy form helper to add submit button."""
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = None

    class Meta:
        """Only allow updating username."""

        model = User
        fields = ["username", "profile_private", "public_css"]


class PasswordChangeForm(PasswordChangeForm):
    """Custom form for changing password."""

    def clean(self):
        """Check if the user is demo before changing the password."""
        cleaned_data = super().clean()
        if self.user.is_demo:
            msg = _("Changing the password is not allowed for the demo account.")
            self.add_error("new_password2", msg)
        return cleaned_data

    def __init__(self, *args, **kwargs):
        """Remove autofocus from password change form."""
        super().__init__(*args, **kwargs)
        self.fields["old_password"].widget.attrs.pop("autofocus", None)
        self.fields["new_password1"].help_text = None


class CatchUpForm(forms.ModelForm):
    """When the catch-up digest is sent and what it covers."""

    catch_up_weekday = forms.TypedChoiceField(
        label=gettext_lazy("Day"), coerce=int, choices=list(WEEKDAYS.items())
    )
    catch_up_days_back = forms.IntegerField(
        label=gettext_lazy("Days back"), min_value=0, max_value=365
    )
    catch_up_days_ahead = forms.IntegerField(
        label=gettext_lazy("Days ahead"), min_value=0, max_value=365
    )
    catch_up_kinds = forms.MultipleChoiceField(
        label=gettext_lazy("Media (none ticked means all)"),
        choices=Kind.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        """Catch-up fields of the user."""

        model = User
        fields = [
            "catch_up_enabled",
            "catch_up_weekday",
            "catch_up_days_back",
            "catch_up_days_ahead",
            "catch_up_kinds",
        ]
        labels = {"catch_up_enabled": gettext_lazy("Send the weekly catch-up digest")}


class NotificationSettingsForm(forms.ModelForm):
    """Form for notification settings."""

    class Meta:
        """Form fields for notification settings."""

        model = User
        fields = [
            "notification_urls",
            "daily_digest_enabled",
            "release_notifications_enabled",
            "notify_on_completion",
            "weekly_digest",
            "evening_checkin",
        ]
        widgets = {
            "notification_urls": forms.Textarea(
                attrs={
                    "rows": 5,
                    "wrap": "off",
                    "placeholder": "discord://webhook_id/webhook_token\ntgram://bot_token/chat_id",
                },
            ),
        }

    def clean_notification_urls(self):
        """Validate that each URL is a valid Apprise URL."""
        notification_urls = self.cleaned_data.get("notification_urls", "")

        if not notification_urls.strip():
            return notification_urls

        # Create Apprise instance for validation
        apobj = apprise.Apprise()

        # Check each URL
        urls = [url.strip() for url in notification_urls.splitlines() if url.strip()]

        for url in urls:
            if not apobj.add(url):
                message = _("'%(url)s' is not a valid Apprise URL.") % {"url": url}
                raise ValidationError(message)

        return notification_urls
