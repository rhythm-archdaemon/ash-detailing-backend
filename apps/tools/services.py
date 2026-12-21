from django.db import transaction

from .models import ToolLink


@transaction.atomic
def save_tool(tool, *, links=None):
    """links: list of {'label', 'url'} in display order (None leaves them alone)."""
    tool.save()
    if links is not None:
        tool.links.all().delete()
        ToolLink.objects.bulk_create(
            ToolLink(tool=tool, label=link["label"], url=link["url"], display_order=i)
            for i, link in enumerate(links)
        )
    return tool