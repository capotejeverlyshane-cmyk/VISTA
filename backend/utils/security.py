import os
from datetime import datetime, timedelta
from typing import Optional
import bcrypt
import hashlib
from jose import jwt, JWTError
from dotenv import load_dotenv

utils_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.dirname(utils_dir)
parent_dir = os.path.dirname(backend_dir)
load_dotenv(os.path.join(backend_dir, '.env'))
load_dotenv(os.path.join(parent_dir, '.env'))
load_dotenv()

# JWT Settings
SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "fallback-secret-change-me-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 # 1 day

# Password Hashing Settings
# Pepper is a secret key combined with the password before hashing
PASSWORD_PEPPER = os.environ.get("PASSWORD_PEPPER", "fallback-pepper-change-me-in-production")

def get_peppered_password(password: str) -> bytes:
    """Concatenates the password with the secret pepper and encodes to bytes."""
    return f"{password}{PASSWORD_PEPPER}".encode('utf-8')

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain password against a salted & peppered hash."""
    if hashed_password.startswith("v2:"):
        material = hashlib.sha256(get_peppered_password(plain_password)).hexdigest().encode()
        return bcrypt.checkpw(material, hashed_password[3:].encode())
    peppers = [
        PASSWORD_PEPPER,
        "fallback-pepper-change-me-in-production",
        "yourpepperhere",
        "",
    ]
    for pepper in set(peppers):
        peppered_password = f"{plain_password}{pepper}".encode('utf-8')
        try:
            if bcrypt.checkpw(peppered_password, hashed_password.encode('utf-8')):
                return True
        except Exception:
            continue
    return False

def get_password_hash(password: str) -> str:
    """Hashes the password with salt (bcrypt automatic) and pepper."""
    peppered_password = get_peppered_password(password)
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(hashlib.sha256(peppered_password).hexdigest().encode(), salt)
    return "v2:" + hashed.decode("utf-8")

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Creates a JWT token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt
