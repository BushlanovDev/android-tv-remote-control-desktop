import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from ssl import SSLError
from stat import S_ISREG

from androidtvremote2 import (
    AndroidTVRemote,
    CannotConnect,
    ConnectionClosed,
    InvalidAuth,
)
from androidtvremote2.model import DeviceInfo, VolumeInfo
from zeroconf import IPVersion, ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

_LOGGER = logging.getLogger(__name__)


SEARCH_TIMEOUT = 10
DIRECT_TIMEOUT = 3
CONNECT_TIMEOUT = 10
SETTLE_TIME = 0.5
RETRY_DELAY = 0.5
REQUEST_MS = 3000
ATTEMPTS = 2


PAIR_ATTEMPTS = 3
CodeProvider = Callable[[], Awaitable[str]]


class PairingCancelledError(Exception):
    """The user dismissed the dialog or disabled automatic pairing."""


class DiscoveryError(Exception):
    """Network discovery failed."""


class CertificateError(OSError):
    """Local pairing files cannot be read or created."""


class _Discovery:
    def __init__(self):
        self.addresses: dict[str, list[str]] = {}
        self.pending: dict[str, asyncio.Task] = {}
        self.tasks: set[asyncio.Task] = set()
        self.updated: set[str] = set()
        self.ready = asyncio.Event()
        self.errors: set[str] = set()

    def changed(self, zeroconf: Zeroconf, service_type: str, name: str, state_change: ServiceStateChange):
        _LOGGER.debug('Service %s: %s', name, state_change)
        if state_change in (ServiceStateChange.Removed, ServiceStateChange.Updated):
            self.addresses.pop(name, None)
            if not self.addresses:
                self.ready.clear()
        if state_change is ServiceStateChange.Removed:
            if task := self.pending.pop(name, None):
                task.cancel()
            self.updated.discard(name)
            self.errors.discard(name)
        elif name in self.pending:
            self.updated.add(name)
        else:
            task = asyncio.create_task(self.resolve(zeroconf, service_type, name))
            self.pending[name] = task
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def resolve(self, zc, service_type, name):
        try:
            while True:
                addresses = await self.request(zc, service_type, name)
                if self.pending.get(name) is not asyncio.current_task():
                    return
                if addresses and name not in self.updated:
                    self.addresses[name] = addresses
                    self.ready.set()
                if name not in self.updated:
                    return
                self.updated.remove(name)
        finally:
            if self.pending.get(name) is asyncio.current_task():
                self.pending.pop(name)

    async def request(self, zc, service_type, name):
        for attempt in range(ATTEMPTS):
            if attempt:
                _LOGGER.debug('Retrying %s', name)
                await asyncio.sleep(RETRY_DELAY)
            try:
                info = AsyncServiceInfo(service_type, name)
                if await info.async_request(zc, REQUEST_MS):
                    self.errors.discard(name)
                    return info.parsed_scoped_addresses(IPVersion.V4Only)
                _LOGGER.warning('Timed out resolving %s', name)
            except Exception:
                self.errors.add(name)
                _LOGGER.exception('Cannot resolve %s', name)
        return []

    async def browse(self, zc):
        try:
            async with AsyncServiceBrowser(zc, ['_androidtvremote2._tcp.local.'], handlers=[self.changed]):
                async with asyncio.timeout(SEARCH_TIMEOUT):
                    while not self.addresses:
                        await self.ready.wait()
                        await asyncio.sleep(SETTLE_TIME)
        except TimeoutError:
            _LOGGER.debug('Discovery deadline reached')
        finally:
            for task in self.tasks:
                task.cancel()
            await asyncio.gather(*self.tasks, return_exceptions=True)


