"""Ed25519 signatures over every file of a plugin folder."""

import base64
import binascii
import hashlib
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

SIGNATURE = "manifest.sig"


def keygen():
    """Return (private, public) keys as base64 text."""
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return base64.b64encode(private).decode(), base64.b64encode(public).decode()


def _message(directory):
    """List every file with its hash; a link would let content change unseen."""
    directory = Path(directory)
    lines = []
    for path in sorted(directory.rglob("*")):
        name = path.relative_to(directory).as_posix()
        if path.is_symlink():
            msg = f"Plugin folders cannot hold links: {name}"
            raise ValueError(msg)
        if path.is_file() and name != SIGNATURE:
            lines.append(f"{name}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n")
    return "".join(lines).encode()


def sign(directory, private):
    """Write manifest.sig for the folder."""
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private))
    signature = base64.b64encode(key.sign(_message(directory))).decode()
    (Path(directory) / SIGNATURE).write_text(signature + "\n")


def verify(directory, public_keys):
    """Return whether the folder is signed by one of the trusted keys."""
    try:
        signature = base64.b64decode((Path(directory) / SIGNATURE).read_text().strip())
        message = _message(directory)
    except (OSError, ValueError, binascii.Error):
        return False
    for public in public_keys:
        try:
            key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public))
            key.verify(signature, message)
        except (InvalidSignature, ValueError, binascii.Error):
            continue
        return True
    return False
