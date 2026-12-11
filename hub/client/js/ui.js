/* DNSC e-Clearance Hub – shared front-end helpers (v3).
   Loaded by every page after api.js. Builds the sidebar, top bar, dialogs, tables and forms. */
const $=s=>document.querySelector(s);
// h('div',{class:'x'},child...) builds elements with textContent only (never innerHTML).
const h=(t,a={},...c)=>{const e=document.createElement(t);for(const k in a){const v=a[k];if(v===false||v==null)continue;k.startsWith('on')?e.addEventListener(k.slice(2),v):e.setAttribute(k,v===true?'':v)}c.flat().forEach(x=>{if(x!=null&&x!==false)e.append(x.nodeType?x:String(x))});return e};

// Browsers without cross-page view transitions get a small fade on the page content instead.
if(!('onpagereveal' in window))document.documentElement.classList.add('no-vt');

/* ---------- icons: one consistent outline set (static strings only, no user data) ---------- */
const ICONS={
'menu':'<path d="M4 6h16M4 12h16M4 18h16"/>',
'sun':'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
'moon':'<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
'bell':'<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
'shield-check':'<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"/><path d="m9 12 2 2 4-4"/>',
'clipboard':'<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="m9 14 2 2 4-4"/>',
'file-text':'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h8M8 9h2"/>',
'database':'<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
'users':'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
'user':'<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
'log-out':'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/>',
'check-circle':'<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/>',
'pause-circle':'<circle cx="12" cy="12" r="10"/><path d="M10 15V9M14 15V9"/>',
'x-circle':'<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/>',
'alert':'<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4M12 17h.01"/>',
'info':'<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
'search':'<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
'download':'<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
'play':'<path d="m6 3 14 9-14 9Z"/>',
'book-open':'<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2Z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7Z"/>',
'wallet':'<path d="M20 12V8H6a2 2 0 0 1 0-4h12v4"/><path d="M4 6v12a2 2 0 0 0 2 2h14v-4"/><path d="M18 12a2 2 0 0 0 0 4h4v-4Z"/>',
'calendar':'<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
'qr':'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3M21 14v.01M14 21h3M21 17v4"/>',
'chevron-down':'<path d="m6 9 6 6 6-6"/>',
'chevron-left':'<path d="m15 18-6-6 6-6"/>',
'chevron-right':'<path d="m9 18 6-6-6-6"/>',
'plus':'<path d="M12 5v14M5 12h14"/>',
'refresh':'<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>',
'external':'<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
'lock':'<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
'clock':'<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
'inbox':'<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11Z"/>',
'x':'<path d="M18 6 6 18M6 6l12 12"/>',
'check':'<path d="M20 6 9 17l-5-5"/>',
'sheet':'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>',
'braces':'<path d="M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5c0 1.1.9 2 2 2h1M16 21h1a2 2 0 0 0 2-2v-5c0-1.1.9-2 2-2a2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1"/>',
'code':'<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
'eye':'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
'eye-off':'<path d="M9.9 4.24A9.1 9.1 0 0 1 12 4c7 0 10 8 10 8a13.2 13.2 0 0 1-1.67 2.68M6.61 6.61A13.5 13.5 0 0 0 2 12s3 8 10 8a9.7 9.7 0 0 0 5.39-1.61M2 2l20 20"/><path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/>',
'arrow-up':'<path d="m5 12 7-7 7 7M12 19V5"/>',
'arrow-down':'<path d="M12 5v14M19 12l-7 7-7-7"/>',
'arrows-up-down':'<path d="m21 16-4 4-4-4M17 20V4M3 8l4-4 4 4M7 4v16"/>',
'building':'<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M12 6h.01M16 6h.01M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01"/>'};

