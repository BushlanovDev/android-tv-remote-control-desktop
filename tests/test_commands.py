from androidtvremote2.remotemessage_pb2 import RemoteKeyCode

from remote_control import RemoteControl


def test_speaker_mute():
    assert RemoteKeyCode.Value('KEYCODE_' + RemoteControl.VOLUME_MUTE) == RemoteKeyCode.KEYCODE_VOLUME_MUTE


def test_key_codes(expected_rows, tmp_path):
    keys = [
        value
        for row in expected_rows
        for value in row
        if value not in {'.', 'SUBPAGE', 'REVEAL'} and not value.startswith('https://')
    ]
    expected_count = 44
    assert len(keys) == len(set(keys)) == expected_count
    for key in keys:
        assert getattr(RemoteControl, f'DIGIT_{key}' if key.isdigit() else key) == key
        assert RemoteKeyCode.Value('KEYCODE_' + key) >= 0
    assert RemoteControl(tmp_path).launch_app(expected_rows[-1][0]) is None
