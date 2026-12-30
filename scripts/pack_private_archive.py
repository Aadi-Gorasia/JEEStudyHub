"""Encrypted, deduplicated archive parts for private cloud storage.

The Study Hub access key protects the archive. The part index contains no
source names. Restore prompts for that key on any machine with cryptography.
"""
import argparse,base64,getpass,hashlib,io,json,os,re,struct,sys,tarfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
MAGIC=b"JEEHUB1"
CHUNK=48*1024*1024

def key(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),salt,600000,32)

class Writer:
    def __init__(self,out,password,salt):
        self.out=out;self.aes=AESGCM(key(password,salt));self.buf=bytearray();self.parts=[]
    def write(self,data):
        self.buf.extend(data)
        while len(self.buf)>=CHUNK:
            part=bytes(self.buf[:CHUNK]);del self.buf[:CHUNK];self.emit(part)
        return len(data)
    def emit(self,plain):
        n=len(self.parts);nonce=os.urandom(12)
        cipher=nonce+self.aes.encrypt(nonce,plain,MAGIC+struct.pack(">Q",n))
        name=f"part-{n:05d}.bin";(self.out/name).write_bytes(cipher)
        self.parts.append({"name":name,"size":len(cipher),"sha256":hashlib.sha256(cipher).hexdigest()})
    def finish(self):
        if self.buf:self.emit(bytes(self.buf));self.buf.clear()

class HashReader:
    def __init__(self,f):self.f=f;self.hash=hashlib.sha256()
    def read(self,n=-1):
        b=self.f.read(n);self.hash.update(b);return b

def pack(out):
    from jeehub.store import PRIVATE
    inventory=json.loads((PRIVATE/"archive-inventory.json").read_text())
    password=(PRIVATE/"vercel-vault-key").read_text().strip()
    if len(password)<24:raise ValueError("Study Hub access key required")
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    salt=os.urandom(16);writer=Writer(out,password,salt)
    unique={r["sha256"]:r for r in inventory}
    manifest=[{k:r[k] for k in ("name","size","sha256")} for r in inventory]
    with tarfile.open(fileobj=writer,mode="w|") as tar:
        data=json.dumps(manifest,ensure_ascii=False).encode()
        info=tarfile.TarInfo("manifest.json");info.size=len(data);tar.addfile(info,io.BytesIO(data))
        for digest,r in unique.items():
            path=Path(r["path"])
            if path.stat().st_size!=r["size"]:raise ValueError("Source size changed")
            info=tarfile.TarInfo("objects/"+digest);info.size=r["size"]
            with path.open("rb") as f:
                reader=HashReader(f);tar.addfile(info,reader)
                if reader.hash.hexdigest()!=digest:raise ValueError("Source checksum changed")
    writer.finish()
    index={"format":"JEEHUB1","salt":base64.b64encode(salt).decode(),"iterations":600000,
           "parts":writer.parts,"files":len(inventory),"unique":len(unique)}
    (out/"index.json").write_text(json.dumps(index))
    print("Packed",len(writer.parts),"encrypted parts",flush=True)

class Reader(io.RawIOBase):
    def __init__(self,folder,index,password):
        self.folder=folder;self.parts=iter(enumerate(index["parts"]));self.buf=bytearray()
        self.aes=AESGCM(key(password,base64.b64decode(index["salt"])));self.eof=False
    def readable(self):return True
    def readinto(self,b):
        while len(self.buf)<len(b) and not self.eof:
            try:n,p=next(self.parts)
            except StopIteration:self.eof=True;break
            if not re.fullmatch(r"part-\d{5}\.bin",p["name"]):raise ValueError("Invalid part name")
            data=(self.folder/p["name"]).read_bytes()
            if hashlib.sha256(data).hexdigest()!=p["sha256"]:raise ValueError("Part checksum failed")
            self.buf.extend(self.aes.decrypt(data[:12],data[12:],MAGIC+struct.pack(">Q",n)))
        n=min(len(b),len(self.buf));b[:n]=self.buf[:n];del self.buf[:n];return n

def restore(folder,out):
    index=json.loads((folder/"index.json").read_text())
    if index.get("format")!="JEEHUB1" or index.get("iterations")!=600000:raise ValueError("Unknown format")
    password=getpass.getpass("Study Hub access key: ")
    out.mkdir(mode=0o700,parents=True,exist_ok=False);(out/"objects").mkdir()
    with io.BufferedReader(Reader(folder,index,password)) as stream,tarfile.open(fileobj=stream,mode="r|") as tar:
        for member in tar:
            if not member.isfile() or not (member.name=="manifest.json" or re.fullmatch(r"objects/[a-f0-9]{64}",member.name)):
                raise ValueError("Invalid archive member")
            source=tar.extractfile(member);target=out/member.name;h=hashlib.sha256()
            with target.open("xb") as f:
                for chunk in iter(lambda:source.read(1024*1024),b""):f.write(chunk);h.update(chunk)
            if member.name.startswith("objects/") and h.hexdigest()!=member.name.split("/")[1]:
                raise ValueError("Object checksum failed")
    print("Restored verified objects and manifest to",out)

def verify(folder,password):
    """Read and authenticate every part without creating a restored copy."""
    index=json.loads((folder/"index.json").read_text())
    if index.get("format")!="JEEHUB1" or index.get("iterations")!=600000:
        raise ValueError("Unknown format")
    expected=None;seen=set()
    with io.BufferedReader(Reader(folder,index,password)) as stream,tarfile.open(fileobj=stream,mode="r|") as tar:
        for member in tar:
            if not member.isfile():raise ValueError("Invalid archive member")
            source=tar.extractfile(member)
            if member.name=="manifest.json" and expected is None:
                manifest=json.load(source)
                if len(manifest)!=index["files"]:raise ValueError("Manifest count mismatch")
                expected={r["sha256"]:r["size"] for r in manifest}
                if len(expected)!=index["unique"]:raise ValueError("Object count mismatch")
                continue
            if expected is None or not re.fullmatch(r"objects/[a-f0-9]{64}",member.name):
                raise ValueError("Invalid archive member")
            digest=member.name.split("/")[1]
            if digest in seen or expected.get(digest)!=member.size:raise ValueError("Unexpected object")
            h=hashlib.sha256()
            for chunk in iter(lambda:source.read(1024*1024),b""):h.update(chunk)
            if h.hexdigest()!=digest:raise ValueError("Object checksum failed")
            seen.add(digest)
        # Tar may stop before the final encryption chunk has been read.
        while stream.read(1024*1024):pass
    if expected is None or seen!=set(expected):raise ValueError("Missing archive objects")
    return len(seen)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["pack","restore","verify"]);p.add_argument("folder",type=Path)
    p.add_argument("--output",type=Path);a=p.parse_args()
    if a.mode=="pack":pack(a.folder)
    elif a.mode=="verify":print("Verified",verify(a.folder,getpass.getpass("Study Hub access key: ")),"objects")
    elif a.output:restore(a.folder,a.output)
    else:p.error("restore requires --output")