const icon=(n,c='')=>{const e=new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true" focusable="false" class="ic '+c+'">'+(ICONS[n]||'')+'</svg>','image/svg+xml').documentElement;return e};

/* ---------- theme: smooth light / dark switch ----------
   Why it used to flash: every colour changed in the same frame. Now .theme-anim (see styles.css)
   fades colours for 0.4s, then is removed so it never slows down normal hover effects. */
const setTheme=(t,animate)=>{const r=document.documentElement;
if(animate&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
  // .legacy = browser cannot blend registered colours (no @property), so it falls back to per-element fading
  r.classList.toggle('legacy',!(window.CSS&&CSS.registerProperty));r.classList.add('theme-anim');
  clearTimeout(setTheme.t);setTheme.t=setTimeout(()=>r.classList.remove('theme-anim'),450)}
r.dataset.theme=t;try{localStorage.theme=t}catch(e){}};
const themeBtn=()=>{const b=h('button',{class:'icon-btn',type:'button',title:'Switch light or dark mode','aria-label':'Switch light or dark mode'});
const paint=()=>{const d=document.documentElement.dataset.theme==='dark';b.replaceChildren(icon(d?'sun':'moon'));b.setAttribute('aria-pressed',String(d))};
b.onclick=()=>{setTheme(document.documentElement.dataset.theme==='dark'?'light':'dark',true);paint()};paint();return b};
const mountThemeBtns=()=>document.querySelectorAll('[data-themebtn]').forEach(e=>e.replaceChildren(themeBtn()));

/* ---------- plain-language texts (kept from the original client) ---------- */
const REASON={UNRETURNED_BOOKS:'You still have unreturned library books. Return them at the Library.',UNPAID_FINES:'You have an unpaid library fine. Settle it at the Library.',BALANCE_DUE:'You have an unpaid balance. Visit the Accounting office.',NO_ACCOUNTING_RECORD:"We can't find your payment record yet. Visit the Accounting office.",AFFAIRS_OUTSTANDING:'You have an unreturned item or pending requirement at Student Affairs.',ON_LOA:'You are on leave of absence, so clearance is not available.',NEEDS_REVIEW:'The office is checking a problem with your record. Please check back soon.'};
const OFFICE={LIBRARY:'Library',ACCOUNTING:'Accounting',STUDENT_AFFAIRS:'Student Affairs',REGISTRAR:'Registrar'};
const OFFICE_ICON={LIBRARY:'book-open',ACCOUNTING:'wallet',STUDENT_AFFAIRS:'users',REGISTRAR:'file-text'};
const office=o=>OFFICE[o]||String(o).replace(/_/g,' ');
const SM={CLEARED:['ok','check-circle'],ACCEPTED:['ok','check-circle'],HOLD:['warn','pause-circle'],REJECTED:['bad','x-circle'],FAILED:['bad','x-circle'],RUNNING:['info','refresh'],ENROLLED:['info','user'],LOA:['warn','pause-circle']};
// Status badge: always an icon AND a text label (colour is never the only signal).
const badge=s=>{const [c,i]=SM[s]||['neutral','info'];return h('span',{class:'badge '+c},icon(i),String(s))};
const fmt=d=>d?new Date(d).toLocaleString('en-PH',{dateStyle:'medium',timeStyle:'short'}):'';
const fmtDay=d=>d?new Date(d+'T00:00:00').toLocaleDateString('en-PH',{year:'numeric',month:'long',day:'numeric'}):'';
const nameOf=u=>u.display_name||u.username||'User';   // the Hub sends a username (no separate display name)
const initials=n=>String(n).split(/\s+/).filter(Boolean).slice(0,2).map(x=>x[0]).join('').toUpperCase();
const STEP={UNRETURNED_BOOKS:'Return the borrowed books to the Library.',UNPAID_FINES:'Pay your library fine at the Library.',BALANCE_DUE:'Settle your balance at the Accounting office.',NO_ACCOUNTING_RECORD:'Visit the Accounting office so they can confirm your payment record.',AFFAIRS_OUTSTANDING:'Return the borrowed item or finish the pending requirement at Student Affairs.',ON_LOA:'Contact the Registrar about your enrollment status.',NEEDS_REVIEW:'Wait while the office checks your record. No action is needed from you yet.'};
const ref=(p,x)=>p+'-'+String(x).replace(/\D/g,'').slice(-5);

/* Presentation only: the real role values (student, staff, admin) are never changed. */
const roleName=r=>({student:'Student',staff:'Staff',admin:'Admin'}[r]||(r?String(r).charAt(0).toUpperCase()+String(r).slice(1):''));
const roleLabel=u=>u.role==='staff'&&u.office?office(u.office)+' Staff':roleName(u.role);
// Readable text for the audit-log action names the Hub writes (the raw name stays in the tooltip).
const AUDIT_ACTION={LOGIN_OK:'Sign-in',LOGIN_FAIL:'Failed sign-in',LOGIN_LOCKED:'Account locked',SIGN_OFF:'Sign-off',SET_HOLD:'Hold placed',VIEW_STUDENT:'Student record viewed',SLIP_ISSUED:'Clearance slip issued',SLIP_VERIFY_FAIL:'Slip check failed',EXPORT:'Report exported',ACCESS_DENIED:'Access denied',VIEW_CLEARANCE:'Clearance record viewed',USER_CREATED:'Account created',USER_ACTIVATED:'Account switched on',USER_DEACTIVATED:'Account switched off',DEADLINE_CHANGED:'Deadline changed'};
const actionLabel=a=>a?(AUDIT_ACTION[a]||String(a).charAt(0)+String(a).slice(1).toLowerCase().replace(/_/g,' ')):null;

/* ---------- academic term label ----------
   The Hub stores the term as '1S 2026-2027' (1S, 2S or SUM, then the academic year). People see
   '1st Semester, Academic Year 2026\u20132027'. Only the display changes; the stored value is never altered.
   A value in any other shape is shown exactly as received. */
const TERM_NAME={'1S':'1st Semester','2S':'2nd Semester','SUM':'Summer'};
function termLabel(t){
  if(!t)return '';const s=String(t).trim(),m=s.match(/^(1S|2S|SUM)\s+(\d{4})\s*[-\u2013]\s*(\d{4})$/i),y=s.match(/^(\d{4})\s*[-\u2013]\s*(\d{4})$/);
  if(m)return TERM_NAME[m[1].toUpperCase()]+', Academic Year '+m[2]+'\u2013'+m[3];
  if(y)return 'Academic Year '+y[1]+'\u2013'+y[2];
  return s}

/* ---------- ID placeholders ----------
   Student IDs look like NNNN-NNNNN (4 digits, a dash, 5 digits). The placeholder shows the pattern only,
   never a number that could belong to a real student. */
const ID_PLACEHOLDER='NNNN-NNNNN',ID_FORMAT_MSG='Enter the Student ID as NNNN-NNNNN (4 digits, a dash, then 5 digits).';

/* ---------- free-text reasons ----------
   cleanText(v) trims and collapses repeated spaces and line breaks, so what is checked is what is sent.
   checkText(v,{min,max,minWords,label}) returns null when the text is fine, or one short sentence saying what to fix.
   It refuses empty text, text that is too short, a single repeated character (aaaa), numbers or symbols only,
   very little variety (abab, 1212), and common filler such as ok / n/a / test / asdf. Backend rules are not replaced:
   the Hub still checks the same text (required for a hold, at most 200 characters). */
const cleanText=v=>String(v==null?'':v).replace(/\s+/g,' ').trim();
const FILLER=new Set(['ok','okay','none','na','n/a','nil','test','testing','asdf','asdfg','qwerty','abc','abcd','xxx','sample','hold','reason','wala','basta','yes','no','null','undefined','lorem ipsum']);
function checkText(v,o){
  const s=cleanText(v),lab=o.label||'text',letters=(s.match(/\p{L}/gu)||[]).length,words=s.split(' ').filter(w=>/\p{L}{2,}/u.test(w)).length;
  if(!s)return o.requiredMsg||'Please enter the '+lab+'.';
  if(s.length<o.min)return 'Please write at least '+o.min+' characters ('+s.length+' so far). '+(o.tip||'');
  if(s.length>(o.max||200))return 'Please keep the '+lab+' within '+(o.max||200)+' characters.';
  if(FILLER.has(s.toLowerCase().replace(/[.!?]+$/,'')))return 'That is too general. '+(o.tip||'Please be more specific.');
  if(letters<Math.max(3,Math.ceil(o.min/2)))return 'Please describe it in words, not only numbers or symbols. '+(o.tip||'');
  if(new Set(s.toLowerCase().replace(/[^\p{L}\p{N}]/gu,'')).size<4)return 'This looks like repeated characters. '+(o.tip||'Please write a meaningful '+lab+'.');
  if(/(.)\1{4,}/u.test(s.replace(/\s/g,'')))return 'Please remove the repeated characters and write a meaningful '+lab+'.';
  const ws=s.toLowerCase().split(' ');
  if(ws.length>1&&new Set(ws).size===1)return 'The same word is repeated. '+(o.tip||'Please write a meaningful '+lab+'.');
  if(/asdf|qwert|zxcv|hjkl|sdfg|dfgh/i.test(s.replace(/[^a-z]/gi,'')))return 'This looks like random typing. '+(o.tip||'Please write a meaningful '+lab+'.');
  if((o.minWords||1)>1&&words<o.minWords)return 'Please use at least '+o.minWords+' words so the '+lab+' is clear. '+(o.tip||'');
  return null}
// Ready-made rules for the two kinds of free text in the app (each sized for what it is used for).
const HOLD_REASON_RULE={min:10,max:200,minWords:2,label:'reason',tip:'For example: Two library books are overdue and not yet returned.',requiredMsg:'Enter the reason for the hold.'};
const AFFAIRS_DESC_RULE={min:6,max:200,minWords:1,label:'description',tip:'For example: Projector borrowed on 2 October.',requiredMsg:'Enter a short description of the record.'};

/* ---------- toast (success / error / info) ---------- */
function toast(t,type='info'){let box=$('#toasts');if(!box){box=h('div',{id:'toasts','aria-live':'polite'});document.body.append(box)}
const e=h('div',{class:'toast '+type,role:type==='error'?'alert':'status'},icon(type==='success'?'check-circle':type==='error'?'x-circle':'info'),h('span',{},t));box.append(e);
setTimeout(()=>{e.classList.add('out');setTimeout(()=>e.remove(),260)},type==='error'?5200:3200)}

/* ---------- button busy state: stops double clicks while a request runs ---------- */
async function busy(btn,fn){if(btn.disabled)return;btn.disabled=true;btn.classList.add('loading');try{return await fn()}finally{btn.disabled=false;btn.classList.remove('loading')}}

/* ---------- form field with ONE reserved message slot ----------
   field({label,id,control,required,hint}) -> {el,setError(text),clear()}
   The slot under the input always keeps its height, so showing or hiding an error
   never moves the fields around it. The hint and the error share the same slot. */
function field(o){const c=o.control;c.id=o.id;c.setAttribute('aria-describedby',o.id+'-m');if(o.required)c.setAttribute('aria-required','true');
const msg=h('div',{class:'fmsg',id:o.id+'-m'},o.hint||'');
const el=h('div',{class:'field'},h('label',{for:o.id},o.label,o.required?h('span',{class:'req','aria-hidden':'true'},'*'):''),c,msg);
return{el,
setError(t){c.classList.add('invalid');c.setAttribute('aria-invalid','true');msg.className='fmsg err';msg.setAttribute('role','alert');msg.replaceChildren(icon('alert'),h('span',{},t))},
clear(){c.classList.remove('invalid');c.removeAttribute('aria-invalid');msg.className='fmsg';msg.removeAttribute('role');msg.replaceChildren(o.hint||'')},
setHint(t){o.hint=t;if(!c.classList.contains('invalid'))msg.replaceChildren(t||'')}}}

/* ---------- compact privacy note (small icon + one line, no big card) ---------- */
const privacyNote=t=>h('p',{class:'privacy-note'},icon('lock'),h('span',{},t));

/* ---------- confirmation dialog ----------
   confirmAction({title,message,confirmText,cancelText,tone,danger,field,run})
   - Cancel / Esc / backdrop: closes and returns false. run() is NEVER called.
   - Confirm: runs run(value) exactly once, shows a spinner, closes on success (returns true),
     stays open with the error message if it fails so the person can try again or cancel. */
function confirmAction(o){return new Promise(resolve=>{
const prev=document.activeElement;let working=false,ta=null,fld=null;const tone=o.tone||'info';
const err=h('div',{class:'dlg-err',role:'alert',hidden:true});
const head=h('div',{class:'dh'},h('span',{class:'di '+tone},icon(tone==='ok'?'check-circle':tone==='info'?'info':'alert')),h('div',{},h('h2',{id:'dlg-t',style:'margin:0 0 6px'},o.title),h('p',{id:'dlg-d',style:'margin:0'},o.message)));
const body=[head];
if(o.field){const f=o.field,max=f.max||200;
  ta=h('textarea',{rows:f.rows||4,maxlength:max,placeholder:f.placeholder||null,autocomplete:'off',spellcheck:'true'});
  fld=field({label:f.label,id:'dlg-f',control:ta,required:true,hint:f.hint});
  // live character count (outside the message slot, so errors never move it)
  const cnt=h('div',{class:'ccount','aria-hidden':'true'},'0 / '+max);
  ta.addEventListener('input',()=>{fld.clear();cnt.textContent=ta.value.length+' / '+max});
  body.push(fld.el,cnt)}
const cancel=h('button',{class:'btn out',type:'button'},o.cancelText||'Cancel'),ok=h('button',{class:'btn'+(o.danger?' danger':''),type:'button'},o.confirmText||'Confirm');
const dlg=h('div',{class:'dlg',role:'dialog','aria-modal':'true','aria-labelledby':'dlg-t','aria-describedby':'dlg-d'},...body,err,h('div',{class:'acts'},cancel,ok));
const ov=h('div',{class:'ov'},dlg);
// close with a short fade-out instead of disappearing instantly
const close=r=>{document.removeEventListener('keydown',key,true);ov.classList.add('closing');setTimeout(()=>ov.remove(),200);if(prev&&prev.focus)prev.focus();resolve(r)};
function key(e){if(e.key==='Escape'&&!working){e.stopPropagation();close(false)}
if(e.key==='Tab'){const f=[...dlg.querySelectorAll('button,textarea,input,select,a[href]')].filter(x=>!x.disabled);if(!f.length)return;const a=f[0],z=f[f.length-1];
if(e.shiftKey&&document.activeElement===a){e.preventDefault();z.focus()}else if(!e.shiftKey&&document.activeElement===z){e.preventDefault();a.focus()}}}
cancel.onclick=()=>{if(!working)close(false)};
ov.addEventListener('mousedown',e=>{if(e.target===ov&&!working)close(false)});
ok.onclick=async()=>{if(working)return;let val;
if(ta){const bad=o.field.check?o.field.check(ta.value):(cleanText(ta.value)?null:(o.field.error||'This field is required.'));
  if(bad){fld.setError(bad);ta.focus();return}
  val=cleanText(ta.value)}
working=true;err.hidden=true;ok.classList.add('loading');ok.disabled=true;cancel.disabled=true;
try{if(o.run)await o.run(val);close(true)}catch(x){working=false;ok.classList.remove('loading');ok.disabled=false;cancel.disabled=false;err.textContent=(x&&x.message)||'Something went wrong. Please try again.';err.hidden=false}};
document.addEventListener('keydown',key,true);document.body.append(ov);(ta||(o.danger?cancel:ok)).focus()})}

/* Log out: the confirm dialog closes FIRST, then the page changes. (Before, the page changed while the dialog was
   still open, so the page transition showed a ghost of the dialog and the sidebar over the sign-in page.) */
const logout=()=>confirmAction({title:'Confirm log out',message:'Are you sure you want to log out of your account?',confirmText:'Log out',cancelText:'Stay logged in',tone:'warn'})
  .then(ok=>{if(ok)setTimeout(()=>{S.clear();location='index.html'},240)});

/* ---------- smooth list updates (search, filter, sort, paging) ----------
   smoothUpdate(box, fn, tbody, changed)
   - fn() redraws the list. The box then eases from its old height to the new one, so the page never jumps.
   - The rows fade in very gently, and only when the rows really changed (not on every key press).
   - With "reduce motion" turned on, the list simply updates. */
function smoothUpdate(box,fn,tb,changed){
  if(matchMedia('(prefers-reduced-motion: reduce)').matches||!box.isConnected){fn();return}
  const h0=box.getBoundingClientRect().height;                // read the height NOW, even if a previous animation is still running
  box.style.transition='none';box.style.height=h0+'px';box.style.overflow='hidden';
  fn();
  box.style.height='auto';const h1=box.getBoundingClientRect().height;
  if(tb&&changed){tb.classList.remove('rows-in');void tb.offsetWidth;tb.classList.add('rows-in')}
  if(Math.abs(h1-h0)<2){box.style.height='';box.style.overflow='';box.style.transition='';return}
  box.style.height=h0+'px';void box.offsetHeight;
  box.style.transition='height var(--t) var(--ease)';box.style.height=h1+'px';
  clearTimeout(box._t);box._t=setTimeout(()=>{box.style.height='';box.style.transition='';box.style.overflow=''},260)}
// put real content in place of a skeleton and let it fade in
function fill(box,...nodes){box.replaceChildren(...nodes);[...box.children].forEach(n=>n.classList.add('reveal'))}

/* ---------- sorting (works on a COPY of the rows, so the real data and its order never change) ----------
   sortKit(cols,state,onChange) -> {thead, bar, sorted(rows)}
   cols  : [{key,label,type:'text'|'id'|'num'|'date',get?,sort?:false}]
   state : {key,dir:'asc'|'desc'}  (kept by the page so the choice survives re-draws)
   thead : clickable column headers with an arrow showing the current direction
   bar   : a "Sort by" menu + direction button, shown only on phones (where headers are hidden) */
const DIRS={text:['A to Z','Z to A'],id:['Lowest first','Highest first'],num:['Lowest first','Highest first'],date:['Oldest first','Newest first']};
const cmp=(a,b,type)=>{if(type==='date')return Date.parse(a)-Date.parse(b);if(type==='num')return Number(a)-Number(b);return String(a).localeCompare(String(b),'en',{numeric:true,sensitivity:'base'})};
function sortRows(rows,col,dir){if(!col)return rows.slice();const get=col.get||(r=>r[col.key]),m=dir==='desc'?-1:1;
return rows.slice().sort((a,b)=>{const x=get(a),y=get(b),nx=x==null||x==='',ny=y==null||y==='';if(nx||ny)return nx&&ny?0:nx?1:-1;return m*cmp(x,y,col.type)})}
function sortKit(cols,st,onChange){
const colOf=k=>cols.find(c=>c.key===k),lab=(c,d)=>DIRS[(c&&c.type)||'text'][d==='asc'?0:1];
const tr=h('tr'),sel=h('select',{'aria-label':'Sort by'}),dirBtn=h('button',{class:'btn out sm',type:'button'});
cols.filter(c=>c.sort!==false).forEach(c=>sel.append(h('option',{value:c.key},c.label)));
const bar=h('div',{class:'sortbar'},h('div',{class:'sb-f'},h('span',{class:'lab'},'Sort by'),sel),dirBtn);
const sync=()=>{
tr.replaceChildren(...cols.map(c=>{if(c.sort===false)return h('th',{scope:'col'},c.label);
const on=st.key===c.key,next=on&&st.dir==='asc'?'desc':'asc';
return h('th',{scope:'col','aria-sort':on?(st.dir==='asc'?'ascending':'descending'):'none'},
h('button',{class:'th-sort'+(on?' on':''),type:'button',title:'Sort by '+c.label+' ('+lab(c,next)+')',onclick:()=>{st.key=c.key;st.dir=next;sync();onChange()}},c.label,icon(on?(st.dir==='asc'?'arrow-up':'arrow-down'):'arrows-up-down')))}));
sel.value=st.key;dirBtn.replaceChildren(icon(st.dir==='asc'?'arrow-up':'arrow-down'),lab(colOf(st.key),st.dir));dirBtn.setAttribute('aria-label','Sort direction: '+lab(colOf(st.key),st.dir)+'. Press to reverse.')};
sel.onchange=()=>{st.key=sel.value;sync();onChange()};
dirBtn.onclick=()=>{st.dir=st.dir==='asc'?'desc':'asc';sync();onChange()};
sync();
return{thead:h('thead',{},tr),bar,sorted:rows=>sortRows(rows,colOf(st.key),st.dir)}}

/* dataTable({cols,rows,st}) -> a ready sortable table. cols[i].cell(row) draws a cell (optional). */
function dataTable(o){const kit=sortKit(o.cols,o.st,()=>{page=1;draw()}),tb=h('tbody'),size=o.pageSize||0;let last='',page=1;
const tw=h('div',{class:'tw stk'},h('table',{},kit.thead,tb)),pager=size?h('div',{class:'pager'}):null,box=h('div',{class:'listbox'},tw,pager),wrap=h('div',{class:'dt'},kit.bar,box);
function draw(first){const all=kit.sorted(o.rows),pages=size?Math.max(1,Math.ceil(all.length/size)):1;page=Math.min(page,pages);const s=size?(page-1)*size:0,rows=size?all.slice(s,s+size):all,
  sig=rows.map(r=>o.rows.indexOf(r)).join()+'#'+page;
  const paint=()=>{tb.replaceChildren(...rows.map(r=>h('tr',{},...o.cols.map(c=>{const v=c.cell?c.cell(r):r[c.key];return h('td',{'data-label':c.label},v==null||v===''?'\u2014':v)}))));
    if(pager){pager.hidden=all.length<=size;pager.replaceChildren(h('span',{},'Showing '+(s+1)+' to '+Math.min(s+size,all.length)+' of '+all.length),
      h('div',{class:'row'},h('button',{class:'btn out sm',type:'button','aria-label':'Previous page',disabled:page<=1,onclick:()=>{page--;draw()}},icon('chevron-left'),'Previous'),h('span',{},'Page '+page+' of '+pages),
        h('button',{class:'btn out sm',type:'button','aria-label':'Next page',disabled:page>=pages,onclick:()=>{page++;draw()}},'Next',icon('chevron-right'))))}};
  if(first)paint();else smoothUpdate(box,paint,tb,sig!==last);last=sig}
draw(true);return wrap}

/* ---------- page header used by every page ---------- */
const pageHead=(crumb,title,sub,extra)=>h('div',{class:'phead'},h('nav',{class:'crumbs','aria-label':'Breadcrumb'},h('span',{},'Home'),icon('chevron-right'),h('span',{'aria-current':'page'},crumb)),
h('div',{class:'row'},h('div',{},h('h1',{},title),sub?h('p',{},sub):''),extra||''));

/* ---------- navigation (only pages that exist, per role; access is still enforced by guard() and the API) ---------- */
const NAV={student:[['Clearance',[['My clearance','student.html','shield-check']]],['Account',[['My profile','profile.html','user']]]],
staff:[['Clearance',[['Staff desk','staff.html','clipboard']]],['Account',[['My profile','profile.html','user']]]],
admin:[['Clearance',[['Staff desk','staff.html','clipboard'],['Reports','reports.html','file-text']]],['Administration',[['Audit log','admin.html','shield-check']]],['Account',[['My profile','profile.html','user']]]]};
// Where each role starts (sign-in, the logo link, and being sent away from a page the role may not open).
// Admin starts on the Staff desk; the Audit log is still one click away under Administration.
const HOME={student:'student.html',staff:'staff.html',admin:'staff.html'};

function buildShell(u){
const app=$('#app'),cur=location.pathname.split('/').pop()||'index.html',mq=matchMedia('(max-width:900px)');let saved='';try{saved=localStorage.side||''}catch(e){}
const shell=h('div',{class:'shell'+(saved==='mini'||(!saved&&innerWidth<1180)?' mini':'')});
const link=([t,hr,ic])=>h('a',{class:'nlink',href:hr,title:t,'aria-current':hr===cur?'page':false},icon(ic),h('span',{class:'lbl'},t));
const groups=(NAV[u.role]||[]).map(([label,items])=>[label,[...items]]);
// Registrar staff can access the official report export; other staff cannot.
if(u.role==='staff'&&u.office==='REGISTRAR'){
  const clearanceGroup=groups.find(([label])=>label==='Clearance');
  if(clearanceGroup)clearanceGroup[1].push(['Reports','reports.html','file-text']);
}
const nav=h('nav',{'aria-label':'Main'},...groups.flatMap(([g,items])=>[h('div',{class:'nsec'},g),...items.map(link)]));
// warm up the other pages so moving between them feels instant
groups.flatMap(([,items])=>items).forEach(([,hr])=>{if(hr!==cur)document.head.append(h('link',{rel:'prefetch',href:hr}))});
// the sign-in page and its photo are warmed up too, so logging out opens instantly
document.head.append(h('link',{rel:'prefetch',href:'index.html'}));
// decode the sign-in photo in advance (while the browser is idle), so it is ready the moment you log out
(window.requestIdleCallback||setTimeout)(()=>{const i=new Image();i.src='assets/dnsc-building.webp';i.decode&&i.decode().catch(()=>{})});
const side=h('aside',{class:'side',id:'side','aria-label':'Sidebar'},
h('div',{class:'side-top'},h('a',{class:'logo',href:HOME[u.role],'aria-label':'DNSC e-Clearance Hub home'},h('span',{class:'mark','aria-hidden':'true'},'DNSC'),h('span',{class:'logo-t'},h('b',{},'e-Clearance Hub'),h('span',{},'Davao del Norte State College')))),nav,
h('div',{class:'side-foot'},h('div',{class:'me'},h('span',{class:'av','aria-hidden':'true'},initials(nameOf(u))),h('div',{},h('b',{},nameOf(u)),h('span',{},roleLabel(u)))),
h('button',{class:'btn out',type:'button','aria-label':'Log out',title:'Log out',onclick:logout},icon('log-out'),h('span',{class:'lbl'},'Log out'))));
const scrim=h('div',{class:'scrim','aria-hidden':'true'});
const btn=h('button',{class:'icon-btn',type:'button','aria-label':'Toggle navigation menu','aria-controls':'side','aria-expanded':String(!mq.matches&&!shell.classList.contains('mini'))},icon('menu'));
const setOpen=o=>{shell.classList.toggle('open',o);document.body.classList.toggle('lock',o&&mq.matches);btn.setAttribute('aria-expanded',String(o));if(o&&mq.matches){const f=side.querySelector('.nlink');f&&f.focus()}};
btn.onclick=()=>{if(mq.matches)setOpen(!shell.classList.contains('open'));else{const m=shell.classList.toggle('mini');try{localStorage.side=m?'mini':'full'}catch(e){}btn.setAttribute('aria-expanded',String(!m))}};
scrim.onclick=()=>{setOpen(false);btn.focus()};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&shell.classList.contains('open')){setOpen(false);btn.focus()}});
mq.addEventListener('change',()=>{shell.classList.remove('open');document.body.classList.remove('lock');btn.setAttribute('aria-expanded',String(!mq.matches&&!shell.classList.contains('mini')))});
side.addEventListener('click',e=>{if(e.target.closest('.nlink'))setOpen(false)});
const top=h('header',{class:'top'},btn,h('span',{class:'sysname'},'DNSC e-Clearance Hub'),h('div',{class:'tools'},themeBtn(),bell(u),profileMenu(u)));
// Layout: top bar, sidebar and footer never move. Only .content (the area that holds the page) scrolls.
const stage=h('div',{class:'stage'},top,h('div',{class:'content',id:'content'},app),h('footer',{class:'foot'},'DNSC e-Clearance Hub, IT312 Final Project 2026'));
app.setAttribute('tabindex','-1');shell.append(side,scrim,stage);document.body.classList.add('app-shell');document.body.prepend(h('a',{class:'skip',href:'#app'},'Skip to content'),shell)}

