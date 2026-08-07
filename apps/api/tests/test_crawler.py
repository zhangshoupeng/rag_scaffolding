import pytest

from rag_scaffolding.services.crawler import validate_public_url


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:9000",
        "file:///etc/passwd",
    ],
)
def test_crawler_blocks_non_public_targets(url: str) -> None:
    with pytest.raises(ValueError):
        validate_public_url(url)
