"""
Tests for deleting a learner's pathway data when the learner is retired.
"""
from unittest import TestCase
from unittest.mock import patch

import pytest
from django.contrib.admin.models import CHANGE, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import DatabaseError, transaction
from edx_django_utils.plugins.constants import PluginSignals
from edx_toggles.toggles.testutils import override_waffle_flag
from openedx.core.djangoapps.user_api.models import UserRetirementRequest
from testfixtures import LogCapture

from learner_pathway_progress import signals, utilities
from learner_pathway_progress.apps import LearnerPathwayProgressConfig
from learner_pathway_progress.models import LearnerEnterprisePathwayMembership, LearnerPathwayProgress
from learner_pathway_progress.signals import handle_learner_retirement, retire_learner_pathway_data
from learner_pathway_progress.utilities import (
    back_fill_learner_pathway_membership_and_progress,
    update_existing_pathways_progress,
)
from learner_pathway_progress.waffle import RETIREMENT_RECEIVERS_V2_FLAG
from test_utils.constants import LEARNER_PATHWAY_UUID
from test_utils.factories import (
    EnterpriseCourseEnrollmentFactory,
    EnterpriseCustomerUserFactory,
    LearnerEnterprisePathwayMembershipFactory,
    LearnerPathwayProgressFactory,
    UserFactory,
)

LOGGER = 'learner_pathway_progress.signals'
HISTORY = LearnerPathwayProgress.history.model  # pylint: disable=no-member


