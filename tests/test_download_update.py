import functools
import threading
import zipfile
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import TEST_URL, row

from flightdelay import config, download, update


@pytest.fixture
def server(tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    with zipfile.ZipFile(folder / "good.zip", "w") as archive:
        archive.writestr("data.csv", "a\n1\n")
    (folder / "bad.zip").write_text("<html>error page</html>")
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(folder))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_download_skips_existing_and_rejects_junk(server, tmp_path, capsys):
    raw = tmp_path / "raw"
    path = download.download("2025-01", raw, url=f"{server}/good.zip")
    download.download("2025-01", raw, url=f"{server}/good.zip")
    assert "already downloaded" in capsys.readouterr().out and path.exists()
    with pytest.raises(ValueError):
        download.download("2025-02", raw, url=f"{server}/bad.zip", retries=1)
    with pytest.raises(download.NotPublished):
        download.download("2025-03", raw, url=f"{server}/missing.zip")
    assert sorted(p.name for p in raw.iterdir()) == ["ontime_2025-01.zip"]


def test_months_to_fetch():
    today = date(2026, 1, 15)
    assert update.months_to_fetch(["2025-10"], None, today, 0) == [("2025-11", False), ("2025-12", False)]
    assert update.months_to_fetch(["2025-12"], None, today, 1) == [("2025-12", True)]
    assert update.months_to_fetch([], "2025-12", today, 0) == [("2025-12", False)]
    with pytest.raises(ValueError):
        update.months_to_fetch([], None, today, 0)


def test_update_stops_at_first_unpublished_month(conn, write_csv, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", TEST_URL)
    path = write_csv([row()])

    def fetch(month, **_):
        if month != "2025-03":
            raise download.NotPublished(month)
        return path

    results = update.update("2025-03", today=date(2025, 7, 1), fetch=fetch)
    assert [r["loaded"] for r in results] == [1]
    assert update.update(today=date(2025, 7, 1), fetch=fetch) == []
