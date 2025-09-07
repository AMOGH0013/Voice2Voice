import secrets

SECRET_KEY = secrets.token_hex(32)  # Generates a secure secret key
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60
