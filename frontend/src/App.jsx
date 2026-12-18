import React, { useEffect, useRef, useState } from 'react';
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Bug, Check, CheckCircle2, ChevronDown, ChevronRight,
  CircleAlert, Code2, Database, Download, FileJson, GitCompareArrows, GitFork, History, KeyRound, Layers3,
  Loader2, Menu, Play, RefreshCw, Search, Server, Settings2, ShieldCheck, Upload, X, Zap
} from 'lucide-react';
import { api, API_BASE_URL } from './services/api';

const SAMPLE='order_support_agent';
const tabs=[
  ['overview','Overview',Activity],
  ['failures','Failure analysis',Bug],
  ['diagnosis','Root cause',GitFork],
  ['replay','Fix verification',ShieldCheck],
  ['runs','Runs & import',Layers3],
  ['system','System & access',Settings2]
];
const cohortInfo={
  regressed:{name:'New regressions',tone:'red',explanation:'Baseline passed → candidate failed'},
  persistent:{name:'Existing failures',tone:'amber',explanation:'Failed in both runs'},
  improved:{name:'Improvements',tone:'green',explanation:'Baseline failed → candidate passed'},
  stable:{name:'Stable passes',tone:'blue',explanation:'Passed in both runs'}
};
const outcomes={
  targeted_recovery:'Targeted cases recovered',
  full_suite_recovery:'Full-suite regression recovery',
  matched_suite_recovery:'Matched-suite regression recovery',
  incomplete:'Verification incomplete',
  not_resolved:'Regression or collateral failures remain',
  no_regressions:'No original regressions'
};
const fmt=n=>n===null||n===undefined?'—':Number(n).toLocaleString('en-US',{maximumFractionDigits:2});
const percent=n=>n==null?'—':fmt(n)+'%';
const signed=n=>n==null?'—':(n>0?'+':'')+fmt(n);
const date=value=>value?new Date(value).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'}):'—';
const runLabel=r=>r?r.version+' · '+r.stats.total+' cases · '+date(r.created_at):'';
const samplePayload={
  project_id:'my-support-agent',project_name:'Support Agent',suite_id:'support-eval-v1',version:'v1.0.0',
  description:'Example evaluation record. Replace with measured results from your agent.',
  manifest:{'prompts/support.txt':'sha256:example-baseline','tools/lookup.json':'requires order_id'},
  cases:[{case_id:'order-001',input:'Check ORD-42',expected:'Order ORD-42 is processing',output:'Order ORD-42 is processing',
    passed:true,latency_ms:812,events:[{timestamp_ms:0,type:'agent_init',component:'agent',message:'Started evaluation',status:'info'},{timestamp_ms:812,type:'assertion',component:'evaluation',message:'Expected output matched',status:'success'}],tags:['order']}]
};
function downloadFile(name,content,type='application/json') {
  const objectUrl=URL.createObjectURL(new Blob([content],{type}));
  const a=document.createElement('a');a.href=objectUrl;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);
}
function Badge({children,tone='neutral'}) { return <span className={'badge '+tone}>{children}</span> }
function Panel({children,className=''}) {return <section className={'panel '+className}>{children}</section>}
function Empty({title,children}) {return <div className="empty"><CircleAlert size={27}/><h3>{title}</h3><p>{children}</p></div>}
function ErrorBox({message,onRetry}) {return <div className="error-box" role="alert"><CircleAlert size={18}/><span>{message}</span>{onRetry&&<button className="button secondary small" onClick={onRetry}>Retry</button>}</div>}
function Button({children,variant='primary',className='',...props}) {return <button {...props} className={'button '+variant+' '+className}>{children}</button>}
function Loading({children='Loading workspace…'}) {return <div className="loading" role="status"><Loader2 className="spin" size={20}/>{children}</div>}
function PageTitle({eyebrow,title,description,children}) {return <div className="page-title"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="muted">{description}</p></div>{children}</div>}

