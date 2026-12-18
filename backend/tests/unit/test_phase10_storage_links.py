"""IHSA 2.0 Phase 10: signed download links and the S3-compatible storage backend (no database)."""

from uuid import uuid4

import boto3
import pytest
from moto import mock_aws

from app.documents import links
from app.documents.storage import S3FileStorage, StorageError

SECRET = "unit-test-secret-that-is-long-enough-1234"


def test_a_signed_link_round_trips_and_expires():
    doc, user, jti = uuid4(), uuid4(), uuid4()
    token, expires = links.sign(SECRET, doc, user, jti, 300, now=1_000)
    assert expires == 1_300
    claims = links.verify(SECRET, token, now=1_299)
    assert (claims.document_id, claims.user_id, claims.token_jti) == (doc, user, jti)
    with pytest.raises(links.LinkError) as err:
        links.verify(SECRET, token, now=1_300)
    assert err.value.reason == "EXPIRED"


@pytest.mark.parametrize("mutate, reason", [
    (lambda t: t[:-2] + ("AA" if not t.endswith("AA") else "BB"), "BAD_SIGNATURE"),
    (lambda t: "x" + t, "BAD_SIGNATURE"),
    (lambda t: t.replace(".", ""), "MALFORMED"),
    (lambda t: "", "MALFORMED"),
])
def test_tampered_links_are_refused(mutate, reason):
    token, _ = links.sign(SECRET, uuid4(), uuid4(), uuid4(), 300)
    with pytest.raises(links.LinkError) as err:
        links.verify(SECRET, mutate(token))
    assert err.value.reason == reason


def test_a_link_signed_with_another_secret_is_refused():
    token, _ = links.sign("another-secret-of-sufficient-length-000", uuid4(), uuid4(), uuid4(), 300)
    with pytest.raises(links.LinkError):
        links.verify(SECRET, token)


def test_changing_the_document_in_a_link_breaks_the_signature():
    token, _ = links.sign(SECRET, uuid4(), uuid4(), uuid4(), 300)
    other, _ = links.sign(SECRET, uuid4(), uuid4(), uuid4(), 300)
    forged = other.split(".")[0] + "." + token.split(".")[1]
    with pytest.raises(links.LinkError):
        links.verify(SECRET, forged)


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="ihsa-test")
        yield S3FileStorage("ihsa-test", client=client, server_side_encryption="AES256")


def test_s3_storage_saves_reads_and_deletes_under_validated_keys(s3):
    key = s3.new_key()
    s3.save(key, b"%PDF-1.7 synthetic")
    assert s3.read(key) == b"%PDF-1.7 synthetic"
    head = s3.client.head_object(Bucket="ihsa-test", Key=key)
    assert head["ServerSideEncryption"] == "AES256"
    s3.delete(key)
    with pytest.raises(StorageError):
        s3.read(key)
    assert s3.new_key(quarantine=True).startswith("quarantine/")


@pytest.mark.parametrize("key", ["../etc/passwd", "uploads/../../x", "uploads/not-a-uuid", "public/" + str(uuid4())])
def test_s3_storage_refuses_keys_it_did_not_make(s3, key):
    for call in (lambda: s3.save(key, b"x"), lambda: s3.read(key), lambda: s3.delete(key)):
        with pytest.raises(StorageError):
            call()


def test_s3_storage_never_overwrites_an_object(s3):
    key = s3.new_key()
    s3.save(key, b"first")
    with pytest.raises(StorageError):
        s3.save(key, b"second")
    assert s3.read(key) == b"first"


def test_public_bucket_settings_are_reported(s3):
    assert s3.public_access_findings() == []
    s3.client.put_bucket_acl(Bucket="ihsa-test", ACL="public-read")
    assert "bucket ACL grants access to everyone" in s3.public_access_findings()
