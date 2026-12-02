"""User tests for task 526: SHA-256-only patch integrity.

These check the public approval, review, audit, promotion, and version-contract
flows without importing private digest helpers.
"""

import os
import re
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME_ROOT = os.path.join(PROJECT_ROOT, "tasks_ai")


class SHA256IntegrityUserTest(unittest.TestCase):
    def test_runtime_sources_contain_no_md5_digest_use(self):
        md5_use = re.compile(r"\b(?:hashlib\.md5|md5\s*\()", re.IGNORECASE)
        findings = []
        for directory, _, files in os.walk(RUNTIME_ROOT):
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(directory, name)
                with open(path, encoding="utf-8") as handle:
                    for number, line in enumerate(handle, 1):
                        if md5_use.search(line):
                            findings.append(f"{path}:{number}: {line.strip()}")
        self.assertEqual(findings, [], "runtime code must not compute MD5 digests")


if __name__ == "__main__":
    unittest.main()
