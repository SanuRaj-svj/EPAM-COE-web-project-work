from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers


class RegisterReviewerSerializer(serializers.Serializer):
    invite_token = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)
    full_name = serializers.CharField(required=True, max_length=150, trim_whitespace=True)
    official_email = serializers.EmailField(required=True, max_length=254)
    contact_number = serializers.CharField(required=True, max_length=32, trim_whitespace=True)
    organization_name = serializers.CharField(required=True, max_length=150, trim_whitespace=True)
    department = serializers.CharField(required=True, max_length=120, trim_whitespace=True)
    employee_id = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        max_length=64,
        trim_whitespace=True,
    )
    password = serializers.CharField(required=True, write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(required=True, write_only=True, trim_whitespace=False)

    def validate_contact_number(self, value):
        cleaned = str(value).strip()
        digits = [ch for ch in cleaned if ch.isdigit()]
        if len(digits) < 7 or len(digits) > 15:
            raise serializers.ValidationError("Enter a valid contact number with 7 to 15 digits.")
        return cleaned

    def validate(self, attrs):
        attrs["official_email"] = attrs["official_email"].strip().lower()
        attrs["employee_id"] = (attrs.get("employee_id") or "").strip() or None

        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})

        try:
            validate_password(attrs["password"])
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})

        return attrs


class LoginSerializer(serializers.Serializer):
    official_email = serializers.EmailField(required=True)
    password = serializers.CharField(required=True, write_only=True, trim_whitespace=False)

    def validate_official_email(self, value):
        return value.strip().lower()


class CreateInvitationSerializer(serializers.Serializer):
    official_email = serializers.EmailField(required=True, max_length=254)
    organization_name = serializers.CharField(
        required=False, allow_blank=True, max_length=150, trim_whitespace=True
    )
    department = serializers.CharField(
        required=False, allow_blank=True, max_length=120, trim_whitespace=True
    )
    role = serializers.ChoiceField(
        choices=("REVIEWER", "UPLOADER", "ADMIN"),
        required=False,
        default="REVIEWER",
    )
    expires_in_hours = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=720,
        default=lambda: settings.DEFAULT_INVITE_EXPIRY_HOURS,
    )

    def validate_official_email(self, value):
        return value.strip().lower()


class UpdateReviewerStatusSerializer(serializers.Serializer):
    account_status = serializers.ChoiceField(choices=("ACTIVE", "SUSPENDED"))
