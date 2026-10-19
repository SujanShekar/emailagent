import base64
import hashlib
import unittest

from app.auth.pkce import (
    generate_code_challenge,
    generate_code_verifier,
    generate_pkce_pair,
)


class TestPKCE(unittest.TestCase):
    def test_code_verifier_length_and_charset(self):
        verifier = generate_code_verifier(64)
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        # Check no padding '='
        self.assertNotIn("=", verifier)

    def test_code_challenge_calculation(self):
        # RFC 7636 Appendix B example test
        # verifier: dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk
        # challenge: E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM
        test_verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        expected_challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        challenge = generate_code_challenge(test_verifier)
        self.assertEqual(challenge, expected_challenge)

    def test_generate_pkce_pair(self):
        verifier, challenge = generate_pkce_pair()
        self.assertTrue(len(verifier) >= 43)
        self.assertTrue(len(challenge) > 0)
        self.assertEqual(challenge, generate_code_challenge(verifier))


if __name__ == "__main__":
    unittest.main()
