"""Entry point for the nltosqlandback extension backend.

Superset auto-discovers this module and imports it on startup. Importing
the API class below triggers the ``@api`` decorator, which registers the
extension's REST endpoints with Superset. It also logs the settings in effect
(see ``settings_report``) and starts the scheduled read of every database, when a system user is
configured (see ``system_reads``).
"""

import logging

from . import settings, settings_report, system_reads
from .api import NlToSqlAndBackAPI  # noqa: F401

logger = logging.getLogger(__name__)
logger.info("AI Assistant backend loaded: %s", settings_report.summary())
try:
    _differing = settings.differing()
except Exception:  # noqa: BLE001 - start-up goes on; the summary already says what it couldn't read
    _differing = []
if _differing:
    logger.warning("These settings are in both the environment and Superset's config, with different "
                   "values; the environment's are used: %s", ", ".join(_differing))
system_reads.start_timer()
