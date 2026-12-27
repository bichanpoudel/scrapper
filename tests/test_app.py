import json
import subprocess
from urllib.parse import quote

import pytest
from webtest import TestApp as Client


@pytest.fixture
def client(tmp_path, monkeypatch):
    from scrapper import core, studio
    monkeypatch.setattr(core, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(studio, "PROJECTS", tmp_path / "projects")
    return Client(studio.app, extra_environ={"HTTP_HOST": "127.0.0.1:28510"})


def test_other_sites_are_refused(client):
    assert client.get("/api/status").status_int == 200
    assert client.get("/api/status", headers={"Host": "evil.example"}, status=403)
    assert client.post("/api/job/stop", headers={"Origin": "https://evil.example"}, status=403)


def test_only_real_projects(client):
    client.get("/api/project?name=" + quote("../../x"), status=404)


def test_changed_link_drops_the_old_text(client):
    from scrapper import core
    name = client.post_json("/api/create", {"links": "https://a.example/one\nhttps://a.example/two"}).json["name"]
    p = core.Project(name)
    p.chapters_dir.mkdir(parents=True)
    for j in p.jobs():
        p.text_file(j["key"]).write_text("text", encoding="utf-8")
    client.post_json("/api/source", {"name": name, "links": "https://a.example/one\nhttps://a.example/three"})
    assert [c["status"] for c in p.chapters()] == ["done", "pending"]


def test_powershell_quoting(tmp_path):
    from scrapper.studio import ps_quote
    odd = tmp_path / "it's ’; Write-Output bad; '"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"[int[]][char[]]{ps_quote(odd)} -join ','"], capture_output=True, text=True).stdout
    assert "".join(chr(int(c)) for c in out.strip().split(",")) == str(odd), json.dumps(out)
