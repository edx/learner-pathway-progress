Change Log
----------

..
   All enhancements and patches to learner_pathway_progress will be documented
   in this file.  It adheres to the structure of https://keepachangelog.com/ ,
   but in reStructuredText instead of Markdown (for ease of incorporation into
   Sphinx documentation and the PyPI description).

   This project adheres to Semantic Versioning (https://semver.org/).

.. There should always be an "Unreleased" section for changes pending release.

Unreleased
~~~~~~~~~~

[2.3.0] - 2026-12-07
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added the ``retire_pathway_data_backlog`` management command, which deletes the pathway data of learners whose
  retirement finished before the ``USER_RETIRE_LMS_CRITICAL`` receiver was turned on (ENT-12476). Learners still in
  the cooling-off period are left alone. Dry run unless ``--commit`` is passed.

[2.2.0] - 2026-11-30
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added a ``USER_RETIRE_LMS_CRITICAL`` receiver that deletes a retired learner's pathway progress, its history and
  their pathway memberships (ENT-12476), and blanks the Django admin log entries for those rows (including those of
  memberships deleted earlier, matched by the learner's username). It is behind the
  ``enterprise.retirement_receivers_v2`` waffle flag, the kill switch shared with edx-enterprise's learner retirement
  receivers.
* Retired learners are skipped when pathway data is created or updated (the enrollment receiver, grade updates, the
  ``update_all_pathways_progress`` backfill and ``update_existing_pathways_progress``), so retirement's deletes are
  not undone. Updating a progress row is now an UPDATE only, so a row deleted while an update runs is not inserted
  again.
* Pathway logs record the user id instead of the learner's email.
* PII annotations now mark the progress, history and membership tables as holding a learner id.

[2.1.0] - 2026-10-12
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added support for Python 3.11 and Django 4.2 so the package can be installed in edxapp (LMS).
* Supported: Python 3.11, 3.12; Django 4.2, 5.2.
* Requirements are now compiled with Python 3.11 and Django 4.2 (the oldest supported versions).

[2.0.0] - 2026-09-28
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Breaking change: Dropped support for Python 3.8 and Django 3.2/4.0.
* Added support for Python 3.12 and Django 5.2 (LTS).
* Regenerated pinned requirements files for the new Python/Django baseline.

[1.4.0]- 2024-11-06
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Deprecated edx-sphinx-theme and replaced it with sphinx-book-theme

[1.3.4]- 2023-06-16
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added management command to update existing LearnerPathwayProgress table.

[1.3.3]- 2022-10-07
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added a data migration to delete data for LearnerEnterprisePathwayMembership and LearnerPathwayProgress table.

[1.3.2]- 2022-09-07
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added enterprise with learner pathway membership.

[1.3.1]- 2022-09-01
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Removed default attribute from `LearnerPathwayProgress.learner_pathway_uuid` field. This field must be provided at the time of instance creation.

[1.3.0]- 2022-08-11
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added endpoint for LearnerPathwayProgress model.

[1.2.3]- 2022-07-14
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Update the pathway progress type.

[1.2.2]- 2022-07-05
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Added waffle flag on the top of signals code.

[1.2.1]- 2022-06-20
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Update signal to accept CourseLocator as course_key.

[1.2.0]- 2022-06-10
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Add management command and signal to update learner pathway progress and membership.

[1.1.0] - 2022-06-02
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Added
_____

* entry point for app
* app_label in model

Changed
_______

* Plugin app configuration


[1.0.1] - 2022-06-01
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Fixed
_____

* Version in __init__.py

Changed
_______

* name of package in setup.py file


[1.0.0] - 2022-06-01
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Added
_____

* Basic skeleton of the app.
* LearnerPathwayMembership model.

Changed
_______

* main branch from `main` to `master`
