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
  const dbLabel = v => !v || v==='-' ? '—' : String(v);
  const dbCell = (tr, v) => td(tr, dbLabel(v), 'db'+(!v||v==='-'?' none':''));
  let currentFilter='';
  function renderAlerts(rows) {
    const b=$('alertsBody'); b.replaceChildren();
    if (!rows?.length) { empty('alertsBody',currentFilter?'No hay alertas en '+dbLabel(currentFilter)+'.':'No hay alertas para mostrar.',7); return; }
    for(const a of rows.slice(0,25)) {
      const tr=document.createElement('tr'); tr.className='clickable';
      td(tr,a.alert_id); dbCell(tr,a.database); td(tr,a.user_id); td(tr,(a.types||[]).join(' + ')||a.signature||a.operation); td(tr,a.score);
      td(tr,(a.severity||'').toUpperCase(),'sev '+String(a.severity||'').toLowerCase()); td(tr,statusWithSource(a.status,a.status_source),'st '+String(a.status||''));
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
  const SOURCE = {web:'Web',vscode:'VS Code'};
  const statusWithSource = (v,src) => v&&v!=='pending'&&SOURCE[src] ? `${statusLabel(v)} · ${SOURCE[src]}` : statusLabel(v);
  const ACTIONS = [['reviewed','Marcar revisada'],['resolved','Marcar resuelta'],['pending','Volver a pendiente']];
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
    for(const [k,v] of [['Base',dbLabel(d.database)],['Clúster',d.cluster],['Usuario',d.user_id],['Operación',d.operation],['Colección',d.collection],['Registros afectados',d.records_affected],['Estado',statusWithSource(d.status,d.status_source)],['Cambiado por',d.reviewed_by],['Ocurrencias',d.occurrence_count??1],['Creada',fmt(d.created_at)],['Última vez',fmt(d.updated_at||d.created_at)]]){
      grid.appendChild(el('dt',k)); grid.appendChild(el('dd',v==null||v===''?'—':v));
    }
    box.appendChild(grid);
    box.appendChild(el('h3','Reglas detectadas'));
    const ul=el('ul',null,'ad-rules');
    if(!d.detections?.length) ul.appendChild(el('li','Sin detalle de reglas.'));
    for(const r of d.detections||[]){const li=el('li');li.appendChild(el('b',r.type+' · '+(r.score??0)+' pts'));li.appendChild(el('span',r.reason||''));ul.appendChild(li);}
    box.appendChild(ul);
    renderStatusEditor(box,d);
    box.appendChild(el('h3','Historial de estados'));
    const hist=el('ol',null,'ad-history');
    const items=(d.status_history||[]).slice().reverse();
    if(!items.length) hist.appendChild(el('li','Sin cambios de estado todavía.','muted'));
    for(const h of items){
      const li=el('li',null,'to-'+String(h.to||''));
      const line=el('div',null,'h-line');
      line.appendChild(el('b',`${statusLabel(h.from)} → ${statusLabel(h.to)}`));
      line.appendChild(el('span',SOURCE[h.source]||'Web','src '+(h.source==='vscode'?'vs':'web')));
      li.appendChild(line);
      li.appendChild(el('p','“'+(h.justification||'')+'”'));
      li.appendChild(el('small',`${h.by||'—'} · ${fmtDate(h.at)}`));
      hist.appendChild(li);
    }
    box.appendChild(hist);
  }
  function renderStatusEditor(box,d) {
    box.appendChild(el('h3','Cambiar estado'));
    const wrap=el('div',null,'st-editor');
    const buttons=el('div',null,'st-buttons');
    const form=el('form',null,'st-form'); form.hidden=true;
    const label=el('label'); const target=el('b','—');
    const title=el('span'); title.appendChild(document.createTextNode('Justificación para ')); title.appendChild(target); label.appendChild(title);
    label.appendChild(el('small','Obligatoria · queda en el historial y en la bitácora'));
    const area=document.createElement('textarea'); area.rows=3; area.maxLength=500;
    area.placeholder='Ej.: Se confirmó con el equipo que fue una limpieza programada.';
    const foot=el('div',null,'st-foot'); const count=el('small','0 / 500');
    const cancel=el('button','Cancelar'); cancel.type='button';
    const ok=el('button','Confirmar cambio','primary'); ok.type='submit'; ok.disabled=true;
    const actions=el('div',null,'st-actions'); actions.append(cancel,ok); foot.append(count,actions);
    form.append(label,area,foot);
    let chosen=null;
    for(const [value,text] of ACTIONS){
      const b=el('button',text,'st-btn '+value); b.type='button';
      if(value===d.status){b.disabled=true;b.classList.add('current');b.title='Estado actual';}
      b.addEventListener('click',()=>{
        chosen=value; target.textContent=statusLabel(value);
        for(const x of buttons.children) x.classList.toggle('chosen',x===b);
        form.hidden=false; area.focus();
      });
      buttons.appendChild(b);
    }
    const update=()=>{const n=area.value.trim().length;count.textContent=area.value.length+' / 500';ok.disabled=n<5;};
    area.addEventListener('input',update);
    cancel.addEventListener('click',()=>{chosen=null;form.hidden=true;area.value='';update();for(const x of buttons.children)x.classList.remove('chosen');});
    form.addEventListener('submit',ev=>{
      ev.preventDefault(); if(!chosen||area.value.trim().length<5)return;
      ok.disabled=true; ok.textContent='Guardando…';
      send('setStatus',{id:d.alert_id,status:chosen,justification:area.value.trim()});
    });
    wrap.append(buttons,form); box.appendChild(wrap);
  }
  function renderEvents(rows) {
    const b=$('eventsBody');b.replaceChildren();
    if(!rows?.length){empty('eventsBody',currentFilter?'No hay eventos en '+dbLabel(currentFilter)+'.':'No hay eventos para mostrar.',7);return;}
    for(const e of rows.slice(0,25)) {
      const tr=document.createElement('tr');td(tr,e.event_id);dbCell(tr,e.database);td(tr,e.operation);td(tr,e.records_affected);td(tr,e.user_id);td(tr,e.anomaly_score);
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
  function renderFilter(info, filter) {
    currentFilter=filter||'';
    const sel=$('dbFilter'); sel.replaceChildren();
    const add=(value,text)=>{const o=document.createElement('option');o.value=value;o.textContent=text;sel.appendChild(o);};
    add('','Todas las bases');
    const names=Array.isArray(info?.databases)?info.databases:[];
    for(const n of names) add(n,n);
    if(info?.has_unknown) add('-','Sin base registrada (—)');
    if(currentFilter&&![...sel.options].some(o=>o.value===currentFilter)) add(currentFilter,dbLabel(currentFilter));
    sel.value=currentFilter; sel.disabled=!info;
    setText('filterInfo',!info?'Inicia sesión para filtrar por base.':(currentFilter?'Mostrando solo '+dbLabel(currentFilter)+'.':'Mostrando todas las bases.'));
  }
  function renderSources(data, active) {
    const list=$('sourcesList'); list.replaceChildren();
    const rows=Array.isArray(data?.sources)?data.sources:[];
    const manage=!!data?.can_manage;
    $('sourcesActions').hidden=!manage;
    setText('sourcesRole',data?(manage?'Administrador':'Solo consulta'):'');
    if(!rows.length){list.appendChild(el('li',data?'No hay bases conectadas.':'Inicia sesión para ver las bases.','muted'));return;}
    for(const s of rows){
      const li=el('li');
      li.appendChild(el('span',s.active?'●':(s.ok===false?'●':'○'),'dot-txt'));
      li.firstChild.style.color=s.active?'#53cba5':(s.ok===false?'#ff7a86':'var(--muted)');
      const box=el('div');box.appendChild(el('b',s.name||s.database));
      box.appendChild(el('small',[s.active?'Vigilada ahora':null,s.can_write?'lectura y escritura':'solo lectura',s.origin==='servidor'?'Render':null,s.ok===false?'no responde':null].filter(Boolean).join(' · ')));
      li.appendChild(box);
      if(manage&&!s.active){const b=el('button','Vigilar');b.addEventListener('click',()=>send('switchDatabase',{id:s.id}));li.appendChild(b);}
      list.appendChild(li);
    }
  }
  $('dbFilter').addEventListener('change',ev=>send('filter',{database:ev.target.value}));
  $('switchDatabase').addEventListener('click',()=>send('switchDatabase'));
  $('addSource').addEventListener('click',()=>send('addSource'));
  const commands = {refresh:'refresh',health:'health',configure:'configure',key:'key',login:'login',googleLogin:'googleLogin',logout:'logout',issues:'issues',dashboard:'dashboard'};
  for (const [id,action] of Object.entries(commands)) $(id).addEventListener('click',()=>send(action));
  for(const b of document.querySelectorAll('[data-preset]')) b.addEventListener('click',()=>send('preset',{kind:b.dataset.preset}));
  $('eventForm').addEventListener('submit',ev=>{
    ev.preventDefault();const fd=new FormData(ev.target);const event={};for(const [k,v] of fd.entries()) event[k]=v;
    if(!event.timestamp) delete event.timestamp; send('event',{event});
  });
  window.addEventListener('message',ev=>{
    const msg=ev.data||{};
    if(msg.type==='status'){
      notice(msg.message,msg.kind||'');
      // Si falló un cambio de estado, el botón vuelve a quedar disponible.
      if(msg.kind==='error') for(const b of document.querySelectorAll('.st-form button.primary')){b.textContent='Confirmar cambio';b.disabled=false;}
    }
    if(msg.type==='config') setText('apiUrl',msg.url);
    if(msg.type==='data'){
      setText('evTotal',msg.summary?.events?.total);setText('evAnom',msg.summary?.events?.anomalous);
      setText('alTotal',msg.summary?.alerts?.total);setText('alCritical',msg.summary?.alerts?.critical);
      renderFilter(msg.databases,msg.filter);renderSources(msg.sources,msg.activeDatabase);renderAlerts(msg.alerts);renderEvents(msg.events);renderHistory(msg.history);renderMonitor(msg.monitor);
      if(msg.summary) notice('Datos actualizados desde FastAPI. Sesión autenticada.','success');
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
