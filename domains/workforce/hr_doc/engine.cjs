'use strict';
// Local stdin/stdout worker, not an HTTP server.
const path=require('node:path'),fs=require('node:fs');
const root=process.argv[2];if(!root||!path.isAbsolute(root))process.exit(2);
const T=require(path.join(root,'core/transaction.js')),C=require(path.join(root,'core/release-coverage.js')),P=require(path.join(root,'core/policy-catalog.js'));
const MAX=4*1024*1024;
try{
 const input=fs.readFileSync(0);if(input.length>MAX)throw Object.assign(new Error(),{code:'INPUT_TOO_LARGE'});
 const x=JSON.parse(input.toString('utf8'));let result;
 switch(x.op){
 case 'create_verified':result=C.createVerified(x.input,x.expected);break;
 case 'apply':result=T.apply(x.state,x.command,x.context,x.receipt??null);break;
 case 'ready':result=T.ready(x.state);break;
 case 'material':{const body=T.material(x.state);result={body,sha256:T.sha(body)};break;}
 case 'resolve_policy':result=P.build({groupRows:x.groupRows,targetRows:x.targetRows}).resolve(x.scope);break;
 case 'settle_frozen':result=P.settleFrozen(x.snapshot,x.context);break;
 default:throw Object.assign(new Error(),{code:'UNKNOWN_OPERATION'});}
 const out=JSON.stringify({ok:true,result:result??null});if(Buffer.byteLength(out)>MAX)throw Object.assign(new Error(),{code:'OUTPUT_TOO_LARGE'});process.stdout.write(out);
}catch(e){process.stdout.write(JSON.stringify({ok:false,code:typeof e.code==='string'&&/^[A-Z0-9_]{1,80}$/.test(e.code)?e.code:'ENGINE_FAILURE'}));}
