import pytest

from backend.secrets.blocker import redact

SECRETS = [
    ("The admin password is Sommer2027!", "password", "Sommer2027!"),
    ("switch pw: Hunter22", "password", "Hunter22"),
    ("Das Kennwort lautet Blume99.", "password", "Blume99"),
    ("I set it at my password to 123456. Then the second floor went back online", "password", "123456"),
    ("Admin-Passwort auf Rosen2027 gesetzt.", "password", "Rosen2027"),
    # no clause end within 60 characters of the trigger
    ("The admin password is Sommer2027 so the team in the branch office can log in to the firewall again without "
     "calling us every morning", "password", "Sommer2027"),
    ("The guest wifi key is GastNetz2027 so visitors who wait in the lobby downstairs can finally get online again "
     "without asking reception", "wifi_key", "GastNetz2027"),
    ("Guest WLAN key is GastNetz2027", "wifi_key", "GastNetz2027"),
    ("used AKIAIOSFODNN7EXAMPLE for the backup bucket", "aws_access_key", "AKIAIOSFODNN7EXAMPLE"),
    ("token ghp_aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789", "github_token", "ghp_aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789"),
    ("api key: sk-proj-abcdefghijklmnopqrstuvwx", "api_key", "sk-proj-abcdefghijklmnopqrstuvwx"),
    ("Server=db1;User Id=sa;Password=Geheim123;", "connection_string", "Geheim123"),
    ("postgres://admin:S3cr3tPass@db.example.local/app", "connection_string", "S3cr3tPass"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n-----END RSA PRIVATE KEY-----", "private_key", "MIIEowIBAAKCAQEA"),
    ("left a note: Zx9Qw3Er7Ty1Ui5Op2As8Df4Gh", "high_entropy", "Zx9Qw3Er7Ty1Ui5Op2As8Df4Gh"),
]


@pytest.mark.parametrize("text,kind,secret", SECRETS)
def test_secret_is_detected_and_redacted(text, kind, secret):
    clean, findings = redact(text, "transcript")
    assert [f.kind for f in findings] == [kind]
    assert secret not in clean and f"[REDACTED:{kind}]" in clean


def test_spoken_secret_split_into_words_is_fully_redacted():
    # what faster-whisper actually wrote for samples/audio/tkt1007_secret.wav
    spoken = ("The admin password is summer 2027 and the new VPN key is KX9 MP2 VQ7 ZL, finished at 10:50, resolved.")
    clean, findings = redact(spoken)
    assert [f.kind for f in findings] == ["password", "api_key"]
    assert not any(part in clean for part in ("summer", "2027", "KX9", "MP2", "VQ7"))
    assert "finished at 10:50, resolved." in clean


def test_punctuation_glued_to_a_secret_is_redacted_with_it():
    clean, findings = redact("The admin password is Sommer2027! and the new VPN key is kX9mP2vQ7zL.")
    assert clean == "The admin password is [REDACTED:password] and the new VPN key is [REDACTED:api_key]."


def test_ordinary_service_notes_are_not_flagged():
    note = ("Serial SN-8F3K29XQ7LMN2P4R, asset AST-2201, started 9:15. The password was changed by the "
            "customer, password reset done. Router password reset to the factory default. The password was changed by the customer yesterday so "
            "nobody on the team in the branch office needs to do anything about the firewall now. The pin is bent. Appointment 451791e5-d61a-4965-9914-ecaf017f4b59.")
    assert redact(note)[1] == []


def test_findings_hold_no_part_of_the_secret():
    _, findings = redact("The admin password is Sommer2027!", "transcript")
    assert findings[0].model_dump() == {"kind": "password", "field": "transcript"}


def test_redaction_markers_do_not_trigger_again():
    clean, _ = redact("the password is Sommer2027!")
    assert redact(clean)[1] == []
