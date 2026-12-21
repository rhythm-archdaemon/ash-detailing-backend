from rest_framework import serializers

from apps.users.api import check_image_size

from .models import Tool, ToolImage, ToolLink
from .services import save_tool


class ToolImageSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    is_gif = serializers.BooleanField(read_only=True)

    class Meta:
        model = ToolImage
        fields = ("id", "image", "alt_text", "is_gif", "display_order")


class ToolLinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = ToolLink
        fields = ("id", "label", "url")


class ToolSerializer(serializers.ModelSerializer):
    images = ToolImageSerializer(many=True, read_only=True)
    links = ToolLinkSerializer(many=True, read_only=True)

    class Meta:
        model = Tool
        fields = (
            "id", "name", "summary", "description", "brand", "rating", "display_order", "is_active",
            "images", "links",
        )


class ToolLinkInputSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=60)
    url = serializers.URLField(max_length=500)

    def validate_url(self, value):
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("Use an http or https link.")
        return value


class ToolWriteSerializer(serializers.ModelSerializer):
    links = ToolLinkInputSerializer(many=True, required=False)

    class Meta:
        model = Tool
        fields = ("name", "summary", "description", "brand", "rating", "display_order", "is_active", "links")

    def create(self, validated_data):
        links = validated_data.pop("links", None)
        return save_tool(Tool(**validated_data), links=links)

    def update(self, instance, validated_data):
        links = validated_data.pop("links", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return save_tool(instance, links=links)


class ToolImageManageSerializer(serializers.ModelSerializer):
    """Upload with multipart: tool, image, alt_text, display_order."""

    is_gif = serializers.BooleanField(read_only=True)

    class Meta:
        model = ToolImage
        fields = ("id", "tool", "image", "alt_text", "display_order", "is_gif")

    def validate_image(self, image):
        return check_image_size(image)