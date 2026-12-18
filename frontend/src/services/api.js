/** Same-origin REST client. Vite proxies /api to localhost in development. */
const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/,'');
export const API_BASE_URL = BASE || 'Same origin (/api)';

export async function request(path, {key='', method='GET', body, signal}={}) {
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  if(signal?.aborted) controller.abort();
  signal?.addEventListener('abort', onAbort, {once:true});
  const timer = setTimeout(()=>controller.abort(), 20000);
  try {
    const res=await fetch(BASE+'/api'+path, {
      method, signal:controller.signal, headers:{
        Accept:'application/json', ...(body!==undefined?{'Content-Type':'application/json'}:{}),
        ...(key?{'X-API-Key':key}:{})
      }, ...(body!==undefined?{body:JSON.stringify(body)}:{})
    });
    const result=await res.json().catch(()=>({detail:'The server did not return JSON.'}));
    if(!res.ok) {
      const detail=result.detail;
      throw new Error(Array.isArray(detail) ? detail.map(d=>[(d.loc||[]).join('.'),d.msg].join(': ')).join('; ') : detail || `Request failed (HTTP ${res.status})`);
    }
    return result;
  } catch(error){
    if(error.name==='AbortError') throw new Error('Request cancelled or timed out. Check the API connection and retry.');
    throw error;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort',onAbort);
  }
}

const esc=encodeURIComponent;
export const api={
  health: options=>request('/health',options),
  projects: options=>request('/projects',options),
  runs:(project,options)=>request('/projects/'+esc(project)+'/runs',options),
  history:(project,options)=>request('/projects/'+esc(project)+'/replays',options),
  compare:(baseline,candidate,options)=>request('/compare?'+new URLSearchParams({baseline,candidate}),options),
  case:(run,caseId,options)=>request('/runs/'+esc(run)+'/cases/'+esc(caseId),options),
  run:(id,options)=>request('/runs/'+esc(id),options),
  importRun:(body,options)=>request('/runs',{...options,method:'POST',body}),
  replay:(body,options)=>request('/replay',{...options,method:'POST',body}),
};