@pytest.mark.django_db
class TestRetireLearnerPathwayProgress(TestCase):
    """
    Tests for the USER_RETIRE_LMS_CRITICAL receiver.
    """

    def setUp(self):
        super().setUp()
        self.user = UserFactory.create(email='retiring.learner@example.com')
        self.progress = LearnerPathwayProgressFactory.create(user=self.user)
        self.progress.save()  # a second history row for the same progress
        self.membership = LearnerEnterprisePathwayMembershipFactory.create(user=self.user)
        self.other_user = UserFactory.create()
        self.other_progress = LearnerPathwayProgressFactory.create(user=self.other_user)
        self.other_membership = LearnerEnterprisePathwayMembershipFactory.create(user=self.other_user)

    def _send_signal(self):
        handle_learner_retirement(
            sender=None,
            user=self.user,
            retired_username='retired__user_abc',
            retired_email='retired__user_abc@retired.invalid',
            original_email='retiring.learner@example.com',
            original_username='learner',
        )

    @override_waffle_flag(RETIREMENT_RECEIVERS_V2_FLAG, active=True)
    def test_deletes_progress_history_and_memberships(self):
        assert HISTORY.objects.filter(user_id=self.user.id).count() >= 2

        with LogCapture(LOGGER) as logs:
            self._send_signal()

        assert not LearnerPathwayProgress.objects.filter(user_id=self.user.id).exists()
        assert not HISTORY.objects.filter(user_id=self.user.id).exists()
        assert not LearnerEnterprisePathwayMembership.objects.filter(user_id=self.user.id).exists()
        message = logs.records[-1].getMessage()
        assert f'lms_user_id={self.user.id}' in message
        assert self.user.email not in message

    @override_waffle_flag(RETIREMENT_RECEIVERS_V2_FLAG, active=True)
    def test_leaves_other_learners_untouched(self):
        self._send_signal()

        assert LearnerPathwayProgress.objects.filter(pk=self.other_progress.pk).exists()
        assert HISTORY.objects.filter(id=self.other_progress.pk).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(pk=self.other_membership.pk).exists()

    @override_waffle_flag(RETIREMENT_RECEIVERS_V2_FLAG, active=False)
    def test_does_nothing_with_the_flag_off(self):
        history_count = HISTORY.objects.filter(user_id=self.user.id).count()
        entry = self._admin_log(self.membership)

        self._send_signal()

        assert LearnerPathwayProgress.objects.filter(pk=self.progress.pk).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(pk=self.membership.pk).exists()
        assert HISTORY.objects.filter(user_id=self.user.id).count() == history_count
        entry.refresh_from_db()
        assert entry.object_repr == str(self.membership)

    def test_idempotent(self):
        retire_learner_pathway_data(self.user.id)

        assert retire_learner_pathway_data(self.user.id) == {
            'pathway_progress': 0,
            'pathway_progress_history': 0,
            'pathway_memberships': 0,
            'admin_log_entries': 0,
        }

    def _admin_log(self, obj, action_flag=CHANGE):
        """
        Write a Django admin log entry for ``obj`` the way the admin does.
        """
        return LogEntry.objects.create(
            user=self.other_user,
            content_type=ContentType.objects.get_for_model(obj),
            object_id=str(obj.pk),
            object_repr=str(obj),
            action_flag=action_flag,
            change_message='[{"changed": {"fields": ["User"]}}]',
        )

    def test_redacts_admin_log_entries(self):
        membership_entry = self._admin_log(self.membership)
        progress_entry = self._admin_log(self.progress)
        # A progress row deleted in the admin earlier: only its history and the deletion log entry are left.
        old_progress = LearnerPathwayProgressFactory.create(user=self.user)
        old_progress_entry = self._admin_log(old_progress, action_flag=DELETION)
        old_progress.delete()
        # A membership deleted in the admin earlier: memberships keep no history, only the deletion log entry is left.
        old_membership = LearnerEnterprisePathwayMembershipFactory.create(user=self.user)
        old_membership_entry = self._admin_log(old_membership, action_flag=DELETION)
        old_membership.delete()
        other_entry = self._admin_log(self.other_membership)
        # A learner whose username starts with this learner's username is not matched.
        similar_user = UserFactory.create(username=f'{self.user.username}1')
        similar_entry = self._admin_log(LearnerEnterprisePathwayMembershipFactory.create(user=similar_user))
        assert self.user.username in membership_entry.object_repr

        counts = retire_learner_pathway_data(self.user.id, self.user.username)

        assert counts['admin_log_entries'] == 4
        for entry in (membership_entry, progress_entry, old_progress_entry, old_membership_entry):
            entry.refresh_from_db()
            assert entry.object_repr.startswith('Retired ')
            assert str(self.user) not in entry.object_repr
            assert entry.change_message == ''
        other_entry.refresh_from_db()
        assert other_entry.object_repr == str(self.other_membership)
        similar_entry.refresh_from_db()
        assert similar_entry.object_repr.startswith(f'User: {similar_user.username}, ')

    @override_waffle_flag(RETIREMENT_RECEIVERS_V2_FLAG, active=True)
    def test_receiver_matches_admin_log_by_the_learners_username(self):
        old_membership = LearnerEnterprisePathwayMembershipFactory.create(user=self.user)
        entry = self._admin_log(old_membership, action_flag=DELETION)
        old_membership.delete()

        self._send_signal()

        entry.refresh_from_db()
        assert entry.object_repr == 'Retired LearnerEnterprisePathwayMembership'


class TestRetirementReceiverWiring(TestCase):
    """
    The receiver only runs in the LMS through the plugin signals config, so check that config.
    """

    def test_receiver_is_registered_for_user_retire_lms_critical(self):
        receivers = LearnerPathwayProgressConfig.plugin_app[PluginSignals.CONFIG]['lms.djangoapp'][
            PluginSignals.RECEIVERS
        ]
        retirement = [
            receiver for receiver in receivers
            if receiver[PluginSignals.SIGNAL_PATH]
            == 'openedx.core.djangoapps.user_api.accounts.signals.USER_RETIRE_LMS_CRITICAL'
        ]

        assert len(retirement) == 1
        receiver_name = retirement[0][PluginSignals.RECEIVER_FUNC_NAME]
        assert getattr(signals, receiver_name) is handle_learner_retirement


