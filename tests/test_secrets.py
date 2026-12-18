import unittest

from agent_reliability.checks.secrets import is_placeholder, luhn_ok, scan

# Token-shaped strings are built at run time so no real-looking token sits in this repo.
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
GITHUB = "ghp_" + "a1B2c3D4e5F6" * 3
ANTHROPIC = "sk-ant-" + "api03-" + "Zz9Yy8Xx7Ww6Vv5Uu4Tt3"
STRIPE = "sk_live_" + "4eC39HqLyjWDarjtT1zdp7dc"
SLACK = "xoxb-" + "1234567890-abcdefghij"
GOOGLE = "AIza" + "SyA1B2C3D4E5F6G7H8I9J0K1L2M3N4O5P6Q"
JWT = "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0" + ".dBjftJeZ4CVPmB92K27uhbUJU1p1r"
KEY_BLOCK = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIabc123\n-----END " + "RSA PRIVATE KEY-----"


def ids(text, **kwargs):
    return [item["id"] for item in scan(text, **kwargs)]


class Detectors(unittest.TestCase):
    def test_provider_tokens(self):
        self.assertEqual(ids(f"key {AWS}"), ["aws-access-key"])
        self.assertEqual(ids(f"t={GITHUB}"), ["github-token"])
        self.assertEqual(ids(ANTHROPIC), ["anthropic-key"])
        self.assertEqual(ids(STRIPE), ["stripe-key"])
        self.assertEqual(ids(SLACK), ["slack-token"])
        self.assertEqual(ids(GOOGLE), ["google-api-key"])
        self.assertEqual(ids(JWT), ["jwt"])
        self.assertEqual(ids(KEY_BLOCK), ["private-key"])

    def test_url_password_wins_over_email(self):
        found = scan("postgres://agent:Sup3rS3cretPw@db.example.com/x")
        self.assertEqual([f["id"] for f in found], ["url-password"])

    def test_bearer_and_assignment(self):
        self.assertEqual(ids("Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123"), ["bearer-token"])
        self.assertEqual(ids("DB_PASSWORD=hunter2hunter2"), ["secret-assignment"])

    def test_placeholders_are_not_secrets(self):
        for text in (
            "password=changeme123", "API_KEY=${API_KEY}", "token: <your-token-here>",
            "secret = os.environ['SECRET']", "password=xxxxxxxxxx", "api_key=YOUR_API_KEY_HERE",
            "Bearer ${DOCS_TOKEN}00000000000",
        ):
            self.assertEqual(ids(text), [], text)

    def test_plain_words_and_slugs_are_not_secrets(self):
        self.assertEqual(ids("secret_name=webhook-secret"), [])
        self.assertEqual(ids("token_field=authorization"), [])

    def test_function_calls_are_not_secrets_even_in_prose(self):
        self.assertEqual(ids("an assignment like `token = get_token()` is code"), [])
        self.assertEqual(ids("password: hunter2hunter2"), ["secret-assignment"])

    def test_urls_assigned_to_secret_named_variables_are_not_secrets(self):
        self.assertEqual(ids('static TOKEN_URL = "https://auth.example.com/oauth/token";'), [])
        self.assertEqual(ids('export const API_KEY_URL = "https://ai.example.com/keys";'), [])

    def test_prefixed_placeholders(self):
        self.assertEqual(ids("PRIVATE_KEY=0xyour_private_key_here_please"), [])
        self.assertEqual(ids("api_key=paste_key_here"), [])
        self.assertEqual(ids("PRIVATE_KEY=0x4f3a9c8e1b7d2a65"), ["secret-assignment"])

    def test_long_numbers_are_not_cards_unless_they_look_like_cards(self):
        self.assertEqual(ids('{"id": 4111111111111}'), [])  # 13 digits, passes the check digit by chance
        self.assertEqual(ids("x 3111111111111111 y"), [])  # 16 digits, no issuer starts with 31
        self.assertEqual(ids("amex 378282246310005 end"), ["credit-card"])
        self.assertEqual(ids("mc 5555555555554444 end"), ["credit-card"])

    def test_card_ssn_phone_email(self):
        self.assertEqual(ids("card 4111 1111 1111 1111 end"), ["credit-card"])
        self.assertEqual(ids("card 4111 1111 1111 1112 end"), [])
        self.assertEqual(ids("ssn 123-45-6789"), ["ssn"])
        self.assertEqual(ids("ssn 000-12-3456"), [])
        self.assertEqual(ids("call 619-555-0100"), ["us-phone"])
        self.assertEqual(ids("mail jane@example.com"), ["email"])

    def test_ignore_list(self):
        self.assertEqual(ids("mail jane@example.com", ignore=("email",)), [])

    def test_line_numbers(self):
        found = scan("a\nb\npassword=hunter2hunter2\n")
        self.assertEqual(found[0]["line"], 3)

    def test_code_mode_needs_a_quoted_value(self):
        code = 'token = get_token(1)\nsecrets = {"secrets": secrets.run,}\npassword = "hunter2hunter2"\n'
        self.assertEqual(ids(code, code=True), ["secret-assignment"])
        self.assertEqual(ids(code, code=True)[0], "secret-assignment")
        self.assertEqual(scan(code, code=True)[0]["line"], 3)
        self.assertEqual(ids("password = hunter2hunter2", code=False), ["secret-assignment"])

    def test_empty_text(self):
        self.assertEqual(scan(""), [])


class Helpers(unittest.TestCase):
    def test_luhn(self):
        self.assertTrue(luhn_ok("4111111111111111"))
        self.assertFalse(luhn_ok("4111111111111112"))

    def test_is_placeholder(self):
        self.assertTrue(is_placeholder("changeme"))
        self.assertTrue(is_placeholder("${X}"))
        self.assertFalse(is_placeholder("hunter2hunter2"))


if __name__ == "__main__":
    unittest.main()