function ComparisonPicker({runs,baseline,candidate,setBaseline,setCandidate,error,loading}) {
  return <Panel className="comparison-picker">
    <div className="picker-label"><GitCompareArrows size={19}/><div><strong>Compare runs</strong><span>Same project & suite</span></div></div>
    <label><span>Baseline</span><select value={baseline} onChange={e=>setBaseline(e.target.value)} disabled={!runs.length} aria-label="Baseline run"><option value="">Select baseline</option>{runs.map(r=><option value={r.id} key={r.id} disabled={r.id===candidate}>{runLabel(r)}</option>)}</select></label>
    <span className="picker-arrow"><ArrowRight size={18}/></span>
    <label><span>Candidate</span><select value={candidate} onChange={e=>setCandidate(e.target.value)} disabled={!runs.length} aria-label="Candidate run"><option value="">Select candidate</option>{runs.map(r=><option value={r.id} key={r.id} disabled={r.id===baseline}>{runLabel(r)}</option>)}</select></label>
    {loading&&<Loader2 className="spin" size={17} aria-label="Loading comparison"/>}
    {error&&<div className="picker-error"><ErrorBox message={error}/></div>}
  </Panel>
}
function Stat({label,value,sub,tone='neutral',Icon}) {
  return <Panel className="stat"><div className="stat-top"><span>{label}</span>{Icon&&<Icon size={19} className={tone}/>}</div><strong className={'stat-value '+tone}>{value}</strong><p>{sub}</p></Panel>
}
function Overview({comp,onInspect,onGo,report}) {
  const [filter,setFilter]=useState('all');
  const [search,setSearch]=useState('');
  const paired=comp.matched_count;
  const excluded=Object.values(comp.excluded).reduce((sum,v)=>sum+v.length,0);
  const rows=comp.cases.filter(c=>(filter==='all'||c.cohort===filter)&&[c.case_id,c.error?.category,c.error?.component].join(' ').toLowerCase().includes(search.trim().toLowerCase()));
  return <>
    <PageTitle eyebrow="EVALUATION WORKSPACE" title="Regression overview" description="Compare agent versions using paired test cases and inspect the evidence behind changes."><Button variant="secondary" onClick={report}><Download size={16}/> Export report</Button></PageTitle>
    {comp.baseline.source==='sample'&&<div className="sample-notice"><Zap size={17}/><span><strong>Executable sample.</strong> The built-in order agent runs deterministic fixture tests with modeled latency. Import your own agent runs for real evaluation data.</span></div>}
    {!paired&&<ErrorBox message="No matching cases with identical input, expected output and assertion matcher. Import matching suites to compare."/>}
    {excluded>0&&<div className="warning-box"><CircleAlert size={18}/><span>{excluded} excluded case records: {comp.excluded.baseline_only.length} baseline only, {comp.excluded.candidate_only.length} candidate only, {comp.excluded.changed_fixtures.length} changed fixtures. Metrics use matched cases only.</span></div>}
    <div className="stat-grid">
      <Stat label="Baseline pass rate" value={percent(comp.baseline_matched.pass_rate)} sub={paired?`${comp.baseline_matched.passed} / ${paired} matched cases passed`:'No matched cases'} Icon={CheckCircle2} tone="blue"/>
      <Stat label="Candidate pass rate" value={percent(comp.candidate_matched.pass_rate)} sub={paired?`${comp.candidate_matched.passed} / ${paired} matched cases passed`:'No matched cases'} Icon={Activity} tone="neutral"/>
      <Stat label="Pass rate change" value={comp.pass_rate_delta_pp==null?'—':signed(comp.pass_rate_delta_pp)+' pp'} sub={comp.cohorts.regressed+' newly failing cases'} tone={comp.pass_rate_delta_pp<0?'red':comp.pass_rate_delta_pp>0?'green':'neutral'} Icon={comp.pass_rate_delta_pp<0?ArrowDownRight:ArrowUpRight}/>
      <Stat label="P50 latency change" value={comp.p50_delta_ms==null?'—':signed(comp.p50_delta_ms)+' ms'} sub={fmt(comp.baseline_matched.p50_ms)+' → '+fmt(comp.candidate_matched.p50_ms)+' ms (matched)'} Icon={Zap} tone={comp.p50_delta_ms>0?'amber':'neutral'}/>
    </div>
    <Panel className="cohort-panel"><div className="panel-heading"><div><h2>Paired outcome breakdown</h2><p>Every comparable case is assigned to exactly one cohort.</p></div><Badge>{paired} matched</Badge></div>
      <div className="cohort-bar" role="img" aria-label={Object.entries(comp.cohorts).map(([k,v])=>cohortInfo[k].name+': '+v).join(', ')}>
        {Object.entries(cohortInfo).map(([k,info])=>comp.cohorts[k]>0&&<div key={k} className={info.tone} style={{flex:comp.cohorts[k]}} title={info.name+': '+comp.cohorts[k]}/>)}
      </div>
      <div className="cohort-legend">{Object.entries(cohortInfo).map(([k,info])=><button key={k} className={'cohort-item '+(filter===k?'active':'')} onClick={()=>setFilter(filter===k?'all':k)} aria-pressed={filter===k}><span className={'bullet '+info.tone}/><div><strong>{comp.cohorts[k]} <span>{info.name}</span></strong><small>{info.explanation}</small></div></button>)}</div>
      <div className="run-total"><span>Raw baseline: <b>{comp.baseline.stats.passed}/{comp.baseline.stats.total}</b> passed</span><span>Raw candidate: <b>{comp.candidate.stats.passed}/{comp.candidate.stats.total}</b> passed</span></div>
    </Panel>
    <Panel><div className="panel-heading"><div><h2>Case comparison</h2><p>Inspect the recorded output and event trace for any matched case.</p></div><Button variant="secondary" onClick={()=>onGo('failures')}>Failure analysis <ArrowRight size={15}/></Button></div>
      <div className="table-controls"><div className="filters">{['all','regressed','persistent','improved','stable'].map(k=><button aria-pressed={filter===k} className={filter===k?'selected':''} key={k} onClick={()=>setFilter(k)}>{k==='all'?'All cases':cohortInfo[k].name}</button>)}</div><label className="search-field"><Search size={16}/><input placeholder="Find a case…" aria-label="Search cases" value={search} onChange={e=>setSearch(e.target.value)}/></label></div>
      <div className="table-scroll"><table><thead><tr><th>Case ID</th><th>Baseline</th><th>Candidate</th><th>Cohort</th><th>Failure component</th><th>Trace</th></tr></thead><tbody>
        {rows.map(c=><tr key={c.case_id}><td className="mono">{c.case_id}</td><td><Badge tone={c.baseline_passed?'green':'red'}>{c.baseline_passed?'Pass':'Fail'}</Badge></td><td><Badge tone={c.candidate_passed?'green':'red'}>{c.candidate_passed?'Pass':'Fail'}</Badge></td><td><Badge tone={cohortInfo[c.cohort].tone}>{cohortInfo[c.cohort].name}</Badge></td><td className="muted wrap-text">{c.error?.component||'—'}</td><td><button className="text-button" onClick={()=>onInspect(c.case_id)}>Inspect <ChevronRight size={15}/></button></td></tr>)}
      </tbody></table>{!rows.length&&<Empty title="No matching cases">Try a different search or cohort.</Empty>}</div><p className="table-footer">Showing {rows.length} of {paired} matched cases</p>
    </Panel>
  </>
}

