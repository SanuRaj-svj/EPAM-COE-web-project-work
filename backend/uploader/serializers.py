from rest_framework import serializers


class CaseUploadSerializer(serializers.Serializer):
    case_number = serializers.CharField(required=True, max_length=50, trim_whitespace=True)
    patient_pseudo_id = serializers.CharField(required=False, allow_blank=True, max_length=100, trim_whitespace=True)
    patient_gender = serializers.CharField(required=False, allow_blank=True, max_length=20, trim_whitespace=True)
    organization_type = serializers.ChoiceField(
        choices=("HOSPITAL", "INSURER", "TPA", "UNKNOWN"),
        required=False,
        allow_blank=True,
    )
    insurer_name = serializers.CharField(required=False, allow_blank=True, max_length=150, trim_whitespace=True)
    hospital_name = serializers.CharField(required=False, allow_blank=True, max_length=150, trim_whitespace=True)
    hospital_reg_no = serializers.CharField(required=False, allow_blank=True, max_length=100, trim_whitespace=True)
    replace = serializers.BooleanField(required=False, default=False)


class OCRCorrectionSerializer(serializers.Serializer):
    task_id = serializers.UUIDField(required=False)
    doc_id = serializers.UUIDField(required=False)
    page_number = serializers.IntegerField(required=False, min_value=1)
    block_id = serializers.CharField(required=False, allow_blank=True)
    action = serializers.ChoiceField(choices=("CONFIRM", "EDIT", "UNREADABLE"), required=True)
    corrected_text = serializers.CharField(required=False, allow_blank=True, allow_null=True, trim_whitespace=False)

    def validate(self, attrs):
        if attrs["action"] == "EDIT" and not str(attrs.get("corrected_text") or "").strip():
            raise serializers.ValidationError({"corrected_text": "Corrected text is required when action is EDIT."})
        if not attrs.get("task_id") and (not attrs.get("doc_id") or attrs.get("page_number") is None):
            raise serializers.ValidationError("Provide task_id or doc_id and page_number.")
        return attrs


class ReplacementReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500, trim_whitespace=True)