@pytest.mark.django_db
class TestRetiredLearnersAreSkipped(TestCase):
    """
    Retirement keeps the user row and their enterprise enrollments, so pathway data must not be created again for them.
    """

    def setUp(self):
        super().setUp()
        self.course_id = 'course-v1:test-enterprise+test1+2029'
        self.retired_user = UserFactory.create()
        UserRetirementRequest.objects.create(user=self.retired_user)
        self.active_user = UserFactory.create()
        EnterpriseCourseEnrollmentFactory(
            enterprise_customer_user=EnterpriseCustomerUserFactory(user_id=self.retired_user.id),
            course_id=self.course_id,
        )
        EnterpriseCourseEnrollmentFactory(
            enterprise_customer_user=EnterpriseCustomerUserFactory(user_id=self.active_user.id),
            course_id=self.course_id,
        )

    def test_backfill_skips_retired_learners(self):
        back_fill_learner_pathway_membership_and_progress([{
            'pathway-uuid': LEARNER_PATHWAY_UUID,
            'pathway-course-runs': [self.course_id],
            'snapshot': {'uuid': LEARNER_PATHWAY_UUID, 'steps': []},
        }])

        assert not LearnerEnterprisePathwayMembership.objects.filter(user=self.retired_user).exists()
        assert not LearnerPathwayProgress.objects.filter(user=self.retired_user).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(user=self.active_user).exists()
        assert LearnerPathwayProgress.objects.filter(user=self.active_user).exists()


@pytest.mark.django_db
class TestProgressUpdateDuringRetirement(TestCase):
    """
    A progress update that loaded a row before retirement deleted it must not insert it again.
    """

    def setUp(self):
        super().setUp()
        self.user = UserFactory.create()
        self.progress = LearnerPathwayProgressFactory.create(user=self.user)
        self.other_user = UserFactory.create()
        self.other_progress = LearnerPathwayProgressFactory.create(user=self.other_user)

    def test_update_of_a_deleted_progress_does_not_insert_it_again(self):
        stale = LearnerPathwayProgress.objects.get(pk=self.progress.pk)
        retire_learner_pathway_data(self.user.id)

        with pytest.raises(DatabaseError), transaction.atomic():
            stale.update_pathway_progress()

        assert not LearnerPathwayProgress.objects.filter(user_id=self.user.id).exists()
        assert not HISTORY.objects.filter(user_id=self.user.id).exists()

    def test_updater_skips_progress_deleted_while_it_runs(self):
        load = utilities.exclude_retired_users
        other_history = HISTORY.objects.filter(user_id=self.other_user.id).count()

        def load_then_retire(queryset, user_id_field):
            rows = list(load(queryset, user_id_field))  # the updater has loaded the rows...
            retire_learner_pathway_data(self.user.id)  # ...then the learner is retired
            return rows

        with patch('learner_pathway_progress.utilities.exclude_retired_users', side_effect=load_then_retire), \
                LogCapture('learner_pathway_progress.utilities') as logs:
            update_existing_pathways_progress()

        assert not LearnerPathwayProgress.objects.filter(user_id=self.user.id).exists()
        assert not HISTORY.objects.filter(user_id=self.user.id).exists()
        assert HISTORY.objects.filter(user_id=self.other_user.id).count() == other_history + 1
        assert any(f'of user {self.user.id}: it was deleted while updating' in record.getMessage()
                   for record in logs.records)

    def test_updater_still_raises_other_database_errors(self):
        with patch.object(LearnerPathwayProgress, 'update_pathway_progress', side_effect=DatabaseError('boom')):
            with pytest.raises(DatabaseError, match='boom'):
                update_existing_pathways_progress()

    def test_updater_skips_retired_learners(self):
        UserRetirementRequest.objects.create(user=self.user)
        history = HISTORY.objects.filter(user_id=self.user.id).count()
        other_history = HISTORY.objects.filter(user_id=self.other_user.id).count()

        update_existing_pathways_progress()

        assert HISTORY.objects.filter(user_id=self.user.id).count() == history
        assert HISTORY.objects.filter(user_id=self.other_user.id).count() == other_history + 1
