"""Todas las ordenes disponibles. Cada una valida sus datos y usa la libreria idotmatrix."""
import asyncio
import io
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from PIL import Image as PilImage
from PIL import ImageFont, ImageOps, ImageSequence, UnidentifiedImageError

from idotmatrix import (Chronograph, Clock, Common, Countdown, Eco, Effect, FullscreenColor,
                        Gif, Graffiti, Image, MusicSync, Scoreboard, System, Text)

from device import DeviceError

FONTS = {"dejavu": "DejaVuSans-Bold.ttf", "rain": "Rain-DRM3.otf"}
FONT_DIR = Path(__file__).parent / "fonts"
SIZES = (16, 32, 64)
MAX_GIF_FRAMES = 64

ACTIONS = {}


def action(name):
    def register(function):
        ACTIONS[name] = function
        return function
    return register


# ---------- validacion ----------
def integer(data, key, low, high, default=None):
    value = data.get(key, default)
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise DeviceError(f"'{key}' debe ser un numero entero.")
    if not low <= value <= high:
        raise DeviceError(f"'{key}' debe estar entre {low} y {high}.")
    return value


def flag(data, key, default=False):
    return str(data.get(key, default)).lower() in ("1", "true", "on", "yes")


def color(value):
    text = str(value).lstrip("#")
    try:
        if len(text) != 6:
            raise ValueError
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        raise DeviceError(f"Color no valido: {value}")


def panel_size(data):
    size = integer(data, "size", 16, 64, 32)
    if size not in SIZES:
        raise DeviceError("El tamano del panel debe ser 16, 32 o 64.")
    return size


# ---------- imagenes ----------
@contextmanager
def temp_file(content, suffix):
    handle, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
        yield path
    finally:
        os.unlink(path)


