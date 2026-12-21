from uuid import uuid4
from datetime import timedelta

from jwt.exceptions import InvalidTokenError

from auth_security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token
)


# TEST 1: Password hashing
password = "DemoPassword@123"

hashed = hash_password(password)

assert hashed != password

print("PASS: Password hashed")


# TEST 2: Correct password
assert verify_password(password, hashed)

print("PASS: Correct password verified")


# TEST 3: Wrong password
assert not verify_password("wrong-password", hashed)

print("PASS: Wrong password rejected")


# TEST 4: Create and verify JWT
user_id = uuid4()
organization_id = uuid4()

token = create_access_token(
    user_id,
    organization_id
)

payload = decode_access_token(token)

assert payload["sub"] == str(user_id)

assert payload["organization_id"] == str(
    organization_id
)

print("PASS: JWT created and verified")


# TEST 5: Expired token
expired_token = create_access_token(
    user_id,
    organization_id,
    expires_in=timedelta(seconds=-1)
)

try:
    decode_access_token(expired_token)

except InvalidTokenError:
    print("PASS: Expired JWT rejected")

else:
    raise AssertionError("Expired token accepted")


# TEST 6: Tampered signature
parts = token.split(".")

parts[2] = (
    ("A" if parts[2][0] != "A" else "B")
    + parts[2][1:]
)

tampered_token = ".".join(parts)

try:
    decode_access_token(tampered_token)

except InvalidTokenError:
    print("PASS: Tampered JWT rejected")

else:
    raise AssertionError("Tampered token accepted")


print("ALL AUTHENTICATION CHECKS PASSED")