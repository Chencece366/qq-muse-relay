#!/usr/bin/env python3
"""Send ONE proactive QQ message to the owner (no incoming burst needed).

Usage:
  qq-relay-proactive.py "text" [--markdown] [--image LOCAL]
                        [--video LOCAL] [--to OPENID]

Unlike qq-relay-send.py (a passive reply to a burst, 60-min window),
this queues an outbox file with "proactive": true; the front sends it
without msg_id only when QQ_PROACTIVE=1 there and the recipient is in
its QQ_ALLOWED_OPENIDS. Use it for notifications the owner asked for
(task done, monitor hits) — never as a retry of a failed passive reply.

Recipient resolution: --to, else $QQ_PROACTIVE_OPENID, else the file
$RELAY_DIR/owner-openid (default ~/messaging-relay/owner-openid).

Prints `RESULT sent|failed|unverified key=...`; exit 0 = sent,
4 = failed, 5 = unverified. A failed send is reported, never retried.
Uses the same RELAY_* environment as muse_client/relay.py.
"""
import argparse
import hashlib
import os
import sys
import time

HOME = os.path.expanduser("~")
REPO = os.environ.get(
    "QQ_MUSE_RELAY_DIR",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from muse_client import send_reply  # noqa: E402
from muse_client.relay import (  # noqa: E402
    DEFAULT_REMOTE_DIR, RemoteFront, SshRunner, safe_name)

RELAY_DIR = os.environ.get("RELAY_DIR", os.path.join(HOME, "messaging-relay"))
OWNER_FILE = os.environ.get(
    "RELAY_OWNER_OPENID_FILE", os.path.join(RELAY_DIR, "owner-openid"))
REMOTE_OUTBOX = DEFAULT_REMOTE_DIR.rstrip("/") + "/outbox"


def resolve_openid(explicit=None, env=None, owner_file=None):
    env = os.environ if env is None else env
    if explicit:
        return explicit.strip()
    if env.get("QQ_PROACTIVE_OPENID"):
        return env["QQ_PROACTIVE_OPENID"].strip()
    try:
        with open(owner_file or OWNER_FILE, encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def verify_settled(reply_name, timeout_secs=30, runner=None):
    """Ask the front server (one SSH call) to wait for sent/failed."""
    if os.environ.get("RELAY_NO_VERIFY") == "1":
        return "unverified"
    reply_name = safe_name(reply_name)
    remote = (
        f"for i in $(seq 1 {int(timeout_secs)}); do "
        f"if [ -e '{REMOTE_OUTBOX}/sent/{reply_name}' ]; then echo sent; exit 0; fi; "
        f"if [ -e '{REMOTE_OUTBOX}/failed/{reply_name}' ]; then echo failed; exit 0; fi; "
        "sleep 1; done; echo unverified")
    try:
        rc, out, _err = (runner or SshRunner()).ssh(
            remote, timeout=timeout_secs + 20)
        lines = out.decode("utf-8", "replace").strip().splitlines()
        if rc == 0 and lines and lines[-1] in ("sent", "failed",
                                               "unverified"):
            return lines[-1]
    except Exception:
        pass
    return "unverified"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("text")
    ap.add_argument("--to", help="recipient openid (default: env/file)")
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--image", action="append", default=[])
    ap.add_argument("--video", action="append", default=[])
    ap.add_argument("--verify-timeout", type=int, default=30)
    args = ap.parse_args(argv)

    openid = resolve_openid(args.to)
    if not openid:
        print("ERROR no recipient openid: pass --to, set "
              "QQ_PROACTIVE_OPENID, or write it to " + OWNER_FILE,
              file=sys.stderr)
        return 2
    if not args.text.strip() and not (args.image or args.video):
        print("ERROR text (or media) is required", file=sys.stderr)
        return 2

    remote = RemoteFront(SshRunner())
    bubbles = send_reply.build_bubbles(
        remote, args.text, markdown=args.markdown,
        images=args.image, videos=args.video)
    # Unique per call: a proactive message has no platform msg_id to
    # dedupe on, so the outbox file name itself must not collide.
    key = "proactive-{}-{}".format(
        int(time.time() * 1000),
        hashlib.sha1(args.text.encode("utf-8")).hexdigest()[:8])
    reply = send_reply.build_proactive(openid, bubbles, key)
    name = send_reply.push(remote, reply)
    result = verify_settled(name, timeout_secs=args.verify_timeout)
    print(f"RESULT {result} key={key}")
    return 0 if result == "sent" else (4 if result == "failed" else 5)


if __name__ == "__main__":
    sys.exit(main())