def fit(frame, size, mode, resample):
    """Ajusta un fotograma al panel: contain (bordes negros), cover (recorta) o stretch."""
    frame = frame.convert("RGBA")
    if mode == "cover":
        frame = ImageOps.fit(frame, (size, size), resample)
    elif mode == "stretch":
        frame = frame.resize((size, size), resample)
    else:
        frame = ImageOps.contain(frame, (size, size), resample)
    canvas = PilImage.new("RGBA", (size, size), (0, 0, 0, 255))
    canvas.alpha_composite(frame, ((size - frame.width) // 2, (size - frame.height) // 2))
    return canvas.convert("RGB")


def open_image(content):
    try:
        return PilImage.open(io.BytesIO(content))
    except (UnidentifiedImageError, PilImage.DecompressionBombError):
        raise DeviceError("El archivo no es una imagen valida o es demasiado grande.")


def make_png(content, size, mode="contain", pixelated=False):
    resample = PilImage.NEAREST if pixelated else PilImage.LANCZOS
    with open_image(content) as image:
        out = io.BytesIO()
        fit(image, size, mode, resample).save(out, format="PNG")
    return out.getvalue()


def make_gif(content, size, mode="contain"):
    """Redimensiona un GIF conservando la duracion de cada fotograma."""
    frames, durations = [], []
    with open_image(content) as image:
        for frame in ImageSequence.Iterator(image):
            durations.append(frame.info.get("duration") or 100)
            frames.append(fit(frame, size, mode, PilImage.NEAREST))
            if len(frames) >= MAX_GIF_FRAMES:
                break
    out = io.BytesIO()
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, disposal=2)
    return out.getvalue()


def upload(files, key="file"):
    if key not in files:
        raise DeviceError("Falta el archivo.")
    return files[key]


async def send_png(device, png):
    image = Image()
    await device.call(lambda: image.setMode(1))
    with temp_file(png, ".png") as path:
        await device.call(lambda: image.uploadUnprocessed(path))


async def send_gif(device, gif):
    with temp_file(gif, ".gif") as path:
        await device.call(lambda: Gif().uploadUnprocessed(path))


# ---------- pantalla y ajustes ----------
@action("screen")
async def screen(device, data, files):
    common = Common()
    await device.call(common.screenOn if flag(data, "on") else common.screenOff)


@action("brightness")
async def brightness(device, data, files):
    value = integer(data, "value", 5, 100)
    await device.call(lambda: Common().setBrightness(value))


@action("flip")
async def flip(device, data, files):
    await device.call(lambda: Common().flipScreen(flag(data, "flip")))


@action("freeze")
async def freeze(device, data, files):
    await device.call(Common().freezeScreen)


@action("time")
async def set_time(device, data, files):
    """Sin 'datetime' sincroniza con la hora de este ordenador."""
    text = data.get("datetime")
    try:
        moment = datetime.fromisoformat(text) if text else datetime.now()
    except ValueError:
        raise DeviceError("Fecha y hora no validas.")
    await device.call(lambda: Common().setTime(moment.year, moment.month, moment.day,
                                               moment.hour, moment.minute, moment.second))


@action("password")
async def password(device, data, files):
    value = str(data.get("password", ""))
    if len(value) != 6 or not value.isascii() or not value.isdigit():
        raise DeviceError("La contrasena debe tener exactamente 6 digitos.")
    await device.call(lambda: Common().setPassword(int(value)))


@action("reset")
async def reset(device, data, files):
    await device.call(Common().reset)


@action("factory-reset")
async def factory_reset(device, data, files):
    await device.call(System().deleteDeviceData)


@action("eco")
async def eco(device, data, files):
    try:
        start = datetime.strptime(data.get("start", ""), "%H:%M")
        end = datetime.strptime(data.get("end", ""), "%H:%M")
    except ValueError:
        raise DeviceError("Indica hora de inicio y de fin.")
    light = integer(data, "light", 5, 100)
    await device.call(lambda: Eco().setMode(int(flag(data, "enabled")), start.hour, start.minute,
                                            end.hour, end.minute, light))


# ---------- reloj y tiempo ----------
@action("clock")
async def clock(device, data, files):
    style = integer(data, "style", 0, 7)
    r, g, b = color(data.get("color", "#ffffff"))
    await device.call(lambda: Clock().setMode(style, flag(data, "date"), flag(data, "h24"), r, g, b))


@action("time-indicator")
async def time_indicator(device, data, files):
    await device.call(lambda: Clock().setTimeIndicator(flag(data, "on")))


@action("chronograph")
async def chronograph(device, data, files):
    mode = integer(data, "mode", 0, 3)
    await device.call(lambda: Chronograph().setMode(mode))


@action("countdown")
async def countdown(device, data, files):
    mode = integer(data, "mode", 0, 3)
    minutes = integer(data, "minutes", 0, 99)
    seconds = integer(data, "seconds", 0, 59)
    if mode == 1 and minutes == 0 and seconds == 0:
        raise DeviceError("La cuenta atras no puede ser cero.")
    await device.call(lambda: Countdown().setMode(mode, minutes, seconds))


@action("scoreboard")
async def scoreboard(device, data, files):
    left, right = integer(data, "left", 0, 999), integer(data, "right", 0, 999)
    await device.call(lambda: Scoreboard().setMode(left, right))


# ---------- color, efectos, dibujo ----------
@action("fill")
async def fill(device, data, files):
    r, g, b = color(data.get("color"))
    await device.call(lambda: FullscreenColor().setMode(r, g, b))


@action("effect")
async def effect(device, data, files):
    style = integer(data, "style", 0, 6)
    colors = [color(c) for c in data.get("colors", [])]
    if not 2 <= len(colors) <= 7:
        raise DeviceError("El efecto necesita entre 2 y 7 colores.")
    await device.call(lambda: Effect().setMode(style, colors))


@action("diy-mode")
async def diy_mode(device, data, files):
    mode = integer(data, "mode", 0, 3)
    await device.call(lambda: Image().setMode(mode))


@action("pixels")
async def pixels(device, data, files):
    """Pinta pixeles sueltos (orden 'graffiti')."""
    size = panel_size(data)
    items = data.get("pixels") or []
    if not 1 <= len(items) <= size * size:
        raise DeviceError("No hay pixeles que enviar.")
    parsed = []
    for item in items:
        x = integer(item, "x", 0, size - 1)
        y = integer(item, "y", 0, size - 1)
        parsed.append((*color(item.get("color")), x, y))
    graffiti = Graffiti()
    for pixel in parsed:
        await device.call(lambda: graffiti.setPixel(*pixel))
        await asyncio.sleep(0.01)


# ---------- texto, imagenes, GIF ----------
@action("text")
async def text(device, data, files):
    message = str(data.get("text", "")).replace("\n", " ")
    if not 1 <= len(message) <= 200:
        raise DeviceError("Escribe entre 1 y 200 caracteres.")
    options = dict(
        text=message,
        font_size=integer(data, "font_size", 6, 40, 16),
        text_mode=integer(data, "mode", 0, 8, 1),
        speed=integer(data, "speed", 1, 100, 95),
        text_color_mode=integer(data, "color_mode", 0, 5, 1),
        text_color=color(data.get("color", "#ff0000")),
        text_bg_mode=integer(data, "bg_mode", 0, 1, 0),
        text_bg_color=color(data.get("bg_color", "#000000")),
    )
    sender = Text()
    if str(data.get("glyph")) == "8x16":  # variante pequena prevista por la libreria
        sender.image_width, sender.image_height = 8, 16
        sender.separator = b"\x02\xff\xff\xff"
    with tempfile.TemporaryDirectory() as folder:
        if "font" in files:
            path = os.path.join(folder, "font")
            Path(path).write_bytes(files["font"])
        else:
            path = str(FONT_DIR / FONTS.get(data.get("font"), FONTS["dejavu"]))
        try:
            ImageFont.truetype(path, options["font_size"])
        except OSError:
            raise DeviceError("No se puede leer esa fuente (usa .ttf u .otf).")
        await device.call(lambda: sender.setMode(font_path=path, **options))


@action("image")
async def image(device, data, files):
    content = upload(files)
    if flag(data, "raw"):
        with open_image(content) as picture:
            if picture.format != "PNG":
                raise DeviceError("Sin procesar solo se puede enviar PNG.")
        png = content
    else:
        png = make_png(content, panel_size(data), data.get("fit", "contain"), flag(data, "pixelated"))
    await send_png(device, png)


@action("gif")
async def gif(device, data, files):
    content = upload(files)
    if flag(data, "raw"):
        with open_image(content) as picture:
            if picture.format != "GIF":
                raise DeviceError("El archivo no es un GIF.")
        await send_gif(device, content)
    else:
        await send_gif(device, make_gif(content, panel_size(data), data.get("fit", "contain")))


# ---------- el tiempo (weatherapi.com, como en el cliente) ----------
@action("weather")
async def weather(device, data, files):
    city = str(data.get("city", "")).strip()
    key = str(data.get("api_key", "")).strip() or os.environ.get("WEATHER_API_KEY", "")
    if not city or not key:
        raise DeviceError("Indica la ciudad y la clave de weatherapi.com.")
    animated = flag(data, "forecast")
    size = panel_size(data)

    def build():
        import weather_utils
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)  # weather_utils escribe en la carpeta actual
            try:
                maker = weather_utils.get_weather_gif if animated else weather_utils.get_weather_img
                # el dibujo original es de 16x16; despues se amplia al tamano del panel
                content = Path(maker(quote(city), quote(key), 16)).read_bytes()
            finally:
                os.chdir(previous)
        return content

    try:
        content = await asyncio.to_thread(build)
    except Exception as error:
        message = str(error).replace(key, "***").replace(quote(key), "***")
        raise DeviceError(f"No se pudo obtener el tiempo: {message}")
    if animated:
        await send_gif(device, make_gif(content, size))
    else:
        await send_png(device, make_png(content, size, pixelated=True))


