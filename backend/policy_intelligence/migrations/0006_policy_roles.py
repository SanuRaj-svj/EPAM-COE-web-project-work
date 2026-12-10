from django.db import migrations


def create_policy_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.get_or_create(name="policy_reviewer")
    Group.objects.get_or_create(name="policy_approver")


def remove_policy_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(
        name__in=["policy_reviewer", "policy_approver"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("policy_intelligence", "0005_rename_policy_claus_clause__b8ad5c_idx_policy_clau_clause__1ba619_idx_and_more"),
    ]

    operations = [
        migrations.RunPython(create_policy_roles, remove_policy_roles),
    ]
