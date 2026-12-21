from rest_framework import serializers

from apps.catalogue.models import MembershipPlan

from .models import Membership


class PlanBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = MembershipPlan
        fields = ("id", "name", "price", "billing_period")


class MembershipSerializer(serializers.ModelSerializer):
    plan = PlanBriefSerializer(read_only=True)
    in_force = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ("id", "plan", "status", "in_force", "started_at", "current_period_end", "requested_at", "cancelled_at")

    def get_in_force(self, obj) -> bool:
        return obj.in_force()


class MembershipAdminSerializer(MembershipSerializer):
    member = serializers.SerializerMethodField()

    class Meta(MembershipSerializer.Meta):
        fields = (*MembershipSerializer.Meta.fields, "member", "notes")

    def get_member(self, obj) -> dict:
        user = obj.user
        return {"id": user.pk, "email": user.email, "name": f"{user.first_name} {user.last_name}".strip()}


class SubscribeSerializer(serializers.Serializer):
    plan = serializers.PrimaryKeyRelatedField(queryset=MembershipPlan.objects.filter(is_active=True))