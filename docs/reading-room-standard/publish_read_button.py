#!/usr/bin/env python3
"""Publish/pin exactly one Telegram navigation post. No external dependencies.
Token is supplied ONLY via READING_ROOM_TOKEN environment variable.
Use with the owner's explicit authorization, for their own bot/channel.
"""
import argparse
import json
import os
import re
import sys
import urllib.request
import urllib.error
from pathlib import Path

def fail(message):
    raise SystemExit(message)

def atomic_json(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--channel", required=True, help="Public channel username without @")
    p.add_argument("--chat-id", required=True, type=int, help="Exact Bot API channel ID")
    p.add_argument("--bot", required=True, help="Bot username without @")
    p.add_argument("--author", required=True)
    p.add_argument("--receipt", required=True, type=Path, help="Local non-public state file")
    p.add_argument("--apply", action="store_true", help="Without this flag, only inspect")
    a = p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", a.channel) or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", a.bot):
        fail("Invalid usernames; omit @ and use exact Telegram names.")
    if not str(a.chat_id).startswith("-100"):
        fail("Use the verified negative Bot API channel ID.")
    token = (os.environ.get("READING_ROOM_TOKEN") or "").strip()
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
        fail("No valid token in environment. Copy it locally; never send it in chat.")
    url = "https://t.me/" + a.bot + "?startapp"
    markup = {"inline_keyboard": [[{"text": "Читать", "url": url}]]}
    text = a.author.upper() + "\n\nЭлектронная библиотека произведений.\nЧитайте в Telegram, выбирайте издания и сохраняйте избранное."

    def api(method, **params):
        try:
            request = urllib.request.Request(
                "https://api.telegram.org/bot" + token + "/" + method,
                data=json.dumps(params, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                obj = json.load(response)
        except urllib.error.HTTPError as e:
            fail(f"{method}: HTTP {e.code}. Verify server state before retrying.")
        except Exception:
            fail(f"{method}: request failed. Verify server state before retrying.")
        if not obj.get("ok"):
            fail(method + ": Telegram rejected the operation.")
        return obj["result"]

    def has_button(msg):
        rows = (msg.get("reply_markup") or {}).get("inline_keyboard") or []
        return (len(rows) == 1 and len(rows[0]) == 1
                and rows[0][0].get("text") == "Читать"
                and rows[0][0].get("url") == url)

    me = api("getMe")
    if me.get("username", "").casefold() != a.bot.casefold() or str(me.get("id")) != token.split(":")[0]:
        fail("Wrong bot identity.")
    chat = api("getChat", chat_id=a.chat_id)
    if chat.get("id") != a.chat_id or chat.get("type") != "channel" or chat.get("username", "").casefold() != a.channel.casefold():
        fail("Wrong target channel.")
    member = api("getChatMember", chat_id=a.chat_id, user_id=me["id"])
    if member.get("status") != "administrator" or not member.get("can_post_messages") or not member.get("can_edit_messages"):
        fail("Bot needs channel Post Messages and Edit Messages of Others rights.")
    identity = {"chat_id": a.chat_id, "bot_id": me["id"], "url": url}
    pinned = chat.get("pinned_message") or {}
    if has_button(pinned):
        print("SUCCESS (already pinned): https://t.me/" + a.channel + "/" + str(pinned["message_id"]))
        return
    if pinned:
        fail("Another pinned message exists. Do not replace it automatically; review in Telegram.")
    if not a.apply:
        print("PREFLIGHT OK: bot, channel, administrator rights and no conflicting pin verified. No changes.")
        return
    a.receipt.parent.mkdir(parents=True, exist_ok=True)
    if a.receipt.exists():
        saved = json.loads(a.receipt.read_text(encoding="utf-8"))
        if any(saved.get(k) != v for k, v in identity.items()):
            fail("Receipt belongs to another bot/channel; do not overwrite.")
        if saved.get("state") in {"sending", "sent_unverified"}:
            fail("Previous send uncertain. Inspect channel history, find and pin the existing post if present. Do not resend blindly.")
        mid = saved.get("message_id")
        if saved.get("state") != "sent" or type(mid) is not int or mid <= 0:
            fail("Invalid receipt. Inspect channel history.")
    else:
        # Exclusive creation before network mutation prevents accidental duplicate send.
        with a.receipt.open("x", encoding="utf-8") as f:
            json.dump(dict(identity, state="sending"), f)
        msg = api("sendMessage", chat_id=a.chat_id, text=text,
                  reply_markup=markup, disable_notification=True)
        mid = msg["message_id"]
        if not has_button(msg):
            atomic_json(a.receipt, dict(identity, state="sent_unverified", message_id=mid))
            fail("Post created but button not confirmed. Inspect channel; do not resend.")
        atomic_json(a.receipt, dict(identity, state="sent", message_id=mid))
    api("pinChatMessage", chat_id=a.chat_id, message_id=mid, disable_notification=True)
    verified = api("getChat", chat_id=a.chat_id).get("pinned_message") or {}
    if verified.get("message_id") != mid or not has_button(verified):
        fail("Pin/button verification failed. Inspect channel; no automatic resend.")
    print("SUCCESS: https://t.me/" + a.channel + "/" + str(mid))

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        # Never print raw exceptions (HTTP request URL could contain credentials).
        fail("Stopped: " + type(exc).__name__ + ". Inspect local receipt and channel before retrying.")
