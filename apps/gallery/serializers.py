from rest_framework import serializers

from apps.users.api import check_image_size

from .models import MediaGroup, MediaItem
from .youtube import youtube_id


class MediaGroupSerializer(serializers.ModelSerializer):
    image_count = serializers.IntegerField(read_only=True)
    video_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = MediaGroup
        fields = ("id", "name", "description", "accepts", "display_order", "is_active", "image_count", "video_count")


class MediaGroupWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = MediaGroup
        fields = ("name", "description", "accepts", "display_order", "is_active")

    def validate(self, attrs):
        accepts = attrs.get("accepts")
        if self.instance and accepts in (MediaGroup.Accepts.IMAGES, MediaGroup.Accepts.VIDEOS):
            clash = MediaItem.MediaType.VIDEO if accepts == MediaGroup.Accepts.IMAGES else MediaItem.MediaType.IMAGE
            if self.instance.items.filter(media_type=clash).exists():
                raise serializers.ValidationError(
                    {"accepts": f"This group already contains {clash.lower()}s. Remove them first."}
                )
        return attrs


class MediaItemSerializer(serializers.ModelSerializer):
    """What the site and the admin read."""

    image = serializers.ImageField(read_only=True)
    groups = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    embed_url = serializers.CharField(read_only=True, allow_null=True)
    thumbnail_url = serializers.CharField(read_only=True, allow_null=True)
    watch_url = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = MediaItem
        fields = (
            "id", "media_type", "title", "caption", "alt_text", "image", "video_url", "embed_url",
            "thumbnail_url", "watch_url", "groups", "display_order", "is_active", "created_at",
        )


class MediaItemWriteSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(required=False)
    groups = serializers.PrimaryKeyRelatedField(queryset=MediaGroup.objects.all(), many=True, required=False)

    class Meta:
        model = MediaItem
        fields = (
            "media_type", "title", "caption", "alt_text", "image", "video_url", "groups",
            "display_order", "is_active",
        )

    def validate_image(self, image):
        return check_image_size(image)

    def validate(self, attrs):
        current = self.instance
        media_type = attrs.get("media_type", current.media_type if current else None)
        if media_type == MediaItem.MediaType.IMAGE:
            if not attrs.get("image") and not (current and current.image):
                raise serializers.ValidationError({"image": "An image is required for image items."})
        else:
            url = attrs.get("video_url", current.video_url if current else "")
            if not youtube_id(url):
                raise serializers.ValidationError(
                    {"video_url": "Enter a YouTube link (Shorts, watch or youtu.be)."}
                )
        groups = attrs.get("groups", list(current.groups.all()) if current else [])
        is_active = OptionalBooleanField(required=False)
        rejected = [g.name for g in groups if not g.allows(media_type)]
        if rejected:
            raise serializers.ValidationError(
                {"groups": f"These groups don't accept {media_type.lower()}s: {', '.join(rejected)}."}
            )
        return attrs