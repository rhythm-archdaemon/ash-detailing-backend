from django.db import transaction

from .models import DIYStep, StepTool


@transaction.atomic
def save_guide(guide, *, steps=None):
    """steps: the whole ordered list of steps (None leaves the steps alone).

    Each step is {'title', 'instructions', 'points', 'video_url', 'tools': [{'tool', 'usage'}]}.
    Passing steps replaces all existing ones."""
    guide.save()
    if steps is not None:
        guide.steps.all().delete()
        for position, data in enumerate(steps):
            step = DIYStep.objects.create(
                guide=guide, position=position, title=data["title"],
                instructions=data.get("instructions", ""),
                points=[p.strip() for p in data.get("points", []) if p.strip()],
                video_url=data.get("video_url", ""),
            )
            seen = set()
            for order, use in enumerate(data.get("tools", [])):
                if use["tool"].pk in seen:
                    continue  # a tool is listed once per step
                seen.add(use["tool"].pk)
                StepTool.objects.create(step=step, tool=use["tool"], usage=use.get("usage", ""), position=order)
    return guide