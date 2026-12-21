from django.db import models

from .youtube import embed_url, thumbnail_url, watch_url, youtube_id


class MediaGroup(models.Model):
    """A named collection such as 'Wash and foam' or 'Finished looks'."""

    class Accepts(models.TextChoices):
        ANY = "ANY", "Images and videos"
        IMAGES = "IMAGES", "Images only"
        VIDEOS = "VIDEOS", "Videos only"

    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=255, blank=True)
    accepts = models.CharField(max_length=6, choices=Accepts.choices, default=Accepts.ANY)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name

    def allows(self, media_type):
        if self.accepts == self.Accepts.ANY:
            return True
        if self.accepts == self.Accepts.IMAGES:
            return media_type == MediaItem.MediaType.IMAGE
        return media_type == MediaItem.MediaType.VIDEO


class MediaItem(models.Model):
    class MediaType(models.TextChoices):
        IMAGE = "IMAGE", "Image"
        VIDEO = "VIDEO", "Video (YouTube)"

    media_type = models.CharField(max_length=5, choices=MediaType.choices)
    title = models.CharField(max_length=120, blank=True)
    caption = models.CharField(max_length=255, blank=True)
    alt_text = models.CharField(max_length=255, blank=True)
    image = models.ImageField(upload_to="gallery/", blank=True)
    video_url = models.URLField(blank=True, help_text="A YouTube Shorts, watch or youtu.be link.")
    video_id = models.CharField(max_length=11, blank=True, editable=False)
    groups = models.ManyToManyField(MediaGroup, blank=True, related_name="items")
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["display_order", "-created_at"]

    def __str__(self):
        return self.title or f"{self.media_type} #{self.pk}"

    def save(self, *args, **kwargs):
        self.video_id = (youtube_id(self.video_url) or "") if self.media_type == self.MediaType.VIDEO else ""
        super().save(*args, **kwargs)

    @property
    def embed_url(self):
        return embed_url(self.video_id)

    @property
    def thumbnail_url(self):
        return thumbnail_url(self.video_id)

    @property
    def watch_url(self):
        return watch_url(self.video_id)