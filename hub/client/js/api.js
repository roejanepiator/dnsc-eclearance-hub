/* DNSC e-Clearance Hub: connection to the Hub REST API.
   The Hub serves this client folder itself (http://127.0.0.1:8000/client/), so the API lives on the SAME address
   under /api/v1 and no extra settings are needed. Nothing here is mock data: every call goes to the real API.

   Login gives a signed token (valid 30 minutes, no refresh). It is kept in sessionStorage (cleared when the tab
   closes) and sent as  Authorization: Bearer <token>.  The Hub checks the token and the role on EVERY request,
   so hiding a button in the browser is only for convenience and never replaces the Hub's own checks. */
const BASE='/api/v1',S=sessionStorage,OFF=['LIBRARY','ACCOUNTING','STUDENT_AFFAIRS'];

/* The Hub reports errors as {"detail":[{"loc":[...],"msg":"...","type":"..."}]}. This turns that into one short sentence. */
const FALLBACK={400:'The request was not accepted. Please check the information and try again.',401:'Please sign in again.',403:'You do not have access to this resource.',404:'Not found.',409:'This action cannot be done right now.',422:'Some of the information is not valid.',429:'Too many attempts. Please try again later.',502:'A connected service did not respond. Please try again.'};
function errText(d,status){
  const first=d&&Array.isArray(d.detail)?d.detail[0]:null;
  let msg=first&&first.msg?String(first.msg):(d&&typeof d.detail==='string'?d.detail:'');
  if(first&&status===422&&Array.isArray(first.loc)&&first.loc.length){const f=first.loc[first.loc.length-1];if(typeof f==='string')msg=f+': '+msg}
  return msg||FALLBACK[status]||(status>=500?'The server had a problem. Please try again.':'Something went wrong. Please try again.')}

/* api(method, path, body, raw)  ->  parsed JSON  (or a Blob when raw is true, used for report downloads)
   Errors are thrown as {status, message}. A 401 with a saved token means the token expired: the session is cleared and
   the person is sent back to the sign-in page with a short notice. */
async function api(m,p,b,raw){
  let r;
  try{r=await fetch(BASE+p,{method:m,cache:'no-store',headers:{...(b!==undefined?{'Content-Type':'application/json'}:{}),...(S.token?{Authorization:'Bearer '+S.token}:{})},body:b!==undefined?JSON.stringify(b):undefined})}
  catch(e){throw{status:0,message:'Cannot reach the server. Please check your connection and try again.'}}
  if(r.ok)return raw?r.blob():(r.status===204?{}:await r.json().catch(()=>({})));
  const d=await r.json().catch(()=>null),msg=errText(d,r.status);
  if(r.status===401&&S.token&&p!=='/auth/login'&&!api.leaving){api.leaving=true;S.clear();location='index.html?expired=1'}
  throw{status:r.status,message:msg}}

/* apiAll(path): the Hub sends lists in pages of at most 50. This reads every page (up to `cap` pages)
   so that searching and sorting work on the whole list. Returns {data, total, capped}. */
async function apiAll(path,cap=20){
  let page=1,out=[],res;
  do{res=await api('GET',path+(path.includes('?')?'&':'?')+'page='+page+'&size=50');out=out.concat(res.data||[]);page++}while(res.has_next&&page<=cap);
  return{data:out,total:res.total,capped:!!res.has_next}}