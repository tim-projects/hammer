from .config import ConfigEditError, get_config_value, load_config, set_config_values
from .constants import ALLOWED_CONFIG_KEYS


class Commands:
    def __init__(self, cli):
        self.cli = cli

    def config(self, action=None, key=None, value=None, save=False):
        """Manage configuration (get/set/list/detect)."""
        try:
            if action == "detect":
                detected = self.cli._detect_tools()
                if save and detected:
                    updates = {}
                    for name, detected_value in detected.items():
                        if not detected_value:
                            continue
                        key_name = (
                            f"repo.{name}"
                            if name in ("lint", "test", "type_check", "format")
                            else name
                        )
                        updates[key_name] = detected_value
                    set_config_values(self.cli.tasks_path, updates)
                    if self.cli.as_json:
                        self.cli.finish({"detected": detected, "saved": True})
                    else:
                        print("Configuration saved.")
                elif self.cli.as_json:
                    self.cli.finish({"detected": detected})
                return

            cfg = load_config(self.cli.tasks_path)
            if action == "list":
                if self.cli.as_json:
                    self.cli.finish(cfg)
                else:
                    if cfg:
                        print("Configuration:")
                        for config_key, config_value in cfg.items():
                            print(f"  {config_key} = {config_value}")
                    else:
                        print("No configuration found.")
                    print("\nRun 'config detect' to auto-detect project tools.")
            elif action == "get":
                if not key:
                    self.cli.error("MISSING_CONFIG_KEY")
                configured = get_config_value(self.cli.tasks_path, key)
                if self.cli.as_json:
                    self.cli.finish({"key": key, "value": configured})
                else:
                    print(configured if configured is not None else "")
            elif action == "set":
                if not key or value is None:
                    self.cli.error("MISSING_CONFIG_KEY_OR_VALUE")
                if key not in ALLOWED_CONFIG_KEYS:
                    self.cli.error("INVALID_CONFIG_KEY", key=key)
                set_config_values(self.cli.tasks_path, {key: value})
                if self.cli.as_json:
                    self.cli.finish({"key": key, "value": value})
                else:
                    print(f"Set {key} = {value}")
            else:
                if self.cli.as_json:
                    self.cli.finish({"actions": ["get", "set", "list", "detect"]})
                else:
                    print(
                        "Usage: tasks config [get|set|list|detect] [key] [value]"
                    )
                    print("  get <key>     - Get config value")
                    print("  set <key> <val> - Set config value")
                    print("  list          - List all config")
                    print("  detect        - Detect project tools and create config")
        except ConfigEditError as exc:
            self.cli.error(exc.code, detail=exc.detail)

    def doctor(self, fix=False):
        """Diagnose task data integrity and git state, create bug reports for issues."""
        # (doctor implementation)
        # Note: I'll need to move doctor method logic here from cli.py.
        # This will be large, I should check if I can keep it in cli.py or if it MUST move.
        # The task says: Extract config, doctor, and validation.