/* guard(roles): shows the page shell at once from the profile saved at the last check, then
   confirms it with the Hub in the background. This removes the blank flash on every page change.
   The Hub API still decides what the person is allowed to do. */
async function guard(roles){let u=null;try{u=JSON.parse(S.me||'null')}catch(e){}
const wrong=x=>{location.replace(HOME[x.role]||'index.html')};
if(u&&S.token){if(!roles.includes(u.role)){wrong(u);return}
buildShell(u);
api('GET','/auth/me').then(f=>{S.me=JSON.stringify(f);if(f.role!==u.role)location.replace(HOME[f.role]||'index.html')}).catch(()=>{});
return u}
if(!S.token){location.replace('index.html');return}
try{u=await api('GET','/auth/me')}catch{location.replace('index.html');return}
if(!roles.includes(u.role)){S.me=JSON.stringify(u);wrong(u);return}
S.me=JSON.stringify(u);buildShell(u);return u}

/* ---------- dropdown open / close with a short animation ---------- */
const isOpen=m=>!m.hidden&&!m.classList.contains('closing');
function setMenu(m,b,open){clearTimeout(m._t);
if(open){m.hidden=false;m.classList.remove('closing')}
else if(!m.hidden&&!m.classList.contains('closing')){m.classList.add('closing');m._t=setTimeout(()=>{m.hidden=true;m.classList.remove('closing')},150)}
b.setAttribute('aria-expanded',String(open))}

