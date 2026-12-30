from django.contrib.auth import get_user_model
from django.test import TestCase

from lists.forms import CustomListForm
from lists.models import CustomList


class CustomListFormTest(TestCase):
    """Test the Custom List form."""

    def setUp(self):
        """Create a user."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

    def test_custom_list_form_valid(self):
        """Test the form with valid data."""
        form_data = {
            "name": "Test List",
            "description": "Test Description",
        }
        form = CustomListForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_custom_list_form_invalid(self):
        """Test the form with invalid data."""
        form_data = {
            "name": "",  # Name is required
            "description": "Test Description",
        }
        form = CustomListForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)

    def test_custom_list_form_with_collaborators(self):
        """Test the form with collaborators."""
        self.credentials = {"username": "test2", "password": "12345"}
        collaborator = get_user_model().objects.create_user(**self.credentials)
        form_data = {
            "name": "Test List",
            "description": "Test Description",
            "collaborators": [collaborator.id],
        }
        form = CustomListForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_custom_list_form_duplicate_name(self):
        """Test the owner can't have two lists with the same name."""
        CustomList.objects.create(name="Test List", owner=self.user)

        form = CustomListForm(data={"name": " Test List "}, owner=self.user)

        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)

    def test_custom_list_form_same_name_as_shared_list(self):
        """Test a user can reuse the name of a list shared with them."""
        other_user = get_user_model().objects.create_user(username="other")
        shared = CustomList.objects.create(name="Test List", owner=other_user)
        shared.collaborators.add(self.user)

        form = CustomListForm(data={"name": "Test List"}, owner=self.user)

        self.assertTrue(form.is_valid())

    def test_custom_list_form_share_with_owner_of_same_name(self):
        """Test a list can be shared with a user that has one with its name."""
        other_user = get_user_model().objects.create_user(username="other")
        CustomList.objects.create(name="Test List", owner=other_user)
        custom_list = CustomList.objects.create(name="Test List", owner=self.user)

        form = CustomListForm(
            data={"name": "Test List", "collaborators": [other_user.id]},
            instance=custom_list,
        )

        self.assertTrue(form.is_valid())
        form.save()
        self.assertEqual(custom_list.collaborators.get(), other_user)

    def test_custom_list_form_edit(self):
        """Test an edit can keep its name but not take the one of another list."""
        CustomList.objects.create(name="Other List", owner=self.user)
        custom_list = CustomList.objects.create(name="Test List", owner=self.user)

        for name, is_valid in (("Test List", True), ("Other List", False)):
            with self.subTest(name=name):
                form = CustomListForm(data={"name": name}, instance=custom_list)
                self.assertEqual(form.is_valid(), is_valid)
