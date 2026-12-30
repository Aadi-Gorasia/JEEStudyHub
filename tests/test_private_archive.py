import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from pack_private_archive import Writer,verify
import base64


class PrivateArchiveTest(unittest.TestCase):
    def test_authenticated_archive(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            salt=os.urandom(16)
            writer=Writer(folder,"test password",salt)
            content=b"study material"
            digest=hashlib.sha256(content).hexdigest()
            manifest=[{"name":"module.pdf","size":len(content),"sha256":digest}]
            with tarfile.open(fileobj=writer,mode="w|") as tar:
                for name,data in [("manifest.json",json.dumps(manifest).encode()),
                                  ("objects/"+digest,content)]:
                    entry=tarfile.TarInfo(name);entry.size=len(data)
                    tar.addfile(entry,io.BytesIO(data))
            writer.finish()
            (folder/"index.json").write_text(json.dumps({
                "format":"JEEHUB1","salt":base64.b64encode(salt).decode(),
                "iterations":600000,"parts":writer.parts,"files":1,"unique":1}))
            self.assertEqual(verify(folder,"test password"),1)
            with self.assertRaises(Exception):verify(folder,"wrong password")
            part=folder/writer.parts[0]["name"]
            part.write_bytes(part.read_bytes()+b"corruption")
            with self.assertRaisesRegex(ValueError,"checksum"):verify(folder,"test password")