function Failures({comp,onInspect,onGo}) {
  const [active,setActive]=useState(0);
  const [newOnly,setNewOnly]=useState(false);
  const patterns=comp.patterns.filter(p=>!newOnly||p.regressed>0);
  const chosen=patterns[active]||patterns[0];
  return <>
    <PageTitle eyebrow="FAILURE ANALYSIS" title="Find the failing patterns" description="Failures are grouped by recorded error category and component. New failures are distinguished from persistent failures."/>
    <div className="stat-grid three"><Stat label="Failure groups" value={fmt(comp.patterns.length)} sub="Category + component fingerprints" Icon={Layers3}/><Stat label="Newly regressed" value={fmt(comp.cohorts.regressed)} sub="Failed after passing baseline" tone="red" Icon={Bug}/><Stat label="Persistent failures" value={fmt(comp.cohorts.persistent)} sub="Present in both versions" tone="amber" Icon={History}/></div>
    <div className="two-panel">
      <Panel><div className="panel-heading"><div><h2>Failure fingerprints</h2><p>{patterns.length} groups shown</p></div><label className="check-label"><input type="checkbox" checked={newOnly} onChange={e=>{setNewOnly(e.target.checked);setActive(0)}}/> New only</label></div>
        {patterns.length?patterns.map((p,i)=><button className={'pattern-card '+(chosen===p?'active':'')} key={p.category+p.component} onClick={()=>setActive(i)} aria-pressed={chosen===p}><div><Badge tone={p.regressed?'red':'amber'}>{p.regressed?'New regression':'Persistent only'}</Badge><h3>{p.category.replaceAll('_',' ')}</h3><small className="mono">{p.component}</small></div><strong>{p.affected}<small>cases</small></strong></button>):<Empty title="No failures in this view">Choose all groups to inspect existing failures.</Empty>}
      </Panel>
      <Panel>{chosen?<><div className="panel-heading"><div><h2>{chosen.category.replaceAll('_',' ')}</h2><p className="mono">{chosen.component}</p></div><Badge tone="red">{chosen.regressed} new</Badge></div><div className="detail-metrics"><div><strong>{chosen.affected}</strong><span>Affected</span></div><div><strong className="red">{chosen.regressed}</strong><span>Regressed</span></div><div><strong className="amber">{chosen.persistent}</strong><span>Persistent</span></div></div>
        <h3 className="section-label">Recorded error examples</h3>{chosen.examples.map((e,i)=><pre className="evidence" key={i}>{e}</pre>)}
        <h3 className="section-label">Affected case IDs</h3><div className="case-list">{chosen.case_ids.map(id=><button onClick={()=>onInspect(id)} key={id}><Code2 size={15}/><span className="mono">{id}</span><ChevronRight size={15}/></button>)}</div>
      </>:<Empty title="No failure fingerprint selected">The comparable candidate cases passed, or there are no comparable cases.</Empty>}</Panel>
    </div>
    <div className="right-actions"><Button onClick={()=>onGo('diagnosis')}>Inspect changed components <ArrowRight size={16}/></Button></div>
  </>
}
function Diagnosis({comp,onInspect,onGo}) {
  return <>
    <PageTitle eyebrow="ROOT CAUSE ANALYSIS" title="Evidence, not guesses" description="Rank changed components by how often the recorded failures directly reference them."/>
    <div className="warning-box"><CircleAlert size={18}/><span>{comp.diagnosis_note}</span></div>
    <Panel><div className="panel-heading"><div><h2>Ranked suspects</h2><p>Coverage of {comp.cohorts.regressed} newly regressed cases.</p></div><Badge>{comp.suspects.length} supported hypotheses</Badge></div>
      {!comp.suspects.length?<Empty title="No evidence-linked changed component">The available traces and manifests do not support a direct ranking. Inspect failure patterns or supply more complete component metadata.</Empty>:comp.suspects.map((s,i)=><div className="suspect" key={s.component}><div className="suspect-title"><span className="rank">{i+1}</span><div><h3 className="mono">{s.component}</h3><p>{s.observed}</p></div><div className="coverage"><strong>{percent(s.coverage_pct)}</strong><small>evidence coverage</small></div></div><div className="meter"><div style={{width:s.coverage_pct+'%'}}/></div><p>{s.hypothesis}</p><div className="tags">{s.case_ids.slice(0,8).map(id=><button className="tag-button mono" key={id} onClick={()=>onInspect(id)}>{id} <ChevronRight size={12}/></button>)}{s.case_ids.length>8&&<span className="muted">+{s.case_ids.length-8} more in failure analysis</span>}</div></div>)}
    </Panel>
    <Panel><div className="panel-heading"><div><h2>Version manifest diff</h2><p>Changes provided by the two immutable run records.</p></div><Badge>{comp.changes.length} changes</Badge></div>{comp.changes.length?comp.changes.map(c=><div className="change" key={c.component}><div className="change-head"><strong className="mono">{c.component}</strong><Badge tone={c.kind==='added'?'green':c.kind==='removed'?'red':'amber'}>{c.kind}</Badge></div><div className="diff-grid"><div><span>BASELINE</span><pre>{c.before??'(not present)'}</pre></div><div><span>CANDIDATE</span><pre>{c.after??'(removed)'}</pre></div></div></div>):<Empty title="No manifest differences">No component changes were provided. This does not establish that the agent was unchanged.</Empty>}</Panel>
    <div className="right-actions"><Button onClick={()=>onGo('replay')}>Verify a fix <ArrowRight size={16}/></Button></div>
  </>
}
function TraceDialog({caseId,baseline,candidate,apiKey,onClose}) {
  const dialog=useRef(null);
  const [state,setState]=useState({loading:true});
  useEffect(()=>{
    dialog.current?.showModal();
    const d=dialog.current; return ()=>{if(d?.open)d.close()};
  },[]);
  useEffect(()=>{
    let cancelled=false;
    Promise.all([api.case(baseline,caseId,{key:apiKey}),api.case(candidate,caseId,{key:apiKey})]).then(([a,b])=>{if(!cancelled)setState({a,b})}).catch(e=>{if(!cancelled)setState({error:e.message})});
    return()=>{cancelled=true};
  },[caseId,baseline,candidate,apiKey]);
  const casePanel=(c,label)=> <div className="trace-case"><div className="panel-heading"><h3>{label}</h3><Badge tone={c.passed?'green':'red'}>{c.passed?'Pass':'Fail'}</Badge></div><div className="detail-metrics"><div><strong>{fmt(c.latency_ms)} ms</strong><span>Recorded latency</span></div></div><h4>Input</h4><pre>{c.input}</pre><h4>Expected output</h4><pre>{c.expected}</pre><h4>Actual output</h4><pre>{c.output||'(empty)'}</pre>{c.error&&<div className="error-box"><CircleAlert size={17}/><span>{c.error.message}</span></div> }
    <h4>Event timeline</h4>{c.events.length?c.events.map((event,i)=><div className={'event '+event.status} key={i}><span className="event-dot"/><div className="event-head"><span>{event.type}</span><small>{fmt(event.timestamp_ms)} ms</small></div><p>{event.message}</p><small className="mono">{event.component}</small>{Object.keys(event.data||{}).length>0&&<details><summary>Recorded payload</summary><pre>{JSON.stringify(event.data,null,2)}</pre></details>}</div>):<p className="muted">No events were provided.</p>}</div>;
  return <dialog ref={dialog} className="trace-dialog" aria-labelledby="trace-title" onCancel={e=>{e.preventDefault();onClose()}} onClick={e=>{if(e.target===e.currentTarget)onClose()}}><header><div><p className="eyebrow">TRACE INSPECTOR</p><h2 id="trace-title" className="mono">{caseId}</h2></div><button className="icon-button" aria-label="Close trace" onClick={onClose} autoFocus><X size={23}/></button></header><div className="trace-body">{state.loading?<Loading>Loading trace…</Loading>:state.error?<ErrorBox message={state.error}/>:<div className="trace-grid">{casePanel(state.a,'Baseline run')}{casePanel(state.b,'Candidate run')}</div>}</div></dialog>
}
function Replay({comp,runs,apiKey,onRefresh,history}) {
  const [scope,setScope]=useState('regressions');
  const [patchId,setPatchId]=useState('');
  const [running,setRunning]=useState(false);
  const [result,setResult]=useState(null);
  const [error,setError]=useState('');
  const sample=comp.baseline.source==='sample'&&comp.candidate.source==='sample';
  const patches=runs.filter(r=>r.suite_id===comp.candidate.suite_id&&r.id!==comp.baseline.id&&r.id!==comp.candidate.id);
  async function execute(){
    setRunning(true);setError('');setResult(null);
    try {
      const data=await api.replay({baseline_id:comp.baseline.id,candidate_id:comp.candidate.id,scope,...(patchId?{patch_id:patchId}:{})},{key:apiKey});
      setResult(data);onRefresh(false);
    } catch(e){setError(e.message)} finally{setRunning(false)}
  }
  return <>
    <PageTitle eyebrow="FIX VERIFICATION" title="Test whether the fix holds" description="Re-evaluate regressions or verify the full comparable suite. Results are computed, never assumed."/>
    <Panel><div className="panel-heading"><div><h2>Verification settings</h2><p>{sample?'Execute the corrected deterministic sample agent, or verify a saved patch run.':'Verify a patch run you executed with the CLI and imported into Direly.'}</p></div><Badge tone={sample?'blue':'neutral'}>{sample?'Executable fixture':'Imported agent'}</Badge></div>
      <div className="scope-grid">{[['regressions','Targeted regression replay',comp.cohorts.regressed,'Check newly failed cases only.'],['full','Full comparable suite',comp.matched_count,'Check all matched cases, including collateral failures.']].map(([k,title,count,copy])=><button key={k} className={'scope-option '+(scope===k?'selected':'')} aria-pressed={scope===k} onClick={()=>{setScope(k);setResult(null)}} disabled={running}><span className="scope-icon">{scope===k?<CheckCircle2 size={20}/>:<Play size={20}/>}</span><strong>{title}</strong><b>{count} cases</b><p>{copy}</p></button>)}</div>
      <label className="field-label">Patch version<select value={patchId} onChange={e=>{setPatchId(e.target.value);setResult(null)}} disabled={running}><option value="">{sample?'Execute built-in corrected v1.5.1':'Choose imported patch run'}</option>{patches.map(p=><option value={p.id} key={p.id}>{runLabel(p)}</option>)}</select></label>
      {!sample&&!patches.length&&<p className="muted">Import a third run from the same project and test suite before verifying an external agent.</p>}
      <div className="right-actions"><Button onClick={execute} disabled={running||!comp.matched_count||(scope==='regressions'&&!comp.cohorts.regressed)||(!sample&&!patchId)}>{running?<Loader2 size={17} className="spin"/>:<Play size={17}/>} {running?'Verifying…':patchId?'Verify recorded patch':'Execute replay'}</Button></div>
    </Panel>
    {error&&<ErrorBox message={error}/>}
    {result&&<Panel><div className="panel-heading"><div><h2>Verification result</h2><p>{result.mode==='executed_fixture_replay'?'Executed corrected sample agent':'Compared recorded patch outcomes'} · {date(result.created_at)}</p></div><Badge tone={result.result.includes('recovery')?'green':result.result==='not_resolved'?'red':'amber'}>{outcomes[result.result]||result.result}</Badge></div>
      <div className="detail-metrics results"><div><strong>{result.tested}/{result.requested}</strong><span>Cases verified</span></div><div><strong className="green">{result.counts.recovered}</strong><span>Recovered</span></div><div><strong className="red">{result.counts.still_failing}</strong><span>Still failing</span></div><div><strong className="red">{result.counts.collateral}</strong><span>Collateral failures</span></div><div><strong className="amber">{result.counts.missing}</strong><span>Missing</span></div><div><strong>{percent(result.patch_stats.pass_rate)}</strong><span>Scoped pass rate</span></div></div>
      <p className="muted">{result.note}</p><p className="muted">{result.persisted?'Stored in evaluation history.':'Public demo: this computed replay is not persisted.'}</p>
      <div className="table-scroll"><table><thead><tr><th>Case</th><th>Original cohort</th><th>Verification</th></tr></thead><tbody>{result.cases.map(c=><tr key={c.case_id}><td className="mono">{c.case_id}</td><td>{c.cohort}</td><td><Badge tone={['recovered','stable','improved'].includes(c.status)?'green':c.status==='missing'?'amber':c.status==='persistent'?'neutral':'red'}>{c.status.replaceAll('_',' ')}</Badge></td></tr>)}</tbody></table></div>
      <div className="right-actions"><Button variant="secondary" onClick={()=>downloadFile('direly-verification-'+result.id+'.json',JSON.stringify(result,null,2))}><Download size={16}/> Download verification</Button></div>
    </Panel>}
    <Panel><div className="panel-heading"><div><h2>Saved verification history</h2><p>Most recent persisted reports for this project.</p></div><History size={20}/></div>{history.length?<div className="history-list">{history.map(h=><button key={h.id} className="history-row" onClick={()=>{setResult(h);setError('')}}><span><strong>{outcomes[h.result]||h.result}</strong><small>{date(h.created_at)} · {h.scope} · {h.tested} tested</small></span><Badge tone={h.result.includes('recovery')?'green':'neutral'}>{h.counts.recovered} recovered</Badge><ChevronRight size={15}/></button>)}</div>:<Empty title="No saved verification runs">Run a verification in an authorized workspace to store results. Public demo computations remain temporary.</Empty>}</Panel>
  </>
}
function ImportRuns({runs,project,health,apiKey,onImported,onCompare}) {
  const [payload,setPayload]=useState('');
  const [message,setMessage]=useState('');
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const fileRef=useRef(null);
  async function readFile(e){
    const f=e.target.files?.[0];if(!f)return;
    setError('');setMessage('');
    if(f.size>2_000_000){setError('File must be smaller than 2 MB.');return}
    try {setPayload(await f.text())}catch{setError('Could not read the selected file.')}
    e.target.value='';
  }
  async function submit(){
    setError('');setMessage('');
    let data;
    try{data=JSON.parse(payload)}catch{setError('Enter valid JSON.');return}
    setBusy(true);
    try{const r=await api.importRun(data,{key:apiKey});setMessage('Stored '+r.version+' ('+r.stats.total+' cases).');setPayload('');onImported(r.project_id);}
    catch(e){setError(e.message)}
    finally{setBusy(false)}
  }
  async function exportRun(id){
    try{const r=await api.run(id,{key:apiKey});downloadFile('direly-run-'+id+'.json',JSON.stringify(r,null,2))}
    catch(e){setError(e.message)}
  }
  return <>
    <PageTitle eyebrow="RUN MANAGEMENT" title="Bring your own agent runs" description="Store immutable evaluation records, compare different versions, and keep reproducible run history."/>
    <Panel><div className="panel-heading"><div><h2>Import evaluation JSON</h2><p>Upload the CLI output or a matching run document. Maximum 500 cases / 2 MB.</p></div><FileJson size={22}/></div>
      {!health?.can_import&&<div className="warning-box"><KeyRound size={18}/><span>The public demo is read-only. Connect an authorized API key in System & access, or run your own local instance.</span></div>}
      <div className="import-actions"><Button variant="secondary" onClick={()=>fileRef.current.click()}><Upload size={16}/> Choose JSON file</Button><input ref={fileRef} className="hidden" type="file" accept=".json,application/json" onChange={readFile}/><Button variant="secondary" onClick={()=>{setPayload(JSON.stringify(samplePayload,null,2));setError('')}}><Code2 size={16}/> Load example</Button><Button variant="secondary" onClick={()=>downloadFile('direly-run-template.json',JSON.stringify(samplePayload,null,2))}><Download size={16}/> Download template</Button></div>
      <textarea className="json-input mono" value={payload} onChange={e=>setPayload(e.target.value)} placeholder='{"project_id":"my-agent","suite_id":"golden-v1","version":"v1.0.0","cases":[...]}' aria-label="Run JSON"/>
      <p className="muted">Only upload evaluation data you are authorized to share. Common secret fields are redacted, but sanitize prompts, traces, outputs and metadata before import.</p>
      {error&&<ErrorBox message={error}/>}
      {message&&<div className="success-box" role="status"><CheckCircle2 size={18}/>{message}</div>}
      <div className="right-actions"><Button disabled={busy||!payload.trim()||!health?.can_import} onClick={submit}>{busy?<Loader2 size={16} className="spin"/>:<Upload size={16}/>} Import run</Button></div>
    </Panel>
    <Panel><div className="panel-heading"><div><h2>Saved runs</h2><p>{project?.name||'Selected project'} · {runs.length} recent immutable records.</p></div><Button variant="secondary" onClick={onCompare}>Compare versions <ArrowRight size={15}/></Button></div><div className="table-scroll"><table><thead><tr><th>Version</th><th>Suite</th><th>Source</th><th>Pass rate</th><th>Created</th><th>Export</th></tr></thead><tbody>{runs.map(r=><tr key={r.id}><td className="mono">{r.version}<small className="id-caption">{r.id.slice(0,12)}</small></td><td className="mono">{r.suite_id}</td><td><Badge tone={r.source==='sample'?'blue':'neutral'}>{r.source}</Badge></td><td>{percent(r.stats.pass_rate)} <span className="muted">({r.stats.passed}/{r.stats.total})</span></td><td>{date(r.created_at)}</td><td><button className="text-button" onClick={()=>exportRun(r.id)} aria-label={'Download '+r.version+' '+r.id.slice(0,12)}><Download size={16}/> JSON</button></td></tr>)}</tbody></table></div>{!runs.length&&<Empty title="No runs yet">Import a run to create a project.</Empty>}</Panel>
  </>
}
function System({health,apiKey,onKey,onRefresh}) {
  const [draft,setDraft]=useState(apiKey);
  const [ping,setPing]=useState('');
  const [busy,setBusy]=useState(false);
  async function check(){
    setBusy(true);setPing('');
    try{const h=await api.health({key:apiKey});setPing('Backend reachable · '+h.storage+' · '+h.status);onRefresh(false)}
    catch(e){setPing('Connection failed: '+e.message)}finally{setBusy(false)}
  }
  return <>
    <PageTitle eyebrow="SYSTEM" title="Connection & workspace access" description="Check the actual API and selected persistence adapter, and unlock private-run access when configured."/>
    <div className="stat-grid three"><Stat label="Backend" value={health?.status==='ok'?'Online':'Offline'} sub={API_BASE_URL} tone={health?.status==='ok'?'green':'red'} Icon={Server}/><Stat label="Storage" value={health?.storage||'—'} sub="Persistent run storage adapter" Icon={Database}/><Stat label="Workspace" value={health?.can_import?'Writable':'Read only'} sub={health?.public_demo?'Public demo policy':'Local / protected instance'} Icon={ShieldCheck}/></div>
    <Panel><div className="panel-heading"><div><h2>API connection</h2><p>Connection status comes directly from the running service.</p></div><Button variant="secondary" onClick={check} disabled={busy}><RefreshCw size={16} className={busy?'spin':''}/> Ping API</Button></div>{ping&&<div className="status-box" role="status">{ping}</div>}<label className="field-label">Workspace API key<input type="password" value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Enter your configured API key" autoComplete="off"/></label><p className="muted">The key is kept only in this page session and sent in the X-API-Key header. It is not bundled with the frontend.</p><div className="right-actions"><Button variant="secondary" onClick={()=>{setDraft('');onKey('')}}>Clear key</Button><Button onClick={()=>onKey(draft.trim())}><KeyRound size={16}/> Apply key</Button></div></Panel>
    <Panel><div className="panel-heading"><div><h2>REST API endpoints</h2><p>Use the CLI or your evaluation pipeline to submit immutable run records.</p></div><a className="button secondary" href={(API_BASE_URL.startsWith('http')?API_BASE_URL:'')+'/docs'} target="_blank" rel="noreferrer">Open API docs <ArrowUpRight size={16}/></a></div><div className="endpoints">{[
        ['GET','/api/health','Storage and access status'],['GET','/api/projects','Discover accessible projects'],['POST','/api/runs','Validate and import an evaluation run'],['GET','/api/compare','Compare baseline and candidate run IDs'],['GET','/api/findings','Failure fingerprints and evidence ranking'],['POST','/api/replay','Execute sample replay or verify imported patch'],['GET','/api/projects/{id}/replays','Saved verification history']
      ].map(([method,path,desc])=><div className="endpoint" key={method+path}><Badge tone={method==='GET'?'green':'blue'}>{method}</Badge><code>{path}</code><span>{desc}</span></div>)}</div></Panel>
  </>
}

