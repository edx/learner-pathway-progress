"""This module contains various configuration settings via waffle switches for the pathway progress app."""
from edx_toggles.toggles import WaffleFlag, WaffleSwitch

# The switch and namespace names variables are preserved for backward compatibility
WAFFLE_NAMESPACE = "learner_pathway_progress"
ENABLE_PATHWAY_PROGRESS_UPDATE = "enable_pathway_progress_update"  # pylint: disable=annotation-missing-token
# .. toggle_name: learner_pathway_progress.enable_pathway_progress_update
# .. toggle_implementation: WaffleSwitch
# .. toggle_default: False
# .. toggle_description: Indicates whether to update learner pathway progress when course grade is changed.
# .. toggle_use_cases: open_edx
ENABLE_PATHWAY_PROGRESS_UPDATE_SWITCH = WaffleSwitch(
    f"{WAFFLE_NAMESPACE}.{ENABLE_PATHWAY_PROGRESS_UPDATE}",
    module_name=__name__,
)

# .. toggle_name: enterprise.retirement_receivers_v2
# .. toggle_implementation: WaffleFlag
# .. toggle_default: False
# .. toggle_description: When on, learner retirement (USER_RETIRE_LMS_CRITICAL) deletes the learner's pathway progress,
#   its history and their pathway memberships. This is the same flag edx-enterprise defines as the kill switch for the
#   enterprise learner retirement changes, so one flag turns all of them on or off.
# .. toggle_use_cases: temporary
# .. toggle_creation_date: 2026-11-30
# .. toggle_target_removal_date: 2027-03-01
RETIREMENT_RECEIVERS_V2_FLAG = WaffleFlag(
    "enterprise.retirement_receivers_v2",
    module_name=__name__,
)
