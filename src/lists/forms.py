from django import forms
from django.utils.translation import gettext as _
from django_select2 import forms as s2forms

from lists.models import CustomList


class CollaboratorsWidget(s2forms.ModelSelect2MultipleWidget):
    """Custom widget for selecting multiple users."""

    search_fields = ["username__icontains"]


class CustomListForm(forms.ModelForm):
    """Form for creating new custom lists."""

    class Meta:
        """Bind form to model."""

        model = CustomList
        fields = ["name", "description", "collaborators"]
        widgets = {
            "collaborators": CollaboratorsWidget(
                attrs={
                    "data-minimum-input-length": 1,
                    "data-placeholder": "Search users to add...",
                    "data-allow-clear": "false",
                },
            ),
        }

    def __init__(self, *args, owner=None, can_manage_collaborators=True, **kwargs):
        """Set the owner of a new list.

        The collaborators field is removed for the users who can't change them.
        """
        super().__init__(*args, **kwargs)
        if owner is not None:
            self.instance.owner = owner
        if not can_manage_collaborators:
            del self.fields["collaborators"]

    def clean_name(self):
        """Check that the owner has no other list with the same name.

        The owner isn't a field of the form, so Django doesn't validate the
        constraint of the model.
        """
        name = self.cleaned_data["name"]
        if (
            CustomList.objects.filter(owner_id=self.instance.owner_id, name=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(_("A list with this name already exists."))
        return name


def get_list_update_form(custom_list, user, changes):
    """Return the form that validates and saves `changes` to a custom list.

    The fields missing from `changes` keep the values of the list, so the form
    validates the updated list like the web form of an edit.
    """
    data = {
        "name": custom_list.name,
        "description": custom_list.description,
        "collaborators": [
            collaborator.pk for collaborator in custom_list.collaborators.all()
        ],
    }
    data.update(changes)
    return CustomListForm(
        data,
        instance=custom_list,
        can_manage_collaborators=custom_list.user_can_manage_collaborators(user),
    )
