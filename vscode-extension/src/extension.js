'use strict';

const crypto = require('crypto');
const vscode = require('vscode');
const {
  DEFAULT_URL, EDITOR_SCHEMES, STATUS_LABELS, NO_DATABASE, normalizeBaseUrl, validateEvent, validateJustification,
  statusText, preset, apiRequest, validateDatabaseName, databaseLabel, withQuery, severityRank, autoRefreshMs,
  alertsToNotify, extractCommand, validateCommand
} = require('./api');
const {htmlForWebview} = require('./view');

const API_SECRET='nosqlMonitor.eventApiKey';
const JWT_SECRET='nosqlMonitor.jwtToken';
const FILTER_KEY='nosqlMonitor.databaseFilter';
const ISSUES='https://github.com/JuanCalderon1218/Proyecto-Base-de-datos-2/issues';
const GOOGLE_WAIT_MS=10*60*1000;
const MUTE_MS=60*60*1000;
const ALERT_ID=/^ALT-[A-Z0-9]{8}$/;
const SOURCE_ID=/^[A-Za-z0-9_-]{1,64}$/;
const COLLECTION_NAME=/^[^$\0]{1,120}$/;

function activate(context) {
  let panel;
  let treeView;
  let lastAlerts=[];
  let lastSummary;
  let lastMonitor;
  let lastSources;      // respuesta de GET /sources
  let lastDatabases;    // respuesta de GET /events/databases
  let pendingAlerts=[]; // alertas pendientes de todas las bases (para los avisos)
  let explorerTree;     // caché de GET /explorer/tree
  let googleLogin;      // {nonce, expires} del inicio con Google en curso
  let refreshing;
  let timer;
  let mutedUntil=0;
  let notifyReady=false;
  const seenAlerts=new Set();
  let dbFilter=context.globalState?.get(FILTER_KEY)||'';
  const emitter=new vscode.EventEmitter();
  const log=vscode.window.createOutputChannel('NoSQL Anomaly Monitor');
  const status=vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right,70);
  status.text='$(shield) NoSQL Monitor';status.tooltip='Abrir Detector de Anomalías NoSQL';
  status.command='nosqlMonitor.openPanel';status.show();
  context.subscriptions.push(emitter,log,status);

  const config=()=>vscode.workspace.getConfiguration('nosqlMonitor');
  const getUrl=()=>normalizeBaseUrl(config().get('apiUrl',DEFAULT_URL));
  const notify=(message,kind='')=>{
    if(panel) void panel.webview.postMessage({type:'status',message,kind});
    if(kind==='error') vscode.window.showErrorMessage(message);
  };
  async function api(route,options){
    try{return await apiRequest(getUrl(),route,options);}
    catch(e){
      if(e&&e.code==='account_disabled'&&await context.secrets.get(JWT_SECRET)){
        await context.secrets.delete(JWT_SECRET);clearData();
        void vscode.window.showErrorMessage(e.message,'Abrir web').then(choice=>{if(choice==='Abrir web')void openWeb(getUrl()+'/');});
      }
      throw e;
    }
  }
  function clearData(){
    lastAlerts=[];lastSummary=undefined;lastMonitor=undefined;lastSources=undefined;lastDatabases=undefined;
    pendingAlerts=[];explorerTree=undefined;seenAlerts.clear();notifyReady=false;
    updateIndicators();emitter.fire();
    if(panel)void panel.webview.postMessage({type:'data',summary:null,alerts:[],events:[],history:[],databases:null,filter:dbFilter,sources:null});
  }
  async function bearer() {
    const token=await context.secrets.get(JWT_SECRET);
    if(!token) throw new Error('Inicia sesión JWT para consultar alertas y eventos.');
    return { Authorization:`Bearer ${token}` };
  }
  async function openWeb(url) {
    const parsed=new URL(url);
    if(parsed.protocol!=='https:'&&!['localhost','127.0.0.1','[::1]'].includes(parsed.hostname)) throw new Error('El enlace externo debe usar HTTPS.');
    await vscode.env.openExternal(vscode.Uri.parse(parsed.href));
  }
  function broadcastConfig(){if(panel)void panel.webview.postMessage({type:'config',url:getUrl()});}

  // ---------------------------------------------------------------- bases
  const canManage=()=>!!(lastSources&&lastSources.can_manage);
  const sourceList=()=>Array.isArray(lastSources?.sources)?lastSources.sources:[];
  const activeSource=()=>sourceList().find(s=>s.active);
  const activeDatabase=()=>activeSource()?.database||lastMonitor?.database||'';
  function publicSources(){
    if(!lastSources)return null;
    return {can_manage:canManage(),sources:sourceList().map(s=>({id:s.id,name:s.name,database:s.database,active:!!s.active,
      can_write:!!s.can_write,origin:s.origin,ok:s.last_check?s.last_check.ok!==false:null}))};
  }
  function sourceDetail(s){
    const parts=[s.active?'Vigilada ahora':null,s.can_write?'lectura y escritura':'solo lectura',s.origin==='servidor'?'configurada en Render':null];
    if(s.last_check&&s.last_check.ok===false)parts.push('no respondió en la última prueba');
    return parts.filter(Boolean).join(' · ');
  }

  // ---------------------------------------------------------------- indicadores
  function pendingCount(){
    const fromSummary=lastSummary?.alerts?.pending;
    return Number.isFinite(fromSummary)?fromSummary:pendingAlerts.length;
  }
  function updateIndicators(){
    const pending=pendingCount();
    const critical=pendingAlerts.some(a=>severityRank(a.severity)>=4);
    const base=activeDatabase();
    status.text=`$(shield) NoSQL${base?' · '+base:''}${pending?` · ${pending} pendiente${pending===1?'':'s'}`:''}`;
    status.tooltip=pending?`${pending} alertas pendientes${critical?' (hay críticas)':''}. Clic para abrir el panel.`:'Abrir Detector de Anomalías NoSQL';
    status.backgroundColor=critical&&vscode.ThemeColor?new vscode.ThemeColor('statusBarItem.errorBackground'):undefined;
    if(treeView)treeView.badge=pending?{value:pending,tooltip:`${pending} alertas pendientes`}:undefined;
  }

  // ---------------------------------------------------------------- avisos
  function handleNotifications(){
    const ids=pendingAlerts.map(a=>a.alert_id).filter(Boolean);
    if(!notifyReady){ids.forEach(id=>seenAlerts.add(id));notifyReady=true;return;}
    const min=config().get('notifyMinSeverity','high');
    const fresh=min==='off'?[]:alertsToNotify(pendingAlerts,seenAlerts,min);
    ids.forEach(id=>seenAlerts.add(id));
    if(!fresh.length||Date.now()<mutedUntil)return;
    const worst=fresh.reduce((a,b)=>severityRank(b.severity)>severityRank(a.severity)?b:a);
    const show=severityRank(worst.severity)>=4?vscode.window.showErrorMessage:vscode.window.showWarningMessage;
    if(fresh.length===1){
      const a=fresh[0];
      const text=`Alerta ${String(a.severity||'').toUpperCase()} en ${databaseLabel(a.database)}${a.collection?'.'+a.collection:''}: `
        +`${a.operation||'operación'} de ${a.records_affected??'?'} registros por ${a.user_id||'—'} (score ${a.score??0}).`;
      void Promise.resolve(show(text,'Ver detalle','Cambiar estado','Silenciar 1 h')).then(choice=>{
        if(choice==='Ver detalle')return vscode.commands.executeCommand('nosqlMonitor.openAlert',a.alert_id);
        if(choice==='Cambiar estado')return vscode.commands.executeCommand('nosqlMonitor.changeAlertStatus',a.alert_id);
        if(choice==='Silenciar 1 h')mutedUntil=Date.now()+MUTE_MS;
      });
    }else{
      void Promise.resolve(show(`${fresh.length} alertas nuevas pendientes (la más grave: ${String(worst.severity||'').toUpperCase()}).`,'Abrir panel','Silenciar 1 h')).then(choice=>{
        if(choice==='Abrir panel')return vscode.commands.executeCommand('nosqlMonitor.openPanel');
        if(choice==='Silenciar 1 h')mutedUntil=Date.now()+MUTE_MS;
      });
    }
  }
  function schedule(){
    if(timer){clearInterval(timer);timer=undefined;}
    const ms=autoRefreshMs(config().get('autoRefreshSeconds',60));
    if(!ms)return;
    timer=setInterval(()=>{void autoRefresh();},ms);
    if(timer.unref)timer.unref();
  }
  async function autoRefresh(){
    if(refreshing||!await context.secrets.get(JWT_SECRET))return;
    try{await refresh({quiet:true});}catch(e){log.appendLine('Actualización automática: '+(e.message||e));}
  }
  context.subscriptions.push({dispose:()=>{if(timer)clearInterval(timer);}});
  if(vscode.workspace.onDidChangeConfiguration){
    context.subscriptions.push(vscode.workspace.onDidChangeConfiguration(e=>{
      if(e.affectsConfiguration('nosqlMonitor.autoRefreshSeconds'))schedule();
    }));
  }
  schedule();

  async function checkHealth() {
    const result=await api('/health',{timeout:30000});
    if(result.status!=='ok') throw new Error('La API respondió, pero el estado no es OK.');
    notify('API activa y conectada: '+getUrl(),'success');
    return result;
  }

  async function saveApiUrl() {
    const existing=config().get('apiUrl',DEFAULT_URL);
    const answer=await vscode.window.showInputBox({prompt:'URL base de FastAPI (sin /docs ni /events)',value:existing,ignoreFocusOut:true,
      validateInput:v=>{try{normalizeBaseUrl(v);return null;}catch(e){return e.message;}}});
    if(answer===undefined)return;
    const url=normalizeBaseUrl(answer);
    await config().update('apiUrl',url,vscode.ConfigurationTarget.Global);
    await context.secrets.delete(JWT_SECRET);
    clearData();
    notify('URL actualizada. Por seguridad, vuelve a iniciar sesión.','success');
    broadcastConfig();
    return url;
  }
  async function saveApiKey() {
    const answer=await vscode.window.showInputBox({prompt:'EVENT_API_KEY de Render o de tu entorno local',password:true,ignoreFocusOut:true,placeHolder:'La clave no se mostrará ni guardará en archivos'});
    if(answer===undefined)return;
    const key=answer.trim();
    if(key.length<8) throw new Error('La API Key parece demasiado corta; revisa el valor.');
    await context.secrets.store(API_SECRET,key);
    notify('API Key guardada de forma segura en VS Code.','success');
  }
  async function login() {
    const choice=await vscode.window.showQuickPick([
      {label:'$(account) Continuar con Google',description:'Se abre el navegador',method:'google'},
      {label:'$(key) Usuario y contraseña',description:'Cuentas creadas por el administrador',method:'password'}
    ],{placeHolder:'¿Cómo quieres iniciar sesión?',ignoreFocusOut:true});
    if(!choice)return;
    if(choice.method==='google')return loginGoogle();
    return loginPassword();
  }
  async function loginGoogle() {
    const cfg=await api('/auth/google/config',{timeout:30000});
    if(!cfg.enabled)throw new Error('El inicio con Google no está activado en el servidor.');
    const scheme=EDITOR_SCHEMES.includes(vscode.env.uriScheme)?vscode.env.uriScheme:'vscode';
    const nonce=crypto.randomBytes(24).toString('base64url');
    googleLogin={nonce,expires:Date.now()+GOOGLE_WAIT_MS};
    const query=new URLSearchParams({client:'vscode',nonce,scheme});
    await openWeb(`${getUrl()}/auth/google/login?${query}`);
    notify('Completa el inicio con Google en el navegador; VS Code se actualizará al volver.','');
  }
  async function handleUri(uri) {
    if(uri.path!=='/auth')return;
    const params=new URLSearchParams(uri.query);
    const pending=googleLogin;googleLogin=undefined;
    const nonce=params.get('nonce')||'';
    const valid=pending&&pending.expires>Date.now()&&nonce.length===pending.nonce.length
      &&crypto.timingSafeEqual(Buffer.from(nonce),Buffer.from(pending.nonce));
    if(!valid)throw new Error('Inicio con Google no reconocido o vencido. Vuelve a intentarlo desde la extensión.');
    const error=params.get('error');
    if(error==='account_disabled'){
      const choice=await vscode.window.showErrorMessage('Tu cuenta está desactivada. Un administrador debe reactivarla; puedes pedirlo desde la web.','Abrir web');
      if(choice==='Abrir web')await openWeb(getUrl()+'/');
      return;
    }
    if(error)throw new Error(error==='cancelled'?'Cancelaste el inicio con Google.':'No se pudo iniciar sesión con Google. Vuelve a intentarlo.');
    const token=params.get('token')||'';
    if(!/^[\w-]+\.[\w-]+\.[\w-]+$/.test(token))throw new Error('El servidor no devolvió un token válido.');
    const me=await apiRequest(getUrl(),'/auth/me',{headers:{Authorization:`Bearer ${token}`},timeout:30000});
    await context.secrets.store(JWT_SECRET,token);
    notify('Sesión iniciada con Google como '+(me.display_name||me.username)+'.','success');
    await refresh();
  }
  async function loginPassword() {
    const username=await vscode.window.showInputBox({prompt:'Usuario de la aplicación (admin / analyst)',ignoreFocusOut:true});
    if(username===undefined)return;
    if(!username.trim()) throw new Error('Indica el usuario.');
    const password=await vscode.window.showInputBox({prompt:'Contraseña del dashboard',password:true,ignoreFocusOut:true});
    if(password===undefined)return;
    const data=await api('/auth/login',{
      method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},
      body:new URLSearchParams({username:username.trim(),password}).toString(),timeout:30000
    });
    if(!data.access_token)throw new Error('El servidor no devolvió un token JWT.');
    await context.secrets.store(JWT_SECRET,data.access_token);
    notify('Sesión JWT iniciada para '+username.trim()+'.','success');
    await refresh();
  }
  async function logout() {
    const token=await context.secrets.get(JWT_SECRET);
    if(token){try{await api('/auth/logout',{method:'POST',headers:{Authorization:`Bearer ${token}`},timeout:8000});}catch{log.appendLine('Logout local; la sesión remota podría haber expirado.');}}
    await context.secrets.delete(JWT_SECRET);
    clearData();
    notify('Sesión cerrada. La API Key de eventos permanece guardada.','success');
  }
  async function refresh(options={}) {
    if(refreshing)return refreshing;
    refreshing=doRefresh(options).finally(()=>{refreshing=undefined;});
    return refreshing;
  }
  async function doRefresh({quiet=false}={}) {
    broadcastConfig();
    const headers=await bearer();
    const filter=dbFilter?{database:dbFilter}:{};
    const results=await Promise.allSettled([
      api('/dashboard/summary',{headers,timeout:30000}),
      api(withQuery('/alerts',{limit:25,...filter}),{headers,timeout:30000}),
      api(withQuery('/events',{limit:25,...filter}),{headers,timeout:30000}),
      api('/integrations/history',{headers,timeout:30000}),
      api('/monitor/status',{headers,timeout:30000}),
      api('/events/databases',{headers,timeout:30000}),
      api('/sources',{headers,timeout:30000}),
      api(withQuery('/alerts',{status:'pending',limit:50}),{headers,timeout:30000})
    ]);
    if(results.slice(0,3).every(r=>r.status==='rejected')) throw results[0].reason;
    const val=i=>results[i].status==='fulfilled'?results[i].value:undefined;
    const names=['resumen','alertas','eventos','integraciones','monitoreo','bases','bases conectadas','pendientes'];
    // /sources y /events/databases pueden no existir en servidores antiguos: no son errores para el usuario.
    const errors=results.map((r,i)=>r.status==='rejected'&&i<5?`${names[i]}: ${r.reason.message}`:null).filter(Boolean);
    results.forEach((r,i)=>{if(r.status==='rejected'&&i>=5)log.appendLine(`Consulta de ${names[i]}: ${r.reason.message}`);});
    lastSummary=val(0);lastAlerts=Array.isArray(val(1))?val(1):[];
    const events=Array.isArray(val(2))?val(2):[];
    const history=Array.isArray(val(3))?val(3):[];
    lastMonitor=val(4);
    if(val(5))lastDatabases=val(5);
    const previousActive=activeSource()?.id;
    if(val(6))lastSources=val(6);
    if(previousActive&&activeSource()?.id!==previousActive)explorerTree=undefined;
    if(Array.isArray(val(7)))pendingAlerts=val(7);
    updateIndicators();
    emitter.fire();
    if(panel)void panel.webview.postMessage({type:'data',summary:lastSummary,alerts:lastAlerts,events,history,monitor:lastMonitor,
      databases:lastDatabases||null,filter:dbFilter,sources:publicSources(),activeDatabase:activeDatabase()});
    handleNotifications();
    if(quiet){if(errors.length)log.appendLine('Actualización parcial. '+errors.join(' | '));return;}
    if(errors.length)notify('Actualización parcial. '+errors.join(' | '),'error');
    else notify(`Alertas y eventos actualizados${dbFilter?' · base '+databaseLabel(dbFilter):''}.`,'success');
  }
  async function setFilter(value) {
    const next=value?validateDatabaseName(value):'';
    dbFilter=next;
    if(context.globalState)await context.globalState.update(FILTER_KEY,next||undefined);
    await refresh();
  }
  async function filterDatabase() {
    await bearer();
    if(!lastDatabases){try{await refresh();}catch(e){log.appendLine(e.message);}}
    const names=Array.isArray(lastDatabases?.databases)?lastDatabases.databases:[];
    const items=[{label:'$(list-flat) Todas las bases',value:''},
      ...names.map(n=>({label:'$(database) '+n,value:n,description:n===activeDatabase()?'vigilada ahora':''})),
      ...(lastDatabases?.has_unknown?[{label:'$(question) Sin base registrada (—)',value:NO_DATABASE,description:'simulador y eventos antiguos'}]:[])];
    for(const i of items)if(i.value===dbFilter)i.description=(i.description?i.description+' · ':'')+'filtro actual';
    const pick=await vscode.window.showQuickPick(items,{placeHolder:'Mostrar alertas y eventos de…',ignoreFocusOut:true});
    if(!pick)return;
    await setFilter(pick.value);
  }

  async function sendEvent(candidate) {
    const key=await context.secrets.get(API_SECRET);
    if(!key)throw new Error('Primero configura la API Key con el botón «API Key».');
    const event=validateEvent(candidate);
    const potentiallyHigh=(event.operation==='DELETE'&&event.records_affected>=200)||(event.operation==='UPDATE'&&event.records_affected>=500);
    const warning=potentiallyHigh
      ? 'Este evento de PRUEBA puede crear una alerta y activar Discord y GitHub Issues. NO modifica documentos reales en MongoDB. ¿Enviar?'
      : 'Se enviará un evento sintético al Detector NoSQL. No modifica documentos reales. ¿Continuar?';
    const confirmed=await vscode.window.showWarningMessage(warning,{modal:potentiallyHigh},'Enviar evento');
    if(confirmed!=='Enviar evento')return;
    const saved=await api('/events',{method:'POST',headers:{'X-API-Key':key,'Content-Type':'application/json'},body:event,timeout:45000});
    if(panel)void panel.webview.postMessage({type:'result',event:saved});
    const analysis=saved.analysis||{};
    vscode.window.showInformationMessage(`NoSQL: ${saved.event_id||'evento'} · ${analysis.score??0} puntos · ${(analysis.severity||'normal').toUpperCase()}`);
    if(await context.secrets.get(JWT_SECRET)){
      // La alerta que crea una prueba propia no se anuncia como aviso nuevo.
      if(analysis.alert_id)seenAlerts.add(analysis.alert_id);
      try{await refresh();}catch(e){log.appendLine('No se pudo refrescar tras envío: '+e.message);}
    }
    return saved;
  }
  async function showAlert(alertId) {
    if(typeof alertId!=='string'||!ALERT_ID.test(alertId))throw new Error('Identificador de alerta no válido.');
    if(!panel) await openPanel();
    void panel.webview.postMessage({type:'alertLoading',id:alertId});
    try{
      const headers=await bearer();
      const row=await api(`/alerts/${alertId}`,{headers});
      const detail={alert_id:row.alert_id,user_id:row.user_id,operation:row.operation,collection:row.collection,
        database:row.database,cluster:row.cluster,
        records_affected:row.records_affected,score:row.score,severity:row.severity,status:row.status,
        occurrence_count:row.occurrence_count,created_at:row.created_at,last_seen_at:row.last_seen_at,updated_at:row.updated_at,
        status_source:row.status_source,reviewed_by:row.reviewed_by,
        status_history:Array.isArray(row.status_history)?row.status_history.slice(-20).map(h=>({from:h.from,to:h.to,by:h.by,source:h.source,justification:h.justification,at:h.at})):[],
        detections:Array.isArray(row.detections)?row.detections.map(d=>({type:d.type,score:d.score,reason:d.reason})):[]};
      void panel.webview.postMessage({type:'alertDetails',detail});
    }catch(e){
      void panel.webview.postMessage({type:'alertError',id:alertId,message:e.message||'No se pudo obtener el detalle.'});
      throw e;
    }
  }
  async function setAlertStatus(alertId,newStatus,justification) {
    if(typeof alertId!=='string'||!ALERT_ID.test(alertId))throw new Error('Identificador de alerta no válido.');
    if(!STATUS_LABELS[newStatus])throw new Error('Estado no válido.');
    const reason=validateJustification(justification);
    const headers={...await bearer(),'Content-Type':'application/json'};
    await api(`/alerts/${alertId}/status`,{method:'PATCH',headers,body:{status:newStatus,justification:reason},timeout:30000});
    notify(`${alertId} marcada como ${STATUS_LABELS[newStatus].toLowerCase()}.`,'success');
    vscode.window.showInformationMessage(`NoSQL: ${alertId} → ${statusText(newStatus,'vscode')}`);
    try{await refresh();}catch(e){log.appendLine('No se pudo refrescar tras cambiar estado: '+e.message);}
    if(panel)await showAlert(alertId);
  }
  async function changeAlertStatus(alertId) {
    if(alertId&&typeof alertId==='object')alertId=alertId.alertId; // desde el menú contextual del árbol
    await bearer();
    if(typeof alertId!=='string'){
      if(!lastAlerts.length)await refresh();
      const pick=await vscode.window.showQuickPick(lastAlerts.slice(0,25).map(a=>({
        label:a.alert_id,description:`${String(a.severity||'').toUpperCase()} · ${a.score||0} pts · ${statusText(a.status,a.status_source)}`,
        detail:`${databaseLabel(a.database)} · ${a.user_id} · ${(a.types||[]).join(' + ')}`,id:a.alert_id})),{placeHolder:'Elige la alerta',ignoreFocusOut:true});
      if(!pick)return;
      alertId=pick.id;
    }
    const current=(lastAlerts.find(a=>a.alert_id===alertId)||pendingAlerts.find(a=>a.alert_id===alertId)||{}).status;
    const options=[['reviewed','$(eye) Marcar revisada'],['resolved','$(check) Marcar resuelta'],['pending','$(history) Volver a pendiente']]
      .filter(([value])=>value!==current).map(([value,label])=>({label,value}));
    const choice=await vscode.window.showQuickPick(options,{placeHolder:`Nuevo estado para ${alertId}`,ignoreFocusOut:true});
    if(!choice)return;
    const justification=await vscode.window.showInputBox({
      prompt:`Justificación para marcar ${alertId} como ${STATUS_LABELS[choice.value].toLowerCase()} (obligatoria)`,
      placeHolder:'Ej.: Se confirmó con el equipo que fue una limpieza programada.',ignoreFocusOut:true,
      validateInput:v=>{try{validateJustification(v);return null;}catch(e){return e.message;}}
    });
    if(justification===undefined)return;
    await setAlertStatus(alertId,choice.value,justification);
  }

  // ---------------------------------------------------------------- bases conectadas
  async function ensureSources(){
    const headers=await bearer();
    if(!lastSources){lastSources=await api('/sources',{headers,timeout:30000});emitter.fire();}
    return headers;
  }
  function requireManage(){
    if(!canManage())throw new Error('Solo un administrador puede cambiar o probar las bases conectadas.');
  }
  async function switchDatabase(target) {
    const headers=await ensureSources();
    requireManage();
    let source=target&&typeof target==='object'?sourceList().find(s=>s.id===target.sourceId):undefined;
    if(!source){
      const others=sourceList().filter(s=>!s.active);
      if(!others.length){
        const open=await vscode.window.showInformationMessage('No hay otras bases conectadas. Agrégalas desde la web.','Abrir web');
        if(open==='Abrir web')await openWeb(getUrl()+'/explorer-page');
        return;
      }
      const current=activeSource();
      const pick=await vscode.window.showQuickPick(sourceList().map(s=>({
        label:(s.active?'$(check) ':'$(database) ')+(s.name||s.database),description:s.database!==s.name?s.database:'',
        detail:sourceDetail(s),id:s.id,active:s.active})),
        {placeHolder:`¿Qué base debe vigilar el detector?${current?' Ahora: '+(current.name||current.database):''}`,ignoreFocusOut:true});
      if(!pick||pick.active)return;
      source=sourceList().find(s=>s.id===pick.id);
    }
    if(!source||source.active)return;
    if(!SOURCE_ID.test(String(source.id)))throw new Error('Identificador de base no válido.');
    const current=activeSource();
    const ok=await vscode.window.showWarningMessage(
      `¿Vigilar ${source.name||source.database} en lugar de ${current?(current.name||current.database):'la base actual'}? El agente se reconectará y las alertas nuevas vendrán de esa base.`,
      {modal:true},'Vigilar esta base');
    if(ok!=='Vigilar esta base')return;
    notify(`Conectando con ${source.name||source.database}…`,'');
    const result=await api(`/sources/${source.id}/activate`,{method:'POST',headers,timeout:60000});
    explorerTree=undefined;lastSources=undefined;
    vscode.window.showInformationMessage(`NoSQL: ahora se vigila ${result.database||source.database}.`);
    await refresh();
  }
  async function testSource(target) {
    const headers=await ensureSources();
    requireManage();
    let source=target&&typeof target==='object'?sourceList().find(s=>s.id===target.sourceId):undefined;
    if(!source){
      const pick=await vscode.window.showQuickPick(sourceList().map(s=>({label:s.name||s.database,detail:sourceDetail(s),id:s.id})),
        {placeHolder:'¿Qué base quieres probar?',ignoreFocusOut:true});
      if(!pick)return;
      source=sourceList().find(s=>s.id===pick.id);
    }
    if(!source||!SOURCE_ID.test(String(source.id)))throw new Error('Identificador de base no válido.');
    const result=await api(`/sources/${source.id}/test`,{method:'POST',headers,timeout:60000});
    const name=source.name||source.database;
    if(result.ok){
      const count=Array.isArray(result.collections)?result.collections.length:0;
      vscode.window.showInformationMessage(`NoSQL: ${name} responde · ${result.ping_ms??'?'} ms · ${count} colecciones · ${result.can_write?'lectura y escritura':'solo lectura'}.`);
    }else{
      vscode.window.showErrorMessage(`NoSQL: ${name} no responde. ${result.error||''}`.trim());
    }
    lastSources=undefined;
    try{await refresh({quiet:true});}catch(e){log.appendLine(e.message);}
  }

  // ---------------------------------------------------------------- explorador
  async function loadExplorerTree(){
    const headers=await bearer();
    explorerTree=await api('/explorer/tree',{headers,timeout:45000});
    return explorerTree;
  }
  async function showJson(header,value){
    const content=`// ${header}\n${JSON.stringify(value,null,2)}\n`;
    const doc=await vscode.workspace.openTextDocument({language:'jsonc',content});
    await vscode.window.showTextDocument(doc,{viewColumn:vscode.ViewColumn.Beside,preview:true});
  }
  async function openCollection(databaseName,collection) {
    if(databaseName&&typeof databaseName==='object'){collection=databaseName.collection;databaseName=databaseName.database;}
    validateDatabaseName(databaseName);
    if(typeof collection!=='string'||!COLLECTION_NAME.test(collection))throw new Error('Colección no válida.');
    const headers=await bearer();
    const data=await api(withQuery('/explorer/documents',{database:databaseName,collection,limit:20}),{headers,timeout:45000});
    const docs=Array.isArray(data.documents)?data.documents:[];
    await showJson(`${databaseName}.${collection} · ${docs.length} de ${data.total??docs.length} documentos (los más recientes)${data.masked?' · datos sensibles ocultos':''}`,docs);
  }
  async function openIndexes(target) {
    const databaseName=target?.database,collection=target?.collection;
    validateDatabaseName(databaseName);
    if(typeof collection!=='string'||!COLLECTION_NAME.test(collection))throw new Error('Colección no válida.');
    const headers=await bearer();
    const data=await api(withQuery('/explorer/indexes',{database:databaseName,collection}),{headers,timeout:45000});
    await showJson(`Índices de ${databaseName}.${collection}`,data.indexes||[]);
  }
  function commandFromEditor(){
    const editor=vscode.window.activeTextEditor;
    if(!editor)throw new Error('Abre un archivo y escribe una consulta, por ejemplo db.pedidos.find({}).');
    const selection=editor.selection;
    const text=selection&&!selection.isEmpty?editor.document.getText(selection):extractCommand(editor.document.getText(),selection?selection.active.line:0);
    return validateCommand(text);
  }
  async function runCommand(command,databaseName){
    const headers={...await bearer(),'Content-Type':'application/json'};
    const body={command,database:databaseName};
    let result;
    try{
      result=await api('/explorer/run',{method:'POST',headers,body,timeout:60000});
    }catch(e){
      if(e.code!=='confirm_required')throw e;
      const ok=await vscode.window.showWarningMessage(e.message,{modal:true},'Ejecutar');
      if(ok!=='Ejecutar')return;
      result=await api('/explorer/run',{method:'POST',headers,body:{...body,confirm:true},timeout:60000});
    }
    const target=result.collection?`${result.database}.${result.collection}`:result.database;
    await showJson(`${target} · ${result.method}() · ${result.summary||''} · ${result.took_ms??'?'} ms${result.masked?' · datos sensibles ocultos':''}`,result.result);
    if(result.write){
      vscode.window.showInformationMessage(`NoSQL: ${result.summary}. El detector registrará el cambio.`);
      try{await refresh({quiet:true});}catch(e){log.appendLine(e.message);}
    }
  }
  async function runQuery() {
    const command=commandFromEditor();
    if(!lastSources&&!lastMonitor){try{await ensureSources();}catch(e){log.appendLine(e.message);}}
    const databaseName=activeDatabase();
    if(!databaseName)return runQueryIn(command);
    await runCommand(command,validateDatabaseName(databaseName));
  }
  async function runQueryIn(preselected) {
    const command=typeof preselected==='string'?preselected:commandFromEditor();
    const tree=explorerTree||await loadExplorerTree();
    const items=(tree.databases||[]).filter(d=>d.accessible!==false).map(d=>({label:'$(database) '+d.name,value:d.name,
      description:d.role==='cliente'?'vigilada · '+(d.writable?'lectura y escritura':'solo lectura'):(d.role==='detector'?'base del detector · solo lectura':'solo lectura')}));
    const pick=await vscode.window.showQuickPick(items,{placeHolder:'¿En qué base ejecutar la consulta?',ignoreFocusOut:true});
    if(!pick)return;
    await runCommand(command,validateDatabaseName(pick.value));
  }

  async function openPanel() {
    if(panel){panel.reveal();return;}
    panel=vscode.window.createWebviewPanel('nosqlMonitor','NoSQL Anomaly Monitor',vscode.ViewColumn.One,
      {enableScripts:true,retainContextWhenHidden:true,localResourceRoots:[vscode.Uri.joinPath(context.extensionUri,'media')]});
    panel.iconPath=vscode.Uri.joinPath(context.extensionUri,'resources','icon.svg');
    panel.webview.html=htmlForWebview(panel.webview,context.extensionUri);
    panel.onDidDispose(()=>{panel=undefined;},null,context.subscriptions);
    panel.webview.onDidReceiveMessage(async msg=>{
      if(!msg||typeof msg!=='object')return;
      try{
        switch(msg.action){
          case 'init':broadcastConfig();if(await context.secrets.get(JWT_SECRET))await refresh();break;
          case 'refresh':await refresh();break;
          case 'health':await checkHealth();break;
          case 'configure':await saveApiUrl();break;
          case 'key':await saveApiKey();break;
          case 'login':await loginPassword();break;
          case 'googleLogin':await loginGoogle();break;
          case 'setStatus':await setAlertStatus(msg.id,msg.status,msg.justification);break;
          case 'logout':await logout();break;
          case 'event':await sendEvent(msg.event);break;
          case 'preset':await sendEvent(preset(msg.kind));break;
          case 'issues':await openWeb(config().get('githubIssuesUrl',ISSUES));break;
          case 'dashboard':await openWeb(getUrl()+'/dashboard');break;
          case 'alertDetails':await showAlert(msg.id);break;
          case 'filter':await setFilter(typeof msg.database==='string'?msg.database:'');break;
          case 'switchDatabase':await switchDatabase(typeof msg.id==='string'?{sourceId:msg.id}:undefined);break;
          case 'addSource':await openWeb(getUrl()+'/explorer-page');break;
        }
      }catch(e){notify(e.message||'Ocurrió un error.','error');log.appendLine(String(e.message||e));}
    },null,context.subscriptions);
    broadcastConfig();
  }
  function cmd(id,handler){context.subscriptions.push(vscode.commands.registerCommand('nosqlMonitor.'+id,async(...args)=>{
    try{return await handler(...args);}catch(e){notify(e.message||String(e),'error');}
  }));}
  cmd('openPanel',openPanel);
  cmd('refresh',()=>refresh());
  cmd('checkHealth',checkHealth);
  cmd('setApiUrl',saveApiUrl);
  cmd('setApiKey',saveApiKey);
  cmd('login',login);
  cmd('loginGoogle',loginGoogle);
  cmd('changeAlertStatus',changeAlertStatus);
  context.subscriptions.push(vscode.window.registerUriHandler({handleUri:async uri=>{
    try{await handleUri(uri);}catch(e){notify(e.message||String(e),'error');}
  }}));
  cmd('logout',logout);
  cmd('sendNormal',()=>sendEvent(preset('normal')));
  cmd('sendCritical',()=>sendEvent(preset('critical-delete')));
  cmd('openIssues',()=>openWeb(config().get('githubIssuesUrl',ISSUES)));
  cmd('openDashboard',()=>openWeb(getUrl()+'/dashboard'));
  cmd('openAlert',showAlert);
  cmd('filterDatabase',filterDatabase);
  cmd('switchDatabase',switchDatabase);
  cmd('testSource',testSource);
  cmd('addSource',()=>openWeb(getUrl()+'/explorer-page'));
  cmd('openCollection',openCollection);
  cmd('openIndexes',openIndexes);
  cmd('runQuery',runQuery);
  cmd('runQueryIn',()=>runQueryIn());
  cmd('refreshExplorer',async()=>{explorerTree=undefined;emitter.fire();});

  // ---------------------------------------------------------------- barra lateral
  function item(label,command,icon,description){
    const t=new vscode.TreeItem(label,vscode.TreeItemCollapsibleState.None);
    t.command={command:'nosqlMonitor.'+command,title:label};t.iconPath=new vscode.ThemeIcon(icon);
    if(description)t.description=description;
    return t;
  }
  function section(label,key,icon,expanded=true,description){
    const t=new vscode.TreeItem(label,expanded?vscode.TreeItemCollapsibleState.Expanded:vscode.TreeItemCollapsibleState.Collapsed);
    t.section=key;t.iconPath=new vscode.ThemeIcon(icon);if(description)t.description=description;return t;
  }
  function alertItem(a){
    const t=item(a.alert_id,'openAlert',a.status==='resolved'?'pass':'warning',`${String(a.severity||'').toUpperCase()} · ${a.score||0} pts · ${statusText(a.status,a.status_source)}`);
    t.command.arguments=[a.alert_id];
    t.tooltip=`${databaseLabel(a.database)}${a.collection?'.'+a.collection:''} | ${a.user_id} | ${(a.types||[]).join(' + ')}`;
    t.contextValue='nosqlAlert';t.alertId=a.alert_id;return t;
  }
  function alertChildren(){
    const groups=new Map();
    for(const a of lastAlerts.slice(0,25)){const key=a.database||NO_DATABASE;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(a);}
    if(dbFilter||groups.size<=1)return lastAlerts.slice(0,10).map(alertItem);
    return [...groups.entries()].map(([db,rows])=>{
      const g=section(db===NO_DATABASE?'Sin base registrada (—)':db,'alertGroup',db===NO_DATABASE?'question':'database',db===activeDatabase(),String(rows.length));
      g.database=db;g.rows=rows;return g;
    });
  }
  async function explorerChildren(node){
    if(node.section==='explorer'){
      let tree;
      try{tree=explorerTree||await loadExplorerTree();}
      catch(e){const t=item('No se pudo cargar: '+(e.message||e),'refreshExplorer','error');t.tooltip='Clic para reintentar';return[t];}
      return (tree.databases||[]).map(d=>{
        const t=section(d.name,'explorerDb','database',false,
          d.accessible===false?'sin acceso':(d.role==='cliente'?'vigilada':d.role==='detector'?'detector':'')+` · ${(d.collections||[]).length}`);
        t.database=d.name;t.collections=d.collections||[];
        t.tooltip=d.role==='cliente'?(d.writable?'Base vigilada · lectura y escritura (administradores)':'Base vigilada · solo lectura'):'Solo lectura';
        if(d.accessible===false)t.collapsibleState=vscode.TreeItemCollapsibleState.None;
        return t;
      });
    }
    if(node.section==='explorerDb'){
      if(!node.collections.length)return[item('Sin colecciones','refreshExplorer','info')];
      return node.collections.map(c=>{
        const t=item(c.name,'openCollection','symbol-field',c.count==null?'':String(c.count));
        t.command.arguments=[node.database,c.name];t.tooltip=`Ver los últimos 20 documentos de ${node.database}.${c.name}`;
        t.contextValue='nosqlCollection';t.database=node.database;t.collection=c.name;return t;
      });
    }
    return[];
  }
  const treeProvider={onDidChangeTreeData:emitter.event,
    getTreeItem:x=>x,
    getChildren:node=>{
      if(node?.section==='alerts')return alertChildren();
      if(node?.section==='alertGroup')return node.rows.map(alertItem);
      if(node?.section==='sources')return sourceList().map(s=>{
        const t=item(s.name||s.database,canManage()&&!s.active?'switchDatabase':'refresh',s.active?'pass-filled':(s.last_check&&s.last_check.ok===false?'error':'circle-large-outline'),sourceDetail(s));
        t.command.arguments=canManage()&&!s.active?[{sourceId:s.id}]:[];
        t.tooltip=`${s.database}${s.cluster?' · '+s.cluster:''}\n${sourceDetail(s)}${canManage()&&!s.active?'\nClic para vigilar esta base':''}`;
        t.contextValue='nosqlSource'+(canManage()?'.manage':'')+(s.active?'.active':'');t.sourceId=s.id;return t;
      }).concat(canManage()?[item('Agregar base (abre la web)','addSource','add')]:[]);
      if(node?.section==='explorer'||node?.section==='explorerDb')return explorerChildren(node);
      if(node)return[];
      const items=[item('Abrir panel completo','openPanel','dashboard'),item('Actualizar alertas','refresh','refresh'),
        item('Comprobar conexión','checkHealth','plug'),item('Iniciar sesión','login','account'),
        item('Guardar API Key','setApiKey','key'),item('Configurar URL','setApiUrl','gear'),
        item('Enviar evento normal','sendNormal','play'),item('Enviar prueba CRITICAL','sendCritical','warning'),
        item('Abrir GitHub Issues','openIssues','github')];
      if(lastMonitor){
        const live=lastMonitor.enabled&&lastMonitor.connected;
        const label=live?'Monitoreo en vivo: activo':(lastMonitor.enabled?'Monitoreo en vivo: reconectando':'Monitoreo en vivo: desactivado');
        const t=item(label,'refresh',live?'pulse':'circle-slash',live?String(lastMonitor.database||''):'');
        t.tooltip=live?`Base: ${lastMonitor.database} · cambios: ${lastMonitor.changes_seen||0} · lotes: ${lastMonitor.batches_sent||0}`:(lastMonitor.last_error||lastMonitor.message||'');
        items.unshift(t);
      }
      if(lastSummary||lastAlerts.length){
        const f=item(dbFilter?`Filtro: ${databaseLabel(dbFilter)}`:'Filtro: todas las bases','filterDatabase','filter','clic para cambiar');
        items.push(f);
      }
      if(lastAlerts.length)items.push(section(`Alertas recientes (${lastAlerts.length})`,'alerts','shield',true,dbFilter?databaseLabel(dbFilter):''));
      if(sourceList().length)items.push(section(`Bases conectadas (${sourceList().length})`,'sources','database',true));
      if(lastSummary||lastSources)items.push(section('Explorador de datos','explorer','search',false));
      return items;
    }
  };
  treeView=vscode.window.createTreeView('nosqlMonitor.sidebar',{treeDataProvider:treeProvider});
  context.subscriptions.push(treeView);
  updateIndicators();
}

function deactivate() {}
module.exports={activate,deactivate};
