from unittest.mock import patch

import pytest

import main


def test_single_instance(qapp, tmp_path, monkeypatch):
    data_dir = tmp_path / 'data'
    lock = main.acquire_instance_lock(data_dir)
    assert lock.isLocked()
    assert lock.staleLockTime() == 0
    monkeypatch.chdir(data_dir)
    assert main.acquire_instance_lock(data_dir) is None
    lock.unlock()
    assert main.acquire_instance_lock(data_dir).isLocked()


def test_instance_lock_error(tmp_path):
    with patch('main.QLockFile') as lock_file:
        lock_file.return_value.tryLock.return_value = False
        lock_file.return_value.error.return_value = lock_file.PermissionError
        with pytest.raises(OSError, match='Cannot lock'):
            main.acquire_instance_lock(tmp_path)


def test_prepare_keys(tmp_path):
    keys = tmp_path / 'keys'
    main.prepare_keys(keys)
    assert list(keys.iterdir()) == []
    for name in ('key.pem', 'cert.pem'):
        (keys / name).write_text(name)
    main.prepare_keys(keys)
    for name in ('key.pem', 'cert.pem'):
        assert (keys / name).read_text() == name


@pytest.mark.parametrize('name', ['key.pem', 'cert.pem'])
def test_incomplete_pair(tmp_path, name):
    (tmp_path / name).write_text(name)
    with pytest.raises(OSError, match='Incomplete certificate'):
        main.prepare_keys(tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path / name]


def test_logging(tmp_path):
    with patch('main.logging.FileHandler', side_effect=PermissionError):
        main.configure_logging(tmp_path)


def test_icon(window):
    assert not main.QIcon(str(main.ICON_PATH)).pixmap(32, 32).isNull()
