from ..config import ConfigEditError, get_config_value, load_config, set_config_values
from ..constants import ALLOWED_CONFIG_KEYS


def run(cli, action=None, key=None, value=None, save=False):
    """Execution logic for 'tasks config'."""
    try:
        if action == "detect":
            detected = cli._detect_tools()
            if not detected:
                if not cli.as_json:
                    cli.log("No tools detected in project root.")
                cli.finish({})
                return
            if save:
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
                set_config_values(cli.tasks_path, updates)
                if not cli.as_json:
                    cli.log("Configuration saved.")
                if cli.as_json:
                    cli.finish({"detected": detected, "saved": True})
                else:
                    cli.finish({})
                return
            if not cli.as_json:
                cli.log("Detected tools:")
                for name, detected_value in detected.items():
                    cli.log(f"  {name}: {detected_value}")
                cli.log("")
                cli.log("Would you like to save this configuration?")
                cli.log(
                    "Run: tasks config set repo.lint "
                    + detected.get("lint", "<tool>")
                )
                cli.log(
                    "      tasks config set repo.type_check "
                    + detected.get("type_check", "<tool>")
                )
                cli.log(
                    "      tasks config set repo.test "
                    + detected.get("test", "<tool>")
                )
                cli.log(
                    "      tasks config set repo.format " + "<path to format tool>"
                )
            cli.finish({"detected": detected})
            return

        cfg = load_config(cli.tasks_path)
        if action == "list":
            cli.finish(cfg)
        elif action == "get":
            if not key:
                cli.error("MISSING_CONFIG_KEY")
            configured = get_config_value(cli.tasks_path, key)
            if cli.as_json:
                cli.finish({"key": key, "value": configured})
            else:
                print(configured if configured is not None else "")
        elif action == "set":
            if not key or value is None:
                cli.error("MISSING_CONFIG_KEY_OR_VALUE")
            if key not in ALLOWED_CONFIG_KEYS:
                cli.error(
                    "INVALID_CONFIG_KEY",
                    key=key,
                    allowed_keys=", ".join(sorted(ALLOWED_CONFIG_KEYS)),
                )
            set_config_values(cli.tasks_path, {key: value})
            if cli.as_json:
                cli.finish({"key": key, "value": value})
            else:
                print(f"Set {key} = {value}")
        else:
            cli.finish(cfg)
    except ConfigEditError as exc:
        cli.error(exc.code, detail=exc.detail)
