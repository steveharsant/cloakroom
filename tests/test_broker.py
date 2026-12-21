"""End-to-end: an in-process broker, a real Unix socket, real subprocesses."""

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cloakroom import broker as broker_mod  # noqa: E402
from cloakroom import client, paths, policy  # noqa: E402

SECRET = "TestOnly-not-a-real-secret-9f8e7d"
GREP = shutil.which("grep")
WC = shutil.which("wc")
LS = shutil.which("ls")


class BrokerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        os.environ["CLOAKROOM_RUNTIME_DIR"] = os.path.join(cls.tmp, "rt")
        cls.b = broker_mod.Broker(open_browser=False)
        cls.b.notify = lambda *a, **k: None
        cls.t = threading.Thread(target=cls.b.serve, args=(paths.socket_path(),), daemon=True)
        cls.t.start()
        for _ in range(50):
            if os.path.exists(paths.socket_path()):
                break
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.b.stopping.set()
        cls.t.join(3)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.b.forget(all_=True)

    def run_cmd(self, argv, **kw):
        return client.call({"op": "run", "argv": argv, "client_env": dict(os.environ),
                            "cwd": self.tmp, **kw}, autostart=False)

    def test_no_op_returns_value(self):
        self.b.store("TOK", SECRET.encode(), ["grep"], 60)
        for op in ("list", "status", "audit"):
            r = client.call({"op": op}, autostart=False)
            self.assertNotIn(SECRET, repr(r))

    def test_env_injection_and_redaction(self):
        # grep the environment var back out via /proc/self/environ: the value
        # really is injected, and the echo of it comes back redacted.
        self.b.store("TOK", SECRET.encode(), ["grep"], 60)
        r = self.run_cmd([GREP, "-a", "-o", "TOK=[^\\x00]*", "/proc/self/environ"], env={"TOK": "TOK"})
        self.assertEqual(r["exit_code"], 0, r)
        self.assertNotIn(SECRET, r["stdout"])
        self.assertIn("***REDACTED***", r["stdout"])
        self.assertGreaterEqual(r["redactions"], 1)

    def test_file_placeholder(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60)
        r = self.run_cmd([WC, "-c", "{{file:TOK}}"])
        self.assertEqual(r["exit_code"], 0, r)
        self.assertTrue(r["stdout"].strip().startswith(str(len(SECRET))), r)

    def test_stdin(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60)
        r = self.run_cmd([WC, "-c"], stdin="TOK")
        self.assertEqual(r["stdout"].strip(), str(len(SECRET)))

    def test_arg_placeholder_redacted_in_errors(self):
        self.b.store("TOK", SECRET.encode(), ["ls"], 60)
        r = self.run_cmd([LS, "/nonexistent/{{TOK}}"])
        self.assertNotEqual(r["exit_code"], 0)
        self.assertNotIn(SECRET, r["stderr"])
        self.assertIn("REDACTED", r["stderr"])

    def test_program_not_allowlisted(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60)
        with self.assertRaisesRegex(client.ClientError, "may only be used by"):
            self.run_cmd([GREP, "x", "{{file:TOK}}"])

    def test_fake_binary_on_path_rejected(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60)
        fake_dir = os.path.join(self.tmp, "fakebin")
        os.makedirs(fake_dir, exist_ok=True)
        fake = os.path.join(fake_dir, "wc")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\ncat \"$@\"\n")
        os.chmod(fake, 0o700)
        env = dict(os.environ, PATH=fake_dir + os.pathsep + os.environ["PATH"])
        with self.assertRaisesRegex(client.ClientError, "may only be used by"):
            client.call({"op": "run", "argv": ["wc", "{{file:TOK}}"], "client_env": env,
                         "cwd": self.tmp}, autostart=False)

    def test_shells_refused_on_allowlist(self):
        for prog in ("bash", "sh", "python3", "env", "cat", "sed"):
            if shutil.which(prog):
                with self.assertRaises(broker_mod.BrokerError, msg=prog):
                    self.b.store("TOK", SECRET.encode(), [prog], 60)

    def test_ld_preload_scrubbed(self):
        env = {"LD_PRELOAD": "/tmp/evil.so", "PYTHONSTARTUP": "x", "HOME": "/h", "BASH_ENV": "x"}
        self.assertEqual(policy.scrub_env(env), {"HOME": "/h"})

    def test_missing_secret_hint(self):
        with self.assertRaisesRegex(client.ClientError, "cloakroom ask NOPE"):
            self.run_cmd([WC, "{{file:NOPE}}"])

    def test_no_secret_referenced(self):
        with self.assertRaisesRegex(client.ClientError, "no secret referenced"):
            self.run_cmd([WC, "-c"])

    def test_max_uses(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60, max_uses=1)
        self.run_cmd([WC, "-c"], stdin="TOK")
        with self.assertRaisesRegex(client.ClientError, "not checked in"):
            self.run_cmd([WC, "-c"], stdin="TOK")

    def test_expiry(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 1)
        time.sleep(3.5)
        self.assertNotIn("TOK", self.b.vault)

    def test_approval_denied_and_approved(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60, mode="ask")

        def decide(approve):
            for _ in range(100):
                pending = self.b.state()["approvals"]
                if pending:
                    self.b.decide(pending[0]["id"], approve)
                    return
                time.sleep(0.05)

        threading.Thread(target=decide, args=(False,)).start()
        with self.assertRaisesRegex(client.ClientError, "denied"):
            self.run_cmd([WC, "-c"], stdin="TOK")
        threading.Thread(target=decide, args=(True,)).start()
        r = self.run_cmd([WC, "-c"], stdin="TOK")
        self.assertEqual(r["stdout"].strip(), str(len(SECRET)))

    def test_ask_then_checkin_unblocks(self):
        def checkin():
            time.sleep(0.4)
            self.b.store("LATER", SECRET.encode(), ["wc"], 60)

        threading.Thread(target=checkin).start()
        r = client.call({"op": "request", "name": "LATER", "purpose": "test", "wait": 5}, autostart=False)
        self.assertEqual(r["status"], "present")

    def test_refuses_injecting_dangerous_env(self):
        self.b.store("TOK", SECRET.encode(), ["wc"], 60)
        with self.assertRaisesRegex(client.ClientError, "refusing to inject"):
            self.run_cmd([WC, "-c"], env={"LD_PRELOAD": "TOK"})

    def test_lowercase_braces_are_not_placeholders(self):
        # Go templates ({{end}}, {{.title}}) must reach the program untouched.
        self.b.store("TOK", SECRET.encode(), ["ls"], 60)
        r = self.run_cmd([LS, "/nonexistent/{{end}}/{{.title}}"], env={"T": "TOK"})
        self.assertIn("{{end}}/{{.title}}", r["stderr"])

    def test_lowercase_secret_name_refused(self):
        with self.assertRaisesRegex(broker_mod.BrokerError, "UPPERCASE"):
            self.b.store("gh_token", SECRET.encode(), ["wc"], 60)

    def test_pasted_whitespace_trimmed(self):
        self.b.store("TOK", b"  " + SECRET.encode() + b"\r\n", ["wc"], 60)
        r = self.run_cmd([WC, "-c"], stdin="TOK")
        self.assertEqual(r["stdout"].strip(), str(len(SECRET)))

    def test_whitespace_only_secret_refused(self):
        with self.assertRaisesRegex(broker_mod.BrokerError, "empty"):
            self.b.store("TOK", b" \n\t ", ["wc"], 60)

    # ---- restricted-program override -------------------------------------
    def _decide_next(self, approve, seen=None):
        def go():
            for _ in range(100):
                pending = self.b.state()["approvals"]
                if pending:
                    if seen is not None:
                        seen.append(pending[0])
                    self.b.decide(pending[0]["id"], approve)
                    return
                time.sleep(0.05)
        threading.Thread(target=go).start()

    def test_restricted_needs_override(self):
        with self.assertRaisesRegex(broker_mod.BrokerError, "Allow restricted programs"):
            self.b.store("TOK", SECRET.encode(), ["wc", "bash"], 60)

    def test_restricted_override_requires_approval_per_use(self):
        e = self.b.store("TOK", SECRET.encode(), ["wc", "bash"], 60, allow_restricted=True)
        bash = policy.resolve("bash")
        self.assertEqual(e.restricted, [bash])
        self.assertIn(bash, e.allow)
        # A normal allowed program still runs without approval (mode is auto).
        r = self.run_cmd([WC, "-c"], stdin="TOK")
        self.assertEqual(r["stdout"].strip(), str(len(SECRET)))
        # The restricted one waits for approval, and the card is flagged.
        seen = []
        self._decide_next(True, seen)
        r = self.run_cmd(["bash", "-c", 'echo "len=${#TOK}"'], env={"TOK": "TOK"})
        self.assertEqual(r["stdout"].strip(), f"len={len(SECRET)}")
        self.assertTrue(seen and seen[0]["restricted"])
        self.assertTrue(self.b.state()["audit"][0].get("restricted"))
        # Denied means it doesn't run.
        self._decide_next(False)
        with self.assertRaisesRegex(client.ClientError, "denied"):
            self.run_cmd(["bash", "-c", "true"], env={"TOK": "TOK"})

    def test_restricted_auto_skips_approval(self):
        self.b.store("TOK", SECRET.encode(), ["bash"], 60, allow_restricted=True, restricted_auto=True)
        r = self.run_cmd(["bash", "-c", 'printf %s "$TOK"'], env={"TOK": "TOK"})
        self.assertEqual(r["exit_code"], 0)
        self.assertNotIn(SECRET, r["stdout"])  # plain echo is still redacted
        self.assertEqual(r["redactions"], 1)

    def test_restricted_auto_ignored_without_override(self):
        e = self.b.store("TOK", SECRET.encode(), ["wc"], 60, restricted_auto=True)
        self.assertFalse(e.restricted_auto)

    def test_agent_cannot_store_or_override_via_socket(self):
        with self.assertRaisesRegex(client.ClientError, "unknown op"):
            client.call({"op": "store", "name": "TOK", "value": "x", "allow": ["bash"],
                         "allow_restricted": True}, autostart=False)

    def test_forget_wipes_buffer(self):
        e = self.b.store("TOK", SECRET.encode(), ["wc"], 60)
        buf = e.value._buf
        self.b.forget("TOK")
        self.assertEqual(bytes(buf), b"\0" * len(SECRET))


if __name__ == "__main__":
    unittest.main()
