'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {DEFAULT_URL,normalizeBaseUrl,validateEvent,validateJustification,statusText,preset,apiRequest,validateDatabaseName,databaseLabel,withQuery,autoRefreshMs,alertsToNotify,extractCommand,validateCommand}=require('../src/api');

test('Default API is the production Render base',()=>assert.equal(normalizeBaseUrl(DEFAULT_URL),'https://detector-anomalias-nosql.onrender.com'));
test('allow local HTTP for dev, not insecure remote',()=>{
 assert.equal(normalizeBaseUrl('http://127.0.0.1:8000/'),'http://127.0.0.1:8000');
 assert.throws(()=>normalizeBaseUrl('http://example.com'),/HTTPS/);
 assert.throws(()=>normalizeBaseUrl('https://api.example.com/events'),/URL base/);
 assert.throws(()=>normalizeBaseUrl('https://alice:secret@example.com'),/credenciales/);
});
test('validates events and rejects out-of-range inputs',()=>{
 assert.deepEqual(validateEvent(preset('normal')),{user_id:'vscode_demo',operation:'READ',collection:'pruebas_vscode',records_affected:3,success:true});
 assert.throws(()=>validateEvent({...preset('normal'),records_affected:-1}),/records_affected/);
 assert.throws(()=>validateEvent({...preset('normal'),operation:'DROP'}),/Operación/);
});
test('all five presets are correctly defined',()=>{
 assert.equal(preset('mass-update').records_affected,550);
 assert.equal(preset('high-delete').operation,'DELETE');
 assert.equal(preset('critical-delete').records_affected,1500);
 assert.match(preset('unusual-hour').timestamp,/T02:30:00-05:00$/);
 assert.throws(()=>preset('unknown'));
});
test('API request uses proper route, headers and payload without redirects',async()=>{
 const mock=async(url,opts)=>{
  assert.equal(url,'https://detector-anomalias-nosql.onrender.com/events');
  assert.equal(opts.method,'POST'); assert.equal(opts.headers['X-API-Key'],'test-key');
  assert.equal(opts.redirect,'error');
  assert.equal(JSON.parse(opts.body).records_affected,1500);
  return {ok:true,text:async()=>JSON.stringify({event_id:'EVT-12345678',analysis:{score:75,severity:'critical'}})};
 };
 const result=await apiRequest(DEFAULT_URL,'/events',{method:'POST',headers:{'X-API-Key':'test-key'},body:preset('critical-delete'),fetchImpl:mock});
 assert.equal(result.analysis.score,75);
});
test('API errors report 401 without leaking token',async()=>{
 const mock=async()=>({ok:false,status:401,text:async()=>JSON.stringify({detail:'invalid key'})});
 await assert.rejects(apiRequest(DEFAULT_URL,'/events',{fetchImpl:mock}),/Credenciales inválidas/);
});
test('invalid route blocked',async()=>{await assert.rejects(apiRequest(DEFAULT_URL,'//attacker.com'),/Ruta no permitida/);});

test('every request identifies the VS Code client',async()=>{
 let headers;const mock=async(url,opts)=>{headers=opts.headers;return {ok:true,text:async()=>'{}'};};
 await apiRequest(DEFAULT_URL,'/health',{fetchImpl:mock});
 assert.match(headers['X-Client'],/^vscode-extension\/\d+\.\d+\.\d+$/);
});
test('disabled account errors are explained',async()=>{
 const mock=async()=>({ok:false,status:403,text:async()=>JSON.stringify({detail:{code:'account_disabled',message:'x'}})});
 await assert.rejects(apiRequest(DEFAULT_URL,'/alerts',{fetchImpl:mock}),e=>e.code==='account_disabled'&&/desactivada/.test(e.message));
});
test('justification is required and normalized',()=>{
 assert.equal(validateJustification('  ok   con  espacios '),'ok con espacios');
 assert.throws(()=>validateJustification('abc'),/al menos 5/);
 assert.throws(()=>validateJustification('x'.repeat(501)),/500/);
});
test('status shows where it was changed',()=>{
 assert.equal(statusText('reviewed','vscode'),'Revisada · VS Code');
 assert.equal(statusText('resolved','web'),'Resuelta · Web');
 assert.equal(statusText('pending','vscode'),'Pendiente');
 assert.equal(statusText('reviewed'),'Revisada');
});


test('database names and labels follow the server rules',()=>{
 assert.equal(validateDatabaseName('tienda_demo'),'tienda_demo');
 assert.equal(validateDatabaseName('-'),'-');
 assert.throws(()=>validateDatabaseName('a/b'),/no válido/);
 assert.equal(databaseLabel(null),'—');assert.equal(databaseLabel('-'),'—');assert.equal(databaseLabel('x'),'x');
 assert.equal(withQuery('/alerts',{limit:25,database:'',status:undefined}),'/alerts?limit=25');
 assert.equal(withQuery('/explorer/documents',{collection:'a b.c'}),'/explorer/documents?collection=a+b.c');
});
test('auto refresh interval is clamped and can be turned off',()=>{
 assert.equal(autoRefreshMs(0),0);assert.equal(autoRefreshMs(-5),0);assert.equal(autoRefreshMs('x'),0);
 assert.equal(autoRefreshMs(5),30000);assert.equal(autoRefreshMs(60),60000);assert.equal(autoRefreshMs(99999),3600000);
});
test('only unseen pending alerts at or above the severity are notified',()=>{
 const rows=[{alert_id:'A',severity:'critical',status:'pending'},{alert_id:'B',severity:'medium',status:'pending'},
  {alert_id:'C',severity:'high',status:'reviewed'},{alert_id:'D',severity:'high',status:'pending'}];
 assert.deepEqual(alertsToNotify(rows,new Set(['D']),'high').map(a=>a.alert_id),['A']);
 assert.deepEqual(alertsToNotify(rows,new Set(),'medium').map(a=>a.alert_id),['A','B','D']);
});
test('the query under the cursor is taken from its block',()=>{
 const text='// a\ndb.a.find()\n\ndb.b.updateMany(\n  {x:1},\n  {$set:{y:2}})\n';
 assert.equal(extractCommand(text,4),'db.b.updateMany(\n  {x:1},\n  {$set:{y:2}})');
 assert.equal(extractCommand(text,2),'');
 assert.equal(validateCommand('// a\ndb.a.find()'),'db.a.find()');
 assert.throws(()=>validateCommand('rm -rf /'),/db\./);
 assert.throws(()=>validateCommand('  '),/Selecciona/);
});
test('confirmation requests keep their message and code',async()=>{
 const mock=async()=>({ok:false,status:409,text:async()=>JSON.stringify({detail:{code:'confirm_required',message:'Esta operación borrará 3 documento(s).'}})});
 await assert.rejects(apiRequest(DEFAULT_URL,'/explorer/run',{method:'POST',body:{},fetchImpl:mock}),e=>e.code==='confirm_required'&&e.message==='Esta operación borrará 3 documento(s).');
});
