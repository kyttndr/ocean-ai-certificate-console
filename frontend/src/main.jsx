import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';

const ACTORS = [
  {token:'east-demo-token', email:'alice@east.test', name:'Alice', tenant:'East', zone:'Australia/Sydney'},
  {token:'west-demo-token', email:'bob@west.test', name:'Bob', tenant:'West', zone:'Australia/Perth'},
];

async function api(actor, path, options={}) {
  const response = await fetch(path, {...options, headers:{
    Authorization:`Bearer ${actor.token}`, ...options.headers,
  }});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function App() {
  const [actorIndex,setActorIndex] = useState(0);
  const actor = ACTORS[actorIndex];
  return <div className="shell">
    <aside className="sidebar"><div className="brand"><span className="brand-icon">O</span> OCEAN <span className="brand-light">/ ADMIN</span></div>
      <div className="workspace-label">TRAINING PLATFORM</div>
      <div className="nav-active"><span>▤</span> Certificates</div>
      <div className="sidebar-bottom"><span className="live-dot"/> Local demo<br/><small>Persistent SQLite storage</small></div>
    </aside>
    <main>
      <header className="topbar"><span>Workspace <span className="slash">/</span> <strong>{actor.tenant}</strong></span>
        <label className="actor-label">Acting as <select aria-label="Actor" value={actorIndex} onChange={e=>setActorIndex(Number(e.target.value))}>
          {ACTORS.map((a,i)=><option key={a.token} value={i}>{a.email}</option>)}
        </select></label>
      </header>
      {/* Remounting isolates all state and in-flight effects when the actor changes. */}
      <Console key={actor.token} actor={actor}/>
    </main>
  </div>;
}

function Console({actor}) {
  const [courses,setCourses] = useState([]);
  const [courseId,setCourseId] = useState('');
  const [courseError,setCourseError] = useState('');
  const [courseRefresh,setCourseRefresh] = useState(0);
  const [search,setSearch] = useState('');
  const [sort,setSort] = useState('issue_date');
  const [direction,setDirection] = useState('desc');
  const [page,setPage] = useState(1);
  const [refresh,setRefresh] = useState(0);
  const [list,setList] = useState({items:[],total:0});
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const [issuing,setIssuing] = useState(false);
  const [issueError,setIssueError] = useState('');
  const [operation,setOperation] = useState(null);
  const attempt = useRef(null);
  const submitLock = useRef(false);
  const mounted = useRef(true);
  const [selected,setSelected] = useState(null);
  const [exporting,setExporting] = useState(false);
  const [exportMessage,setExportMessage] = useState('');
  const query = new URLSearchParams({search,sort,direction});

  useEffect(()=>{mounted.current=true; return ()=>{mounted.current=false;};},[]);
  useEffect(()=>{
    const controller = new AbortController();
    setCourseError('');
    api(actor,'/api/courses',{signal:controller.signal}).then(data=>{
      setCourses(data.items); setCourseId(String(data.items[0]?.id || ''));
    }).catch(e=>{if(e.name!=='AbortError')setCourseError(e.message);});
    return ()=>controller.abort();
  },[actor,courseRefresh]);

  useEffect(()=>{
    const controller = new AbortController();
    setLoading(true); setError('');
    api(actor,`/api/certificates?${new URLSearchParams({search,sort,direction,page,page_size:10})}`,{signal:controller.signal})
      .then(data=>{setList(data);setLoading(false);})
      .catch(e=>{if(e.name!=='AbortError'){setError(e.message);setLoading(false);}});
    return ()=>controller.abort();
  },[actor,search,sort,direction,page,refresh]);

  async function issue() {
    if(submitLock.current || !courseId)return;
    submitLock.current=true; setIssuing(true); setIssueError(''); setOperation(null);
    if(!attempt.current) attempt.current={key:crypto.randomUUID(),courseId};
    try {
      const result=await api(actor,`/api/courses/${attempt.current.courseId}/issue`,{
        method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':attempt.current.key},body:'{}',
      });
      if(!mounted.current)return;
      setOperation(result); attempt.current=null; setRefresh(v=>v+1);
    }catch(e){if(mounted.current)setIssueError(e.message);}
    finally{submitLock.current=false;if(mounted.current)setIssuing(false);}
  }

  async function exportCsv(){
    setExporting(true);setExportMessage('');
    try{
      const response=await fetch(`/api/certificates/export.csv?${query}`,{headers:{Authorization:`Bearer ${actor.token}`}});
      if(!response.ok){const data=await response.json();throw new Error(data.error);}
      const blob=await response.blob();
      if(!mounted.current)return;
      const url=URL.createObjectURL(blob);const a=document.createElement('a');
      a.href=url;a.download=`${actor.tenant.toLowerCase()}-certificates.csv`;a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);setExportMessage('CSV downloaded. Includes all matching rows.');
    }catch(e){if(mounted.current)setExportMessage(`Export failed: ${e.message}`);}
    finally{if(mounted.current)setExporting(false);}
  }

  return <div className="content">
    <div className="eyebrow">LEARNING OPERATIONS</div>
    <div className="heading"><div><h1>Certificates</h1><p>Review achievements. Issue with confidence.</p></div>
      <button className="secondary" onClick={exportCsv} disabled={exporting}>{exporting?'Exporting…':'↓ Export CSV'}</button></div>
    <div className="context-strip"><span><span className="live-dot"/> {actor.tenant} workspace</span><span>{actor.zone}</span><span>Dates follow your tenant’s timezone</span></div>
    {exportMessage&&<p role="status" className="notice">{exportMessage}</p>}

    <section className="issue-card" aria-labelledby="issue-heading">
      <div className="issue-intro"><span className="section-number">01</span><div><h2 id="issue-heading">Issue certificates</h2><p>Completed learners only. Existing certificates are skipped.</p></div></div>
      <div className="issue-controls"><label>Course<select aria-label="Course" value={courseId} disabled={issuing||!!attempt.current} onChange={e=>{setCourseId(e.target.value);setOperation(null);}}>
        {!courses.length&&<option value="">Loading courses…</option>}
        {courses.map(c=><option key={c.id} value={c.id}>{c.title}</option>)}
      </select></label><button className="primary" onClick={issue} disabled={issuing||!courseId}>{issuing?'Issuing…':issueError?'Retry same operation':'Issue eligible learners'}</button></div>
      {courseError&&<p role="alert" className="error">{courseError} <button onClick={()=>setCourseRefresh(x=>x+1)}>Retry courses</button></p>}
      {issuing&&<p role="status" className="notice">Issuance in progress. Please wait.</p>}
      {issueError&&<p role="alert" className="error">{issueError} Retry uses the same operation key.</p>}
      {operation&&<div className="operation" role="status"><strong>Operation completed</strong><span className="operation-counts">{operation.counts.issued} issued · {operation.counts.skipped} skipped · {operation.counts.failed} failed</span>
        <ul>{operation.outcomes.map(o=><li key={o.learner_id}><span>{o.learner_name}</span><span className={`badge ${o.status}`}>{o.status}</span>{o.reason&&<small>{o.reason.replaceAll('_',' ')}</small>}</li>)}</ul>
        <small className="muted">Operation {operation.operation_id}</small>
      </div>}
    </section>

    <section className="register" aria-labelledby="register-heading">
      <div className="register-heading"><h2 id="register-heading">Certificate register</h2><span className="count">{loading?'…':list.total} records</span></div>
      <div className="filters"><label className="search"><span>⌕</span><input aria-label="Search certificates" placeholder="Search learner or serial number…" value={search} onChange={e=>{setSearch(e.target.value);setPage(1);}}/></label>
        <label className="sort-label">Sort by <select aria-label="Sort field" value={sort} onChange={e=>{setSort(e.target.value);setPage(1);}}>
          <option value="issue_date">Issue date</option><option value="learner">Learner</option><option value="course">Course</option><option value="serial">Serial number</option><option value="status">Status</option>
        </select></label><button className="sort-direction" aria-label="Toggle sort direction" onClick={()=>{setDirection(d=>d==='asc'?'desc':'asc');setPage(1);}}>{direction==='asc'?'↑ Asc':'↓ Desc'}</button>
      </div>
      {loading?<div className="empty" role="status">Loading certificates…</div>:error?<div className="empty error" role="alert">{error}<button onClick={()=>setRefresh(v=>v+1)}>Retry list</button></div>:!list.items.length?<div className="empty"><strong>No certificates found</strong><p>{search?'Try a different learner or serial number.':'Issue certificates to completed learners to get started.'}</p></div>:
        <div className="table-wrap"><table><thead><tr><th>Learner</th><th>Course</th><th>Serial number</th><th>Issued · local</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{list.items.map(c=><tr key={c.id}><td className="learner"><span className="avatar">{c.learner_name.split(' ').map(n=>n[0]).slice(0,2).join('')}</span>{c.learner_name}</td><td>{c.course_title}</td><td className="serial" title={c.serial}>{c.serial}</td><td className="date">{c.issued_local}</td><td><span className={`badge ${c.status.toLowerCase()}`}>{c.status==='ACTIVE'?'Active':'Revoked'}</span></td><td><button className="text-button" onClick={()=>setSelected(c.id)} aria-label={`View certificate for ${c.learner_name}`}>View ↗</button></td></tr>)}</tbody>
        </table></div>}
      <footer className="pagination"><span>Page {page} of {Math.max(1,Math.ceil(list.total/10))}</span><div><button disabled={page===1||loading} onClick={()=>setPage(p=>p-1)}>Previous</button><button disabled={page*10>=list.total||loading} onClick={()=>setPage(p=>p+1)}>Next</button></div></footer>
    </section>
    <p className="footer-note">Every issuance and revocation is recorded in the audit trail.</p>
    {selected!==null&&<Detail actor={actor} id={selected} close={()=>setSelected(null)} changed={()=>setRefresh(x=>x+1)}/>}
  </div>;
}

