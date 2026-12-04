'use strict';
(function () {
  const vscode = acquireVsCodeApi();
  const $ = id => document.getElementById(id);
  const send = (action, extra = {}) => vscode.postMessage({action, ...extra});
  const notice = (text, kind='') => { $('notice').textContent = String(text); $('notice').className='notice '+kind; };
  const setText = (id, text) => { $(id).textContent = text == null ? '—' : String(text); };
  const td = (tr, value, styleClass) => {
    const cell=document.createElement('td'); cell.textContent=String(value == null ? '—' : value);
    if (styleClass) cell.className=styleClass;
    tr.appendChild(cell); return cell;
  };
  const empty = (id, text, columns) => { const tbody=$(id); tbody.replaceChildren(); const tr=document.createElement('tr'); const cell=td(tr,text); cell.colSpan=columns; tbody.appendChild(tr); };
  function renderAlerts(rows) {
    const b=$('alertsBody'); b.replaceChildren();
    if (!rows?.length) { empty('alertsBody','No hay alertas para mostrar.',6); return; }
    for(const a of rows.slice(0,25)) {
      const tr=document.createElement('tr'); tr.className='clickable';
      td(tr,a.alert_id); td(tr,a.user_id); td(tr,(a.types||[]).join(' + ')||a.signature||a.operation); td(tr,a.score);
      td(tr,(a.severity||'').toUpperCase(),'sev '+String(a.severity||'').toLowerCase()); td(tr,statusLabel(a.status));
      tr.dataset.id=a.alert_id;tr.tabIndex=0;tr.setAttribute('role','button');tr.setAttribute('aria-label','Ver detalle de '+a.alert_id);
      const open=()=>{selectRow(a.alert_id);send('alertDetails',{id:a.alert_id});};
      tr.addEventListener('click',open);tr.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();open();}});b.appendChild(tr);
    }
  }
  function selectRow(id) {
    for(const r of document.querySelectorAll('#alertsBody tr')) r.classList.toggle('selected',r.dataset.id===id);
  }
  function showDetailBox() {
    const box=$('alertDetails'); box.hidden=false; box.replaceChildren();
    box.scrollIntoView({behavior:'smooth',block:'start'}); return box;
  }
  // La API devuelve fechas en UTC; si no traen zona horaria se interpretan como UTC.
  const toDate = v => { const t=String(v); return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(t)?t:t+'Z'); };
  const fmtDate = v => v ? toDate(v).toLocaleString('es-PE') : '—';
  const STATUS = {pending:'Pendiente',reviewed:'Revisada',resolved:'Resuelta'};
  const statusLabel = v => STATUS[v] || v || '—';
  function el(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=String(text);if(cls)n.className=cls;return n;}
  function renderAlertDetail(d) {
    const box=showDetailBox(); selectRow(d.alert_id);
    const head=el('div',null,'ad-head');
    head.appendChild(el('strong',d.alert_id));
    head.appendChild(el('span',String(d.severity||'').toUpperCase(),'sev '+String(d.severity||'').toLowerCase()));
    head.appendChild(el('span','Score '+(d.score??0)+'/100','ad-score'));
    const close=el('button','Cerrar','ad-close');close.addEventListener('click',()=>{box.hidden=true;selectRow(null);});
    head.appendChild(close); box.appendChild(head);
    const fmt=fmtDate;
    const grid=el('dl',null,'ad-grid');
    for(const [k,v] of [['Usuario',d.user_id],['Operación',d.operation],['Colección',d.collection],['Registros afectados',d.records_affected],['Estado',statusLabel(d.status)],['Ocurrencias',d.occurrence_count??1],['Creada',fmt(d.created_at)],['Última vez',fmt(d.updated_at||d.created_at)]]){
      grid.appendChild(el('dt',k)); grid.appendChild(el('dd',v==null||v===''?'—':v));
    }
    box.appendChild(grid);
    box.appendChild(el('h3','Reglas detectadas'));
    const ul=el('ul',null,'ad-rules');
    if(!d.detections?.length) ul.appendChild(el('li','Sin detalle de reglas.'));
    for(const r of d.detections||[]){const li=el('li');li.appendChild(el('b',r.type+' · '+(r.score??0)+' pts'));li.appendChild(el('span',r.reason||''));ul.appendChild(li);}
    box.appendChild(ul);
  }
  function renderEvents(rows) {
    const b=$('eventsBody');b.replaceChildren();
    if(!rows?.length){empty('eventsBody','No hay eventos para mostrar.',6);return;}
    for(const e of rows.slice(0,25)) {
      const tr=document.createElement('tr');td(tr,e.event_id);td(tr,e.operation);td(tr,e.records_affected);td(tr,e.user_id);td(tr,e.anomaly_score);
      td(tr,e.is_anomalous?'Anómalo':'Normal',e.is_anomalous?'sev high':'');b.appendChild(tr);
    }
  }
  function renderHistory(rows) {
    const list=$('historyList');list.replaceChildren();
    if(!rows?.length){const li=document.createElement('li');li.textContent='No hay registros de integración.';list.appendChild(li);return;}
    for(const row of rows.slice(0,10)) {
      const li=document.createElement('li');li.textContent=`${String(row.provider||'integración').toUpperCase()} · ${row.status||'registrado'}`;
      const sm=document.createElement('small');sm.textContent=`${row.alert_id||'—'} · ${fmtDate(row.created_at)}`;
      li.appendChild(sm);list.appendChild(li);
    }
  }
  function renderMonitor(m) {
    const stats=$('liveStats');stats.replaceChildren();
    const live=!!(m&&m.enabled&&m.connected);
    $('liveDot').className='dot '+(live?'green':(m&&m.enabled?'amber':'off'));
    if(!m){setText('liveState','Estado no disponible.');return;}
    if(!m.enabled){setText('liveState','Desactivado');setText('liveDetail',m.message||'Configura SOURCE_MONGO_URI en el servidor.');return;}
    setText('liveState',live?'Activo · vigilando cambios reales':'Reconectando…');
    setText('liveDetail',live?'Cada INSERT, UPDATE o DELETE de la base del cliente se analiza automáticamente.':(m.last_error||'Esperando conexión con la base del cliente.'));
    const fmt=fmtDate;
    const rows=[['Base vigilada',m.database],['Colecciones',(m.collections||[]).join(', ')],['Cambios detectados',m.changes_seen],['Lotes enviados al detector',m.batches_sent],['Último cambio',fmt(m.last_change_at)]];
    for(const [k,v] of rows){const li=document.createElement('li');li.textContent=k;const sm=document.createElement('small');sm.textContent=String(v==null?'—':v);li.appendChild(sm);stats.appendChild(li);}
  }
  const commands = {refresh:'refresh',health:'health',configure:'configure',key:'key',login:'login',logout:'logout',issues:'issues',dashboard:'dashboard'};
  for (const [id,action] of Object.entries(commands)) $(id).addEventListener('click',()=>send(action));
  for(const b of document.querySelectorAll('[data-preset]')) b.addEventListener('click',()=>send('preset',{kind:b.dataset.preset}));
  $('eventForm').addEventListener('submit',ev=>{
    ev.preventDefault();const fd=new FormData(ev.target);const event={};for(const [k,v] of fd.entries()) event[k]=v;
    if(!event.timestamp) delete event.timestamp; send('event',{event});
  });
  window.addEventListener('message',ev=>{
    const msg=ev.data||{};
    if(msg.type==='status') notice(msg.message,msg.kind||'');
    if(msg.type==='config') setText('apiUrl',msg.url);
    if(msg.type==='data'){
      setText('evTotal',msg.summary?.events?.total);setText('evAnom',msg.summary?.events?.anomalous);
      setText('alTotal',msg.summary?.alerts?.total);setText('alCritical',msg.summary?.alerts?.critical);
      renderAlerts(msg.alerts);renderEvents(msg.events);renderHistory(msg.history);renderMonitor(msg.monitor);
      notice('Datos actualizados desde FastAPI. Sesión autenticada.','success');
    }
    if(msg.type==='result'){
      const e=msg.event||{}; const a=e.analysis||{};
      const detections=(a.detections||[]).map(d=>d.type+' ('+d.score+' puntos)').join(', ')||'Ninguna';
      const integrations=Object.entries(a.integrations||{}).map(([k,v])=>k+': '+(v.status||'—')).join(', ')||'Sin integraciones nuevas';
      $('lastResult').hidden=false;
      $('resultText').textContent=`Evento: ${e.event_id||'—'}\nOperación: ${e.operation||'—'}\nAnómalo: ${a.is_anomalous?'SÍ':'NO'}\nScore: ${a.score??0}/100\nSeveridad: ${String(a.severity||'NORMAL').toUpperCase()}\nDetecciones: ${detections}\nAlerta: ${a.alert_id||'—'}\nAgrupada: ${a.alert_merged?'Sí':'No'}\nIntegraciones: ${integrations}`;
      notice('Evento enviado y analizado correctamente.','success');
    }
    if(msg.type==='alertLoading'){selectRow(msg.id);showDetailBox().appendChild(el('p','Cargando detalle de '+msg.id+'…','muted'));}
    if(msg.type==='alertError'){showDetailBox().appendChild(el('p','No se pudo cargar '+msg.id+': '+msg.message,'muted'));}
    if(msg.type==='alertDetails'&&msg.detail) renderAlertDetail(msg.detail);
  });
  send('init');
}());
