"""Adapt the standalone check CLI to Hammer's JSON output contract."""

import argparse
import json
import os
import subprocess
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tasks_ai.cli_io import NextStepArgumentParser, configure_sigpipe
from tasks_ai.help_text import agent_epilog
from tasks_ai.validator import format_check_results

COMMAND_HELP = {
    "lint": "Run linter (exit 0 = pass, 1 = fail)",
    "test": "Run test suite (exit 0 = pass, 1 = fail)",
    "typecheck": "Run type checker (exit 0 = pass, 1 = fail)",
    "format": "Run formatter check (exit 0 = pass, 1 = fail)",
    "debug": "Check for debug messages (exit 0 = pass, 1 = fail)",
    "all": "Run every check (exit 0 = pass, 1 = fail)",
}
CHECK_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "check.py"
)


def build_parser():
    parser = NextStepArgumentParser(
        prog="check",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=agent_epilog("check"),
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--fix", action="store_true", help="Apply fixes where possible."
    )
    common.add_argument(
        "--dev", action="store_true", help="Use /tmp/.tasks for config."
    )
    common.add_argument(
        "-j",
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="JSON output.",
    )
    parser.add_argument(
        "-j",
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="JSON output.",
    )
    sub = parser.add_subparsers(dest="command", metavar="command")
    for name, help_text in COMMAND_HELP.items():
        sub.add_parser(
            name,
            parents=[common],
            help=help_text,
            description=f"check {name} - {help_text}",
        )
    return parser


def error_result(message):
    return {
        "success": False,
        "status": "next_step",
        "tool": "validation",
        "stdout": message,
        "stderr": "",
        "exit_code": 1,
    }


def main():
    configure_sigpipe()
    parser = build_parser()
    args = parser.parse_args()
    args.json = getattr(args, "json", False)

    if not args.command:
        parser.print_help()
        return 1

    command = [sys.executable, CHECK_SCRIPT, args.command]
    if args.fix:
        command.append("--fix")
    if args.dev:
        command.append("--dev")
    command.append("--json")
    result = subprocess.run(command, capture_output=True, text=True, check=False)

    results = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            results.append(payload)
    if not results:
        message = result.stderr.strip() or result.stdout.strip() or "Check failed"
        results = [error_result(message)]

    success = result.returncode == 0 and all(item["success"] for item in results)
    if args.json:
        print(json.dumps({"success": success, "results": results}))
    else:
        print(format_check_results(results))
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
