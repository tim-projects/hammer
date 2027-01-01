"""Single source of truth for the vNext version contract.

APP_VERSION is what `tasks --version` reports. STORE_VERSION and
RECORD_VERSION are the on-disk formats: `store_version` in the store's
config.yaml and `Rv` in each task record's metadata. A store or record
lacking the current version is rejected before any mutation. Upgrading is a
manual operator action, so this module deliberately provides no migration
path.
"""

from .config import set_config_values
from .constants import load_config

APP_VERSION = "1.0.0"
STORE_VERSION = 1
RECORD_VERSION = 2
STORE_VERSION_KEY = "store_version"
RECORD_VERSION_KEY = "Rv"


def _as_version(value):
    text = str(value)
    return int(text) if text.isdigit() else None


def store_version(tasks_path):
    """Version stamped in the store's config.yaml, or None when absent."""
    cfg = load_config(tasks_path)
    if not isinstance(cfg, dict):
        return None
    return _as_version(cfg.get(STORE_VERSION_KEY))


def record_version(metadata):
    """Version stamped in a task record's metadata, or None when absent."""
    if not isinstance(metadata, dict):
        return None
    return _as_version(metadata.get(RECORD_VERSION_KEY))


def found_label(found):
    """Render a missing version distinctly from an older one."""
    return "missing" if found is None else str(found)


def write_store_version(tasks_path):
    """Stamp the store with the current version; True when it wrote."""
    if store_version(tasks_path) == STORE_VERSION:
        return False
    return set_config_values(tasks_path, {STORE_VERSION_KEY: STORE_VERSION})
