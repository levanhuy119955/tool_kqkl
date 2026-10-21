"""Bảo vệ thông tin đăng nhập, phiên làm việc và chứng chỉ HTTPS."""

import hashlib
import ipaddress
import logging
import os
import secrets
import socket
from datetime import datetime, timedelta, timezone

import keyring
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from itsdangerous import BadSignature, URLSafeTimedSerializer

from web import settings

_fernet = None
_serializer = None


def _load_master_key():
    settings.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        encoded = keyring.get_password(settings.KEYRING_SERVICE, "master_key")
        if encoded:
            return encoded.encode("ascii")
        if settings.SECRET_KEY_PATH.exists():
            encoded = settings.SECRET_KEY_PATH.read_bytes().strip()
            Fernet(encoded)
            keyring.set_password(settings.KEYRING_SERVICE, "master_key", encoded.decode("ascii"))
            return encoded
        encoded = Fernet.generate_key().decode("ascii")
        keyring.set_password(settings.KEYRING_SERVICE, "master_key", encoded)
        return encoded.encode("ascii")
    except Exception as exc:
        if settings.SECRET_KEY_PATH.exists():
            encoded = settings.SECRET_KEY_PATH.read_bytes().strip()
            Fernet(encoded)
            logging.getLogger("ppc_web").warning(
                "Windows Credential Manager unavailable; PPC Web key is stored at %s.",
                settings.SECRET_KEY_PATH,
            )
            return encoded
        encoded = Fernet.generate_key()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(settings.SECRET_KEY_PATH, flags, 0o600)
        with os.fdopen(fd, "wb") as key_file:
            key_file.write(encoded)
        logging.getLogger("ppc_web").warning(
            "Windows Credential Manager unavailable (%s); PPC Web key is stored at %s.",
            type(exc).__name__,
            settings.SECRET_KEY_PATH,
        )
        return encoded


def initialize():
    global _fernet, _serializer
    key = _load_master_key()
    _fernet = Fernet(key)
    derived = hashlib.sha256(key + b"ppc-web-session").digest()
    _serializer = URLSafeTimedSerializer(derived, salt="ppc-web-session")


def hash_password(password, salt=None):
    salt_bytes = bytes.fromhex(salt) if salt else secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=2**14, r=8, p=1)
    return derived.hex(), salt_bytes.hex()


def verify_password(password, expected_hash, salt):
    actual, _ = hash_password(password, salt)
    return secrets.compare_digest(actual, expected_hash)


def encrypt_secret(value):
    if _fernet is None:
        initialize()
    return _fernet.encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value):
    if _fernet is None:
        initialize()
    return _fernet.decrypt(value.encode("ascii")).decode("utf-8")


def sign_session(session_id):
    if _serializer is None:
        initialize()
    return _serializer.dumps(session_id)


def unsign_session(value, max_age):
    if _serializer is None:
        initialize()
    try:
        return _serializer.loads(value, max_age=max_age)
    except BadSignature:
        return None


def sign_login_csrf(value):
    if _serializer is None:
        initialize()
    return _serializer.dumps({"login_csrf": value})


def verify_login_csrf(token):
    if _serializer is None:
        initialize()
    try:
        payload = _serializer.loads(token, max_age=900)
        return isinstance(payload, dict) and isinstance(payload.get("login_csrf"), str)
    except BadSignature:
        return False


def _local_addresses():
    addresses = {"127.0.0.1", "::1"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, type=socket.SOCK_STREAM):
            addresses.add(info[4][0].split("%", 1)[0])
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("192.0.2.1", 80))
            addresses.add(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    return addresses


def ensure_tls_certificate():
    settings.TLS_DIR.mkdir(parents=True, exist_ok=True)
    if settings.CERT_PATH.exists() and settings.KEY_PATH.exists():
        try:
            cert = x509.load_pem_x509_certificate(settings.CERT_PATH.read_bytes())
            serialization.load_pem_private_key(settings.KEY_PATH.read_bytes(), password=None)
            if cert.not_valid_after_utc > datetime.now(timezone.utc):
                return
        except (ValueError, TypeError):
            pass

    hostname = socket.gethostname()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)])
    sans = [x509.DNSName("localhost"), x509.DNSName(hostname)]
    for address in sorted(_local_addresses()):
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(address)))
        except ValueError:
            continue
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    key_bytes = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)
    for path, data in ((settings.KEY_PATH, key_bytes), (settings.CERT_PATH, cert_bytes)):
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_bytes(data)
        os.replace(temp_path, path)
