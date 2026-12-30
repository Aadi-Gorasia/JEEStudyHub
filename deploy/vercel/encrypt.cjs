const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const [raw,out]=process.argv.slice(2),pass=process.env.JEEHUB_VAULT_KEY;
if(!pass||pass.length<24)throw Error('Missing vault key');
const salt=Buffer.from(process.env.JEEHUB_VAULT_SALT,'base64'),key=crypto.pbkdf2Sync(pass,salt,310000,32,'sha256');
fs.mkdirSync(out,{recursive:true});fs.writeFileSync(path.join(out,'config.json'),JSON.stringify({salt:salt.toString('base64')}));
for(const file of fs.readdirSync(raw)){
 if(!file.endsWith('.bin'))continue;
 const iv=crypto.randomBytes(12),cipher=crypto.createCipheriv('aes-256-gcm',key,iv);
 const encrypted=Buffer.concat([cipher.update(fs.readFileSync(path.join(raw,file))),cipher.final()]);
 fs.writeFileSync(path.join(out,file),Buffer.concat([iv,encrypted,cipher.getAuthTag()]));
}
