"""Proactive QQ messages: explicit opt-in, allowlist-only, no msg_id.
Offline only."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import relay_common as rc  # noqa: E402
from front import qq_front as qf  # noqa: E402
from muse_client import send_reply  # noqa: E402
from tests.test_reply_features import RecHttp, make_sender  # noqa: E402


def proactive(openid="U1", text="hi", **rb_extra):
    rb = {"target": "user", "user_openid": openid}
    rb.update(rb_extra)
    return {"version": 1, "channel": "qq", "idempotency_key": "p1",
            "proactive": True, "reply": rb,
            "bubbles": [{"type": "text", "text": text}]}


class ProactiveSenderTests(unittest.TestCase):
    def test_sends_without_msg_id_to_allowlisted_user(self):
        http = RecHttp()
        s = make_sender(http, proactive=True, allowed_openids={"U1"})
        out = s.send_reply(proactive())
        self.assertEqual(out["messages_sent"], 1)
        [(url, body)] = http.sends()
        self.assertTrue(url.endswith("/v2/users/U1/messages"))
        self.assertEqual(body, {"content": "hi", "msg_type": 0})

    def test_api_path_in_file_is_ignored(self):
        http = RecHttp()
        s = make_sender(http, proactive=True, allowed_openids={"U1"})
        s.send_reply(proactive(api_path="/v2/users/EVIL/messages"))
        [(url, _body)] = http.sends()
        self.assertTrue(url.endswith("/v2/users/U1/messages"))

    def test_refused_when_disabled(self):
        http = RecHttp()
        s = make_sender(http, proactive=False, allowed_openids={"U1"})
        with self.assertRaises(RuntimeError):
            s.send_reply(proactive())
        self.assertEqual(http.sends(), [])

    def test_refused_for_non_allowlisted_or_empty_allowlist(self):
        for allowed in ({"OTHER"}, set()):
            http = RecHttp()
            s = make_sender(http, proactive=True, allowed_openids=allowed)
            with self.assertRaises(RuntimeError):
                s.send_reply(proactive())
            self.assertEqual(http.sends(), [])

    def test_refused_for_group_target(self):
        http = RecHttp()
        s = make_sender(http, proactive=True, allowed_openids={"G1"})
        bad = proactive()
        bad["reply"] = {"target": "group", "group_openid": "G1"}
        with self.assertRaises(RuntimeError):
            s.send_reply(bad)
        self.assertEqual(http.sends(), [])

    def test_passive_reply_unchanged(self):
        http = RecHttp()
        s = make_sender(http, proactive=True, allowed_openids={"U1"})
        s.send_reply({"version": 1, "channel": "qq",
                      "idempotency_key": "cmsg1",
                      "reply": {"target": "user", "user_openid": "U1",
                                "msg_id": "cmsg1",
                                "api_path": "/v2/users/U1/messages"},
                      "bubbles": [{"type": "text", "text": "re"}]})
        [(_url, body)] = http.sends()
        self.assertEqual(body["msg_id"], "cmsg1")
        self.assertEqual(body["msg_seq"], 1)


class ProactiveFormatTests(unittest.TestCase):
    def test_build_proactive_validates(self):
        r = send_reply.build_proactive(
            "U1", [{"type": "text", "text": "hi"}], "k1")
        self.assertTrue(r["proactive"])
        self.assertNotIn("msg_id", r["reply"])

    def test_validate_outbox_rejects_bad_proactive(self):
        bad = proactive()
        bad["reply"] = {"target": "group", "group_openid": "G1"}
        with self.assertRaises(ValueError):
            rc.validate_outbox(bad)
        bad2 = proactive()
        bad2["proactive"] = "yes"
        with self.assertRaises(ValueError):
            rc.validate_outbox(bad2)


if __name__ == "__main__":
    unittest.main()
