from src.core.security import SecurityUtils


class TestSecurityUtils:
    def test_hash_is_deterministic(self):
        content = "Hello, world!"
        assert SecurityUtils.compute_content_hash(content) == SecurityUtils.compute_content_hash(content)

    def test_hash_differs_for_different_content(self):
        assert SecurityUtils.compute_content_hash("foo") != SecurityUtils.compute_content_hash("bar")

    def test_hash_is_64_char_hex(self):
        result = SecurityUtils.compute_content_hash("test content")
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)

    def test_hash_encodes_as_utf8(self):
        # Non-ASCII characters should not raise
        result = SecurityUtils.compute_content_hash("こんにちは")
        assert len(result) == 64