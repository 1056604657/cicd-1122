import json
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "release-management/bridge")
)
import admission


class HTTPS(unittest.TestCase):
    def test_tls(self):
        with tempfile.TemporaryDirectory() as temp:
            cert, key = Path(temp) / "tls.crt", Path(temp) / "tls.key"
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-nodes",
                    "-newkey",
                    "rsa:2048",
                    "-days",
                    "1",
                    "-subj",
                    "/CN=localhost",
                    "-addext",
                    "subjectAltName=IP:127.0.0.1",
                    "-keyout",
                    str(key),
                    "-out",
                    str(cert),
                ],
                check=True,
                capture_output=True,
            )
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)

            def auth(info):
                if info["uid"] != "ok":
                    raise ValueError("private evidence")
                return "test-release"

            with admission.Server(("127.0.0.1", 0), context, auth) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    client = urllib.request.build_opener(
                        urllib.request.ProxyHandler({}),
                        urllib.request.HTTPSHandler(
                            context=ssl.create_default_context(cafile=str(cert))
                        ),
                    )
                    url = "https://127.0.0.1:" + str(server.server_port) + "/validate"
                    for uid in ("ok", "denied"):
                        envelope = dict(
                            apiVersion=admission.API,
                            kind="AdmissionReview",
                            request=dict(uid=uid),
                        )
                        req = urllib.request.Request(
                            url,
                            json.dumps(envelope).encode(),
                            {"Content-Type": "application/json"},
                        )
                        with client.open(req, timeout=4) as reply:
                            result = json.load(reply)["response"]
                            self.assertEqual(result["uid"], uid)
                            self.assertEqual(result["allowed"], uid == "ok")
                            self.assertNotIn("private evidence", str(result))
                finally:
                    server.shutdown()
                    thread.join(3)


class Policy(unittest.TestCase):
    def test_signature_policy(self):
        from unittest.mock import patch
        import supply

        c = {
            "registry": "ccr.lab.test/demo",
            "service": "go-api",
            "notation_identity": "x509.subject: C=CN, O=Pilot, CN=Release",
            "notation_store": "ca:pilot",
        }
        rule = dict(
            name="pilot",
            registryScopes=["ccr.lab.test/demo/go-api"],
            signatureVerification={"level": "strict"},
            trustStores=["ca:pilot"],
            trustedIdentities=[c["notation_identity"]],
        )
        policy = dict(version="1.0", trustPolicies=[rule])
        with patch.object(supply, "run") as run:
            run.return_value = json.dumps(policy)
            supply.strict_policy(c)
            for field, changed in [
                ("registryScopes", ["*"]),
                ("trustedIdentities", ["*"]),
                ("trustStores", ["ca:other"]),
                ("signatureVerification", {"level": "skip"}),
                (
                    "signatureVerification",
                    {"level": "strict", "override": {"revocation": "skip"}},
                ),
            ]:
                run.return_value = json.dumps(
                    dict(policy, trustPolicies=[dict(rule, **{field: changed})])
                )
                self.assertRaises(ValueError, supply.strict_policy, c)
