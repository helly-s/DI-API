import datetime

import pytest


VALID_PAYLOAD = {
    "user_id": "user_abc",
    "title": "Integration Test Doc",
    "content": "This is some test content for the document insights API.",
}


class TestSubmitDocument:
    async def test_returns_201_with_document_id(self, test_client):
        response = await test_client.post("/api/v1/documents", json=VALID_PAYLOAD)
        assert response.status_code == 201
        data = response.json()
        assert "document_id" in data
        assert data["status"] == "queued"
        assert data["cached"] is False

    async def test_returns_location_header(self, test_client):
        response = await test_client.post("/api/v1/documents", json=VALID_PAYLOAD)
        assert "location" in response.headers
        assert response.headers["location"].startswith("/api/v1/documents/")

    async def test_returns_422_on_missing_field(self, test_client):
        response = await test_client.post("/api/v1/documents", json={"user_id": "u1", "title": "T"})
        assert response.status_code == 422

    async def test_returns_422_on_content_too_short(self, test_client):
        payload = {**VALID_PAYLOAD, "content": "short"}
        response = await test_client.post("/api/v1/documents", json=payload)
        assert response.status_code == 422

    async def test_returns_422_on_invalid_user_id_chars(self, test_client):
        payload = {**VALID_PAYLOAD, "user_id": "user with spaces"}
        response = await test_client.post("/api/v1/documents", json=payload)
        assert response.status_code == 422

    async def test_returns_429_when_rate_limit_exceeded(self, test_client):
        user_id = "rate_limit_user"
        for i in range(3):
            resp = await test_client.post("/api/v1/documents", json={
                "user_id": user_id,
                "title": f"Doc {i}",
                "content": f"Unique rate-limit test content number {i} for this submission.",
            })
            assert resp.status_code == 201
        response = await test_client.post("/api/v1/documents", json={
            "user_id": user_id,
            "title": "Doc 3",
            "content": "A fourth distinct content that should exceed the per-user rate limit.",
        })
        assert response.status_code == 429
        assert response.json()["error_code"] == "RATE_LIMIT_EXCEEDED"

    async def test_returns_cached_on_duplicate_content(self, test_client, mock_redis):
        from src.config.settings import Settings
        from src.core.security import SecurityUtils
        from src.services.cache_service import CacheService

        settings = Settings(
            MONGODB_URI="mongodb://localhost:27017",
            REDIS_URL="redis://localhost:6379/0",
        )
        content_hash = SecurityUtils.compute_content_hash(VALID_PAYLOAD["content"])
        CacheService(mock_redis, settings).set_cached_summary(
            content_hash, "Cached summary text", word_count=10
        )

        response = await test_client.post("/api/v1/documents", json=VALID_PAYLOAD)
        assert response.status_code == 201
        data = response.json()
        assert data["cached"] is True
        assert data["status"] == "completed"

    async def test_degraded_mode_still_accepts_documents(self, test_client_no_redis):
        response = await test_client_no_redis.post("/api/v1/documents", json=VALID_PAYLOAD)
        assert response.status_code == 201

    async def test_rate_limit_enforced_via_mongodb_when_redis_unavailable(self, test_client_no_redis):
        user_id = "no_redis_rate_limit_user"
        for i in range(3):
            resp = await test_client_no_redis.post("/api/v1/documents", json={
                "user_id": user_id,
                "title": f"Doc {i}",
                "content": f"Unique content for no-redis rate limit test document number {i}.",
            })
            assert resp.status_code == 201

        response = await test_client_no_redis.post("/api/v1/documents", json={
            "user_id": user_id,
            "title": "Doc 3",
            "content": "A fourth distinct document that should be rejected by the MongoDB fallback limit.",
        })
        assert response.status_code == 429
        assert response.json()["error_code"] == "RATE_LIMIT_EXCEEDED"

    async def test_returns_existing_document_id_on_sequential_duplicate_content(self, test_client):
        user_id = "dedup_user"
        payload = {**VALID_PAYLOAD, "user_id": user_id}

        first = await test_client.post("/api/v1/documents", json=payload)
        assert first.status_code == 201
        first_id = first.json()["document_id"]

        second = await test_client.post("/api/v1/documents", json=payload)
        assert second.status_code == 201
        data = second.json()
        assert data["document_id"] == first_id
        assert data["cached"] is False

    async def test_returns_422_for_whitespace_only_content(self, test_client):
        payload = {**VALID_PAYLOAD, "content": "          "}
        response = await test_client.post("/api/v1/documents", json=payload)
        assert response.status_code == 422

    async def test_different_user_same_content_gets_own_document(self, test_client):
        content = "Identical content submitted by two different users for cross-user dedup test."

        resp_a = await test_client.post("/api/v1/documents", json={
            "user_id": "dedup_user_a",
            "title": "Doc A",
            "content": content,
        })
        assert resp_a.status_code == 201
        doc_id_a = resp_a.json()["document_id"]

        resp_b = await test_client.post("/api/v1/documents", json={
            "user_id": "dedup_user_b",
            "title": "Doc B",
            "content": content,
        })
        assert resp_b.status_code == 201
        doc_id_b = resp_b.json()["document_id"]

        assert doc_id_a != doc_id_b

        get_a = await test_client.get(f"/api/v1/documents/{doc_id_a}")
        get_b = await test_client.get(f"/api/v1/documents/{doc_id_b}")
        assert get_a.json()["user_id"] == "dedup_user_a"
        assert get_b.json()["user_id"] == "dedup_user_b"
        assert get_a.json()["status"] == "queued"
        assert get_b.json()["status"] == "queued"

    async def test_same_user_same_content_returns_existing_document(self, test_client):
        content = "Same user sequential re-submission test content for deduplication check."
        user_id = "dedup_same_user"

        first = await test_client.post("/api/v1/documents", json={
            "user_id": user_id, "title": "First", "content": content,
        })
        assert first.status_code == 201
        first_id = first.json()["document_id"]

        second = await test_client.post("/api/v1/documents", json={
            "user_id": user_id, "title": "Second", "content": content,
        })
        assert second.status_code == 201
        assert second.json()["document_id"] == first_id


