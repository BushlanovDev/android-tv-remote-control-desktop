import logging
import os
import time
from unittest.mock import patch

import pytest

import main


def test_single_instance(qapp, tmp_path, monkeypatch, caplog):
    data_dir = tmp_path / 'data'
    lock = main.acquire_instance_lock(data_dir)
    assert lock.isLocked()
    assert lock.staleLockTime() == 0
    monkeypatch.chdir(data_dir)
    with caplog.at_level(logging.INFO):
        assert main.acquire_instance_lock(data_dir) is None
    assert f'PID {os.getpid()}' in caplog.text
    lock.unlock()
    assert main.acquire_instance_lock(data_dir).isLocked()


def _write_old_lock(path, contents):
    path.write_bytes(contents)
    old = time.time() - 3600
    os.utime(path, (old, old))


def test_readable_instance_lock_does_not_expire(qapp, tmp_path):
    path = tmp_path / 'control-tv.lock'
    lock = main.acquire_instance_lock(tmp_path)
    contents = path.read_bytes()
    lock.unlock()
    # Keep Qt's record for this live process without relying on an OS file handle.
    _write_old_lock(path, contents)
    assert main.acquire_instance_lock(tmp_path) is None
    assert path.read_bytes() == contents


@pytest.mark.parametrize('contents', [b'', b'invalid pid\n'])
def test_recover_stale_instance_lock(qapp, tmp_path, contents):
    path = tmp_path / 'control-tv.lock'
    _write_old_lock(path, contents)
    lock = main.acquire_instance_lock(tmp_path)
    assert lock is not None
    assert lock.isLocked()
    assert lock.staleLockTime() == 0
    assert main.acquire_instance_lock(tmp_path) is None
    lock.unlock()
    assert not path.exists()


def test_incomplete_instance_lock_may_still_be_in_progress(qapp, tmp_path):
    path = tmp_path / 'control-tv.lock'
    path.touch()
    with pytest.raises(OSError, match='control-tv[.]lock'):
        main.acquire_instance_lock(tmp_path)
    assert path.read_bytes() == b''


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
