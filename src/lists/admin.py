from django.contrib import admin
from django.db.models import Count, OuterRef, Subquery

from lists.models import CustomList, CustomListItem


@admin.register(CustomList)
class CustomListAdmin(admin.ModelAdmin):
    """Admin configuration for CustomList model."""

    search_fields = ["name", "description", "owner__username"]
    list_display = ["name", "owner", "item_count", "get_last_update"]
    list_filter = ["owner"]
    raw_id_fields = ["owner"]
    autocomplete_fields = ["collaborators"]
    filter_horizontal = ["collaborators"]

    def get_queryset(self, request):
        """Annotate the item count and last update used by the list columns."""
        return (
            super()
            .get_queryset(request)
            .annotate(
                items_count=Count("items", distinct=True),
                latest_update=Subquery(
                    CustomListItem.objects.filter(custom_list=OuterRef("pk"))
                    .order_by("-date_added")
                    .values("date_added")[:1],
                ),
            )
        )

    @admin.display(description="Number of items")
    def item_count(self, obj):
        """Return the number of items in the list."""
        return obj.items_count

    @admin.display(description="Last updated")
    def get_last_update(self, obj):
        """Return the date of the last item added."""
        return obj.latest_update or "-"


@admin.register(CustomListItem)
class CustomListItemAdmin(admin.ModelAdmin):
    """Admin configuration for CustomListItem model."""

    search_fields = ["item__title", "custom_list__name", "item__media_id"]
    list_display = ["item", "custom_list", "date_added", "get_media_type"]
    list_filter = ["custom_list", "item__media_type", "custom_list__owner"]
    raw_id_fields = ["item", "custom_list"]
    autocomplete_fields = ["item", "custom_list"]
    readonly_fields = ["date_added"]

    @admin.display(description="Media Type")
    def get_media_type(self, obj):
        """Return the media type of the item."""
        return obj.item.get_media_type_display()
