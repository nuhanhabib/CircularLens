from httpx import AsyncClient

from app.services.documents import display_filename
from tests.conftest import register, upload
from tests.pdf_factory import CIRCULAR_PAGES, make_pdf

PDF = make_pdf(CIRCULAR_PAGES)


async def test_upload_queues_the_document(client: AsyncClient) -> None:
    await register(client, "u@example.com")

    body = await upload(client, PDF, "FE Circular 12.pdf")

    assert body["status"] == "queued"
    assert body["filename"] == "FE Circular 12.pdf"
    assert body["byte_size"] == len(PDF)
    listed = (await client.get("/api/documents")).json()
    assert [d["id"] for d in listed] == [body["id"]]
    assert (await client.get(f"/api/documents/{body['id']}")).json()["status"] == "queued"


async def test_upload_requires_authentication(client: AsyncClient) -> None:
    await upload(client, PDF, expect=401)


async def test_non_pdf_content_is_rejected_whatever_its_name(client: AsyncClient) -> None:
    await register(client, "u@example.com")

    response = await upload(client, b"MZ\x90\x00 executable bytes", "invoice.pdf", expect=415)

    assert "Only PDF" in response["detail"]


async def test_oversized_upload_is_rejected(client: AsyncClient) -> None:
    await register(client, "u@example.com")
    too_big = PDF + b"0" * (1024 * 1024)  # conftest sets MAX_UPLOAD_MB=1

    response = await client.post(
        "/api/documents", files={"file": ("big.pdf", too_big, "application/pdf")}
    )

    assert response.status_code == 413


async def test_request_body_far_over_the_limit_is_cut_off(client: AsyncClient) -> None:
    await register(client, "u@example.com")
    huge = b"%PDF-" + b"0" * (3 * 1024 * 1024)

    response = await client.post(
        "/api/documents", files={"file": ("huge.pdf", huge, "application/pdf")}
    )

    assert response.status_code == 413
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_duplicate_upload_is_refused(client: AsyncClient) -> None:
    await register(client, "u@example.com")
    await upload(client, PDF)

    response = await upload(client, PDF, "copy.pdf", expect=409)

    assert "already uploaded" in response["detail"]


async def test_filenames_are_reduced_to_a_safe_display_name(client: AsyncClient) -> None:
    await register(client, "u@example.com")

    body = await upload(client, PDF, "../../etc/passwd.pdf")

    assert body["filename"] == "passwd.pdf"


def test_display_filename_strips_paths_and_control_characters() -> None:
    assert display_filename("C:\\Users\\x\\a\x00b\x1f.pdf") == "ab.pdf"
    assert display_filename("") == "document.pdf"
    long_name = display_filename("x" * 500 + ".pdf")
    assert len(long_name) == 200 and long_name.endswith(".pdf")


async def test_uploads_are_rate_limited(client: AsyncClient) -> None:
    await register(client, "u@example.com")
    for i in range(5):  # conftest sets UPLOAD_MAX_ATTEMPTS=5
        await upload(client, make_pdf([[f"document {i}"]]))

    await upload(client, make_pdf([["one more"]]), expect=429)


async def test_delete_removes_the_document(client: AsyncClient) -> None:
    await register(client, "u@example.com")
    doc = await upload(client, PDF)

    assert (await client.delete(f"/api/documents/{doc['id']}")).status_code == 204
    assert (await client.get(f"/api/documents/{doc['id']}")).status_code == 404
    assert (await client.get("/api/documents")).json() == []


async def test_unknown_or_malformed_ids_return_404_or_422(client: AsyncClient) -> None:
    await register(client, "u@example.com")

    missing = await client.get("/api/documents/00000000-0000-0000-0000-000000000000")
    malformed = await client.get("/api/documents/not-a-uuid")

    assert missing.status_code == 404
    assert malformed.status_code == 422


async def test_uploaded_files_are_never_served_back(client: AsyncClient) -> None:
    await register(client, "u@example.com")
    doc = await upload(client, PDF)

    body = (await client.get(f"/api/documents/{doc['id']}")).text
    for path in (
        f"/api/documents/{doc['id']}/file",
        "/uploads/circular.pdf",
        "/.env",
        "/.git/config",
    ):
        assert (await client.get(path)).status_code == 404
    assert "%PDF" not in body
