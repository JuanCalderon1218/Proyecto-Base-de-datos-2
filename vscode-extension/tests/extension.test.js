'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const Module=require('node:module');
const path=require('node:path');

function mockVSCode() {
  const commands=new Map();const views=[];const webviews=[];
  class Em{constructor(){this.listeners=[];this.event=(listener)=>{this.listeners.push(listener);return {dispose(){}};};}fire(){this.listeners.forEach(x=>x());}dispose(){}}
  class Item{constructor(label,collapsibleState){this.label=label;this.collapsibleState=collapsibleState;}}
  class Icon{constructor(id){this.id=id;}}
  const settings={apiUrl:'https://detector-anomalias-nosql.onrender.com',githubIssuesUrl:'https://github.com/JuanCalderon1218/Proyecto-Base-de-datos-2/issues'};
  const mock={
    EventEmitter:Em,TreeItem:Item,TreeItemCollapsibleState:{None:0,Expanded:2},ThemeIcon:Icon,
    StatusBarAlignment:{Right:1},ViewColumn:{One:1},ConfigurationTarget:{Global:1},
    Uri:{joinPath:(base,...parts)=>({fsPath:path.join(base.fsPath||String(base),...parts)}),parse:url=>({url})},
    workspace:{getConfiguration:()=>({get:(k,fallback)=>settings[k]??fallback,update:async(k,v)=>{settings[k]=v;}})},
    commands:{registerCommand:(name,fn)=>{commands.set(name,fn);return {dispose(){}};}},
    env:{uriScheme:'vscode',opened:[],openExternal:async uri=>{mock.env.opened.push(uri.url);return true;}},
    uriHandlers:[],quickPicks:[],inputs:[],
    window:{createOutputChannel:()=>({appendLine(){},dispose(){}}),createStatusBarItem:()=>({show(){},dispose(){}}),
      createTreeView:(name,opt)=>{views.push({name,opt});return {dispose(){}};},
      createWebviewPanel:()=>{
        const listeners=[];
        const webview={cspSource:'vscode-resource:',asWebviewUri:uri=>uri.fsPath,postMessage:async()=>true,
          onDidReceiveMessage:fn=>{listeners.push(fn);return {dispose(){}};}};
        const panel={webview,iconPath:null,onDidDispose:()=>({dispose(){}}),reveal(){},listeners};webviews.push(panel);return panel;
      },
      registerUriHandler:handler=>{mock.uriHandlers.push(handler);return {dispose(){}};},
      showQuickPick:async items=>{const want=mock.quickPicks.shift();return want===undefined?undefined:items.find(i=>i.value===want||i.method===want||i.id===want);},
      showWarningMessage:async()=>undefined,showInformationMessage:async()=>{},showErrorMessage:async(...args)=>{mock.errors=(mock.errors||[]).concat(args[0]);},
      showInputBox:async()=>mock.inputs.shift()}
  };
  return {mock,commands,views,webviews};
}

test('extension activates, registers native sidebar and renders webview',async()=>{
 const {mock,commands,views,webviews}=mockVSCode();
 const original=Module._load;Module._load=function(request,...args){if(request==='vscode')return mock;return original.call(this,request,...args);};
 try{
  delete require.cache[require.resolve('../src/view')];delete require.cache[require.resolve('../src/extension')];
  const extension=require('../src/extension');
  const secrets=new Map();
  const context={subscriptions:[],extensionUri:{fsPath:path.resolve(__dirname,'..')},
   secrets:{get:async key=>secrets.get(key),store:async(k,v)=>secrets.set(k,v),delete:async k=>secrets.delete(k)}};
  extension.activate(context);
  assert.ok(commands.has('nosqlMonitor.openPanel'));
  assert.ok(commands.has('nosqlMonitor.sendCritical'));
  assert.ok(commands.has('nosqlMonitor.login'));
  assert.equal(views[0].name,'nosqlMonitor.sidebar');
  await commands.get('nosqlMonitor.openPanel')();
  assert.equal(webviews.length,1);
  assert.match(webviews[0].webview.html,/NoSQL Anomaly Monitor/);
  assert.match(webviews[0].webview.html,/Content-Security-Policy/);
  assert.match(webviews[0].webview.html,/integraciones automáticas/i);
 } finally {Module._load=original;}
});


function loadExtension() {
 const env=mockVSCode();
 const original=Module._load;Module._load=function(request,...args){if(request==='vscode')return env.mock;return original.call(this,request,...args);};
 delete require.cache[require.resolve('../src/view')];delete require.cache[require.resolve('../src/extension')];
 const extension=require('../src/extension');
 const secrets=new Map();
 const context={subscriptions:[],extensionUri:{fsPath:path.resolve(__dirname,'..')},
  secrets:{get:async key=>secrets.get(key),store:async(k,v)=>secrets.set(k,v),delete:async k=>secrets.delete(k)}};
 extension.activate(context);
 return {...env,secrets,restore:()=>{Module._load=original;}};
}

