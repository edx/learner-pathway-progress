"""
Module for learner_pathway_progress related signals.
"""
from logging import getLogger

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_save

from learner_pathway_progress import waffle
from learner_pathway_progress.models import LearnerEnterprisePathwayMembership, LearnerPathwayProgress
from learner_pathway_progress.utilities import (
    get_learner_pathways_associated_with_course,
    is_user_retired,
    update_learner_pathway_progress,
)

try:
    from enterprise.models import EnterpriseCourseEnrollment
except ImportError:
    EnterpriseCourseEnrollment = None

log = getLogger(__name__)

User = get_user_model()


def listen_for_course_grade_upgrade_in_learner_pathway(
        sender,
        user_id,
        course_id,
        **kwargs
):  # pylint: disable=unused-argument
    """
    Listen for a signal indicating that the user has passed course grade.

    Call update_learner_pathway_progress function to update learner course grade in pathway.
    """
    if waffle.ENABLE_PATHWAY_PROGRESS_UPDATE_SWITCH.is_enabled():
        update_learner_pathway_progress(user_id, course_id)


def create_learner_enterprise_pathway_membership_for_user(
        sender,
        instance,
        created,
        **kwargs
):   # pylint: disable=unused-argument
    """
    Watches for post_save signal for creates on the EnterpriseCourseEnrollment table.

    Generate a Learner Pathway Membership for the User with Enterprise
    """
    if waffle.ENABLE_PATHWAY_PROGRESS_UPDATE_SWITCH.is_enabled() and created:
        user_id = instance.enterprise_customer_user.user_id
        if is_user_retired(user_id):
            return
        user = User.objects.filter(id=user_id).first()
        learner_pathways = get_learner_pathways_associated_with_course(user, instance.course_id)
        if learner_pathways:
            for pathway in learner_pathways:
                _, newly_created = LearnerEnterprisePathwayMembership.objects.get_or_create(
                    user=user,
                    learner_pathway_uuid=pathway,
                    enterprise_customer_uuid=instance.enterprise_customer_user.enterprise_customer.uuid,

                )
                membership_status = 'updated'
                if newly_created:
                    membership_status = 'created'
                log.info(
                    f"Membership for pathway:{pathway} {membership_status} for user_id:{user.id} and"
                    f" enterprise: {instance.enterprise_customer_user.enterprise_customer.uuid}"
                    f" with course: {instance.course_id}."
                )


def _redact_admin_log(model, object_ids, repr_prefix=None):
    """
    Blank the text the Django admin log keeps for the given objects of ``model``.

    ``object_repr`` holds the object's ``__str__``, which names the learner (a pathway membership shows the
    username), and it stays in ``django_admin_log`` after the object is deleted (tech spec R3). The entries themselves
    are kept for the audit trail. Entries whose ``object_repr`` starts with ``repr_prefix`` are blanked too, for objects
    whose ids are no longer known.

    Returns:
        The number of admin log entries changed.
    """
    condition = Q(object_id__in=[str(object_id) for object_id in object_ids])
    if repr_prefix:
        condition |= Q(object_repr__startswith=repr_prefix)
    return LogEntry.objects.filter(
        condition, content_type=ContentType.objects.get_for_model(model),
    ).update(object_repr=f'Retired {model._meta.object_name}', change_message='')


def membership_repr_prefix(username):
    """
    Return how ``LearnerEnterprisePathwayMembership.__str__`` starts for ``username``.

    Usernames cannot hold a comma, so the prefix matches only that learner's memberships.
    """
    return f'User: {username}, Pathway UUID: '


def retire_learner_pathway_data(user_id, username=None):
    """
    Delete all pathway data of a learner: their pathway progress with all its history, and their pathway memberships.

    Privacy requires this data to be deleted rather than kept with a user id (tech spec EE-9, Privacy Q2). Django admin
    log entries for the deleted rows are blanked (tech spec R3). Memberships keep no history, so the admin log entries
    of memberships deleted earlier are found by the ``username`` their text starts with, when it is given. Safe to call
    more than once: a second call finds nothing.

    Returns:
        A dict of the number of rows deleted or changed per table. It holds no personal data, so it can be logged.
    """
    with transaction.atomic():
        progress = LearnerPathwayProgress.objects.filter(user_id=user_id)
        history = LearnerPathwayProgress.history.model.objects.filter(user_id=user_id)  # pylint: disable=no-member
        memberships = LearnerEnterprisePathwayMembership.objects.filter(user_id=user_id)
        # The history also has the ids of progress rows that were already deleted (for example from the admin).
        progress_ids = set(progress.values_list('id', flat=True)) | set(history.values_list('id', flat=True))
        admin_log_entries = (
            _redact_admin_log(LearnerPathwayProgress, progress_ids)
            + _redact_admin_log(
                LearnerEnterprisePathwayMembership,
                memberships.values_list('id', flat=True),
                membership_repr_prefix(username) if username else None,
            )
        )
        # Deleting the progress rows writes a final history row each, so the history is deleted afterwards.
        progress_deleted = progress.delete()[1].get(LearnerPathwayProgress._meta.label, 0)
        history_deleted = history.delete()[0]
        memberships_deleted = memberships.delete()[0]
    return {
        'pathway_progress': progress_deleted,
        'pathway_progress_history': history_deleted,
        'pathway_memberships': memberships_deleted,
        'admin_log_entries': admin_log_entries,
    }


def handle_learner_retirement(sender, user, **kwargs):  # pylint: disable=unused-argument
    """
    Handle USER_RETIRE_LMS_CRITICAL: delete the retiring learner's pathway data.

    Behind the ``enterprise.retirement_receivers_v2`` flag, the kill switch shared with edx-enterprise's retirement
    receivers. With the flag off, nothing changes. Logs only counts and the user id.
    """
    if not waffle.RETIREMENT_RECEIVERS_V2_FLAG.is_enabled():
        return
    # The LMS replaces the username only after sending the signal, so this is still the learner's own.
    counts = retire_learner_pathway_data(user.id, user.username)
    log.info('[Learner Retirement] Deleted pathway data for lms_user_id=%s: %s', user.id, counts)


if EnterpriseCourseEnrollment is not None:
    post_save.connect(create_learner_enterprise_pathway_membership_for_user, sender=EnterpriseCourseEnrollment)
