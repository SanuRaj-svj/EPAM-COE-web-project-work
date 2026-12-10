from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("policy_intelligence", "0003_clause_review_models"),
    ]

    operations = [
        migrations.CreateModel(
            name="Insurer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"db_table": "policy_insurers", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="InsuranceProduct",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("insurer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="products", to="policy_intelligence.insurer")),
            ],
            options={"db_table": "policy_insurance_products", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="PolicyVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.CharField(blank=True, max_length=100)),
                ("effective_from", models.DateField(blank=True, null=True)),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("immutable", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("product", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="versions", to="policy_intelligence.insuranceproduct")),
                ("source_document", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="policy_version_record", to="policy_intelligence.policydocument")),
            ],
            options={"db_table": "policy_versions"},
        ),
        migrations.CreateModel(
            name="DocumentPage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("page_number", models.PositiveIntegerField()),
                ("source_kind", models.CharField(max_length=16)),
                ("raw_text", models.TextField(blank=True)),
                ("normalized_text", models.TextField(blank=True)),
                ("extraction_status", models.CharField(max_length=16)),
                ("ocr_confidence", models.FloatField(blank=True, null=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="persisted_pages", to="policy_intelligence.policydocument")),
            ],
            options={"db_table": "policy_document_pages", "ordering": ["page_number"]},
        ),
        migrations.CreateModel(
            name="PolicySection",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("section_key", models.CharField(max_length=100)),
                ("node_type", models.CharField(max_length=32)),
                ("heading", models.CharField(max_length=500)),
                ("numbering", models.CharField(blank=True, max_length=100)),
                ("level", models.PositiveIntegerField()),
                ("page_start", models.PositiveIntegerField()),
                ("page_end", models.PositiveIntegerField()),
                ("confidence", models.FloatField(blank=True, null=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="persisted_sections", to="policy_intelligence.policydocument")),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="children", to="policy_intelligence.policysection")),
            ],
            options={"db_table": "policy_sections"},
        ),
        migrations.CreateModel(
            name="PolicyClause",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("candidate_id", models.CharField(max_length=100)),
                ("clause_number", models.CharField(blank=True, max_length=100)),
                ("exact_text", models.TextField()),
                ("normalized_text", models.TextField()),
                ("page_start", models.PositiveIntegerField()),
                ("page_end", models.PositiveIntegerField()),
                ("primary_category", models.CharField(blank=True, max_length=32)),
                ("classification_confidence", models.FloatField(blank=True, null=True)),
                ("review_status", models.CharField(default="PENDING", max_length=16)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="persisted_clauses", to="policy_intelligence.policydocument")),
                ("section", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="clauses", to="policy_intelligence.policysection")),
            ],
            options={"db_table": "policy_clauses"},
        ),
        migrations.CreateModel(
            name="ClauseEvidence",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("page_number", models.PositiveIntegerField()),
                ("source_kind", models.CharField(max_length=16)),
                ("start_offset", models.PositiveIntegerField()),
                ("end_offset", models.PositiveIntegerField()),
                ("excerpt", models.TextField()),
                ("clause", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="evidence", to="policy_intelligence.policyclause")),
            ],
            options={"db_table": "policy_clause_evidence"},
        ),
        migrations.CreateModel(
            name="ClauseAttribute",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("attributes", models.JSONField(default=dict)),
                ("clause", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="attributes", to="policy_intelligence.policyclause")),
            ],
            options={"db_table": "policy_clause_attributes"},
        ),
        migrations.CreateModel(
            name="ClauseRelationshipRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("relationship_key", models.CharField(max_length=100)),
                ("relationship_type", models.CharField(max_length=32)),
                ("target_reference", models.CharField(blank=True, max_length=500)),
                ("evidence_excerpt", models.TextField()),
                ("resolved", models.BooleanField(default=False)),
                ("confidence", models.FloatField()),
                ("review_required", models.BooleanField(default=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="persisted_relationships", to="policy_intelligence.policydocument")),
                ("source_clause", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="outgoing_relationships", to="policy_intelligence.policyclause")),
                ("target_clause", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="incoming_relationships", to="policy_intelligence.policyclause")),
            ],
            options={"db_table": "policy_clause_relationships"},
        ),
        migrations.CreateModel(
            name="ExtractionJob",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("QUEUED", "Queued"), ("PROCESSING", "Processing"), ("COMPLETED", "Completed"), ("PARTIAL", "Partially completed"), ("FAILED", "Failed")], default="QUEUED", max_length=16)),
                ("attempt", models.PositiveIntegerField(default=1)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("error_code", models.CharField(blank=True, max_length=100)),
                ("result", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="extraction_jobs", to="policy_intelligence.policydocument")),
            ],
            options={"db_table": "policy_extraction_jobs", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="ReviewHistory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("candidate_id", models.CharField(max_length=100)),
                ("reviewer", models.CharField(max_length=200)),
                ("previous_status", models.CharField(max_length=16)),
                ("new_status", models.CharField(max_length=16)),
                ("reason", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("clause", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="review_history", to="policy_intelligence.policyclause")),
                ("document", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="review_history", to="policy_intelligence.policydocument")),
            ],
            options={"db_table": "policy_review_history", "ordering": ["-created_at", "-id"]},
        ),
        migrations.AddConstraint(
            model_name="insuranceproduct",
            constraint=models.UniqueConstraint(fields=("insurer", "name"), name="uniq_policy_insurer_product"),
        ),
        migrations.AddConstraint(
            model_name="policyversion",
            constraint=models.UniqueConstraint(fields=("product", "version", "effective_from"), name="uniq_policy_product_version_effective"),
        ),
        migrations.AddConstraint(
            model_name="documentpage",
            constraint=models.UniqueConstraint(fields=("document", "page_number"), name="uniq_policy_document_page"),
        ),
        migrations.AddConstraint(
            model_name="policysection",
            constraint=models.UniqueConstraint(fields=("document", "section_key"), name="uniq_policy_document_section"),
        ),
        migrations.AddConstraint(
            model_name="policyclause",
            constraint=models.UniqueConstraint(fields=("document", "candidate_id"), name="uniq_policy_document_clause"),
        ),
        migrations.AddConstraint(
            model_name="clauserelationshiprecord",
            constraint=models.UniqueConstraint(fields=("document", "relationship_key"), name="uniq_policy_document_relationship"),
        ),
        migrations.AddConstraint(
            model_name="extractionjob",
            constraint=models.UniqueConstraint(fields=("document", "attempt"), name="uniq_policy_document_extraction_attempt"),
        ),
        migrations.AddIndex(
            model_name="clauseevidence",
            index=models.Index(fields=["clause", "page_number"], name="policy_claus_clause__b8ad5c_idx"),
        ),
        migrations.AddIndex(
            model_name="policyclause",
            index=models.Index(fields=["document", "primary_category"], name="policy_claus_document_2d4e8d_idx"),
        ),
        migrations.AddIndex(
            model_name="policyclause",
            index=models.Index(fields=["document", "review_status"], name="policy_claus_document_3cfe1f_idx"),
        ),
    ]
