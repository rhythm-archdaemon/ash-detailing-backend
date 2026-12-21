from rest_framework import serializers

from apps.catalogue.models import VehicleType
from apps.gallery.youtube import youtube_id
from apps.tools.models import Tool
from apps.tools.serializers import ToolSerializer
from apps.users.api import check_image_size

from .models import DIYComment, DIYGuide, DIYStep, StepTool
from .services import save_guide


class StepToolReadSerializer(serializers.ModelSerializer):
    tool = ToolSerializer(read_only=True)

    class Meta:
        model = StepTool
        fields = ("tool", "usage")


class StepSerializer(serializers.ModelSerializer):
    tools = StepToolReadSerializer(source="tool_uses", many=True, read_only=True)
    embed_url = serializers.CharField(read_only=True, allow_null=True)

    class Meta:
        model = DIYStep
        fields = ("id", "position", "title", "instructions", "points", "video_url", "embed_url", "tools")


class GuideListSerializer(serializers.ModelSerializer):
    vehicle_type = serializers.SerializerMethodField()
    cover_image = serializers.ImageField(read_only=True)
    step_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = DIYGuide
        fields = (
            "id", "title", "summary", "vehicle_type", "cover_image", "cover_alt", "difficulty",
            "estimated_minutes", "step_count",
        )

    def get_vehicle_type(self, obj) -> dict | None:
        v = obj.vehicle_type
        return {"id": v.pk, "name": v.name} if v else None


class GuideDetailSerializer(GuideListSerializer):
    steps = StepSerializer(many=True, read_only=True)
    comment_count = serializers.IntegerField(read_only=True)

    class Meta(GuideListSerializer.Meta):
        fields = (*GuideListSerializer.Meta.fields, "steps", "comment_count")


class GuideManageReadSerializer(GuideDetailSerializer):
    class Meta(GuideDetailSerializer.Meta):
        fields = (*GuideDetailSerializer.Meta.fields, "is_published", "display_order", "created_at", "updated_at")


class StepToolInputSerializer(serializers.Serializer):
    tool = serializers.PrimaryKeyRelatedField(queryset=Tool.objects.all())
    usage = serializers.CharField(allow_blank=True, required=False, default="")


class StepInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=150)
    instructions = serializers.CharField(allow_blank=True, required=False, default="")
    points = serializers.ListField(
        child=serializers.CharField(max_length=255, allow_blank=True), required=False, default=list
    )
    video_url = serializers.URLField(allow_blank=True, required=False, default="")
    tools = StepToolInputSerializer(many=True, required=False)

    def validate_video_url(self, value):
        if value and not youtube_id(value):
            raise serializers.ValidationError("Enter a YouTube link (Shorts, watch or youtu.be).")
        return value


class GuideWriteSerializer(serializers.ModelSerializer):
    """Create or edit a guide. Sending `steps` replaces all its steps, in the order given."""

    vehicle_type = serializers.PrimaryKeyRelatedField(
        queryset=VehicleType.objects.all(), required=False, allow_null=True
    )
    steps = StepInputSerializer(many=True, required=False)

    class Meta:
        model = DIYGuide
        fields = (
            "title", "summary", "vehicle_type", "cover_alt", "difficulty", "estimated_minutes",
            "is_published", "display_order", "steps",
        )

    def validate(self, attrs):
        current = self.instance
        if attrs.get("is_published", current.is_published if current else False):
            steps = attrs.get("steps", None)
            has_steps = bool(steps) if steps is not None else bool(current and current.steps.exists())
            if not has_steps:
                raise serializers.ValidationError({"is_published": "Add at least one step before publishing."})
        return attrs

    def create(self, validated_data):
        steps = validated_data.pop("steps", None)
        return save_guide(DIYGuide(**validated_data), steps=steps)

    def update(self, instance, validated_data):
        steps = validated_data.pop("steps", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return save_guide(instance, steps=steps)


class GuideCoverSerializer(serializers.ModelSerializer):
    class Meta:
        model = DIYGuide
        fields = ("cover_image",)

    def validate_cover_image(self, image):
        return check_image_size(image)


class CommentSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = DIYComment
        fields = ("id", "author", "body", "status", "created_at")
        read_only_fields = ("id", "author", "status", "created_at")

    def get_author(self, obj) -> str:
        first = obj.author.first_name or "Member"
        initial = obj.author.last_name[:1]
        return f"{first} {initial}." if initial else first

    def validate_body(self, value):
        value = value.strip()
        if len(value) < 3 or len(value) > 2000:
            raise serializers.ValidationError("Comments must be between 3 and 2000 characters.")
        return value


class CommentAdminSerializer(serializers.ModelSerializer):
    guide_title = serializers.CharField(source="guide.title", read_only=True)
    author_email = serializers.CharField(source="author.email", read_only=True)

    class Meta:
        model = DIYComment
        fields = ("id", "guide", "guide_title", "author_email", "body", "status", "created_at")
        read_only_fields = ("id", "guide", "guide_title", "author_email", "body", "created_at")