function Detail({actor,id,close,changed}){
  const [data,setData]=useState(null),[error,setError]=useState(''),[confirm,setConfirm]=useState(false),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0);
  const dialog=useRef(null),lock=useRef(false);
  useEffect(()=>{dialog.current.showModal();},[]);
  useEffect(()=>{
    const controller=new AbortController();setError('');
    api(actor,`/api/certificates/${id}`,{signal:controller.signal}).then(setData).catch(e=>{if(e.name!=='AbortError')setError(e.message);});
    return ()=>controller.abort();
  },[actor,id,refresh]);
  async function revoke(){
    if(lock.current)return;lock.current=true;setBusy(true);setError('');
    try{
      const result=await api(actor,`/api/certificates/${id}/revoke`,{method:'POST'});
      // Use the committed status and audit returned by the mutation itself.
      // A separate refresh failure must never leave a successful revocation looking ACTIVE.
      setData(result);setConfirm(false);changed();
    }
    catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}
  }
  return <dialog ref={dialog} onCancel={close} aria-labelledby="detail-title"><div className="dialog-header"><span className="eyebrow">CERTIFICATE DETAIL</span><button aria-label="Close detail" onClick={close}>×</button></div>
    <h2 id="detail-title">{data?.learner_name||'Certificate'}</h2>
    {error&&<p role="alert" className="error">{error} <button onClick={()=>setRefresh(x=>x+1)}>Retry detail</button></p>}
    {!data&&!error&&<p role="status">Loading certificate…</p>}
    {data&&<><span className={`badge ${data.status.toLowerCase()}`}>{data.status}</span><dl><dt>Course</dt><dd>{data.course_title}</dd><dt>Serial number</dt><dd className="serial-full">{data.serial}</dd><dt>Issued · {data.timezone}</dt><dd>{data.issued_local}</dd></dl>
      <h3>Audit trail</h3><ul className="audit">{data.audit.map(e=><li key={e.action}><strong>{e.action==='issued'?'Issued':'Revoked'}</strong><span>{e.actor}</span><small>{e.occurred_at} · UTC</small></li>)}</ul>
      {data.status==='ACTIVE'&&(confirm?<div className="confirm"><p>Revoke this certificate? This action cannot be undone.</p><button className="danger" disabled={busy} onClick={revoke}>{busy?'Revoking…':'Confirm revocation'}</button><button disabled={busy} onClick={()=>setConfirm(false)}>Cancel</button></div>:<button className="danger-outline" onClick={()=>setConfirm(true)}>Revoke certificate</button>)}
    </>}
  </dialog>;
}

createRoot(document.getElementById('root')).render(<App/>);