function fakeFetch(routes,calls) {
 return async(url,opts)=>{
  const route=new URL(url).pathname;calls.push({route,opts});
  const hit=routes[route]||routes[opts.method+' '+route];
  if(!hit)return {ok:true,status:200,text:async()=>'[]'};
  const [status,body]=typeof hit==='function'?hit(opts):hit;
  return {ok:status<400,status,text:async()=>JSON.stringify(body)};
 };
}

test('Google login only accepts the nonce the extension created',async()=>{
 const env=loadExtension();const calls=[];const realFetch=globalThis.fetch;
 globalThis.fetch=fakeFetch({'/auth/google/config':[200,{enabled:true}],'/auth/me':[200,{username:'maria.lopez',display_name:'María'}],'/dashboard/summary':[200,{}]},calls);
 try{
  await env.commands.get('nosqlMonitor.loginGoogle')();
  const opened=new URL(env.mock.env.opened.at(-1));
  assert.equal(opened.pathname,'/auth/google/login');
  assert.equal(opened.searchParams.get('client'),'vscode');
  assert.equal(opened.searchParams.get('scheme'),'vscode');
  const nonce=opened.searchParams.get('nonce');assert.match(nonce,/^[\w-]{32}$/);
  const handler=env.mock.uriHandlers[0];
  await handler.handleUri({path:'/auth',query:'nonce=otro-nonce-cualquiera-1234&token=a.b.c'});
  assert.equal(env.secrets.has('nosqlMonitor.jwtToken'),false,'un nonce ajeno se rechaza');
  await env.commands.get('nosqlMonitor.loginGoogle')();
  const nonce2=new URL(env.mock.env.opened.at(-1)).searchParams.get('nonce');
  await handler.handleUri({path:'/auth',query:`nonce=${nonce2}&token=aaa.bbb.ccc`});
  assert.equal(env.secrets.get('nosqlMonitor.jwtToken'),'aaa.bbb.ccc');
  assert.ok(calls.every(c=>c.opts.headers['X-Client'].startsWith('vscode-extension/')));
  await handler.handleUri({path:'/auth',query:`nonce=${nonce2}&token=ddd.eee.fff`});
  assert.equal(env.secrets.get('nosqlMonitor.jwtToken'),'aaa.bbb.ccc','el nonce es de un solo uso');
 } finally {globalThis.fetch=realFetch;env.restore();}
});

test('changing an alert status sends the justification',async()=>{
 const env=loadExtension();const calls=[];const realFetch=globalThis.fetch;
 const alert={alert_id:'ALT-ABCDEF12',user_id:'u1',status:'pending',severity:'high',score:50};
 globalThis.fetch=fakeFetch({'/alerts':[200,[alert]],'PATCH /alerts/ALT-ABCDEF12/status':opts=>[200,{status:JSON.parse(opts.body).status}]},calls);
 try{
  env.secrets.set('nosqlMonitor.jwtToken','aaa.bbb.ccc');
  env.mock.quickPicks.push('ALT-ABCDEF12','reviewed');env.mock.inputs.push('  Revisado con   el equipo ');
  await env.commands.get('nosqlMonitor.changeAlertStatus')();
  const patch=calls.find(c=>c.opts.method==='PATCH');
  assert.ok(patch,'se envió el PATCH');
  assert.deepEqual(JSON.parse(patch.opts.body),{status:'reviewed',justification:'Revisado con el equipo'});
  assert.equal(patch.opts.headers.Authorization,'Bearer aaa.bbb.ccc');
 } finally {globalThis.fetch=realFetch;env.restore();}
});

test('a disabled account closes the session in VS Code',async()=>{
 const env=loadExtension();const calls=[];const realFetch=globalThis.fetch;
 globalThis.fetch=fakeFetch({'/dashboard/summary':[403,{detail:{code:'account_disabled',message:'Tu cuenta está desactivada.'}}],
  '/alerts':[403,{detail:{code:'account_disabled'}}],'/events':[403,{detail:{code:'account_disabled'}}]},calls);
 try{
  env.secrets.set('nosqlMonitor.jwtToken','aaa.bbb.ccc');
  await env.commands.get('nosqlMonitor.refresh')();
  assert.equal(env.secrets.has('nosqlMonitor.jwtToken'),false);
  assert.ok(env.mock.errors.some(m=>/desactivada/.test(m)));
 } finally {globalThis.fetch=realFetch;env.restore();}
});
