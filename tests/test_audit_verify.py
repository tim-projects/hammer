import hashlib
import json
import os

from tasks_ai.audit import generate_audit, verify_audit


def test_sha256_hashing_consistency(tmp_path):
    """Test that hashing files produces consistent SHA-256 hashes."""
    test_file = tmp_path / "test.txt"
    content = b"test content"
    test_file.write_bytes(content)
    expected_hash = hashlib.sha256(content).hexdigest()
    with open(test_file, "rb") as f:
        actual_hash = hashlib.sha256(f.read()).hexdigest()
    assert actual_hash == expected_hash


def test_generate_and_verify_audit(tmp_path):
    """Test full audit generation and verification cycle."""
    task_path = tmp_path / "task"
    os.makedirs(task_path)
    patches_dir = task_path / "patches"
    os.makedirs(patches_dir)
    patch_file = patches_dir / "test.patch"
    audit_file = task_path / "test.audit"
    patch_content = b"diff --git a/file b/file"
    patch_file.write_bytes(patch_content)
    generate_audit("192", str(task_path), str(patches_dir), str(audit_file))
    assert audit_file.exists()
    with open(audit_file) as handle:
        audit = json.load(handle)
    assert "patch_sha256" in audit
    assert "patch_hash" not in audit
    assert len(audit["patch_sha256"]) == 64
    assert verify_audit(str(task_path), str(patches_dir), str(audit_file))
    with open(patch_file, "wb") as f:
        f.write(b"tampered content")
    assert not verify_audit(str(task_path), str(patches_dir), str(audit_file))
