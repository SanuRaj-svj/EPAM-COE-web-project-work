from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("policy_intelligence", "0002_policydocument_extracted_at_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="ClauseReviewRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("candidate_id", models.CharField(max_length=100)),
                ("status", models.CharField(choices=[("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected"), ("NEEDS_REVIEW", "Needs review")], default="PENDING", max_length=16)),
                ("reason", models.CharField(blank=True, max_length=500)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="clause_reviews", to="policy_intelligence.policydocument")),
            ],
            options={"db_table": "policy_clause_reviews"},
        ),
        migrations.CreateModel(
            name="ClauseReviewAudit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("candidate_id", models.CharField(max_length=100)),
                ("reviewer", models.CharField(max_length=200)),
                ("previous_status", models.CharField(max_length=16)),
                ("new_status", models.CharField(max_length=16)),
                ("reason", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="clause_review_audits", to="policy_intelligence.policydocument")),
            ],
            options={"db_table": "policy_clause_review_audits", "ordering": ["-created_at", "-id"]},
        ),
        migrations.AddConstraint(
            model_name="clausereviewrecord",
            constraint=models.UniqueConstraint(fields=("document", "candidate_id"), name="uniq_policy_clause_review_document_candidate"),
        ),
    ]
