def _create(client, text="Hello world", **extra):
    res = client.post("/api/transcriptions", json={"text": text, **extra})
    assert res.status_code == 201, res.text
    return res.json()


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["database"] == "ok"


def test_create_detects_hinglish_and_generates_title(client):
    body = _create(client, "आज की meeting में हम new feature discuss करेंगे", duration_seconds=4.257)
    assert body["detected_languages"] == "en,hi"
    assert body["word_count"] == 9
    assert body["title"].startswith("आज की meeting")
    assert body["duration_seconds"] == 4.26
    assert body["provider"] == "manual"
    assert body["created_at"].endswith("+00:00")


def test_create_rejects_blank_text(client):
    res = client.post("/api/transcriptions", json={"text": "   "})
    assert res.status_code == 422


def test_get_and_404(client):
    created = _create(client)
    assert client.get(f"/api/transcriptions/{created['id']}").json()["text"] == "Hello world"
    assert client.get("/api/transcriptions/9999").status_code == 404


def test_update_recomputes_metadata(client):
    created = _create(client, "Hello world", title="Greeting")
    res = client.patch(f"/api/transcriptions/{created['id']}", json={"text": "नमस्ते दुनिया"})
    assert res.status_code == 200
    body = res.json()
    assert body["text"] == "नमस्ते दुनिया"
    assert body["detected_languages"] == "hi"
    assert body["word_count"] == 2
    assert body["title"] == "Greeting"  # untouched when not sent

    # An empty title regenerates one from the text.
    body = client.patch(f"/api/transcriptions/{created['id']}", json={"title": ""}).json()
    assert body["title"] == "नमस्ते दुनिया"


def test_delete(client):
    created = _create(client)
    assert client.delete(f"/api/transcriptions/{created['id']}").status_code == 204
    assert client.get(f"/api/transcriptions/{created['id']}").status_code == 404
    assert client.delete(f"/api/transcriptions/{created['id']}").status_code == 404


def test_list_search_filter_and_pagination(client):
    _create(client, "Pure English sentence")
    _create(client, "पूरा हिंदी वाक्य")
    _create(client, "मैं office जा रहा हूँ")
    for i in range(5):
        _create(client, f"Note number {i}")

    page = client.get("/api/transcriptions", params={"page_size": 3}).json()
    assert page["total"] == 8 and page["pages"] == 3 and len(page["items"]) == 3
    assert page["items"][0]["text"] == "Note number 4"  # newest first

    assert client.get("/api/transcriptions", params={"q": "office"}).json()["total"] == 1
    assert client.get("/api/transcriptions", params={"q": "100%"}).json()["total"] == 0
    assert client.get("/api/transcriptions", params={"script": "mixed"}).json()["total"] == 1
    assert client.get("/api/transcriptions", params={"script": "hi"}).json()["total"] == 2
    assert client.get("/api/transcriptions", params={"script": "fr"}).status_code == 422


def test_stats(client):
    _create(client, "Hello world", duration_seconds=2)
    _create(client, "मैं office जा रहा हूँ", duration_seconds=3)
    stats = client.get("/api/stats").json()
    assert stats["total"] == 2
    assert stats["total_duration_seconds"] == 5
    assert stats["total_words"] == 7
    assert stats["mixed_language_count"] == 1


def test_download(client):
    created = _create(client, "नमस्ते world")
    res = client.get(f"/api/transcriptions/{created['id']}/download")
    assert res.status_code == 200
    assert res.text == "नमस्ते world"
    assert "attachment" in res.headers["content-disposition"]


def test_config_without_providers(client):
    body = client.get("/api/config").json()
    assert body["languages"][0]["value"] == "auto"
    assert isinstance(body["providers"], list)


def test_dashboard_is_served(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Vaani" in res.text
