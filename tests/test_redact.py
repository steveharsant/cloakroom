import base64
import binascii
import json
import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cloakroom.redact import MARK, Redactor  # noqa: E402

SECRET = b"tok_TestOnly1234567890abcdefXYZ"


class RedactTest(unittest.TestCase):
    def setUp(self):
        self.r = Redactor([SECRET])

    def check(self, blob: bytes):
        out, n = self.r(blob)
        self.assertGreaterEqual(n, 1, blob)
        self.assertNotIn(SECRET, out)
        return out

    def test_literal(self):
        out = self.check(b"Authorization: Bearer " + SECRET + b"\n")
        self.assertIn(MARK, out)

    def test_hex(self):
        self.check(binascii.hexlify(SECRET))
        self.check(binascii.hexlify(SECRET).upper())

    def test_urlencoded_and_json(self):
        s = b'pa$$ "w0rd"/with+stuff&more'
        r = Redactor([s])
        for blob in (urllib.parse.quote(s.decode(), safe="").encode(),
                     urllib.parse.quote_plus(s.decode(), safe="").encode(),
                     json.dumps(s.decode()).encode()):
            out, n = r(blob)
            self.assertGreaterEqual(n, 1, blob)

    def test_base64_any_alignment(self):
        # e.g. HTTP basic auth: base64("user:" + secret)
        for prefix in (b"", b"u", b"us", b"user:", b"user:x"):
            for enc in (base64.b64encode, base64.urlsafe_b64encode):
                blob = enc(prefix + SECRET + b":tail")
                out, n = self.r(blob)
                self.assertGreaterEqual(n, 1, (prefix, blob))

    def test_reversed(self):
        self.check(SECRET[::-1])

    def test_innocent_output_untouched(self):
        text = b"HTTP/1.1 200 OK\ncontent-type: application/json\n{\"login\":\"steve\"}\n"
        out, n = self.r(text)
        self.assertEqual(n, 0)
        self.assertEqual(out, text)


if __name__ == "__main__":
    unittest.main()
