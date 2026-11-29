1. 1. Replace approval patch hashes with SHA-256 metadata.
2. 2. Remove MD5 from review receipts while retaining SHA-256 and byte-count checks.
3. 3. Replace the patch audit digest with an explicit SHA-256 field.
4. 4. Remove old constants, aliases, imports, and fixtures.
5. 5. Add tamper and rejection tests, then run validation.