from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import AuditLog, Document


@receiver(pre_save, sender=Document)
def remember_if_adding(sender, instance, **kwargs):
    # By the time post_save fires Django has already set _state.adding = False,
    # so we capture it here, while it is still accurate.
    instance._was_adding = instance._state.adding


@receiver(post_save, sender=Document)
def write_document_audit_log(sender, instance, created, **kwargs):
    """Runs inside the caller's transaction.atomic() block, so the audit row
    commits or rolls back together with the document and its version."""
    was_adding = getattr(instance, "_was_adding", created)
    actor = getattr(instance, "_actor", None) or instance.created_by
    AuditLog.objects.create(
        actor=actor,
        action=AuditLog.Action.CREATED if was_adding else AuditLog.Action.UPDATED,
        model_name="Document",
        object_id=instance.pk,
        workspace=instance.workspace,
        details={"title": instance.title, "status": instance.status},
    )
