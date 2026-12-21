from django.conf import settings
from django.db import models

from apps.catalogue.models import VehicleType
from apps.gallery.youtube import embed_url, youtube_id
from apps.tools.models import Tool


class DIYGuide(models.Model):
    """A step-by-step guide to detailing your own vehicle."""

    class Difficulty(models.TextChoices):
        EASY = "EASY", "Easy"
        MEDIUM = "MEDIUM", "Medium"
        HARD = "HARD", "Hard"

    title = models.CharField(max_length=150)
    summary = models.CharField(max_length=255, blank=True)
    vehicle_type = models.ForeignKey(
        VehicleType, null=True, blank=True, on_delete=models.PROTECT, related_name="diy_guides",
        help_text="Leave blank for a guide that suits every vehicle type.",
    )
    cover_image = models.ImageField(upload_to="diy/", blank=True)
    cover_alt = models.CharField(max_length=255, blank=True)
    difficulty = models.CharField(max_length=6, choices=Difficulty.choices, default=Difficulty.EASY)
    estimated_minutes = models.PositiveIntegerField(null=True, blank=True)
    is_published = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "title"]

    def __str__(self):
        return self.title


class DIYStep(models.Model):
    guide = models.ForeignKey(DIYGuide, on_delete=models.CASCADE, related_name="steps")
    position = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=150)
    instructions = models.TextField(blank=True)
    points = models.JSONField(default=list, blank=True, help_text="Bullet points, one string each.")
    video_url = models.URLField(blank=True, help_text="Optional YouTube link.")
    video_id = models.CharField(max_length=11, blank=True, editable=False)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["guide", "position"], name="uniq_step_position")]

    def __str__(self):
        return f"{self.guide}: {self.position + 1}. {self.title}"

    def save(self, *args, **kwargs):
        self.video_id = youtube_id(self.video_url) or ""
        super().save(*args, **kwargs)

    @property
    def embed_url(self):
        return embed_url(self.video_id)


class StepTool(models.Model):
    """A tool used in a step, and what it's used for there."""

    step = models.ForeignKey(DIYStep, on_delete=models.CASCADE, related_name="tool_uses")
    tool = models.ForeignKey(Tool, on_delete=models.CASCADE, related_name="step_uses")
    usage = models.TextField(blank=True, help_text="How the tool is used in this step.")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["step", "tool"], name="uniq_tool_per_step")]

    def __str__(self):
        return f"{self.step}: {self.tool}"


class DIYComment(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Awaiting approval"
        APPROVED = "APPROVED", "Approved"
        HIDDEN = "HIDDEN", "Hidden"

    guide = models.ForeignKey(DIYGuide, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="diy_comments")
    body = models.TextField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.author} on {self.guide}"