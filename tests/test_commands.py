from androidtvremote2.remotemessage_pb2 import RemoteKeyCode

from remote_control import RemoteControl


def test_speaker_mute():
    assert RemoteKeyCode.Value('KEYCODE_' + RemoteControl.VOLUME_MUTE) == RemoteKeyCode.KEYCODE_VOLUME_MUTE
