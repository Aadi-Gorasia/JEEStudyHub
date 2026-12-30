"""Run interactively yourself to create a separate Telegram cloud session."""
import asyncio,getpass,json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pathlib import Path
from telethon import TelegramClient
from telethon.sessions import StringSession
from jeehub.store import PRIVATE,atomic
async def main():
    cfg=json.loads((PRIVATE/"telegram.json").read_text())
    client=TelegramClient(StringSession(),cfg["api_id"],cfg["api_hash"])
    try:
        await client.start(phone=lambda: input("Telegram phone number: ").strip(),
            code_callback=lambda: input("Telegram sign-in code: ").strip(),
            password=lambda: getpass.getpass("Telegram two-step password: "))
        target=PRIVATE/"telegram-cloud-session"
        atomic(target,client.session.save().encode());target.chmod(0o600)
        print("Separate cloud session saved privately. Do not share it in chat.")
    finally:await client.disconnect()
if __name__=="__main__":asyncio.run(main())