class RemoteControl:
    POWER: str = 'POWER'
    BACK: str = 'BACK'
    HOME: str = 'HOME'
    MENU: str = 'MENU'
    VOLUME_MUTE: str = 'VOLUME_MUTE'
    VOLUME_UP: str = 'VOLUME_UP'
    VOLUME_DOWN: str = 'VOLUME_DOWN'
    DPAD_UP: str = 'DPAD_UP'
    DPAD_DOWN: str = 'DPAD_DOWN'
    DPAD_LEFT: str = 'DPAD_LEFT'
    DPAD_RIGHT: str = 'DPAD_RIGHT'
    DPAD_CENTER: str = 'DPAD_CENTER'
    CHANNEL_UP: str = 'CHANNEL_UP'
    CHANNEL_DOWN: str = 'CHANNEL_DOWN'
    INFO: str = 'INFO'
    LAST_CHANNEL: str = 'LAST_CHANNEL'
    TV_TELETEXT: str = 'TV_TELETEXT'
    BOOKMARK: str = 'BOOKMARK'
    TV_INPUT: str = 'TV_INPUT'
    GUIDE: str = 'GUIDE'
    PROG_RED: str = 'PROG_RED'
    PROG_GREEN: str = 'PROG_GREEN'
    PROG_YELLOW: str = 'PROG_YELLOW'
    PROG_BLUE: str = 'PROG_BLUE'
    MEDIA_PLAY_PAUSE: str = 'MEDIA_PLAY_PAUSE'
    MEDIA_REWIND: str = 'MEDIA_REWIND'
    MEDIA_FAST_FORWARD: str = 'MEDIA_FAST_FORWARD'
    MEDIA_RECORD: str = 'MEDIA_RECORD'
    MEDIA_STOP: str = 'MEDIA_STOP'
    MEDIA_PREVIOUS: str = 'MEDIA_PREVIOUS'
    MEDIA_NEXT: str = 'MEDIA_NEXT'
    TV_RADIO_SERVICE: str = 'TV_RADIO_SERVICE'
    CAPTIONS: str = 'CAPTIONS'
    MEDIA_AUDIO_TRACK: str = 'MEDIA_AUDIO_TRACK'
    DIGIT_0: str = '0'
    DIGIT_1: str = '1'
    DIGIT_2: str = '2'
    DIGIT_3: str = '3'
    DIGIT_4: str = '4'
    DIGIT_5: str = '5'
    DIGIT_6: str = '6'
    DIGIT_7: str = '7'
    DIGIT_8: str = '8'
    DIGIT_9: str = '9'

    def __init__(self, keys: Path):
        self.keys = keys
        self.available = False
        self.host: str | None = None
        self.remote: AndroidTVRemote | None = None
        self._generation = 0
        self._on_availability: Callable[[bool], None] | None = None
        self._on_invalid_auth: Callable[[], None] | None = None

    def set_callbacks(
        self,
        on_availability: Callable[[bool], None],
        on_invalid_auth: Callable[[], None],
    ) -> None:
        """Register UI callbacks for connection state changes."""
        self._on_availability = on_availability
        self._on_invalid_auth = on_invalid_auth

    async def find_android_tv(self) -> list[str]:
        start = asyncio.get_running_loop().time()
        _LOGGER.info('Searching for Android TV...')
        search = _Discovery()
        try:
            discovery = AsyncZeroconf()
        except RuntimeError as exc:
            if not str(exc).startswith('No interfaces to listen on'):
                raise
            raise DiscoveryError('No network interfaces available') from exc
        async with discovery as zc:
            await search.browse(zc.zeroconf)
        found = list(dict.fromkeys(ip for ips in search.addresses.values() for ip in ips))
        _LOGGER.info(
            'Discovery finished in %.2fs: %d addresses, %d errors',
            asyncio.get_running_loop().time() - start,
            len(found),
            len(search.errors),
        )
        if not found and search.errors:
            raise DiscoveryError('Cannot resolve Android TV services')
        return found

    async def try_saved(self, host: str) -> bool:
        """Only reuse an existing pairing. A saved IP can now belong to another device."""
        try:
            if not all(S_ISREG((self.keys / name).stat().st_mode) for name in ('cert.pem', 'key.pem')):
                return False
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise CertificateError('Cannot check certificate files') from exc
        _LOGGER.info('Trying saved TV address')
        try:
            async with asyncio.timeout(DIRECT_TIMEOUT):
                await self.pair(host, None)
        except CertificateError:
            raise
        except (CannotConnect, ConnectionClosed, InvalidAuth, OSError) as exc:
            _LOGGER.info('Saved address failed (%s), starting discovery', type(exc).__name__)
            return False
        return True

    async def pair(self, host: str, callback: CodeProvider | None) -> None:
        self.disconnect()
        self.host = host
        try:
            await self._connect(host, callback)
        except (Exception, asyncio.CancelledError) as exc:
            self.disconnect()
            if isinstance(exc, (SSLError, PermissionError, FileNotFoundError)):
                raise CertificateError('Cannot read certificate files') from exc
            raise
        self.available = True

    async def _prepare_pairing(self, callback: CodeProvider) -> None:
        try:
            if (self.keys / 'cert.pem').exists() != (self.keys / 'key.pem').exists():
                raise OSError('Incomplete certificate pair')
            generated = await self.remote.async_generate_cert_if_missing()
        except OSError as exc:
            raise CertificateError('Cannot prepare certificate files') from exc
        if generated:
            _LOGGER.info('Generated new certificate')
            await self._pair(callback)

    async def _connect(self, host: str, callback: CodeProvider | None):
        generation = self._generation

        self.remote = AndroidTVRemote(
            'Android TV Remote Control',
            str(self.keys / 'cert.pem'),
            str(self.keys / 'key.pem'),
            host,
            enable_voice=True,
        )

        if callback is not None:
            await self._prepare_pairing(callback)

        self.remote.add_is_on_updated_callback(self._is_on_updated)
        self.remote.add_current_app_updated_callback(self._current_app_updated)
        self.remote.add_volume_info_updated_callback(self._volume_info_updated)
        self.remote.add_is_available_updated_callback(
            lambda is_available: self._is_available_updated(generation, is_available)
        )

        while True:
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    await self.remote.async_connect()
                break
            except InvalidAuth as exc:
                if callback is None:
                    raise
                _LOGGER.error('Need to pair again. Error: %s', exc)
                await self._pair(callback)

        self.remote.keep_reconnecting(invalid_auth_callback=lambda: self._invalid_auth(generation))

        _LOGGER.info('device_info: %s', self.remote.device_info)
        _LOGGER.info('current_app: %s', self.remote.current_app)
        _LOGGER.info('volume_info: %s', self.remote.volume_info)

    def send_key(self, key_code: str) -> None:
        if self.remote is None:
            return
        self.remote.send_key_command(key_code)

    def launch_app(self, url: str) -> None:
        if self.remote is None:
            return
        self.remote.send_launch_app_command(url)

    def device_info(self) -> DeviceInfo | None:
        if self.remote is None:
            return None
        return self.remote.device_info

    def mark_unavailable(self) -> None:
        """Record a lost connection while the current client keeps reconnecting."""
        self.available = False

    def disconnect(self) -> None:
        self._generation += 1
        self.available = False
        self.host = None
        client, self.remote = self.remote, None
        if client:
            client.disconnect()

    async def _pair(self, callback: CodeProvider) -> None:
        for attempt in range(PAIR_ATTEMPTS):
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    await self.remote.async_start_pairing()
                while True:
                    pairing_code = await callback()
                    try:
                        await self.remote.async_finish_pairing(pairing_code)
                        return
                    except InvalidAuth as exc:
                        _LOGGER.error('Invalid pairing code. Error: %s', exc)
            except ConnectionClosed:
                if attempt == PAIR_ATTEMPTS - 1:
                    raise
                _LOGGER.warning('Restarting pairing after connection loss')

    def _is_on_updated(self, is_on: bool) -> None:
        _LOGGER.info('Notified that is_on: %s', is_on)

    def _current_app_updated(self, current_app: str) -> None:
        _LOGGER.info('Notified that current_app: %s', current_app)

    def _volume_info_updated(self, volume_info: VolumeInfo) -> None:
        _LOGGER.info('Notified that volume_info: %s', volume_info)

    def _is_available_updated(self, generation: int, is_available: bool) -> None:
        _LOGGER.info('Notified that is_available: %s', is_available)
        if generation != self._generation:
            return
        self.available = is_available
        if self._on_availability:
            self._on_availability(is_available)

    def _invalid_auth(self, generation: int) -> None:
        if generation != self._generation:
            return
        self.available = False
        _LOGGER.warning('Invalid auth: TV requires re-pairing')
        if self._on_invalid_auth:
            self._on_invalid_auth()
