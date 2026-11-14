"""Fotos da solicitação de manutenção (multipart/form-data)."""

from pathlib import Path

from sqlalchemy import text

from tests.conftest import ALINE, UPLOAD_DIR, as_user, error_code, url

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.7\n%%EOF\n"


def _form(client, **extra):
    def pick(path, name):
        return next(i["id"] for i in client.get(url(path)).json() if i["name"] == name)

    unit = next(u["id"] for u in client.get(url("/units")).json() if u["label"] == "Apto 302 · Bloco B")
    return {
        "title": "Vazamento no teto da garagem",
        "description": "Goteira perto da vaga 214",
        "location_id": pick("/maintenance-locations", "Garagem G2"),
        "maintenance_type_id": pick("/maintenance-types", "Hidráulica"),
        "unit_id": unit,
        **extra,
    }


def _post(client, data, files):
    return client.post(url("/incidents"), data=data, files=files, headers=as_user(ALINE))


def _disk(file_url: str) -> Path:
    return Path(UPLOAD_DIR) / file_url.removeprefix("/files/")


def test_open_incident_with_photos(client, session):
    files = [("photos", ("teto.png", PNG, "image/png")), ("photos", ("vaga.jpg", JPEG, "image/jpeg"))]
    response = _post(client, _form(client), files)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "submitted"
    urls = [a["file_url"] for a in body["attachments"]]
    assert len(urls) == 2 and all(u.startswith("/files/incidents/") for u in urls)
    assert sorted(_disk(u).read_bytes() for u in urls) == sorted([PNG, JPEG])

    stored = session.scalars(text("SELECT file_url FROM incident_attachment WHERE incident_id = :id"), {"id": body["id"]}).all()
    assert sorted(stored) == sorted(urls)

    photo = client.get(urls[0])
    assert photo.status_code == 200 and photo.headers["content-disposition"].startswith("inline")
    assert photo.headers["x-content-type-options"] == "nosniff"


def test_photos_are_optional_and_json_still_works(client):
    assert _post(client, _form(client), None).status_code == 201
    as_json = client.post(url("/incidents"), json={**_form(client), "photo_urls": ["/files/x.jpg"]}, headers=as_user(ALINE))
    assert as_json.status_code == 201 and as_json.json()["attachments"][0]["file_url"] == "/files/x.jpg"


def test_rejects_invalid_photos_and_saves_nothing(client):
    before = client.get(url("/incidents"), params={"mine": True}, headers=as_user(ALINE)).json()
    cases = [
        ([("photos", ("laudo.pdf", PDF, "application/pdf"))], 415, "invalid_file_type"),  # PDF não é foto
        ([("photos", ("foto.jpg", PNG, "image/jpeg"))], 415, "invalid_file_type"),
        ([("photos", ("ok.png", PNG, "image/png")), ("photos", ("vazia.png", b"", "image/png"))], 422, "empty_file"),
        ([("photos", ("grande.png", PNG + b"0" * 256 * 1024, "image/png"))], 413, "file_too_large"),
        ([("photos", (f"{n}.png", PNG, "image/png")) for n in range(6)], 422, "too_many_files"),
        ([("outro", ("a.png", PNG, "image/png"))], 422, "unexpected_file"),
    ]
    for files, status, code in cases:
        response = _post(client, _form(client), files)
        assert (response.status_code, error_code(response)) == (status, code), response.text
    after = client.get(url("/incidents"), params={"mine": True}, headers=as_user(ALINE)).json()
    assert after == before
    assert not list(Path(UPLOAD_DIR).glob("incidents/*/ok*"))


def test_add_photo_to_existing_incident(client):
    incident = _post(client, _form(client), None).json()
    added = client.post(
        url(f"/incidents/{incident['id']}/attachments"), files={"file": ("nova.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp")},
        headers=as_user(ALINE),
    )
    assert added.status_code == 201, added.text
    assert added.json()["file_url"].endswith(".webp")
    missing = client.post(url(f"/incidents/{incident['id']}/attachments"), json={}, headers=as_user(ALINE))
    assert missing.status_code == 422 and error_code(missing) == "file_required"


def test_file_follows_transaction(session):
    from app import storage

    photo = storage.ValidatedFile(PNG, storage.PNG, "a.png")
    kept = storage.save(session, "incidents/teste", photo)
    session.commit()
    assert _disk(kept).exists()

    discarded = storage.save(session, "incidents/teste", photo)
    session.rollback()  # ex.: erro de regra depois de gravar o arquivo
    assert not _disk(discarded).exists()
    assert _disk(kept).exists()


def test_download_rejects_paths_outside_uploads(client):
    for path in ("/files/../pyproject.toml", "/files/%2e%2e/%2e%2e/etc/passwd", "/files/incidents/nada.png"):
        assert client.get(path).status_code == 404, path