# ---------- sonido y funciones experimentales ----------
@action("mic-type")
async def mic_type(device, data, files):
    value = integer(data, "value", 0, 255)
    await device.call(lambda: MusicSync().setMicType(value))


@action("image-rhythm")
async def image_rhythm(device, data, files):
    value = integer(data, "value", 0, 255)
    await device.call(lambda: MusicSync().sendImageRythm(value))


@action("dance")
async def dance(device, data, files):
    """Alterna valores de ritmo para animar el muneco que baila."""
    beats = integer(data, "beats", 2, 100, 20)
    for beat in range(beats):
        await device.call(lambda: MusicSync().sendImageRythm(1 + beat % 7))
        await asyncio.sleep(0.25)


@action("stop-rhythm")
async def stop_rhythm(device, data, files):
    await device.call(MusicSync().stopRythm)


@action("raw")
async def raw(device, data, files):
    """Envia bytes escritos a mano (usa MusicSync.sendRhythm, que manda el paquete tal cual)."""
    try:
        packet = bytearray.fromhex(str(data.get("hex", "")))
    except ValueError:
        raise DeviceError("Escribe bytes en hexadecimal, por ejemplo: 05 00 07 01 01")
    if not 1 <= len(packet) <= 4096:
        raise DeviceError("El paquete debe tener entre 1 y 4096 bytes.")
    await device.call(lambda: MusicSync().sendRhythm(0, packet))


@action("speed")
async def speed(device, data, files):
    value = integer(data, "value", 0, 255)
    await device.call(lambda: Common().setSpeed(value))


@action("joint")
async def joint(device, data, files):
    value = integer(data, "value", 0, 255)
    await device.call(lambda: Common().setJoint(value))


@action("location")
async def location(device, data, files):
    await device.call(System().getDeviceLocation)
