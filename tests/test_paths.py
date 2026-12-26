from unittest.mock import patch

import pytest

import main


def test_migration(tmp_path):
    old = tmp_path / 'old'
    new = tmp_path / 'new'
    old.mkdir()
    for name in ('key.pem', 'cert.pem'):
        (old / name).write_text(name)
    main.prepare_keys(new, old)
    assert (old / 'key.pem').read_text() == (new / 'key.pem').read_text()
    (old / 'key.pem').write_text('other')
    main.prepare_keys(new, old)
    assert (new / 'key.pem').read_text() == 'key.pem'
    (new / 'cert.pem').unlink()
    with pytest.raises(OSError, match='Incomplete certificate'):
        main.prepare_keys(new, old)
    assert not (new / 'cert.pem').exists()


def test_logging(tmp_path):
    with patch('main.logging.FileHandler', side_effect=PermissionError):
        main.configure_logging(tmp_path)


def test_icon(window):
    assert not main.QIcon(str(main.ICON_PATH)).pixmap(32, 32).isNull()
