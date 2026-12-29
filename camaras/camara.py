"""Cámaras simuladas: en cada ejecución envía una foto por zona al gateway.

Kubernetes lo lanza como CronJob (una vez por minuto).
Si un pod del gateway falla, reintenta y el Service lo manda a otro pod.
"""
import os
import random
import sys
import time
from pathlib import Path

import requests

GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://epis-gateway").rstrip("/")
ZONAS = [z.strip() for z in os.environ.get("ZONAS", "andamios").split(",") if z.strip()]
FOTOS_DIR = Path(os.environ.get("FOTOS_DIR", Path(__file__).parent / "fotos"))
REINTENTOS = int(os.environ.get("REINTENTOS", "3"))

TIPOS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def enviar(foto: Path, zona: str) -> bool:
    for intento in range(1, REINTENTOS + 1):
        try:
            with foto.open("rb") as f:
                r = requests.post(
                    f"{GATEWAY_URL}/foto",
                    data={"zona": zona},
                    files={"imagen": (foto.name, f, TIPOS[foto.suffix.lower()])},
                    timeout=15,
                )
            if r.status_code == 201:
                info = r.json()
                print(f"[OK] {zona}: {foto.name} -> {info['clave']} (atendido por {info['pod']})", flush=True)
                return True
            print(f"[ERROR {r.status_code}] {zona}: {r.text}", flush=True)
            if r.status_code < 500:
                return False  # error nuestro: reintentar no sirve
        except requests.RequestException as e:
            print(f"[REINTENTO {intento}/{REINTENTOS}] {zona}: {e}", flush=True)
        time.sleep(2 * intento)
    return False


def main() -> int:
    fotos = [p for p in FOTOS_DIR.iterdir() if p.suffix.lower() in TIPOS] if FOTOS_DIR.is_dir() else []
    if not fotos:
        print(f"No hay fotos .jpg/.png en {FOTOS_DIR}", flush=True)
        return 1

    enviadas = sum(enviar(random.choice(fotos), zona) for zona in ZONAS)
    print(f"Enviadas {enviadas}/{len(ZONAS)} fotos", flush=True)
    return 0 if enviadas == len(ZONAS) else 1


if __name__ == "__main__":
    sys.exit(main())
