"""Puente entre la web y la libreria idotmatrix (la que usa python3-idotmatrix-client)."""
import asyncio
import logging
import threading

from bleak import BleakClient
from idotmatrix import ConnectionManager

log = logging.getLogger("web")


class DeviceError(Exception):
    """Error que se puede mostrar tal cual al usuario."""


class _Capture(logging.Handler):
    """La libreria se traga las excepciones y solo las registra: aqui las recogemos."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


class _FakeCharacteristic:
    max_write_without_response_size = 512


class _FakeServices:
    def get_characteristic(self, _uuid):
        return _FakeCharacteristic()


class FakeClient:
    """Panel simulado (--demo): guarda los bytes en lugar de enviarlos por Bluetooth."""

    def __init__(self, address):
        self.address = address
        self.is_connected = False
        self.services = _FakeServices()
        self.sent = []

    async def connect(self):
        self.is_connected = True

    async def disconnect(self):
        self.is_connected = False

    async def write_gatt_char(self, _uuid, data, response=False):
        self.sent.append(bytes(data))
        del self.sent[:-500]


class Device:
    """Una unica conexion BLE, en un bucle asyncio propio, con las ordenes en serie."""

    def __init__(self, demo=False):
        self.demo = demo
        self.conn = ConnectionManager()
        self.loop = asyncio.new_event_loop()
        self.lock = None
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def run(self, factory, timeout=180):
        """Ejecuta la corrutina devuelta por factory() y espera el resultado."""

        async def locked():
            if self.lock is None:
                self.lock = asyncio.Lock()
            async with self.lock:
                return await asyncio.wait_for(factory(), timeout)

        try:
            return asyncio.run_coroutine_threadsafe(locked(), self.loop).result()
        except asyncio.TimeoutError:
            raise DeviceError("El panel no ha respondido a tiempo.")
        except DeviceError:
            raise
        except Exception as error:  # errores de bleak / sistema operativo
            log.exception("fallo BLE")
            raise DeviceError(f"{type(error).__name__}: {error}")

    @property
    def connected(self):
        return bool(self.conn.client and self.conn.client.is_connected)

    @property
    def address(self):
        return self.conn.address

    async def scan(self):
        if self.demo:
            return ["DE:MO:00:00:00:01"]
        return await self.conn.scan()

    async def connect(self, address):
        if address.lower() == "auto":
            found = await self.scan()
            if not found:
                raise DeviceError("No se ha encontrado ningun panel IDM-*.")
            address = found[0]
        await self.disconnect()
        self.conn.address = address
        self.conn.client = FakeClient(address) if self.demo else BleakClient(address)
        try:
            await self.conn.connect()
        except BaseException:
            self.conn.client = None
            raise

    async def disconnect(self):
        try:
            await self.conn.disconnect()
        finally:
            self.conn.client = None

    async def ensure(self):
        """Comprueba la conexion y reconecta si se ha caido."""
        if self.connected:
            return
        if not self.address or self.conn.client is None:
            raise DeviceError("No hay ningun panel conectado. Pulsa Conectar.")
        await self.connect(self.address)

    async def call(self, operation):
        """Lanza una operacion de la libreria y convierte sus fallos silenciosos en errores."""
        await self.ensure()
        capture = _Capture()
        logger = logging.getLogger("idotmatrix")
        logger.addHandler(capture)
        try:
            result = await operation()
        finally:
            logger.removeHandler(capture)
        if result is False or capture.messages:
            raise DeviceError("; ".join(capture.messages) or "La libreria ha rechazado la orden.")
        if not self.connected:
            raise DeviceError("Se ha perdido la conexion durante el envio.")
        return result
