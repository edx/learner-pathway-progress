"""
Tests for the ``retire_pathway_data_backlog`` management command.
"""
from unittest import TestCase
from unittest.mock import patch

import ddt
import pytest
from django.core.management import CommandError, call_command
from openedx.core.djangoapps.user_api.models import RetirementState, UserRetirementRequest, UserRetirementStatus
from testfixtures import LogCapture

from learner_pathway_progress.models import LearnerEnterprisePathwayMembership, LearnerPathwayProgress
from test_utils.factories import LearnerEnterprisePathwayMembershipFactory, LearnerPathwayProgressFactory, UserFactory

COMMAND = 'retire_pathway_data_backlog'
LOGGER = 'learner_pathway_progress.management.commands.retire_pathway_data_backlog'
HISTORY = LearnerPathwayProgress.history.model  # pylint: disable=no-member


@ddt.ddt
@pytest.mark.django_db
class TestRetirePathwayDataBacklog(TestCase):
    """
    Tests for the ``retire_pathway_data_backlog`` command.
    """

    def setUp(self):
        super().setUp()
        # Retired learner with progress (two history rows) and a membership.
        self.retired = UserFactory.create()
        UserRetirementRequest.objects.create(user=self.retired)
        LearnerPathwayProgressFactory.create(user=self.retired).save()
        LearnerEnterprisePathwayMembershipFactory.create(user=self.retired)
        # Retired learner with only a membership.
        self.retired_membership_only = UserFactory.create()
        UserRetirementRequest.objects.create(user=self.retired_membership_only)
        LearnerEnterprisePathwayMembershipFactory.create(user=self.retired_membership_only)
        # Retired learner whose retirement is complete but not cleaned up yet: its status row is still there.
        self.retired_complete = UserFactory.create()
        self._request_retirement(self.retired_complete, 'COMPLETE')
        LearnerEnterprisePathwayMembershipFactory.create(user=self.retired_complete)
        # Learners whose retirement has not finished: two in the cooling-off period (can cancel), one errored. The
        # counts differ, so counting the wrong state shows in the log.
        self.cooling_off = UserFactory.create()
        self._request_retirement(self.cooling_off, 'PENDING')
        LearnerPathwayProgressFactory.create(user=self.cooling_off)
        LearnerEnterprisePathwayMembershipFactory.create(user=self.cooling_off)
        self.cooling_off_membership_only = UserFactory.create()
        self._request_retirement(self.cooling_off_membership_only, 'PENDING')
        LearnerEnterprisePathwayMembershipFactory.create(user=self.cooling_off_membership_only)
        self.errored = UserFactory.create()
        self._request_retirement(self.errored, 'ERRORED')
        LearnerEnterprisePathwayMembershipFactory.create(user=self.errored)
        # Retired learner with no pathway data, and an active learner with data.
        UserRetirementRequest.objects.create(user=UserFactory.create())
        self.active = UserFactory.create()
        LearnerPathwayProgressFactory.create(user=self.active)
        LearnerEnterprisePathwayMembershipFactory.create(user=self.active)

    @staticmethod
    def _request_retirement(user, state_name):
        UserRetirementRequest.objects.create(user=user)
        state, _ = RetirementState.objects.get_or_create(state_name=state_name)
        UserRetirementStatus.objects.create(user=user, current_state=state)

    def _has_data(self, user):
        return any(model.objects.filter(user_id=user.id).exists()
                   for model in (LearnerPathwayProgress, HISTORY, LearnerEnterprisePathwayMembership))

    def test_dry_run_by_default(self):
        with LogCapture(LOGGER) as logs:
            call_command(COMMAND)

        assert self._has_data(self.retired)
        assert self._has_data(self.retired_membership_only)
        logs.check((
            LOGGER, 'INFO',
            '[Retire Pathway Data Backlog] Dry run: would remove the pathway data of 3 retired learners: '
            "{'pathway_progress': 1, 'pathway_progress_history': 2, 'pathway_memberships': 3}; "
            'skipped 2 learners with pathway data in the retirement cooling-off period (handled by the receiver) and 1 '
            'with another unfinished retirement (if above 0, run again once those retirements finish)',
        ))

    def test_commit_removes_only_retired_learners_data(self):
        with LogCapture(LOGGER) as logs:
            call_command(COMMAND, '--commit', '--sleep', '0')

        assert not self._has_data(self.retired)
        assert not self._has_data(self.retired_membership_only)
        assert not self._has_data(self.retired_complete)
        # A learner in the cooling-off period can still cancel, so their data is kept, as is an errored one's.
        assert LearnerPathwayProgress.objects.filter(user_id=self.cooling_off.id).exists()
        assert HISTORY.objects.filter(user_id=self.cooling_off.id).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(user_id=self.cooling_off.id).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(user_id=self.cooling_off_membership_only.id).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(user_id=self.errored.id).exists()
        assert LearnerPathwayProgress.objects.filter(user_id=self.active.id).exists()
        assert HISTORY.objects.filter(user_id=self.active.id).exists()
        assert LearnerEnterprisePathwayMembership.objects.filter(user_id=self.active.id).exists()
        message = logs.records[-1].getMessage()
        assert message.startswith('[Retire Pathway Data Backlog] Removed the pathway data of 3 retired learners: ')
        assert "'pathway_progress': 1" in message
        assert "'pathway_memberships': 3" in message
        assert '; skipped 2 learners with pathway data in the retirement cooling-off period' in message
        assert 'and 1 with another unfinished retirement' in message

    def test_removes_a_retired_learner_with_only_history_left(self):
        # Their progress row was deleted earlier (for example in the admin), so only its history rows remain.
        user = UserFactory.create()
        UserRetirementRequest.objects.create(user=user)
        LearnerPathwayProgressFactory.create(user=user).delete()
        assert HISTORY.objects.filter(user_id=user.id).exists()
        assert not LearnerPathwayProgress.objects.filter(user_id=user.id).exists()

        call_command(COMMAND, '--commit', '--sleep', '0')

        assert not self._has_data(user)

    def test_second_run_finds_nothing(self):
        call_command(COMMAND, '--commit', '--sleep', '0')

        with LogCapture(LOGGER) as logs:
            call_command(COMMAND, '--commit', '--sleep', '0')

        assert 'pathway data of 0 retired learners: {}; skipped 2 learners' in logs.records[-1].getMessage()

    @patch('learner_pathway_progress.management.commands.retire_pathway_data_backlog.time.sleep')
    def test_sleeps_between_batches(self, mock_sleep):
        call_command(COMMAND, '--commit', '--batch-size', '1', '--sleep', '2')

        assert not self._has_data(self.retired)
        assert not self._has_data(self.retired_membership_only)
        assert mock_sleep.call_count == 2  # three learners in batches of one
        mock_sleep.assert_called_with(2.0)

    @ddt.data(
        (['--batch-size', '0'], '--batch-size must be at least 1.'),
        (['--sleep', '-1'], '--sleep must be a finite number of seconds, 0 or more.'),
        (['--sleep', 'nan'], '--sleep must be a finite number of seconds, 0 or more.'),
        (['--sleep', 'inf'], '--sleep must be a finite number of seconds, 0 or more.'),
    )
    @ddt.unpack
    def test_rejects_invalid_options_before_removing_anything(self, args, message):
        with pytest.raises(CommandError, match=message):
            call_command(COMMAND, '--commit', *args)

        assert self._has_data(self.retired)
