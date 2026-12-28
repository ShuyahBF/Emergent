"""Code à usage unique d'une application d'authentification (RFC 6238 : SHA-1, 6 chiffres, 30 secondes)."""
import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
from urllib.parse import quote

import segno

PAS_S = 30


def nouveau_secret() -> str:
    """Secret de 160 bits, écrit en base 32 (ce que l'application d'authentification attend)."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code(secret: str, pas: int) -> str:
    empreinte = hmac.new(base64.b32decode(secret), struct.pack(">Q", pas), hashlib.sha1).digest()
    debut = empreinte[-1] & 15
    return f"{(struct.unpack('>I', empreinte[debut:debut + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def verifier(secret: str, saisi: str, dernier_pas: int = 0, maintenant=None):
    """Rend le « pas » accepté (une avance ou un retard de 30 s est toléré), sinon None. Un code déjà utilisé est refusé."""
    actuel = int((maintenant if maintenant is not None else time.time()) // PAS_S)
    for pas in (actuel - 1, actuel, actuel + 1):
        if pas > dernier_pas and hmac.compare_digest(code(secret, pas), str(saisi)):
            return pas
    return None


def adresse(secret: str, compte: str = "super-admin") -> str:
    """Adresse « otpauth » : lue par l'application d'authentification (QR code ou lien)."""
    return f"otpauth://totp/{quote('Pollen-i:' + compte)}?secret={secret}&issuer=Pollen-i"


def codes_de_secours(nombre: int = 8) -> list:
    return [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(nombre)]


def qr(secret: str, compte: str = "super-admin") -> str:
    """QR code (image PNG en « data: ») à scanner avec l'application d'authentification."""
    image = io.BytesIO()
    segno.make(adresse(secret, compte), error="m").save(image, kind="png", scale=5, border=3)
    return "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()
