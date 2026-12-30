const crypto=require('node:crypto'),fs=require('node:fs');
const key=crypto.pbkdf2Sync(process.env.JEEHUB_VAULT_KEY,Buffer.from(process.env.JEEHUB_VAULT_SALT,'base64'),310000,32,'sha256');
const obj=JSON.parse(fs.readFileSync(0,'utf8'));
if(obj.op==='encrypt'){
 const iv=crypto.randomBytes(12),c=crypto.createCipheriv('aes-256-gcm',key,iv);
 const bytes=Buffer.concat([c.update(JSON.stringify(obj.value)),c.final()]);
 process.stdout.write(Buffer.concat([iv,bytes,c.getAuthTag()]).toString('base64'));
}else if(obj.op==='decrypt'||obj.op==='decrypt_bytes'){
 const b=Buffer.from(obj.body,'base64'),d=crypto.createDecipheriv('aes-256-gcm',key,b.subarray(0,12));
 d.setAuthTag(b.subarray(-16));const plain=Buffer.concat([d.update(b.subarray(12,-16)),d.final()]);process.stdout.write(obj.op==='decrypt_bytes'?plain.toString('base64'):plain);
}else throw Error('Unknown operation');
