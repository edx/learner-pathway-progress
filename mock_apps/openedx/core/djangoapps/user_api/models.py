"""
Mock of edx-platform's user_api models used by learner_pathway_progress.
"""
from django.conf import settings
from django.db import models


class UserRetirementRequest(models.Model):
    """
    Records that a user asked to be retired. edx-platform keeps these rows after the retirement completes.

    .. no_pii:
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'user_api'


class RetirementState(models.Model):
    """
    A step of the retirement pipeline, e.g. ``PENDING`` or ``COMPLETE``.

    .. no_pii:
    """

    state_name = models.CharField(max_length=30, unique=True)

    class Meta:
        app_label = 'user_api'


class UserRetirementStatus(models.Model):
    """
    Where a user's retirement is. edx-platform deletes these rows once the retirement completes and is cleaned up.

    .. no_pii:
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    current_state = models.ForeignKey(RetirementState, on_delete=models.CASCADE)

    class Meta:
        app_label = 'user_api'
