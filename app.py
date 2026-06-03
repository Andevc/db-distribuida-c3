"""
app.py — Inicialización Flask del Coordinador M1
QuickShip Nacional — Nodo Coordinador M1
"""

import logging
import os

from flask import Flask

from routes import register_routes


logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')


def create_app():
    """Crea la aplicación Flask y registra sus rutas."""
    app = Flask(__name__)
    app.secret_key = os.environ.get('FLASK_SECRET', 'devkey')
    register_routes(app)
    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
