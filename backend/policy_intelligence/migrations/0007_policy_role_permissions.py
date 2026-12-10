from django.db import migrations


def configure_policy_role_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")

    reviewer_permissions = [
        "view_policydocument",
        "view_extractionjob",
        "view_policysection",
        "view_policyclause",
        "view_clauseevidence",
        "view_clauseattribute",
        "view_clausereviewrecord",
        "view_clausereviewaudit",
        "view_reviewhistory",
    ]
    approver_permissions = reviewer_permissions + [
        "change_policyclause",
        "change_clausereviewrecord",
        "add_clausereviewaudit",
        "add_reviewhistory",
    ]

    reviewer, _ = Group.objects.get_or_create(name="policy_reviewer")
    approver, _ = Group.objects.get_or_create(name="policy_approver")

    reviewer_permissions = Permission.objects.filter(
        content_type__app_label="policy_intelligence",
        codename__in=reviewer_permissions,
    )
    approver_permissions = Permission.objects.filter(
        content_type__app_label="policy_intelligence",
        codename__in=approver_permissions,
    )
    reviewer.permissions.set(reviewer_permissions)
    approver.permissions.set(approver_permissions)


def remove_policy_role_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name in ("policy_reviewer", "policy_approver"):
        group = Group.objects.filter(name=name).first()
        if group:
            group.permissions.clear()


class Migration(migrations.Migration):
    dependencies = [
        ("policy_intelligence", "0006_policy_roles"),
    ]

    operations = [
        migrations.RunPython(
            configure_policy_role_permissions,
            remove_policy_role_permissions,
        ),
    ]
