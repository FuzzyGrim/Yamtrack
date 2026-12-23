"""Passphrase encryption of backup files: scrypt, then AES-GCM in 1 MiB chunks.

Each chunk's nonce holds its number and whether it is the last one, so a cut,
reordered or extended file fails to decrypt.
"""

import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"MLBK1"
CHUNK = 1 << 20
TAG = 16


def _cipher(passphrase, salt):
    if not passphrase:
        msg = "ML_BACKUP_PASSPHRASE is not set"
        raise ValueError(msg)
    key = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())
    return AESGCM(key)


def _nonce(prefix, number, *, last):
    return prefix + number.to_bytes(4, "big") + bytes([last])


def encrypt_file(source, target, passphrase):
    """Write an encrypted copy of source to target."""
    salt, prefix = os.urandom(16), os.urandom(7)
    cipher = _cipher(passphrase, salt)
    with Path(source).open("rb") as plain, Path(target).open("wb") as out:
        out.write(MAGIC + salt + prefix)
        chunk, number = plain.read(CHUNK), 0
        while True:
            following = plain.read(CHUNK)
            sealed = cipher.encrypt(
                _nonce(prefix, number, last=not following), chunk, None
            )
            out.write(len(sealed).to_bytes(4, "big") + sealed)
            if not following:
                return
            chunk, number = following, number + 1


def decrypt_file(source, target, passphrase):
    """Write the decrypted copy of source to target, or raise ValueError."""
    bad = "Wrong passphrase, or the file is damaged"
    with Path(source).open("rb") as sealed, Path(target).open("wb") as out:
        header = sealed.read(len(MAGIC) + 23)
        if not header.startswith(MAGIC):
            msg = "Not an encrypted MediaLedger backup"
            raise ValueError(msg)
        salt, prefix = header[len(MAGIC) : -7], header[-7:]
        cipher = _cipher(passphrase, salt)
        size, number = sealed.read(4), 0
        while size:
            length = int.from_bytes(size, "big")
            if length > CHUNK + TAG:
                raise ValueError(bad)
            block = sealed.read(length)
            size = sealed.read(4)
            try:
                out.write(
                    cipher.decrypt(_nonce(prefix, number, last=not size), block, None)
                )
            except InvalidTag as e:
                raise ValueError(bad) from e
            number += 1
        if not number:
            raise ValueError(bad)