export default function App() {
  const [tab,setTab]=useState('overview');
  const [menu,setMenu]=useState(false);
  const [apiKey,setApiKey]=useState('');
  const [health,setHealth]=useState(null);
  const [projects,setProjects]=useState([]);
  const [projectId,setProjectId]=useState(SAMPLE);
  const [runs,setRuns]=useState([]);
  const [history,setHistory]=useState([]);
  const [baseline,setBaseline]=useState('');
  const [candidate,setCandidate]=useState('');
  const [comp,setComp]=useState(null);
  const [connectionError,setConnectionError]=useState('');
  const [runError,setRunError]=useState('');
  const [compareError,setCompareError]=useState('');
  const [busy,setBusy]=useState(true);
  const [comparing,setComparing]=useState(false);
  const [revision,setRevision]=useState(0);
  const [trace,setTrace]=useState('');
  const project=projects.find(p=>p.id===projectId);
  const selectionRef=useRef({baseline:'',candidate:'',projectId:''});
  selectionRef.current={baseline,candidate,projectId};
  function refresh(reset=true){if(reset)setConnectionError('');setRevision(x=>x+1)}
  function selectProject(id){setProjectId(id);setBaseline('');setCandidate('');setRuns([]);setHistory([]);setComp(null);setTrace('')}
  function changeTab(value){setTab(value);setMenu(false);window.scrollTo({top:0,behavior:'smooth'})}
  useEffect(()=>{
    let cancelled=false;
    setBusy(true);setConnectionError('');
    Promise.all([api.health({key:apiKey}),api.projects({key:apiKey})]).then(([h,p])=>{
      if(cancelled)return;
      setHealth(h);setProjects(p);
      if(!p.some(x=>x.id===selectionRef.current.projectId))selectProject(p[0]?.id||SAMPLE);
    }).catch(e=>{if(!cancelled){setConnectionError(e.message);setHealth(null);setProjects([]);setRuns([]);setComp(null)}}).finally(()=>{if(!cancelled)setBusy(false)});
    return()=>{cancelled=true};
  },[apiKey,revision]);
  useEffect(()=>{
    if(!health)return;
    let cancelled=false;
    setRunError('');
    Promise.all([api.runs(projectId,{key:apiKey}),api.history(projectId,{key:apiKey})]).then(([rs,hs])=>{
      if(cancelled)return;
      setRuns(rs);setHistory(hs);
      const selected=selectionRef.current;
      const available=rs.map(r=>r.id);
      if(available.includes(selected.baseline)&&available.includes(selected.candidate))return;
      if(projectId===SAMPLE&&available.includes('sample-baseline-v1')&&available.includes('sample-candidate-v1')){
        setBaseline('sample-baseline-v1');setCandidate('sample-candidate-v1');return;
      }
      const c=rs[0];const b=rs.find(r=>r.id!==c?.id&&r.suite_id===c?.suite_id);
      setBaseline(b?.id||'');setCandidate(c?.id||'');
    }).catch(e=>{if(!cancelled){setRunError(e.message);setRuns([]);setHistory([]);setComp(null)}});
    return()=>{cancelled=true};
  },[projectId,apiKey,revision,health?.status]);
  useEffect(()=>{
    if(!baseline||!candidate){setComp(null);setComparing(false);return}
    let cancelled=false;setComparing(true);setCompareError('');setComp(null);
    api.compare(baseline,candidate,{key:apiKey}).then(c=>{if(!cancelled)setComp(c)}).catch(e=>{if(!cancelled)setCompareError(e.message)}).finally(()=>{if(!cancelled)setComparing(false)});
    return()=>{cancelled=true};
  },[baseline,candidate,apiKey]);
  function exported(){
    if(comp)downloadFile('direly-comparison-'+comp.candidate.id+'.json',JSON.stringify(comp,null,2))
  }
  function onImported(id){selectProject(id);refresh(false)}
  const needsComparison=['overview','failures','diagnosis','replay'].includes(tab);
  const content= !health&&tab!=='system'?(busy?<Loading/>:<Panel><Empty title="Backend not reachable">Start the FastAPI backend or check your configured API URL, then refresh.</Empty><div className="right-actions"><Button onClick={()=>refresh()}>Retry connection <RefreshCw size={16}/></Button></div></Panel>):
    tab==='runs'?<ImportRuns runs={runs} project={project} health={health} apiKey={apiKey} onImported={onImported} onCompare={()=>changeTab('overview')}/>:
    tab==='system'?<System health={health} apiKey={apiKey} onKey={key=>{setApiKey(key);refresh(false)}} onRefresh={refresh}/>:
    !comp?(comparing?<Loading>Comparing paired runs…</Loading>:<Panel><Empty title="Choose two compatible runs">Select a baseline and candidate from the same project and test suite, or import evaluation records.</Empty><div className="right-actions"><Button variant="secondary" onClick={()=>changeTab('runs')}>Runs & import <ArrowRight size={16}/></Button></div></Panel>):
    tab==='overview'?<Overview key={comp.baseline.id+comp.candidate.id} comp={comp} onInspect={setTrace} onGo={changeTab} report={exported}/>:
    tab==='failures'?<Failures key={comp.baseline.id+comp.candidate.id} comp={comp} onInspect={setTrace} onGo={changeTab}/>:
    tab==='diagnosis'?<Diagnosis comp={comp} onInspect={setTrace} onGo={changeTab}/>:
    <Replay key={comp.baseline.id+comp.candidate.id} comp={comp} runs={runs} apiKey={apiKey} history={history} onRefresh={refresh}/>;
  return <div className="shell">
    <aside className={'sidebar '+(menu?'mobile-open':'')}>
      <a className="brand" href="#" onClick={e=>{e.preventDefault();changeTab('overview')}}><span className="brand-icon"><Activity size={23}/></span><span>direly<span className="brand-period">.</span><small>Evaluation studio</small></span></a>
      <div className="workspace"><label htmlFor="project">WORKSPACE</label><div className="workspace-select"><GitFork size={17}/><select id="project" aria-label="Project" value={projectId} onChange={e=>selectProject(e.target.value)} disabled={!projects.length}>{projects.length?projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>):<option value={projectId}>No project loaded</option>}</select><ChevronDown size={15}/></div><span className="workspace-sub">{project?.source==='sample'?'Built-in sample':project?'Imported run workspace':'Waiting for API'}</span></div>
      <nav aria-label="Workspace navigation"><p className="nav-label">ANALYZE</p>{tabs.slice(0,4).map(([key,label,Icon])=><button key={key} aria-current={tab===key?'page':undefined} className={tab===key?'active':''} onClick={()=>changeTab(key)}><Icon size={19}/>{label}<ChevronRight size={15} className="nav-chevron"/></button>)}<p className="nav-label">MANAGE</p>{tabs.slice(4).map(([key,label,Icon])=><button key={key} aria-current={tab===key?'page':undefined} className={tab===key?'active':''} onClick={()=>changeTab(key)}><Icon size={19}/>{label}<ChevronRight size={15} className="nav-chevron"/></button>)}</nav>
      <div className="sidebar-bottom"><span className={'online-dot '+(health?'connected':'')}/><div><strong>{health?'API connected':'API offline'}</strong><small>{health?health.storage+' · '+(health.can_import?'Writable':'Read only'):'Connect to continue'}</small></div></div>
    </aside>
    {menu&&<button className="mobile-backdrop" aria-label="Close navigation" onClick={()=>setMenu(false)}/>}
    <main className="main"><header className="topbar"><div className="topbar-left"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={()=>setMenu(!menu)}><Menu size={22}/></button><span className="breadcrumb">Workspace <ChevronRight size={15}/> <strong>{tabs.find(t=>t[0]===tab)?.[1]}</strong></span></div><div className="topbar-actions"><Badge tone={health?'green':'red'}><span className={'online-dot '+(health?'connected':'')}/>{health?'Live API':'Offline'}</Badge><Button variant="secondary" className="small" onClick={()=>refresh()} disabled={busy}><RefreshCw size={16} className={busy?'spin':''}/> Refresh</Button></div></header>
      <div className="page">
        {connectionError&&<ErrorBox message={connectionError} onRetry={()=>refresh()}/>}
        {runError&&<ErrorBox message={runError}/>}
        {health&&needsComparison&&<ComparisonPicker runs={runs} baseline={baseline} candidate={candidate} setBaseline={setBaseline} setCandidate={setCandidate} error={compareError} loading={comparing}/>}
        {content}
      </div>
      <footer>Direly · Evidence-driven evaluation and replay <span>v2.0</span></footer>
    </main>
    {trace&&comp&&<TraceDialog key={trace} caseId={trace} baseline={comp.baseline.id} candidate={comp.candidate.id} apiKey={apiKey} onClose={()=>setTrace('')}/>}
  </div>
}
