"""Token checks: the only thing the API trusts from a browser is a signed, unexpired token for this audience."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

from fuelco2_api.auth import DevVerifier, JwtVerifier, LocalVerifier, from_settings
from fuelco2_api.errors import ApiError
from fuelco2_api.settings import Settings

from .helpers import SECRET, token


def test_a_valid_token_gives_the_user_id():
    assert JwtVerifier(SECRET, ["HS256"]).user_id(token("user-1")) == "user-1"


@pytest.mark.parametrize("bad", ["", "abc", "a.b.c", "Bearer x"])
def test_malformed_tokens_are_refused(bad):
    with pytest.raises(ApiError) as e:
        JwtVerifier(SECRET, ["HS256"]).user_id(bad)
    assert e.value.code == "unauthorised" and e.value.status == 401


def test_expired_wrong_secret_and_wrong_audience_are_refused():
    v = JwtVerifier(SECRET, ["HS256"], leeway_s=0)
    for t in (token("u", exp_in=-5), token("u", secret="another-secret-that-is-long-enough-123456"), token("u", aud="anon")):
        with pytest.raises(ApiError):
            v.user_id(t)


def test_a_token_without_sub_or_exp_is_refused():
    v = JwtVerifier(SECRET, ["HS256"])
    for claims in ({"aud": "authenticated", "exp": int(time.time()) + 60}, {"aud": "authenticated", "sub": "u"}):
        with pytest.raises(ApiError):
            v.user_id(jwt.encode(claims, SECRET, algorithm="HS256"))


def test_the_none_algorithm_is_not_accepted():
    forged = jwt.encode({"sub": "admin", "aud": "authenticated", "exp": int(time.time()) + 60}, None, algorithm="none")
    with pytest.raises(ApiError):
        JwtVerifier(SECRET, ["HS256"]).user_id(forged)


def test_an_hs256_token_is_not_accepted_where_only_es256_is_configured():
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    v = JwtVerifier(pub, ["ES256"])
    good = jwt.encode({"sub": "u", "aud": "authenticated", "exp": int(time.time()) + 60}, key, algorithm="ES256")
    assert v.user_id(good) == "u"
    with pytest.raises(ApiError):
        v.user_id(token("u"))                              # the key-confusion attack: sign with HS256 using the public key as the secret


def test_dev_verifier_is_refused_in_production():
    with pytest.raises(RuntimeError):
        Settings(auth_mode="dev", environment="production")
    assert DevVerifier().user_id("dev:bob") == "bob"
    with pytest.raises(ApiError):
        DevVerifier().user_id("bob")


def test_verifier_needs_its_configuration():
    with pytest.raises(RuntimeError):
        from_settings(Settings(auth_mode="secret", jwt_secret=None))
    with pytest.raises(RuntimeError):
        from_settings(Settings(auth_mode="jwks", supabase_url=None))
    assert from_settings(Settings(auth_mode="jwks", supabase_url="https://x.supabase.co")) is not None


def test_local_mode_is_a_personal_install_and_never_silently_public():
    with pytest.raises(RuntimeError):
        Settings(auth_mode="local", environment="production")                       # refused unless the personal-install compose file says so
    assert Settings(auth_mode="local", environment="production", allow_local_auth=True).auth_mode == "local"
    assert Settings(auth_mode="local", environment="development").auth_mode == "local"
    assert isinstance(from_settings(Settings(auth_mode="local", environment="development")), LocalVerifier)
    assert LocalVerifier().user_id("local:madhu") == "madhu"


@pytest.mark.parametrize("bad", ["", "madhu", "dev:madhu", "local:", "local:Madhu", "local:a b", "local:../x", "local:" + "a" * 33, "local:a;b"])
def test_local_mode_refuses_odd_names_and_other_modes_tokens(bad):
    with pytest.raises(ApiError):
        LocalVerifier().user_id(bad)


def test_a_local_token_is_not_accepted_by_the_other_modes():
    with pytest.raises(ApiError):
        DevVerifier().user_id("local:madhu")
    with pytest.raises(ApiError):
        JwtVerifier(SECRET, ["HS256"]).user_id("local:madhu")