class TestGetDocument:
    async def test_returns_200_for_queued_document(self, test_client):
        submit_resp = await test_client.post("/api/v1/documents", json=VALID_PAYLOAD)
        document_id = submit_resp.json()["document_id"]

        response = await test_client.get(f"/api/v1/documents/{document_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["document_id"] == document_id
        assert data["status"] == "queued"

    async def test_returns_404_for_unknown_id(self, test_client):
        response = await test_client.get("/api/v1/documents/000000000000000000000001")
        assert response.status_code == 404
        assert response.json()["error_code"] == "DOCUMENT_NOT_FOUND"

    async def test_returns_422_for_invalid_id_format(self, test_client):
        response = await test_client.get("/api/v1/documents/not-a-valid-id")
        assert response.status_code == 422

    async def test_returns_200_for_completed_document_with_summary(self, test_client, mock_db):
        now = datetime.datetime.now(datetime.timezone.utc)
        doc_id = mock_db["documents"].insert_one({
            "user_id": "user_abc",
            "title": "Completed Doc",
            "content": "Some processed content here.",
            "content_hash": "completehash001",
            "status": "completed",
            "summary": "This is the AI-generated summary.",
            "word_count": 4,
            "retry_count": 0,
            "error_message": None,
            "created_at": now,
            "updated_at": now,
            "processing_started_at": now,
            "completed_at": now,
        }).inserted_id

        response = await test_client.get(f"/api/v1/documents/{doc_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert data["summary"] == "This is the AI-generated summary."
        assert data["completed_at"] is not None

    async def test_returns_200_for_failed_document_with_error(self, test_client, mock_db):
        now = datetime.datetime.now(datetime.timezone.utc)
        doc_id = mock_db["documents"].insert_one({
            "user_id": "user_abc",
            "title": "Failed Doc",
            "content": "Some content that failed processing.",
            "content_hash": "failedhash001",
            "status": "failed",
            "summary": None,
            "word_count": 5,
            "retry_count": 3,
            "error_message": "Simulated random processing failure",
            "created_at": now,
            "updated_at": now,
            "processing_started_at": now,
            "completed_at": now,
        }).inserted_id

        response = await test_client.get(f"/api/v1/documents/{doc_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "failed"
        assert data["summary"] is None
        assert data["error_message"] == "Simulated random processing failure"
        assert data["retry_count"] == 3


class TestListUserDocuments:
    async def test_returns_200_with_empty_list_for_unknown_user(self, test_client):
        response = await test_client.get("/api/v1/users/unknown_user/documents")
        assert response.status_code == 200
        data = response.json()
        assert data["documents"] == []
        assert data["total"] == 0

    async def test_returns_submitted_documents(self, test_client):
        user_id = "list_test_user"
        payload = {**VALID_PAYLOAD, "user_id": user_id}
        await test_client.post("/api/v1/documents", json=payload)

        response = await test_client.get(f"/api/v1/users/{user_id}/documents")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert len(data["documents"]) == 1

    async def test_pagination_defaults(self, test_client):
        response = await test_client.get("/api/v1/users/anyone/documents")
        data = response.json()
        assert data["page"] == 1
        assert data["page_size"] == 10

    async def test_status_filter(self, test_client):
        user_id = "filter_test_user"
        payload = {**VALID_PAYLOAD, "user_id": user_id}
        await test_client.post("/api/v1/documents", json=payload)

        response = await test_client.get(
            f"/api/v1/users/{user_id}/documents?status=completed"
        )
        assert response.status_code == 200
        assert response.json()["total"] == 0

    async def test_status_filter_returns_queued_documents(self, test_client):
        user_id = "queued_filter_user"
        payload = {**VALID_PAYLOAD, "user_id": user_id}
        await test_client.post("/api/v1/documents", json=payload)

        response = await test_client.get(f"/api/v1/users/{user_id}/documents?status=queued")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 1
        assert data["documents"][0]["status"] == "queued"

    async def test_page_parameter_returns_correct_subset(self, test_client):
        user_id = "pagination_user"
        for i in range(3):
            await test_client.post("/api/v1/documents", json={
                "user_id": user_id,
                "title": f"Doc {i}",
                "content": f"Unique pagination test content for document number {i}.",
            })

        resp1 = await test_client.get(f"/api/v1/users/{user_id}/documents?page=1&page_size=2")
        data1 = resp1.json()
        assert data1["total"] == 3
        assert data1["total_pages"] == 2
        assert len(data1["documents"]) == 2

        resp2 = await test_client.get(f"/api/v1/users/{user_id}/documents?page=2&page_size=2")
        assert len(resp2.json()["documents"]) == 1

    async def test_returns_422_for_invalid_status(self, test_client):
        response = await test_client.get("/api/v1/users/u1/documents?status=invalid_status")
        assert response.status_code == 422

    async def test_returns_422_for_page_size_too_large(self, test_client):
        response = await test_client.get("/api/v1/users/u1/documents?page_size=200")
        assert response.status_code == 422


class TestHealthCheck:
    async def test_returns_200(self, test_client):
        response = await test_client.get("/api/v1/health")
        assert response.status_code == 200

    async def test_degraded_when_redis_unavailable(self, test_client_no_redis):
        response = await test_client_no_redis.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["redis"]["status"] == "degraded"
