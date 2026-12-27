# iDotMatrix Web

Panel de control web, en Python, para pantallas iDotMatrix (IDM-*). Usa la misma librería que
[python3-idotmatrix-client](https://github.com/derkalle4/python3-idotmatrix-client) (`idotmatrix` 0.0.9).

## Requisitos
- Python 3.10 o superior.
- Un ordenador con Bluetooth LE cerca del panel (Windows, Linux o macOS; también Raspberry Pi).
- La app del móvil cerrada: el panel solo admite una conexión a la vez.

## Arrancar
- **Windows:** doble clic en `run.bat`
- **Linux / macOS:** `sh run.sh`

Se abre `http://127.0.0.1:5000`. Elige el tamaño del panel y pulsa **Conectar** (vacío = el primero que encuentre).

| Opción | Para qué |
|---|---|
| `--demo` | Probar la web sin panel |
| `--lan` | Entrar desde el móvil por la WiFi (usa el enlace con token que sale en la consola) |
| `--port 8080` | Cambiar de puerto |

En macOS el puerto 5000 suele estar ocupado por AirPlay: usa `--port 8080`. La primera vez hay que dar permiso de Bluetooth a la terminal.

## Notas
- `--lan` usa HTTP sin cifrar: solo en tu red de casa, nunca abierto a Internet.
- Las direcciones en macOS son un identificador largo en lugar de una MAC; usa **Buscar**.
- Si algo se cuelga: **Reiniciar**, o desenchufa el panel.
- El tiempo se dibuja en 16×16 y se amplía al tamaño de tu panel.
- El proyecto original está archivado por su autor, así que no habrá correcciones de la librería.

## Archivos
`app.py` (servidor), `actions.py` (órdenes), `device.py` (Bluetooth), `static/` (interfaz).
`weather_utils.py`, `fonts/Rain-DRM3.otf` y la licencia vienen del cliente original (GPLv3).
