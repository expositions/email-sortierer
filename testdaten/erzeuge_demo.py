"""Baut aus testmails.jsonl ein Demo-Postfach mit .eml-Dateien.

Aufruf: python3 testdaten/erzeuge_demo.py ZIELORDNER
"""

import json
import shutil
import sys
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from datetime import datetime, timezone
from pathlib import Path

quelle = Path(__file__).parent / "testmails.jsonl"
ziel = Path(sys.argv[1])
if ziel.exists():
    shutil.rmtree(ziel)
(ziel / "posteingang").mkdir(parents=True)

for zeile in quelle.read_text().splitlines():
    if not zeile.strip():
        continue
    m = json.loads(zeile)
    msg = EmailMessage()
    msg["From"] = m["von"]
    msg["To"] = "test@example.org"
    msg["Subject"] = m["betreff"]
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain="demo.example")
    if m["liste"]:
        msg["List-Unsubscribe"] = "<mailto:abmelden@example.org>"
    msg.set_content(m["text"])
    (ziel / "posteingang" / f"{m['id']}.eml").write_bytes(bytes(msg))

print(f"{len(list((ziel / 'posteingang').glob('*.eml')))} Mails in {ziel / 'posteingang'}")