function profileMenu(u){const m=h('div',{class:'menu',hidden:true}),b=h('button',{class:'who-btn',type:'button','aria-haspopup':'true','aria-expanded':'false',onclick:()=>setMenu(m,b,!isOpen(m))},h('span',{class:'av','aria-hidden':'true'},initials(nameOf(u))),h('span',{class:'nm'},nameOf(u)),icon('chevron-down')),w=h('div',{class:'prof'},b,m);
const close=()=>setMenu(m,b,false);
m.append(h('div',{class:'mh'},h('b',{},nameOf(u)),h('span',{class:'muted'},roleLabel(u)),u.student_id?h('span',{class:'muted'},'Student ID: '+u.student_id):''),h('a',{class:'mi',href:'profile.html'},icon('user'),'My profile'),
h('button',{class:'btn out sm',type:'button',onclick:()=>{close();logout()}},icon('log-out'),'Log out'));
document.addEventListener('click',e=>{if(!w.contains(e.target))close()});document.addEventListener('keydown',e=>{if(e.key==='Escape')close()});return w}

/* ---------- notifications (built from real API data, same logic as before) ---------- */
async function notes(u){const n=[],nm=nameOf(u);
if(u.role==='student'){const c=await api('GET','/clearance/'+u.student_id);
c.offices.filter(o=>o.status!=='CLEARED').forEach(o=>{const on=office(o.office),why=REASON[o.reason]||o.reason||'The office placed a hold on your clearance.';
n.push({t:on+' clearance is on hold',d:why,body:'Dear '+nm+',\n\nYour clearance at the '+on+' office is currently on hold.\n\nReason:\n'+why+'\n\nWhat happens next:\n1. '+(STEP[o.reason]||'Visit the '+on+' office.')+'\n2. The office updates your record. Your status changes once they sign off or the next import runs.\n3. Check your dashboard again to see the new status.\n\nThank you for your patience.'})});
if(c.overall==='CLEARED')n.push({t:'You are cleared',d:'Your clearance slip is ready',body:'Dear '+nm+',\n\nCongratulations! Every office has signed off your clearance.\n\nWhat happens next:\n1. Open your dashboard and select "Get my clearance slip".\n2. Show the QR code to the staff member who asks for it.\n\nThank you.'})}
else{const s=await api('POST','/clearance/summary',{});
n.push({t:s.hold+' students on hold',d:s.cleared+' of '+s.total+' students are cleared',body:'Hello '+nm+',\n\n'+s.hold+' of '+s.total+' students are on hold, and '+s.cleared+' are cleared.\n\nWhat to do:\n1. Open the Staff desk and look up a student by ID.\n2. Check the records for your office.\n3. Sign off students whose issues are resolved.\n\nThank you.'});
if(u.role==='admin'){const v=await api('GET','/audit-log?verify=true&size=1');
if(v.chain_valid===false)n.push({t:'Audit chain is broken',d:'Entry '+v.first_bad_audit_id+' does not match',body:'Hello '+nm+',\n\nThe audit log check found that entry '+v.first_bad_audit_id+' (or an entry before it) was changed, removed or re-ordered.\n\nWhat to do:\n1. Open the Audit log page.\n2. Report this to the security engineer.\n\nThank you.'})}}
return n}
function bell(u){const key='seen_'+u.username,id=i=>i.t+'|'+i.d;let items=[],tab='all';
const seenSet=()=>{try{return new Set(JSON.parse(localStorage[key]||'[]'))}catch(e){return new Set()}},save=s=>{try{localStorage[key]=JSON.stringify([...s])}catch(e){}};
const dot=h('span',{class:'dot',hidden:true}),list=h('div',{class:'notes'}),tabs=h('div',{class:'tabs',role:'tablist'}),
mk=h('button',{class:'linkbtn',type:'button',onclick:()=>{const s=seenSet();items.forEach(i=>s.add(id(i)));save(s);draw()}},'Mark all as read'),
lv=h('div',{class:'stack-gap'},h('div',{class:'row'},h('span',{class:'nh'},'Notifications'),mk),tabs,list),dv=h('div',{hidden:true}),m=h('div',{class:'menu nmenu',hidden:true},lv,dv),
b=h('button',{class:'icon-btn bellb',type:'button','aria-label':'Notifications','aria-haspopup':'true','aria-expanded':'false'},icon('bell'),dot),w=h('div',{class:'prof'},b,m);
const back=()=>{dv.hidden=true;lv.hidden=false},close=()=>{setMenu(m,b,false);setTimeout(back,170)},
show=i=>{lv.hidden=true;dv.hidden=false;dv.replaceChildren(h('div',{class:'row'},h('h2',{style:'margin:0'},i.t),h('button',{class:'x',type:'button','aria-label':'Close',onclick:close},icon('x'))),h('button',{class:'linkbtn',type:'button',onclick:back},h('span',{style:'display:inline-flex;align-items:center;gap:4px'},icon('chevron-left','sm'),'All notifications')),h('div',{class:'msg'},i.body))};
const read=i=>{const z=seenSet();z.add(id(i));save(z);draw();show(i)};
function draw(){const s=seenSet(),un=items.filter(i=>!s.has(id(i)));dot.hidden=!un.length;
tabs.replaceChildren(...[['all','All'],['unread','Unread']].map(([k,t])=>h('button',{type:'button',role:'tab','aria-selected':String(tab===k),onclick:()=>{tab=k;draw()}},t)));
const shown=tab==='all'?items:un;
list.replaceChildren(...(shown.length?shown.map(i=>h('div',{class:'note'+(s.has(id(i))?'':' unread'),tabindex:0,role:'button',onclick:()=>read(i),onkeydown:e=>{if(e.key==='Enter')read(i)}},h('b',{},i.t),h('span',{class:'muted'},i.d))):[h('p',{class:'muted'},tab==='all'?"You're all caught up.":'No unread notifications.')]))}
b.onclick=()=>{const open=!isOpen(m);setMenu(m,b,open);if(open)back()};
document.addEventListener('click',e=>{if(!e.composedPath().includes(w)&&isOpen(m))close()});document.addEventListener('keydown',e=>{if(e.key==='Escape'&&isOpen(m))close()});
draw();notes(u).then(r=>{items=r;draw()}).catch(()=>{});return w}