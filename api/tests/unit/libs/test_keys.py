"""Keys derived from the master key stay the same across releases."""

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from libs.keys import derive_key

SAVED_BEFORE_THE_RENAME = "v1:OCRJEp_oV4vdtl2-zK2CIyh_zMutHIWa4zyTqAH4SSMprL6FrPzBL73361SdMrT47OE3txig"


def test_credentials_saved_before_the_rename_can_be_read() -> None:
    """Fails when the salt, the purpose, or the derivation changes: every install would lose its credentials."""
    cipher = AesGcmCredentialCipher(derive_key("k" * 40, "provider-credentials"))

    assert cipher.decrypt(SAVED_BEFORE_THE_RENAME, "ctx") == "sk-saved-before-the-rename"
