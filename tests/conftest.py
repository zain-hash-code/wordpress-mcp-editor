import pytest

from wpmcp.client import WordPress
from wpmcp.editor import Editor

from .fake_wp import FakeWP


@pytest.fixture
def wp():
    return FakeWP()


@pytest.fixture
def editor(wp, tmp_path):
    (tmp_path / "room.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    (tmp_path / "evil.jpg").write_bytes(b"<?php echo 1;")
    return Editor(WordPress("https://site.test", "u", "p", tmp_path, transport=wp.transport))
