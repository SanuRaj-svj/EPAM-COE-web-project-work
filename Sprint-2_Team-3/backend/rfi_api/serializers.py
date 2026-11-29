from rest_framework import serializers
import uuid


class GenerateRFIRequestSerializer(serializers.Serializer):
    case_id = serializers.CharField(required=False, allow_blank=False, trim_whitespace=True)
    case_number = serializers.CharField(required=False, allow_blank=False, trim_whitespace=True)

    def validate(self, attrs):
        if not attrs.get("case_id") and not attrs.get("case_number"):
            raise serializers.ValidationError("Provide case_id, case_number, or both.")
        if attrs.get("case_id"):
            try:
                attrs["case_id"] = str(uuid.UUID(attrs["case_id"]))
            except (ValueError, TypeError, AttributeError):
                raise serializers.ValidationError({"case_id": "case_id must be a valid UUID."})
        return attrs
