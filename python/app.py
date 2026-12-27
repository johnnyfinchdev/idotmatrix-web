#!/usr/bin/env python3
"""iDotMatrix Web: controla el panel desde el navegador.  python app.py [--demo] [--lan]"""
import argparse
import hmac
import logging
import secrets
import socket
import webbrowser
import threading

from flask import Flask, jsonify, make_response, redirect, request, send_from_directory

from actions import ACTIONS
from device import Device, DeviceError


def create_app(device, token=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

    @app.before_request
    def guard():
        if token is None:
            # solo local: evita que otra web llegue aqui mediante DNS rebinding
            host = request.host.rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost", "[::1]"):
                return jsonify(ok=False, error="Host no permitido."), 403
        else:
            given = request.args.get("token") or request.cookies.get("token") or ""
            if not hmac.compare_digest(given.encode(), token.encode()):
                return "Acceso denegado. Usa el enlace con ?token= que muestra la consola.", 403
        # una web ajena no puede anadir esta cabecera sin permiso CORS (evita CSRF)
        if request.method == "POST" and request.headers.get("X-IDM") != "1":
            return jsonify(ok=False, error="Peticion no permitida."), 403

    @app.get("/")
    def index():
        if token and request.args.get("token"):
            response = make_response(redirect("/"))
            response.set_cookie("token", token, httponly=True, samesite="Strict", max_age=2592000)
            return response
        return send_from_directory(app.static_folder, "index.html")

    def status():
        return {"connected": device.connected, "address": device.address, "demo": device.demo}

    @app.get("/api/status")
    def get_status():
        return jsonify(ok=True, **status())

    @app.post("/api/scan")
    def scan():
        return jsonify(ok=True, devices=device.run(device.scan, 40))

    @app.post("/api/connect")
    def connect():
        address = str((request.get_json(silent=True) or {}).get("address") or "auto").strip()
        device.run(lambda: device.connect(address), 60)
        return jsonify(ok=True, **status())

    @app.post("/api/disconnect")
    def disconnect():
        device.run(device.disconnect, 20)
        return jsonify(ok=True, **status())

    @app.post("/api/do/<name>")
    def do(name):
        function = ACTIONS.get(name)
        if function is None:
            return jsonify(ok=False, error="Orden desconocida."), 404
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = request.form.to_dict()
        files = {key: value.read() for key, value in request.files.items()}
        device.run(lambda: function(device, data, files))
        return jsonify(ok=True, **status())

    @app.errorhandler(DeviceError)
    def device_error(error):
        return jsonify(ok=False, error=str(error), **status()), 400

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(ok=False, error="Archivo demasiado grande (maximo 10 MB)."), 413

    @app.errorhandler(500)
    def internal(_error):
        return jsonify(ok=False, error="Error interno; mira la consola."), 500

    return app


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # no envia nada
            return probe.getsockname()[0]
        except OSError:
            return "IP-DE-ESTE-EQUIPO"


def main():
    parser = argparse.ArgumentParser(description="Web para paneles iDotMatrix")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--lan", action="store_true", help="permite entrar desde el movil (con token)")
    parser.add_argument("--demo", action="store_true", help="panel simulado, sin Bluetooth")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    logging.getLogger().setLevel(logging.INFO)  # la libreria lo deja en DEBUG

    token = secrets.token_urlsafe(12) if args.lan else None
    query = f"?token={token}" if token else ""
    url = f"http://127.0.0.1:{args.port}/{query}"
    print(f"\n  Abre: {url}")
    if args.lan:
        print(f"  Desde el movil (misma WiFi): http://{lan_ip()}:{args.port}/{query}")
    print()
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    create_app(Device(demo=args.demo), token).run(
        host="0.0.0.0" if args.lan else "127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
