'use strict';

const $ = selector => document.querySelector(selector);
const streets = ['Preflop', 'Flop', 'Turn', 'River'];
const seats = ['BB', 'SB'];
const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
const number = n => (Number(n) || 0).toLocaleString('en-US');
const signed = n => (n > 0 ? '+' : '') + number(n);
const percent = p => number(Math.round(p * 1000) / 10) + '%';
// Match learning.display.frequency without rounding rare moves to never or always.
const frequency = p => p>0 && p<.001 ? '&lt;0.1%' :
  p>.999 && p<1 ? '&gt;99.9%' : p>=.0495 && p<.05 ? '&lt;5%' : percent(p);
const gapBB = gap => gap>0 && gap<.001 ? '&lt;0.001' :
  gap>.05+1e-10 && gap<.0505 ? '&gt;0.05' : number(gap);
const tone = n => n < 0 ? 'loss' : n > 0 ? 'gain' : '';
const page = () => ['practice','progress','ranges','pots'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'play';
const storageKey = 'riverlab.stats.v1';
const emptyProgress = () => ({hands: [], count: 0, net: 0, wins: 0, attempts: 0, correct: 0, gap: 0, queue: [], streets: {}, strengths: {}});
let saved = emptyProgress();
const attemptTypes = {first:'First recorded',due:'Due reviews',repeat:'Other repeats'};
const potBands={under20:'Under 20 BB',atLeast20:'20+ BB'};
const newScore=()=>({n:0,correct:0,gap:0});
function newAttempts() {
  return {since:Date.now(),keys:[],first:newScore(),due:newScore(),repeat:newScore()};
}
let storageWarning = '';
function readProgress(data) {
  const record = obj => obj!==null && typeof obj==='object' && !Array.isArray(obj);
  const natural = n => Number.isSafeInteger(n) && n>=0;
  const time = n => natural(n) && n<=8640000000000000;
  const cardList = xs => Array.isArray(xs) && xs.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c));
  const token = t => typeof t==='string' && /^(check|fold|call|(bet|raise|allin):[1-9][0-9]*)$/.test(t);
  const note = item => record(item) && token(item.action) && (!item.mix ||
    (record(item.mix) && Object.entries(item.mix).every(([t,v])=>token(t) && Number.isFinite(v))));
  const complete = h => record(h) && [0,1].includes(h.seat) && [0,1,2,3].includes(h.street) &&
    cardList(h.hole) && h.hole.length===2 && cardList(h.board) && [0,3,4,5].includes(h.board.length) &&
    (!h.villain || cardList(h.villain)) && time(h.time) && Number.isSafeInteger(h.profit) &&
    (h.review==null || (Array.isArray(h.review) && h.review.every(note)));
  if (!record(data)) throw Error();
  let damaged = false;
  const take = (name,valid) => {
    if (!Array.isArray(data[name])) { damaged=true; return []; }
    const accepted = data[name].filter(valid);
    if (accepted.length!==data[name].length) damaged=true;
    return accepted;
  };
  saved.hands = take('hands',complete);
  saved.queue = take('queue',item=>record(item) && typeof item.key==='string' && item.key.length>0 &&
    [0,1,2].includes(item.stage) && time(item.due));
  for (const k of ['count','net','wins','attempts','correct','gap']) {
    if (!(k in data)) continue;
    const v = data[k];
    if (k==='net' ? Number.isSafeInteger(v) : k==='gap' ? Number.isFinite(v) && v>=0 : natural(v)) saved[k]=v;
    else damaged=true;
  }
  for (const k of ['streets','strengths']) {
    if (!(k in data)) continue;
    if (!record(data[k])) { damaged=true; continue; }
    saved[k] = Object.fromEntries(Object.entries(data[k]).filter(([,r])=>{
      if (record(r) && natural(r.n) && Number.isFinite(r.total) && r.total>=0) return true;
      damaged=true;
      return false;
    }));
  }
  const validScore=v=>record(v) && natural(v.n) && natural(v.correct) && v.correct<=v.n &&
    Number.isFinite(v.gap) && v.gap>=0 && (v.n || v.gap===0);
  if ('pairedPractice' in data) {
    const pairs=data.pairedPractice;
    const validResult=r=>record(r) && Number.isFinite(r.gap) && r.gap>=0 && r.gap<=401 &&
      typeof r.accepted==='boolean' && (r.accepted || r.gap>0.05);
    const validPair=x=>record(x) && typeof x.key==='string' && x.key.trim() &&
      typeof x.id==='string' && /^[0-9a-f]{64}$/.test(x.id) &&
      [1,2,3].includes(x.street) && Object.hasOwn(potBands,x.band) &&
      (!('staleMiss' in x) || typeof x.staleMiss==='boolean') &&
      validResult(x.first) && (!('last' in x) || validResult(x.last)) &&
      (!('due' in x) || (x.last && validResult(x.due)));
    if (record(pairs) && time(pairs.since) && Array.isArray(pairs.items) && pairs.items.every(validPair) &&
        new Set(pairs.items.map(x=>x.key)).size===pairs.items.length) saved.pairedPractice=pairs;
    else {
      damaged=true;
      saved.pairedPractice=null;
    }
  }
  if ('practicePots' in data) {
    const x=data.practicePots;
    if (record(x) && time(x.since) && Object.keys(potBands).every(k=>validScore(x[k]))) {
      saved.practicePots=x;
    } else {
      damaged=true;
      saved.practicePots=null;
    }
  }
  if ('attemptTypes' in data) {
    const x=data.attemptTypes;
    if (record(x) && time(x.since) && Array.isArray(x.keys) && x.keys.every(k=>typeof k==='string' && k) &&
        Object.keys(attemptTypes).every(k=>validScore(x[k]))) {
      saved.attemptTypes=x;
    } else {
      damaged=true;
      saved.attemptTypes=null;
    }
  }
  saved = {...data, ...saved}; // Preserve extra fields from other app versions.
  // Never replace a partially readable save with the smaller recovered subset.
  if (damaged) storageWarning='Some saved entries could not load. The original stays intact. New results stay in memory.';
}
let lastSave = null;
function syncProgress() {
  if (storageWarning) return;
  try {
    const raw = localStorage.getItem(storageKey);
    if (raw===lastSave) return;
    const data = raw===null ? null : JSON.parse(raw);
    saved = emptyProgress();
    if (raw!==null) readProgress(data);
    lastSave = raw;
  } catch {
    storageWarning = 'Cannot read saved progress. This page will track results in memory.';
  }
}
syncProgress();

async function updateProgress(change) {
  let started = false;
  function update() {
    started = true;
    syncProgress();
    change();
    if (storageWarning) return;
    try {
      const text=JSON.stringify(saved);
      localStorage.setItem(storageKey,text);
      lastSave=text;
    } catch {
      storageWarning = 'Browser storage is full or unavailable. New results stay on this page.';
    }
  }
  try {
    if (navigator.locks) return await navigator.locks.request(storageKey, update);
  } catch (err) {
    if (started) throw err;
  }
  update();
}

window.addEventListener('storage', e=>{
  if (storageWarning || (e.key!==storageKey && e.key!==null) || e.newValue===lastSave) return;
  // Avoid moving a hand under the pointer while the player is choosing a review.
  const refresh = $('[data-do="sync-progress"]');
  if (refresh) { refresh.hidden=false; return; }
  if (!busy) {
    syncProgress();
    refreshReviewPanel();
  }
});

let hand, drill, grade, chosen, statusInfo, seat = '', busy = false, size, invalidSize=null;
const failures={play:null,practice:null};
const session = [];
const activeKey = 'riverlab.active.v1';
function newDeal() {
  const body=seat===''?{}:{seat:+seat};
  if (globalThis.crypto?.randomUUID) {
    body.deal=crypto.randomUUID().replaceAll('-','');
    // A lost first response has no hand id yet. Keep the original seat choice.
    rememberHand('deal/'+body.deal+'/'+seat);
  }
  return body;
}
function activeRequest() {
  try {
    const id = sessionStorage.getItem(activeKey);
    if (id && /^[a-f0-9]{32}$/.test(id)) return {resume:id};
    const pending=/^deal\/([a-f0-9]{32})\/([01]?)$/.exec(id || '');
    if (pending) return pending[2] ? {deal:pending[1],seat:+pending[2]} : {deal:pending[1]};
  } catch { /* The table also works when session storage is unavailable. */ }
  return newDeal();
}
function rememberHand(id) {
  try {
    if (id) sessionStorage.setItem(activeKey,id);
    else sessionStorage.removeItem(activeKey);
  } catch { /* Recovery is optional. */ }
}
// Keep retired drills in storage in case a different library becomes available.
const unavailableReviews = new Set();
async function api(route, body) {
  const response = await fetch('/api/' + route, {
    ...(body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)}),
    signal: AbortSignal.timeout(30000)
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result || result.error) {
    const error=Error(result?.error || 'The local engine could not complete this request.');
    error.status=response.status;
    throw error;
  }
  return result;
}
async function checkStatus() {
  try {
    statusInfo = await api('status');
    $('#status').textContent = statusInfo.trained ? 'Model trained' : 'Local engine';
    $('#status').className = 'online';
    if ($('#app-copy')) $('#app-copy').textContent=statusInfo.appCopy || '';
    if ($('#practice-coverage')) $('#practice-coverage').innerHTML = coveragePanel();
    const retry=$('.pair-retry');
    if (retry) {
      const {items,which}=pairSelection(retry.closest('.practice-pairs'));
      retry.innerHTML=pairRetry(items,which);
    }
    if (page()==='practice' && !drill?.unanswered && !drill?.position && $('.heading span')) $('.heading span').textContent = number(statusInfo.drills)+' drills';
  } catch {
    $('#status').textContent = 'Status unavailable';
    $('#status').className = '';
  }
}
function validDrill(row) {
  const text = s => typeof s==='string' && s.trim().length>0;
  if (!text(row?.key) || ![1,2,3].includes(row.street) || ![0,1].includes(row.seat) ||
      !['srp200_lab','3bp200_lab'].includes(row.pot_type)) return false;
  const {hole,board,stacks,pot,actions,history=[],pool,position,cursor} = row;
  if (!Array.isArray(hole) || hole.length!==2 || !Array.isArray(board) || board.length!==row.street+2) return false;
  const cards = [...hole,...board];
  if (!cards.every(c=>text(c) && /^[2-9TJQKA][cdhs]$/.test(c)) || new Set(cards).size!==cards.length ||
      !Array.isArray(stacks) || stacks.length!==2 || !stacks.every(x=>Number.isFinite(x) && x>=0) ||
      !Number.isFinite(pot) || pot<=0 || !Array.isArray(history) || !history.every(text) ||
      !Array.isArray(actions) || actions.length<2 || !actions.every(text) || new Set(actions).size!==actions.length ||
      ['best','evs','mix','reason','gap_bb','revisit','lm_mix','folds','villain','rival','bets','over','profit','showdown','review']
        .some(k=>Object.hasOwn(row,k))) return false;
  const call = stacks[row.seat]-stacks[1-row.seat];
  if (Math.abs(stacks[0]+stacks[1]+pot-40000)>1e-6 || call<0 ||
      (call>0 ? actions[0]!=='Fold' || actions[1]!=='Call' : actions[0]!=='Check')) return false;
  if (!drillStreetBets(row)) return false;
  if (pool!==undefined && (!Number.isSafeInteger(pool) || pool<1)) return false;
  if (position===undefined) return cursor==null;
  if (!Number.isInteger(position) || position<1 || pool===undefined || position>pool) return false;
  if (position===pool) return cursor==null;
  return cursor?.index===position && Number.isInteger(cursor.seed) && cursor.seed>=0 && cursor.seed<2**32 &&
    Number.isInteger(cursor.offset) && cursor.offset>=0 && cursor.offset<pool;
}

// Replay the displayed postflop line. Solver exports allow fractional chips.
// Use hundredths of a chip so that the pot and wager percentages agree exactly.
function drillStreetBets(row) {
  const cents=v=>Math.round(v*100);
  const exact=v=>Number.isSafeInteger(cents(v)) && cents(v)/100===v;
  if (!Array.isArray(row.history) || !exact(row.pot) || !row.stacks.every(exact)) return false;
  let pot=row.pot_type==='srp200_lab'?50000:175000;
  const stacks=[2000000-pot/2,2000000-pot/2], paid=[0,0];
  const streets=['','Flop','Turn','River'];
  let street=1, actor=0;
  function payment(label) {
    const other=1-actor, call=paid[other]-paid[actor];
    if (label==='Check') return call===0?0:null;
    if (label==='Call') return call>0?call:null;
    const match=call?/^Raise ([1-9]\d*(?:\.\d{1,2})?)$/.exec(label):
      /^Bet ([1-9]\d*(?:\.\d{1,2})?) \(([1-9]\d*)%\)$/.exec(label);
    if (!match) return null;
    const total=cents(Number(match[1]));
    const add=total-paid[actor];
    if (!Number.isSafeInteger(total) || add<=call || add>stacks[actor] ||
        (add<stacks[actor] && add-call<Math.max(10000,call)) ||
        (!call && total*100!==pot*Number(match[2]))) return null;
    return add;
  }
  for (const line of row.history) {
    const prefix=streets[street]+' seat '+actor+' ';
    if (!stacks[actor] || street>3 || !line.startsWith(prefix)) return false;
    const token=line.slice(prefix.length), add=payment(token);
    if (add===null) return false;
    pot+=add;
    stacks[actor]-=add;
    paid[actor]+=add;
    if (token==='Call' || (token==='Check' && actor===1)) {
      street++;
      paid.fill(0);
      actor=0;
    } else actor=1-actor;
  }
  if (row.street!==street || row.seat!==actor || !stacks[actor] || cents(row.pot)!==pot ||
      stacks.some((s,i)=>s!==cents(row.stacks[i]))) return false;
  const sizes=new Set();
  for (const label of row.actions.slice(paid[actor]===paid[1-actor]?1:2)) {
    const add=payment(label);
    if (!add || sizes.has(add) || label==='Call') return false;
    sizes.add(add);
  }
  return paid.map(v=>v/100);
}

function matchesDrillRequest(h,body) {
  if (body.key) return h.key===body.key;
  if (body.related) return body.related.street===h.street &&
    (body.related.call===0)===(h.actions[0]==='Check');
  const f=body.filters || {};
  if ((f.street && f.street!==String(h.street)) || (f.seat && f.seat!==String(h.seat)) ||
      (f.pot_type && f.pot_type!==h.pot_type) ||
      (f.situation && f.situation!==(h.actions[0]==='Check'?'free':'facing')) ||
      (f.minimum && 40000-2*Math.min(...h.stacks)<100*Number(f.minimum)) ||
      (f.strength && showdownScores(h.board).best(h.hole).label!==f.strength)) return false;
  if (body.cursor && h.position!==undefined && (h.position!==body.cursor.index+1 ||
      (h.cursor && (h.cursor.seed!==body.cursor.seed ||
        (body.cursor.index && h.cursor.offset!==body.cursor.offset))))) return false;
  return !(h.pool>1 && body.previous===h.key);
}

function cleanPracticeEstimates(result,actions) {
  const probability=p=>Number.isFinite(p) && p>=0 && p<=1;
  const copy={...result};
  const q=result.lm_mix;
  if (!Array.isArray(q) || q.length!==actions.length || !q.every(probability) ||
      Math.abs(q.reduce((a,b)=>a+b,0)-1)>1e-5) delete copy.lm_mix;
  if (!probability(result.folds?.acpc) || !probability(result.folds?.trace)) delete copy.folds;
  return copy;
}

function validGrade(result, actions, choice) {
  if (!Array.isArray(actions) || !Number.isInteger(choice) || choice<0 || choice>=actions.length) return false;
  const {mix,evs,best,gap_bb:gap,revisit} = result;
  if (!Array.isArray(mix) || !Array.isArray(evs) || mix.length!==actions.length || evs.length!==actions.length ||
      !mix.every(p=>Number.isFinite(p) && p>=0 && p<=1) || Math.abs(mix.reduce((x,y)=>x+y,0)-1)>1e-5 ||
      !evs.every(Number.isFinite) || !Number.isInteger(best) || best<0 || best>=actions.length ||
      evs[best]!==Math.max(...evs) || !Number.isFinite(gap) || gap<0 ||
      Math.abs(gap-(evs[best]-evs[choice])/100)>1e-10) return false;
  return revisit===undefined || revisit===(gap>0.05+1e-10 && mix[choice]<0.05);
}

// Node-relative chips: previous investments are sunk. Allow the same export
// rounding as the offline practice audit, including tiny fold residuals.
function validPracticePayoffs(spot,evs) {
  const {pot,stacks,seat,street}=spot;
  const hero=stacks[seat], other=stacks[1-seat], cost=hero-other;
  const tol=.001;
  if (!evs.every(v=>v>=-hero-tol && v<=pot+other+tol)) return false;
  if (cost && Math.abs(evs[0])>tol) return false;
  if (street!==3) return !cost || other!==0 || evs[1]-evs[0]<=pot+tol && evs[1]-evs[0]>=-cost-tol;
  // Only the last check or a call ends betting for certain.
  if (!cost && seat===0) return true;
  const gain=cost?evs[1]-evs[0]:evs[0];
  if (gain < -cost-tol || gain > pot+tol) return false;
  const returns=possibleChecks(spot.hole,spot.board,true).map(sign=>
    sign>0?pot:sign<0?-cost:(pot-cost)/2);
  return gain>=Math.min(...returns)-tol && gain<=Math.max(...returns)+tol;
}

async function request(route, body, unansweredOnly=false) {
  if (busy) return;
  busy = true;
  const section = route==='play'?'play':'practice';
  failures[section] = null;
  // The request already contains the previous key and cursor. Retire the old
  // cards and grade before showing the requested filters, even on a timeout.
  if (route === 'drill') {
    drill = null;
    grade = null;
    chosen = null;
  }
  render();
  try {
    const result = await api(route, body);
    if (route === 'play') {
      if (!validHandView(result)) throw Error('Inconsistent hand data. Your score has not changed.');
      if (!sameDeal(hand,body,result)) throw Error('The server returned another hand. Your score has not changed.');
      if (body.id) {
        const move=result.history[hand.history.length];
        if (result.seq<=body.seq || move?.seat!==hand.seat)
          throw Error('The server did not confirm your move. Your score has not changed.');
        if (move.token!==body.action) {
          // A duplicate tab can submit a different move first. Never resend a conflicting move.
          body={resume:body.id};
          throw Error('This hand already has a different move. Select Retry to load the recorded hand.');
        }
      }
      hand = result;
      // Leave the identifier available until the final score is recorded.
      rememberHand(hand.id);
      size = sizes()[0] ?? hand.min_to;
      invalidSize=null;
      if (hand.over && !session.some(item => item.id === hand.id)) {
        session.push(hand);
        await updateProgress(()=>{
          if (saved.hands.some(item=>item.id===hand.id)) return;
          saved.count++;
          saved.net += hand.profit;
          saved.wins += Number(hand.profit > 0);
          saved.hands.unshift({...hand, time: Date.now()});
          saved.hands.length = Math.min(100, saved.hands.length);
        });
      }
      if (hand.over) rememberHand(null);
    } else if (route === 'drill') {
      if (!validDrill(result)) throw Error('Incomplete drill data.');
      if (!matchesDrillRequest(result,body)) throw Error('The library returned a different drill. Please retry.');
      if (body.related) preferUnansweredMatch(result,body);
      result.related=body.related;
      result.unanswered=unansweredOnly;
      unavailableReviews.delete(result.key);
      drill = result;
    } else {
      if (!result || result.key!==drill.key || result.index!==body.index ||
          typeof result.reason!=='string' || !result.reason.trim() ||
          (result.strength!==undefined && result.strength!==showdownScores(drill.board).best(drill.hole).label) ||
          !validGrade(result,drill.actions,body.index) || !validPracticePayoffs(drill,result.evs)) {
        throw Error('Inconsistent solver result. Your score has not changed.');
      }
      grade = cleanPracticeEstimates(result,drill.actions);
      grade.revisit ??= grade.gap_bb > 0.05 + 1e-10 && grade.mix[body.index] < 0.05;
      chosen = body.index;
      const id=await practiceIdentity(drill,grade);
      await updateProgress(()=>recordDrill(id));
    }
  } catch (error) {
    if (route === 'drill' && body?.key && error.message === 'Unknown drill key') {
      unavailableReviews.add(body.key);
      error.message = 'This drill is missing from the current library. Your review stays saved.';
    }
    const expired = route==='play' && error.message==='Hand expired. Deal a new hand.';
    if (expired) {
      hand = null;
      rememberHand(null);
    }
    const uncertain = route==='play' && error.status!==400;
    failures[section] = {route, body, unansweredOnly, expired, uncertain, message: error.name === 'TimeoutError' ? 'The local engine took too long.' :
      error instanceof TypeError ? 'Cannot reach the local engine.' : error.message};
  } finally {
    busy = false;
    // A page switch can occur while the other section owns the request.
    // Check only the current destination. Failed operations still require Retry.
    if (page()===section || !loadCurrentGame()) render();
    if (route === 'drill' && page() === 'practice') window.scrollTo(0,0);
    if (route === 'grade' && grade && page() === 'practice') $('#feedback').scrollIntoView({block:'start'});
  }
}

function validMiss(miss) {
  return miss && [1,2,3].includes(miss.street) && [0,1].includes(miss.seat) &&
    typeof miss.action==='string' && Number.isFinite(miss.gap) && miss.gap>0 &&
    Array.isArray(miss.hole) && miss.hole.length===2 &&
    miss.hole.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c));
}

async function practiceIdentity(h,g) {
  // A key can survive a new solve. Compare the exact same question and solution.
  const fields=[h.key,h.street,h.seat,h.pot_type,h.hole,h.board,h.history||[],
    h.pot,h.stacks,h.actions,g.evs,g.mix];
  try {
    const bytes=new TextEncoder().encode(JSON.stringify(fields));
    const digest=await crypto.subtle.digest('SHA-256',bytes);
    return Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('');
  } catch {
    // A browser without digest support can still grade answers and schedule reviews.
    return null;
  }
}

function recordPracticePair(id,now,band,category) {
  if (!id) return;
  const pairs=saved.pairedPractice ??= {since:now,items:[]};
  const result={gap:grade.gap_bb,accepted:!grade.revisit};
  const index=pairs.items.findIndex(r=>r.key===drill.key);
  const old=pairs.items[index];
  if (old?.id===id && old.street===drill.street && old.band===band) {
    old.last=result;
    if (category==='due') old.due=result;
    return old;
  }
  const baseline={key:drill.key,id,street:drill.street,band,first:result};
  if (index<0) pairs.items.push(baseline);
  else pairs.items[index]=baseline;
  return baseline;
}

function activeMiss(key,miss) {
  return validMiss(miss) && !saved.pairedPractice?.items.find(r=>r.key===key)?.staleMiss;
}

function comparableMiss(id,prior) {
  const old=saved.pairedPractice?.items.find(r=>r.key===drill.key);
  if (old?.staleMiss || (id && old && old.id!==id)) return false;
  const i=drill.actions.indexOf(prior.action);
  if (i<0 || prior.street!==drill.street || prior.seat!==drill.seat ||
      prior.hole.join('')!==drill.hole.join('')) return false;
  // Older saves have no signature. Check their recorded action against the current solution.
  const gap=(grade.evs[grade.best]-grade.evs[i])/100;
  return Math.abs(gap-prior.gap)<=1e-10 && gap>0.05+1e-10 && grade.mix[i]<0.05;
}

// Revisit a missed decision after ten minutes, then one and three days.
function recordDrill(id) {
  const previous = saved.queue.find(item => item.key === drill.key);
  const missed = grade.revisit;
  const prior = previous?.miss;
  if (validMiss(prior)) {
    if (comparableMiss(id,prior)) grade.previousMiss=prior;
    else grade.incompatibleMiss=true;
  }
  const now = Date.now();
  const groups = saved.attemptTypes ??= newAttempts();
  const seen = groups.keys.includes(drill.key);
  const category = previous && previous.due<=now ? 'due' : previous || seen ? 'repeat' : 'first';
  if (!seen) groups.keys.push(drill.key);
  const pots=saved.practicePots ??= {since:now,under20:newScore(),atLeast20:newScore()};
  const groupKey=40000-2*Math.min(...drill.stacks)>=2000?'atLeast20':'under20';
  const pair=recordPracticePair(id,now,groupKey,category);
  if (pair) {
    if (!missed && grade.incompatibleMiss) pair.staleMiss=true;
    else delete pair.staleMiss;
  }
  for (const score of [groups[category],pots[groupKey]]) {
    score.n++;
    score.correct+=Number(!missed);
    score.gap+=grade.gap_bb;
  }
  if (previous && !missed && previous.due > now) {
    grade.scheduleNote = 'Early practice counted. Your scheduled review stays at ' + new Date(previous.due).toLocaleString() + '.';
  } else if (missed || previous) {
    saved.queue = saved.queue.filter(item => item.key !== drill.key);
    const stage = missed ? 0 : previous.stage + 1;
    if (stage < 3) {
      const miss = missed ? {street:drill.street,seat:drill.seat,hole:drill.hole.slice(),
        action:drill.actions[chosen],gap:grade.gap_bb} : previous.miss;
      saved.queue.push({key:drill.key,stage,due:now+[10,1440,4320][stage]*60000,miss});
    }
    grade.scheduleNote = ['Repeat this drill in 10 minutes.', 'Review this drill in 1 day.',
      'Review this drill in 3 days.', 'All three reviews complete.'][stage];
  }
  const record = saved.streets[drill.street] ??= {n:0,total:0};
  record.n++;
  record.total += Math.max(0,grade.gap_bb);
  if (grade.strength) {
    const group = saved.strengths[grade.strength] ??= {n:0,total:0};
    group.n++;
    group.total += Math.max(0,grade.gap_bb);
  }
  saved.attempts++;
  saved.correct += Number(!missed);
  saved.gap += Math.max(0, grade.gap_bb);
}
function card(code) {
  if (!code) return '<span class="card back" aria-label="Hidden card"><i>♠</i></span>';
  const suit = code.slice(-1);
  const rank = code.slice(0,-1).replace('T','10');
  const symbol = {s:'♠',h:'♥',c:'♣',d:'♦'}[suit];
  return `<span class="card ${'hd'.includes(suit)?'red':''}" aria-label="${esc(code)}"><b>${esc(rank)}</b><i>${symbol || ''}</i></span>`;
}
const cards = list => `<span class="cards">${list.map(card).join('')}</span>`;
const chip = '<i class="chip" aria-hidden="true"></i>';
const actionName = token => {
  const [verb, amount] = token.split(':');
  const title=verb==='allin'?'All-in':verb==='raise' && amount?'Raise to':verb[0].toUpperCase()+verb.slice(1);
  return esc(title)+(amount?' '+number(amount):'');
};
function table(h, practice) {
  const bets=practice?drillStreetBets(h):h.bets;
  function player(hero) {
    const index = hero ? h.seat : 1-h.seat;
    const bet = bets?.[index];
    return `<div class="player ${hero?'hero':'opponent'}">
      <div class="identity"><strong>${hero?'You':'Opponent'}</strong><small>${seats[index]}</small><b>${number(h.stacks[index])}</b></div>
      <div class="pocket">${cards(hero?h.hole:!practice && h.villain?.length?h.villain:[null,null])}
      ${index===1?'<span class="dealer" title="Dealer">D</span>':''}
      ${bet && !h.over?`<span class="bet">${chip}${number(bet)}</span>`:''}</div></div>`;
  }
  return `<div class="arena">
    <div class="table-meta"><span>${practice?'Solver drill':'Hand #'+String(session.length + (h.over?0:1)).padStart(3,'0')}</span><span>${h.over?'Complete':streets[h.street]}</span></div>
    <div class="felt"></div>
    ${player(false)}
    <div class="center"><div class="pot">${chip} Pot <b>${number(h.pot)}</b></div>
      <div class="board">${h.board.map(card).join('')}${'<span class="slot"></span>'.repeat(Math.max(0,5-h.board.length))}</div>
    </div>
    ${player(true)}</div>`;
}
const sizes = () => (hand?.legal || []).filter(a => a.includes(':')).map(a => +a.split(':')[1]);
function sizedToken() {
  const kind = size === hand.max_to ? 'allin' : hand.street === 0 || hand.call_add ? 'raise' : 'bet';
  return hand.legal.find(a => a.endsWith(':'+size)) || kind+':'+size;
}
function wagerChips(h,total) {
  if (!Number.isSafeInteger(total) || h.min_to==null || h.max_to==null ||
      total<h.min_to || total>h.max_to) return null;
  const added=total-h.bets[h.seat], reply=total-h.bets[1-h.seat];
  return {added,left:h.stacks[h.seat]-added,reply,called:h.pot+added+reply};
}
function fractionTotals(h) {
  if (h.min_to==null || h.max_to==null) return [];
  // Match the outstanding amount before measuring the pot for the raise.
  const matched=h.pot+h.call_add;
  const fractions=[[1,4,'25%'],[1,3,'1/3'],[1,2,'50%'],[2,3,'2/3'],[3,4,'75%'],[1,1,'100%'],[3,2,'150%'],[2,1,'200%']];
  const options=[];
  for (const [n,d,label] of fractions) {
    const total=h.bets[1-h.seat]+Math.round(matched*n/d);
    if (total>=h.min_to && total<=h.max_to && !options.some(o=>o.total===total)) options.push({total,label});
  }
  return options;
}
function fractionPicker(h) {
  const options=fractionTotals(h);
  if (!options.length) return '';
  return `<select class="pot-fraction" aria-label="Size by pot after calling" aria-describedby="size-preview">
    <option value="" disabled selected>Pot %</option>
    ${options.map(({total,label})=>`<option value="${total}">${label} pot &middot; ${total===h.max_to?'All-in ':''}${number(total)}</option>`).join('')}
  </select>`;
}
function sizePreview() {
  const {added,left,reply,called}=wagerChips(hand,size);
  const label = hand.legal.includes(sizedToken()) ? 'Menu size' : 'Custom size';
  return `${label} · Add ${number(added)} · ${number(left)} left\nOpponent call ${number(reply)} \u00b7 Pot if called ${number(called)}`;
}
function returnedChips(h) {
  if (!h.returned) return '';
  const recipient = h.returned_to === h.seat ? 'you' : 'opponent';
  return `<p class="returned">Uncalled chips returned to ${recipient} · ${number(h.returned)}</p>`;
}
function controls() {
  if (hand.over) return `<div class="finish"><strong class="${tone(hand.profit)}">${hand.profit === 0?'Split pot':signed(hand.profit)+' chips'}</strong>
    <button data-do="review">Review hand</button><button class="primary" data-do="deal">Next hand →</button></div>
    ${returnedChips(hand)}
    ${hand.tip?`<p class="tip"><b>Human play sample</b> ${esc(hand.tip)}</p>`:''}`;
  const {legal, min_to:lo, max_to:hi} = hand;
  const canSize = lo != null && hi != null;
  return `${canSize?`<div class="sizer">
    <div class="presets">${fractionPicker(hand)}${[...new Set([lo,...sizes(),hi])].map(n=>`<button data-size="${n}" aria-pressed="${n===size}">${n===hi?'All-in':number(n)}</button>`).join('')}</div>
    <input type="range" aria-label="Bet total" min="${lo}" max="${hi}" value="${size}">
    <input type="number" inputmode="numeric" aria-label="Exact chip total" aria-describedby="size-preview" min="${lo}" max="${hi}" value="${size}">
    <output id="size-preview" aria-live="polite">${sizePreview()}</output></div>`:''}
    <div class="actions">${legal.filter(a=>!canSize || !a.includes(':')).map(a=>`<button class="${a==='fold'?'fold':''}" data-action="${esc(a)}">${actionName(a)}${a==='call'?' '+number(hand.call_add):''}</button>`).join('')}
    ${canSize?`<button class="primary" data-do="size">${actionName(sizedToken())}</button>`:''}</div>`;
}
function stat(label, value, color='') {
  return `<div><small>${label}</small><strong class="${color}">${value}</strong></div>`;
}
function graph(list) {
  let sum = 0;
  const values = [0,...list.map(h => sum+=h.profit)];
  const low = Math.min(...values), high = Math.max(...values);
  const y = v => high === low ? 34 : 62-56*(v-low)/(high-low);
  const points = values.map((v,i)=>[list.length ? i*290/list.length : 0,y(v)]);
  if (!list.length) points.push([290,34]);
  return `<svg class="chart ${tone(sum)}" viewBox="-5 0 300 70" role="img" aria-label="Cumulative chip change, ${signed(sum)}">
    <defs><linearGradient id="fill" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".24"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
    <path d="M0 ${y(0)}H290" stroke="#66817a" stroke-dasharray="3 5"/>
    <polygon points="0,70 ${points.join(' ')} 290,70" fill="url(#fill)"/>
    <polyline points="${points.join(' ')}" stroke="currentColor" stroke-width="2" fill="none"/>
    <circle cx="290" cy="${y(sum)}" r="4" fill="currentColor"/></svg>`;
}
function tracker() {
  const net = session.reduce((n,h)=>n+h.profit,0);
  return `<section><h2>Session <span class="live">Live</span></h2>
    <div class="stats">${stat('Hands',session.length)}${stat('Won',session.filter(h=>h.profit>0).length)}${stat('Net chips',signed(net),tone(net))}</div>
    ${graph(session)}</section>`;
}
function drillAction(h,label) {
  if (label==='Call') return 'Call '+number(h.stacks[h.seat]-h.stacks[1-h.seat]);
  return label.replace(/^Raise /,'Raise to ').replace(/\d{4,}/,n=>number(+n));
}

function history(h) {
  let last = -1;
  const rows = (h.history || []).map(event => {
    let street,seat,action;
    if (typeof event==='string') {
      const found = /^(Flop|Turn|River) seat ([01]) (.+)$/.exec(event);
      if (!found) return `<p>${esc(event)}</p>`;
      street=streets.indexOf(found[1]);
      seat=Number(found[2]);
      action=esc(found[3].replace(/^Raise /,'Raise to '));
    } else {
      ({street,seat}=event);
      action=actionName(event.token)+(event.token==='call'?' '+number(event.add):'');
    }
    const head = last!==street ? `<small>${streets[street]}</small>` : '';
    last = street;
    return head + `<div class="row"><span class="${seat===h.seat?'gain':''}">${seat===h.seat?'You':'Opponent'}</span><b>${action}</b></div>`;
  }).join('');
  return `<section class="log"><h2>Hand history</h2><div class="events">${h===hand?`<small>Blinds</small><div class="row"><span>${h.seat===1?'You':'Opponent'} · SB</span><b>50</b></div><div class="row"><span>${h.seat===0?'You':'Opponent'} · BB</span><b>100</b></div>`:''}${rows || (h===hand?'':'<p>No actions yet.</p>')}
    ${h===drill && grade?`<div class="turn">Your answer &middot; ${esc(drillAction(h,h.actions[chosen]))}</div>`:
      !h.over?'<div class="turn">Your turn</div>':''}</div></section>`;
}
function mix(labels, probs, evs, best, played=-1) {
  return labels.map((label,i)=>`<div class="mix ${i===best?'best':''}${i===played?' played':''}">
    <span>${i===played?'<small>Played</small>':''}${esc(label)}${i===best?' ✓':''}</span><meter min="0" max="1" value="${+probs[i]}"></meter>
    <b>${frequency(probs[i])}</b>${evs?`<span>${signed(Math.round(evs[i]*100)/100)}</span>`:''}</div>`).join('');
}
function compareEstimate() {
  if (grade.lm_mix?.length !== drill.actions.length) return '';
  const delta = grade.lm_mix[chosen] - grade.mix[chosen];
  const points = Math.round(Math.abs(delta)*1000)/10;
  const comparison = points === 0 ? 'The two estimates agree within 0.1 percentage points.'
    : `Qwen is ${number(points)} percentage ${points===1?'point':'points'} ${delta>0?'above':'below'} the solver.`;
  return `<div class="estimate"><small>Qwen · practice estimate</small>
    ${mix(drill.actions,grade.lm_mix)}
    <p class="comparison"><b>${esc(drill.actions[chosen])}</b> · Qwen ${frequency(grade.lm_mix[chosen])} · Solver ${frequency(grade.mix[chosen])}<br>${comparison}</p>
    <small>Only the solver grades your choice.</small></div>`;
}
function riverCallFacts(spot, result) {
  if (spot?.street!==3 || !Array.isArray(spot.actions) || !Array.isArray(spot.stacks) ||
      ![0,1].includes(spot.seat) || !Array.isArray(result?.evs)) return null;
  const fold = spot.actions.indexOf('Fold'), call = spot.actions.indexOf('Call');
  if (call<0 || fold<0) return null;
  const cost = spot.stacks[spot.seat]-spot.stacks[1-spot.seat];
  const finalPot = spot.pot+cost;
  const gain = result.evs[call]-result.evs[fold];
  if (![cost, finalPot, gain].every(Number.isFinite) || cost<=0 || cost>spot.pot ||
      gain < -cost-.001 || gain > spot.pot+.001) return null;
  // A solver export can round a certain win a fraction of a chip above the pot.
  const share = Math.min(1,Math.max(0,(gain+cost)/finalPot));
  return {cost,finalPot,price:cost/finalPot,share,gain};
}

function solverRiverShare(spot,result) {
  const call=riverCallFacts(spot,result);
  if (call) return call.share;
  // The second check goes directly to showdown. A first check can face a bet.
  if (spot?.street!==3 || spot.seat!==1 || spot.actions?.[0]!=='Check' ||
      !Number.isFinite(spot.pot) || spot.pot<=0 || !Array.isArray(spot.stacks) ||
      !Number.isFinite(spot.stacks[0]) || spot.stacks[0]!==spot.stacks[1]) return null;
  const value=result?.evs?.[0];
  if (!Number.isFinite(value) || value<-.001 || value>spot.pot+.001) return null;
  return Math.min(1,Math.max(0,value/spot.pot));
}

function riverCallLesson(spot, result) {
  const facts = riverCallFacts(spot,result);
  if (!facts) return '';
  const {cost,finalPot,price,share,gain} = facts;
  const delta = Math.abs(gain)<.01 ? 'The estimated difference is under 0.01 chip.' :
    `${gain>0?'Calling':'Folding'} earns ${number(Math.round(Math.abs(gain)*100)/100)} more chips on average.`;
  const alternative = spot.actions.length>2 ?
    `<p>Including raises, ${esc(spot.actions[result.best])} has the highest estimated value.</p>` : '';
  return `<div class="river-lesson"><h3>River call or fold</h3>
    <p>A call costs ${number(cost)} chips. The final pot would be ${number(finalPot)}.</p>
    <div class="row"><span>Break-even share</span><b>${priceDigits(100*price)}%</b></div>
    <div class="row"><span>Solver&#8217;s estimated share</span><b>${shareDigits(100*share)}%</b></div>
    <p>${delta}</p>${alternative}
    <details><summary>How the numbers work</summary>
    <p>Divide ${number(cost)} by ${number(finalPot)} for the break-even share.</p>
    <p>The solver estimates your share against the opponent&#8217;s possible hands. A tie counts as half the pot.</p>
    <p>Multiply that share by the final pot and subtract the call cost. This gives the value of calling compared with folding.</p>
    </details></div>`;
}

// Allocate whole slider ticks with the largest remainder rule. Always keep 100%.
function mixUnits(weights,total=1000) {
  const sum=weights.reduce((a,b)=>a+b,0);
  const parts=weights.map(w=>sum ? total*w/sum : total/weights.length);
  const units=parts.map(Math.floor);
  const left=total-units.reduce((a,b)=>a+b,0);
  const order=parts.map((value,i)=>({i,fraction:value-units[i]}))
    .sort((a,b)=>b.fraction-a.fraction || a.i-b.i);
  order.slice(0,left).forEach(({i})=>units[i]++);
  return units;
}

function adjustMix(units,i,value) {
  const rest=mixUnits(units.filter((_,j)=>j!==i),1000-value);
  rest.splice(i,0,value);
  return rest;
}

function mixValues(units,result) {
  const sum=result.mix.reduce((a,b)=>a+b,0);
  const fractions=result.mix.map(v=>v/sum);
  // Compute the gap directly. This avoids subtracting almost equal total values.
  const best=result.evs[result.best];
  const contributions=[];
  let distance=0, value=0, reference=0, gap=0;
  for (const [i,ev] of result.evs.entries()) {
    const p=units[i]/1000;
    value+=p*ev;
    const cost=p*(best-ev);
    contributions.push(cost);
    gap+=cost;
    reference+=fractions[i]*ev;
    distance+=Math.abs(p-fractions[i])/2;
  }
  return {value,reference,gap,distance,contributions};
}

function setupPracticeMix(panel,h,result,picked) {
  const box=panel.querySelector('.mix-body');
  if (box.childElementCount) return;
  const answer=h.actions.map((_,i)=>i===picked?1000:0);
  const plans={answer,solver:mixUnits(result.mix),even:mixUnits(answer.map(()=>1))};
  if (result.lm_mix) plans.qwen=mixUnits(result.lm_mix);
  let units=answer, active='answer';
  box.innerHTML=`<p>Try each action a different percentage of the time. The other sliders share the rest.</p>
    <div class="mix-tools"><button data-plan="answer">Your answer</button>
    <button data-plan="solver">Solver mix</button><button data-plan="even">Even split</button>
    ${plans.qwen?'<button data-plan="qwen">Qwen mix</button>':''}</div>
    ${h.actions.map((action,i)=>`<label class="mix-unit">
      <span>${esc(drillAction(h,action))}</span><b></b>
      <input type="range" min="0" max="1000" step="1" aria-label="${esc(drillAction(h,action))} frequency">
      </label>`).join('')}
    <div class="mix-values" role="status"></div>
    <details class="mix-costs"><summary>Which actions explain the gap?</summary>
      <p>Each action contributes its frequency times its gap to the best action, in chips.</p>
      <div class="mix-cost-rows"></div>
      <p>The total uses the original chip values before rounding.</p>
    </details>
    <p>EV is the average value in chips. These estimates keep the opponent's strategy fixed.
    Similar values can hide different frequencies. An opponent could adjust.</p>
    <p>Sliders use steps of 0.1%. Solver EV uses the original frequencies. Your grade stays unchanged.</p>`;
  const fields=[...box.querySelectorAll('.mix-unit input')];
  function chips(v) {
    if (Math.abs(v)<.005 && v!==0) return v<0?'&minus;0.005 to 0':'&lt;0.005';
    return number(Math.sign(v)*Math.round(Math.abs(v)*100)/100);
  }
  function update() {
    box.querySelectorAll('[data-plan]').forEach(button=>button.setAttribute('aria-pressed',button.dataset.plan===active));
    fields.forEach((field,i)=>{
      field.value=units[i];
      const percent=number(units[i]/10)+'%';
      field.setAttribute('aria-valuetext',percent);
      field.closest('label').querySelector('b').textContent=percent;
    });
    const {value,gap,reference,distance,contributions}=mixValues(units,result);
    const best=result.evs[result.best];
    box.querySelector('.mix-cost-rows').innerHTML=h.actions.map((action,i)=>
      `<div><span>${esc(drillAction(h,action))}</span><b>${chips(contributions[i])} chips</b></div>
       <small>${number(units[i]/10)}% &times; ${chips(best-result.evs[i])} chips</small>`).join('');
    const moved=distance<1e-12?'0%':distance<.001?'&lt;0.1%':percent(distance);
    box.querySelector(':scope > .mix-values').innerHTML=`
      <div>Trial EV <b>${chips(value)}</b></div>
      ${active==='qwen'?'<p>Trial uses Qwen frequencies rounded to slider steps. The solver supplies all action values.</p>':''}
      <div>Solver mix EV <b>${chips(reference)}</b></div>
      <div>Gap to best action <b>${chips(gap)}</b></div>
      <p>Matching the solver mix would change ${moved} of decisions at minimum.</p>`;
  }
  fields.forEach((field,i)=>field.oninput=()=>{
    active='';
    units=adjustMix(units,i,field.valueAsNumber);
    update();
  });
  box.onclick=e=>{
    const plan=e.target.closest('[data-plan]')?.dataset.plan;
    if (!Object.hasOwn(plans,plan)) return;
    active=plan;
    units=plans[plan];
    update();
  };
  update();
}

document.addEventListener('toggle',e=>{
  if (e.target.matches?.('.practice-mix') && e.target.open && e.target.isConnected && drill && grade)
    setupPracticeMix(e.target,drill,grade,chosen);
},true);

function nextCardPanel(hole,board) {
  if (![3,4].includes(board.length)) return '';
  const street=board.length===3?'turn':'river';
  return `<details class="next-card-study" data-held="${esc(hole.join(' '))}" data-exposed="${esc(board.join(' '))}">
    <summary>Which ${street} cards improve my hand?</summary><div></div></details>`;
}

function setupNextMatchups(panel,hole,board,code,changeTurn,restore) {
  const output=panel.querySelector('.next-match-body');
  let current;
  panel.ontoggle=()=>{
    if (!panel.open || output.dataset.ready) return;
    const task={};
    current=task;
    output.textContent='Comparing hands...';
    const active=()=>task===current && panel.open && panel.isConnected;
    runBoardCount(nextCardMatchups(hole,board,code),active,groups=>{
      if (!groups || !active()) return;
      output.dataset.ready='true';
      const names=['Ahead','Tied','Behind'];
      const total=groups.reduce((n,g)=>n+g.length,0);
      const changes=[2,6,1,3,5,7,0,4,8].filter(i=>groups[i].length);
      const row=(label,x,y)=>`<div><span>${label}</span><b>${x}</b><b>${y}</b></div>`;
      const count=(i,after)=>groups.reduce((n,g,k)=>n+((after?k%3:Math.floor(k/3))===i?g.length:0),0);
      output.innerHTML=`<p>Compare the same ${number(total)} possible hands. Both counts exclude ${code}.</p>
        <div class="match-counts">${row('You','Before','After')}
          ${names.map((name,i)=>row(name,number(count(i,false)),number(count(i,true)))).join('')}</div>
        <p>All hands count equally. This compares current ranks only.</p>
        <label>How your hand compares<select class="match-group">${changes.map(i=>
          `<option value="${i}">${names[Math.floor(i/3)]} to ${names[i%3].toLowerCase()} (${number(groups[i].length)})</option>`).join('')}</select></label>
        <div class="match-picker"><button type="button" data-shift="-1" aria-label="Previous example">&lsaquo;</button>
          <span></span><button type="button" data-shift="1" aria-label="Next example">&rsaquo;</button></div>
        <p>Possible opponent hand</p><div class="match-hole"></div>
        <details class="match-custom"><summary>Choose opponent cards</summary>
          <p>Change either card to find that example in the list.</p>
          <label>First card<select></select></label><label>Second card<select></select></label>
        </details>
        <div class="match-phases" role="group" aria-label="Compare best five">
          <button type="button" data-phase="before">Before</button>
          <button type="button" data-phase="after">With ${code}</button>
        </div>
        <div class="match-example" role="status"></div>
        <details class="match-equity">
          <summary>Compare your pot share</summary>
          <p>Only against this example hand, with no more bets. You get half the pot for a tie.</p>
          <div role="status"></div>
          <div class="match-rivers"></div>
        </details>`;
      const picker=output.querySelector('.match-picker'), select=output.querySelector('.match-group');
      const fields=Array.from(output.querySelectorAll('.match-custom select'));
      const available=new Set(groups.flat(2));
      const suits={s:'spades',h:'hearts',d:'diamonds',c:'clubs'};
      const menu=Object.entries(suits).map(([s,name])=>`<optgroup label="${name}">
        ${Array.from('AKQJT98765432',r=>r+s).filter(c=>available.has(c))
          .map(c=>`<option value="${c}">${c[0]==='T'?'10':c[0]} of ${name}</option>`).join('')}</optgroup>`).join('');
      function findPair([a,b]) {
        if (a!==b) for (const g of changes) {
          const i=groups[g].findIndex(pair=>pair.includes(a) && pair.includes(b));
          if (i<0) continue;
          select.value=String(g);
          show(i,[a,b]);
          return;
        }
        show(index);
      }
      for (const field of fields) {
        field.innerHTML=menu;
        field.onchange=()=>findPair(fields.map(f=>f.value));
      }
      const example=output.querySelector('.match-example');
      const here=showdownScores(board), then=showdownScores([...board,code]);
      const phases=output.querySelector('.match-phases');
      let index=0, after=true;
      const equity=output.querySelector('.match-equity');
      const results=equity.querySelector('[role=status]');
      const rivers=equity.querySelector('.match-rivers');
      let pending;
      function compareShares() {
        const pair=groups[+select.value][index];
        if (!equity.open || results.dataset.pair===pair.join('')) return;
        const token=pending={};
        results.textContent='Counting final boards...';
        const active=()=>token===pending && equity.isConnected && equity.open;
        runBoardCount(countFinishes(hole,pair,board),active,all=>{
          // All possible boards include the selected card. Only the second
          // comparison fixes that card as the next one to come.
          const fixed=all.byCard[code];
          results.innerHTML=finishLine('Before',all)+finishLine('With '+code,fixed)+
            (board.length===3?'<p>990 possible final boards before. With this turn, 44 river cards remain.</p>':
              '<p>44 possible rivers before. With this river, the result is final.</p>');
          results.dataset.pair=pair.join('');
          const turnBoard=board.length===3?[...board,code]:board;
          const possible=board.length===3?fromTurn(hole,pair,turnBoard):all;
          rivers.innerHTML=(board.length===3?turnMenu(all,code,true):'')+riverMenu(possible);
          const turns=rivers.querySelector('.possible-turns');
          if (turns) turns.onclick=event=>{
            const next=event.target.closest('[data-turn]')?.dataset.turn;
            if (!Object.hasOwn(all.byCard,next)) return;
            changeTurn(next,{pair:fields.map(f=>f.value),editing:output.querySelector('.match-custom').open});
          };
          chooseRiver(rivers,possible,hole,pair,turnBoard);
        });
      }
      equity.ontoggle=compareShares;
      function comparePair(pair) {
        const result=(after?then:here).against(hole,pair);
        example.innerHTML=bestFiveBody(result,after?[...board,code]:board,false,true);
        phases.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String((b.dataset.phase==='after')===after)));
      }
      phases.onclick=e=>{
        const button=e.target.closest('[data-phase]');
        if (!button) return;
        after=button.dataset.phase==='after';
        comparePair(groups[+select.value][index]);
      };
      function show(i,requested) {
        const list=groups[+select.value];
        if (!list[i]) return;
        index=i;
        picker.querySelector('span').textContent=(i+1)+' of '+number(list.length);
        picker.querySelector('[data-shift="-1"]').disabled=!i;
        picker.querySelector('[data-shift="1"]').disabled=i===list.length-1;
        // Keep the edited card in its field even if the pair is stored in reverse order.
        const display=requested || list[i];
        fields.forEach((field,j)=>{
          field.value=display[j];
          for (const option of field.options) option.disabled=option.value===display[1-j];
        });
        output.querySelector('.match-hole').innerHTML=cards(display);
        comparePair(list[i]);
        pending=null;
        delete results.dataset.pair;
        results.replaceChildren();
        rivers.replaceChildren();
        compareShares();
      }
      picker.onclick=e=>{
        const button=e.target.closest('[data-shift]');
        if (button) show(index+Number(button.dataset.shift));
      };
      select.onchange=()=>show(0);
      if (restore) {
        findPair(restore.pair);
        output.querySelector('.match-custom').open=restore.editing;
        equity.open=true;
        equity.querySelector('summary').focus({preventScroll:true});
        equity.scrollIntoView({block:'center'});
      } else show(0);
    });
  };
  if (restore) panel.open=true;
}

function setupNextCards(panel) {
  const box=panel.querySelector('div');
  if (box.childElementCount) return;
  const hole=panel.dataset.held.split(' '), board=panel.dataset.exposed.split(' ');
  const study=nextCardChoices(hole,board);
  if (!study) return;
  const {entries,before}=study;
  const names=[...new Set(entries.map(e=>e.best.label))];
  const types=entries.filter(e=>e.index===0).length;
  const ranks=entries.filter(e=>e.index>0).length;
  const group=title=>entries.filter(e=>e.best.label===title);
  box.innerHTML=`<p>Current best five &middot; <strong>${before.label}</strong></p>
    ${cards(before.cards)}
    <p>Among ${entries.length} unseen cards</p>
    <div class="row"><span>Higher hand type</span><b>${types}</b></div>
    <div class="row"><span>Stronger within this type</span><b>${ranks}</b></div>
    <div class="row"><span>Same value</span><b>${entries.length-types-ranks}</b></div>
    <p>These counts do not predict a win. The new card can help both players.</p>
    <label>Next hand type<select>${names.map((label,i)=>
      `<option value="${i}">${label} (${group(label).length})</option>`).join('')}</select></label>
    <div class="next-options" role="group" aria-label="Choose a possible next card"></div>
    <div class="next-outcome" aria-live="polite"></div>`;
  const options=box.querySelector('.next-options');
  const select=box.querySelector('select');
  const result=box.querySelector('.next-outcome');
  const displayRank=n=>({11:'J',12:'Q',13:'K',14:'A'})[n]||String(n);
  function choose(code,restore) {
    const entry=entries.find(e=>e.code===code);
    if (!entry) return;
    const {best,index,part}=entry;
    options.querySelectorAll('button').forEach(b=>{
      const active=b.dataset.nextCard===code;
      b.setAttribute('aria-pressed',String(active));
      b.tabIndex=active?0:-1;
    });
    const why=index<0?'The value of your best five stays the same.':
      index===0?`Your hand changes from ${before.label.toLowerCase()} to ${best.label.toLowerCase()}.`:
      `Your ${part} changes from ${displayRank(before.score[index])} to ${displayRank(best.score[index])}.`;
    const used=best.cards.filter(c=>hole.includes(c)).length;
    result.innerHTML=`<p>With ${code} &middot; <strong>${best.label}</strong></p>${cards(best.cards)}
      <p>${why} ${used===0?'The board alone makes this hand.':used===1?'One of your cards plays.':'Both of your cards play.'}</p>
      <details class="next-match"><summary>Compare opponent hands</summary>
        <div class="next-match-body"></div></details>`;
    setupNextMatchups(result.querySelector('.next-match'),hole,board,code,draw,restore);
  }
  function draw(next,restore) {
    if (restore) {
      const entry=entries.find(e=>e.code===next);
      if (!entry || restore.pair.includes(next)) return;
      select.value=String(names.indexOf(entry.best.label));
    }
    const list=group(names[+select.value]);
    options.innerHTML=list.map(e=>`<button type="button" aria-label="Try ${e.code}" data-next-card="${e.code}">${card(e.code)}</button>`).join('');
    options.scrollTop=0;
    choose(restore?next:list[0].code,restore);
    if (restore) {
      const button=options.querySelector('[aria-pressed=true]');
      options.scrollTop=button.getBoundingClientRect().top-options.getBoundingClientRect().top;
    }
  }
  select.onchange=()=>draw();
  options.onclick=event=>choose(event.target.closest('[data-next-card]')?.dataset.nextCard);
  options.onkeydown=event=>{
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const keys=['ArrowRight','ArrowLeft','ArrowUp','ArrowDown','Home','End'];
    if (!keys.includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const buttons=[...options.querySelectorAll('button')];
    const i=buttons.indexOf(event.target);
    const cols=buttons.filter(b=>b.offsetTop===buttons[0].offsetTop).length;
    const steps=[i+1,i-1,i-cols,i+cols,0,buttons.length-1];
    const next=buttons[Math.max(0,Math.min(buttons.length-1,steps[keys.indexOf(event.key)]))];
    choose(next.dataset.nextCard);
    next.focus();
  };
  draw();
}

document.addEventListener('toggle',e=>{
  if (e.target.matches?.('.next-card-study') && e.target.open && e.target.isConnected) setupNextCards(e.target);
},true);

function feedback() {
  return `<section id="feedback"><h2>Solver result</h2>
    <strong class="${grade.revisit?'loss':'gain'}">${grade.revisit?'Review again':grade.gap_bb===0?'Best value':grade.mix[chosen]>=0.05?'Solver mix':'Within tolerance'} · ${esc(drill.actions[chosen])}</strong>
    ${grade.incompatibleMiss?'<p class="changed-miss">The earlier mistake does not match this solution. Its gap stays out of this comparison.</p>':''}
    ${grade.previousMiss?`<p class="previous-miss">Last missed choice &middot; ${esc(grade.previousMiss.action)}<br>
      EV gap then &middot; ${gapBB(grade.previousMiss.gap)} BB<br>EV gap now &middot; ${gapBB(grade.gap_bb)} BB</p>`:''}
    <p>${esc(grade.reason)}</p>
    <p>EV gap · ${gapBB(grade.gap_bb)} BB</p><small>Solver frequency · EV in chips</small>
    ${mix(drill.actions,grade.mix,grade.evs,grade.best)}
    <p>✓ Best expected value (EV) · 1 BB = 100 chips</p>
    <details class="practice-mix"><summary>Try a different mix</summary><div class="mix-body"></div></details>
    ${nextCardPanel(drill.hole,drill.board)}
    ${riverCallLesson(drill,grade)}
    ${compareCallPrices(drill)}
    ${anotherMatch(drill)}
    ${riverPanel(drill)}
    ${compareEstimate()}
    ${grade.folds?`<details><summary>Compare fold estimates</summary><p>Competition model ${frequency(grade.folds.acpc)} · Trace model ${frequency(grade.folds.trace)}</p><p>These models predict recorded folds using limited features. Only the solver grades your choice.</p></details>`:''}
    <p><b>Practice rule</b> · Repeat only when the EV gap exceeds 0.05 BB and the solver frequency is below 5%.</p>
    ${grade.scheduleNote?`<p class="review-note">${esc(grade.scheduleNote)}</p>`:''}</section>`;
}
function reviewStatus() {
  const now=Date.now();
  let count=0, next=Infinity, first=null, missing=0;
  for (const item of saved.queue) {
    if (unavailableReviews.has(item.key)) {
      missing++;
    } else if (item.due<=now) {
      count++;
      if (!first || item.due<first.due) first=item;
    } else if (item.due<next) next=item.due;
  }
  return {count,next,now,first,missing};
}

function repeatPanel() {
  return `<section id="spaced-review"><h2>Spaced review</h2>
    <p aria-live="polite" data-due-count></p>
    <button data-do="repeat" hidden>Review a mistake &rarr;</button>
    <p data-next-review></p></section>`;
}

let reviewTimer;
function refreshReviewPanel() {
  clearTimeout(reviewTimer);
  const panel=$('#spaced-review');
  if (!panel) return;
  const {count,next,now,missing}=reviewStatus();
  const text=`${count} due · ${saved.queue.length} scheduled`;
  const summary=missing ? text+' / '+missing+' unavailable in this library' : text;
  const counter=panel.querySelector('[data-due-count]');
  if (counter.textContent!==summary) counter.textContent=summary;
  panel.querySelector('[data-do="repeat"]').hidden=!count;
  const note=panel.querySelector('[data-next-review]');
  note.hidden=!!count || (missing>0 && !Number.isFinite(next));
  if (!note.hidden) note.textContent=saved.queue.length ? 'Next review '+new Date(next).toLocaleString() :
    'Missed decisions return after 10 minutes. Successful scheduled reviews move the next review to 1 day, then 3 days.';
  if (Number.isFinite(next)) {
    reviewTimer=setTimeout(refreshReviewPanel,Math.min(next-now,2147483647));
  }
}
function streetStats(){
  return '<section><h2>Average EV gap</h2>'+[1,2,3].map(n=>{
    const record=saved.streets[n];
    return `<div class="row"><span>${streets[n]} · ${record?.n||0} attempts</span><b>${record?.n?number(record.total/record.n)+' BB':'—'}</b></div>`;
  }).join('')+'</section>';
}
function handTypeStats(){
  const rows = Object.entries(saved.strengths).filter(([,r])=>r?.n>0);
  if (!rows.length) return '';
  rows.sort((a,b)=>b[1].total/b[1].n-a[1].total/a[1].n);
  const tracked = rows.reduce((n,[,r])=>n+r.n,0);
  return `<section class="hand-types"><h2>Practice by hand type</h2>
    <p>Average EV gap across ${number(tracked)} tracked ${tracked===1?'attempt':'attempts'}. Select a hand type to practice it.</p>
    ${rows.map(([label,r])=>`<button data-strength="${esc(label)}" class="record">
      <span>${esc(label)} · ${number(r.n)}</span><b>${number(r.total/r.n)} BB</b> ›</button>`).join('')}</section>`;
}
const defaultReviewFilters = {record:'any',botMove:'any',seat:'any',preRaises:'any',result:'all', minimum:'0', order:'recent', ending:'any', street:'any', cost:'0', afterCall:'0', share:'any', wager:'any', response:'any'};
const reviewFilters = {...defaultReviewFilters};
let listOnly = false;

function targetsWager(filters) {
  return filters.street!=='any' || filters.cost!=='0' || filters.wager!=='any' ||
    filters.response!=='any' || (filters.share??'any')!=='any' || Number(filters.afterCall)>0;
}

function priceBand(call,potAfterCall) {
  // Compare whole chips. Rounding before this test changes the group at both boundaries.
  return call*5<potAfterCall?'low':call*3<potAfterCall?'middle':'high';
}

// An all-in is also a bet or raise. The big blind counts as the opening preflop bet.
function wagerAt(frame) {
  return frame.street===0 || frame.bets[frame.actor]>0 ? 'raise' : 'bet';
}

// Only the first reply after checking can be a check-raise. The player
// facing that raise can still fold or call when the raise was all-in.
function checkRaiseChance(h,frames,step) {
  const f=frames[step], prior=h.history[step-2];
  return !!(f?.street && f.call && f.stacks[1-f.actor]>0 && prior?.street===f.street &&
    prior.seat===f.actor && prior.token==='check');
}

function facingCheckRaise(h,frames,step) {
  const f=frames[step];
  return !!(f?.call && checkRaiseChance(h,frames,step-1) &&
    frames[step-1].street===f.street && h.history[step-1].add>frames[step-1].call);
}

function endingMatches(h,frames,ending) {
  if (!ending || ending==='any') return true;
  const last=frames.at(-1);
  if (!last) return false;
  const folded=h.history.at(-1).token==='fold';
  const pot=folded?last.pot-last.call:last.pot+last.call;
  // Verify even a split pot. Zero profit alone says nothing about its size.
  if (h.over!==true || h.pot!==pot) return false;
  if (folded) {
    const visible=[...h.hole,...h.board];
    if (new Set(visible).size!==visible.length) return false;
    const mine=last.actor===h.seat;
    return ending===(mine?'mine':'opponent') && h.profit===(mine?-pot/2:pot/2);
  }
  if (endedByFold(h)) return false;
  const result=compareShowdown(h.hole,h.villain,h.board);
  if (!result || h.profit!==result.sign*pot/2) return false;
  if (ending==='early') return h.over===true && h.pot===40000 && last.street<3 &&
    h.history.at(-1).token==='call' && last.call>0 && last.stacks[1-last.actor]===0 &&
    last.stacks[last.actor]===last.call;
  return ending==='showdown' || (ending==='same' && result.index!==0) ||
    (ending==='kicker' && result.part.endsWith('kicker'));
}

// Older saves may omit the final pot. Use a display copy only when the
// complete action history and showdown agree with the recorded result.
function withReviewPot(h,frames) {
  if (h.pot!=null) return h;
  const result=savedSettlement(h,frames);
  return recordCheck(result)==='checked' ? {...h,pot:result.pot} : h;
}

function reviewDecisions(hands, filters) {
  const minimum = Number(filters.minimum)*100, minCall = Number(filters.cost)*100;
  const minAfterCall = Number(filters.afterCall??0)*100;
  const targeted = targetsWager(filters);
  const counts = {any:0,fold:0,call:0,raise:0};
  const rows = [];
  hands.forEach((h,index)=>{
    if (filters.seat && filters.seat!=='any' && h.seat!==Number(filters.seat)) return;
    if (filters.result==='lost' && h.profit>=0 || filters.result==='won' && h.profit<=0 ||
        filters.result==='split' && h.profit!==0) return;
    const frames = reviewTimeline(h);
    h = withReviewPot(h,frames);
    // Equal matched stakes and no rake. Exclude returned chips from the pot.
    const pot = h.profit===0 ? h.pot : 2*Math.abs(h.profit);
    if (minimum && !(pot>=minimum)) return;
    if (filters.record && filters.record!=='any' && recordCheck(savedSettlement(h,frames))!==filters.record) return;
    if (!endingMatches(h,frames,filters.ending)) return;
    if (filters.preRaises && filters.preRaises!=='any') {
      if (!frames.length) return;
      // The blinds are already in the pot. Count only chips beyond the price to call.
      const raises=frames.filter((f,i)=>f.street===0 && h.history[i].add>f.call).length;
      if (Math.min(raises,3)!==Number(filters.preRaises)) return;
    }
    // First identify the full sequence. The remaining filters select decisions
    // within that hand, so a final fold still qualifies after an earlier raise.
    const multi=filters.street==='river-repeat';
    if (multi && savedRiverPrices(h,frames).length<2) return;
    const choices=filters.botMove && filters.botMove!=='any'?matchedBotMoves(h,frames,filters.botMove):null;
    if (choices && !choices.size) return;
    const matches = [];
    frames.forEach((frame,i)=>{
      const {street,actor,call,stacks} = frame;
      if (!i || actor!==h.seat || !call || call<minCall) return;
      // With a wager filter, only count the decision facing that precise bot move.
      if (targeted && choices && !choices.has(i-1)) return;
      if (filters.street!=='any' && street!==(multi?3:Number(filters.street))) return;
      if (filters.wager==='checkraise') {
        if (!checkRaiseChance(h,frames,i)) return;
      } else if (filters.wager==='facingCheckRaise') {
        if (!facingCheckRaise(h,frames,i)) return;
      } else if (filters.wager==='allin' ? stacks[1-actor]!==0 :
                 filters.wager!=='any' && filters.wager!==wagerAt(frame)) return;
      const afterCall=frame.pot+call;
      if (afterCall<minAfterCall) return;
      if (filters.share && filters.share!=='any' && filters.share!==priceBand(call,afterCall)) return;
      // Count every decision before applying the response filter. An all-in
      // beyond the price is a raise. Calling off the last chip remains a call.
      const token = h.history[i].token;
      const reply = token==='call' || token==='fold' ? token : 'raise';
      counts.any++;
      counts[reply]++;
      if (filters.response==='any' || filters.response===reply) matches.push(i);
    });
    if (targeted && !matches.length) return;
    const row={h,index,frames,matches:targeted?matches:null,pot};
    if (choices) row.botMove=targeted?choices.get(matches[0]-1):choices.values().next().value;
    rows.push(row);
  });
  if (filters.order==='size') rows.sort((a,b)=>(b.pot || 0)-(a.pot || 0));
  if (filters.order==='loss') rows.sort((a,b)=>a.h.profit-b.h.profit);
  return {rows,counts};
}

function reviewRows(hands, filters) {
  return reviewDecisions(hands,filters).rows;
}

// Rebuild positions before each decision from public chip additions only.
// Riverlab uses 50/100 blinds, equal 20,000-chip stacks and no rake.
function reviewTimeline(h, inferAdds=false, current=false) {
  if (!h || typeof h.over!=='boolean' || h.over===current || ![0,1].includes(h.seat) || !Array.isArray(h.history) ||
      !Array.isArray(h.hole) || h.hole.length!==2 || !Array.isArray(h.board)) return [];
  if (!validReplayCards(h)) return [];
  const frames = [], stacks = [19900,19950], bets = [100,50];
  const boardCount = [0,3,4,5];
  let street = 0, actor = 1, first = true, finished = false, minRaise = 100;
  for (const move of h.history) {
    if (finished || !move || move.seat!==actor || move.street!==street ||
        boardCount[street]>h.board.length || typeof move.token!=='string') return [];
    const {token} = move;
    const call = bets[1-actor]-bets[actor];
    // Compact study lines store street totals. Live saves must include the original chip amounts.
    const add = inferAdds===true ?
      (token==='call' ? call : token.includes(':') ? Number(token.split(':')[1])-bets[actor] : 0) : move.add;
    if (!Number.isSafeInteger(add) || add<0 || add>stacks[actor] || call<0) return [];
    const passive = token==='call' || token==='check';
    if (token==='fold') {
      if (!call || add) return [];
    } else if (passive) {
      if (add!==call || (token==='check')!==(call===0)) return [];
    } else {
      const kind = add===stacks[actor]?'allin':(street===0 || call?'raise':'bet');
      if (add<=call || token!==kind+':'+(bets[actor]+add)) return [];
      if (kind!=='allin' && add-call<minRaise) return [];
      minRaise=add-call;
    }
    frames.push({actor,street,board:h.board.slice(0,boardCount[street]),
      stacks:[...stacks],bets:[...bets],pot:40000-stacks[0]-stacks[1],call});
    stacks[actor]-=add;
    bets[actor]+=add;
    if (token==='fold') {
      if (h.board.length!==boardCount[street]) return [];
      finished=true;
    } else if (passive && !first) {
      if (street===3 || !stacks[actor]) {
        if (h.board.length!==5) return [];
        finished=true;
      } else {
        street++;
        actor=0;
        bets.fill(0);
        minRaise=100;
        first=true;
      }
    } else {
      actor=1-actor;
      first=false;
    }
  }
  if (current) return finished ? [] : [{actor,street,stacks,bets,pot:40000-stacks[0]-stacks[1],call:bets[1-actor]-bets[actor],minRaise}];
  return finished && (h.history.at(-1).token==='fold' || h.board.length===5) ? frames : [];
}

function validReplayCards(h) {
  const visible=[...h.hole,...h.board];
  // Legacy folded records sometimes carry hidden opponent cards. Never use
  // those fields to select a replay or to explain why it is unavailable.
  const folded=(Array.isArray(h.history) && h.history.some(m=>m?.token==='fold')) ||
    (Array.isArray(h.review) && h.review.some(r=>r?.action==='fold'));
  if (h.villain?.length && !folded) {
    if (!Array.isArray(h.villain) || h.villain.length!==2) return false;
    visible.push(...h.villain);
  }
  return new Set(visible).size===visible.length &&
    visible.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c));
}

// Score all 21 five-card subsets, independently of any stored result.
// Try the shared board first, so ties never require unnecessary hole cards.
function compareShowdown(hole,rival,board) {
  if (![hole,rival,board].every(Array.isArray) || hole.length!==2 || rival.length!==2 || board.length!==5) return null;
  const all=[...hole,...rival,...board];
  if (new Set(all).size!==9 || !all.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c))) return null;
  return showdownScores(board).against(hole,rival);
}

// Reuse the five-card rules for checking a public review without a revealed opponent.
function showdownScores(board) {
  const names=['High card','One pair','Two pair','Three of a kind','Straight','Flush',
    'Full house','Four of a kind','Straight flush'];
  const rank=c=>'23456789TJQKA'.indexOf(c[0])+2;
  function five(cards) {
    const counts=new Map();
    for (const r of cards.map(rank)) counts.set(r,(counts.get(r)||0)+1);
    const ranks=[...counts.keys()].sort((a,b)=>counts.get(b)-counts.get(a)||b-a);
    const flush=cards.every(c=>c[1]===cards[0][1]);
    const wheel=ranks.join(',')==='14,5,4,3,2';
    if (wheel) ranks.push(ranks.shift());
    const straight=wheel || (ranks.length===5 && ranks[0]-ranks[4]===4);
    const first=counts.get(ranks[0]), second=counts.get(ranks[1]);
    const category=straight && flush?8:first===4?7:first===3 && second===2?6:flush?5:
      straight?4:first===3?3:second===2?2:first===2?1:0;
    cards.sort((a,b)=>ranks.indexOf(rank(a))-ranks.indexOf(rank(b)));
    return {label:names[category],cards,score:[category,...(straight?[ranks[0]]:ranks)]};
  }
  function compare(a,b) {
    const index=a.score.findIndex((value,i)=>value!==b.score[i]);
    return {index,sign:index<0?0:Math.sign(a.score[index]-b.score[index])};
  }
  function best(pair) {
    const visible=[...pair,...board];
    if (visible.length===5) return five(visible);
    let result;
    // On the turn omit one card. On the river omit two.
    for (let i=0;i<6;i++) for (let j=visible.length===6?6:i+1;j<7;j++) {
      const row=five(visible.filter((_,k)=>k!==i && k!==j));
      if (!result || compare(row,result).sign>0) result=row;
    }
    return result;
  }
  const digits=['top card','second card','third card','fourth card','fifth card'];
  const parts=[digits,['pair','first kicker','second kicker','third kicker'],
    ['top pair','second pair','kicker'],['three of a kind','first kicker','second kicker'],
    ['straight high card'],digits,['three of a kind','pair'],['four of a kind','kicker'],
    ['straight flush high card']];
  function against(hole,rival) {
    const ours=best(hole), theirs=best(rival);
    const {sign,index}=compare(ours,theirs);
    const part=index>0?parts[ours.score[0]][index-1]:'';
    return {ours,theirs,sign,index,part};
  }
  return {best,five,compare,names,against,parts};
}

// Use only the player's cards and the visible board. An unseen card may
// belong to the opponent. These are hand ranks, not chances of winning.
function nextCardChoices(hole,board) {
  if (!Array.isArray(hole) || hole.length!==2 || !Array.isArray(board) || ![3,4].includes(board.length)) return null;
  const shown=[...hole,...board];
  if (!shown.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c)) || new Set(shown).size!==shown.length) return null;
  const judge=showdownScores(board);
  const before=judge.best(hole);
  const entries=[];
  for (const rank of 'AKQJT98765432') for (const suit of 'shdc') {
    const code=rank+suit;
    if (shown.includes(code)) continue;
    const best=showdownScores([...board,code]).best(hole);
    const {index,sign}=judge.compare(best,before);
    const part=index>0?judge.parts[best.score[0]][index-1]:null;
    entries.push({code,best,index,part,sign});
  }
  entries.sort((a,b)=>judge.compare(b.best,a.best).sign);
  return {before,entries};
}

// Condition on the chosen card in both counts. Otherwise the comparison
// would mix rank changes with hands removed by the next card.
function* nextCardMatchups(hole,board,code) {
  const visible=[...hole,...board,code];
  if (hole.length!==2 || ![3,4].includes(board.length) ||
      !visible.every(c=>typeof c==='string' && /^[2-9TJQKA][shdc]$/.test(c)) ||
      new Set(visible).size!==visible.length) return null;
  const deck=Array.from('AKQJT98765432').flatMap(r=>Array.from('shdc',s=>r+s)).filter(c=>!visible.includes(c));
  const now=showdownScores(board), next=showdownScores([...board,code]);
  const hero=now.best(hole), changed=next.best(hole);
  const groups=Array.from({length:9},()=>[]);
  for (let i=0;i<deck.length;i++) for (let j=i+1;j<deck.length;j++) {
    const pair=[deck[i],deck[j]];
    const from=1-now.compare(hero,now.best(pair)).sign;
    const to=1-next.compare(changed,next.best(pair)).sign;
    groups[from*3+to].push(pair);
    yield;
  }
  return groups;
}

// A reply can be valid on its own and still contradict the hand already on screen.
function sameDeal(previous,body,result) {
  const id=body.id || body.resume;
  if (!id) return body.seat===undefined || result.seat===body.seat;
  if (result.id!==id) return false;
  if (!previous || previous.id!==id) return !body.id;
  return previous.seat===result.seat && previous.seq<=result.seq &&
    previous.hole.every((card,i)=>result.hole[i]===card) &&
    previous.board.every((card,i)=>result.board[i]===card) &&
    previous.history.every((move,i)=>{
      const next=result.history[i];
      return next && move.seat===next.seat && move.street===next.street &&
        move.token===next.token && move.add===next.add;
    });
}

function reviewActionAllowed(frame,token) {
  if (token==='check') return frame.call===0;
  if (token==='call' || token==='fold') return frame.call>0;
  if (!frame.stacks[1-frame.actor]) return false;
  const total=Number(token.split(':')[1]);
  const high=frame.bets[frame.actor]+frame.stacks[frame.actor];
  if (total===high) return token==='allin:'+high;
  const low=frame.bets[1-frame.actor]+Math.max(100,frame.call);
  const kind=frame.street===0 || frame.call?'raise':'bet';
  return Number.isSafeInteger(total) && total>=low && total<high && token===kind+':'+total;
}

function validReviewMix(entries,frame) {
  return entries.every(([t,p])=>reviewActionAllowed(frame,t) && Number.isFinite(p) && p>=0 && p<=1) &&
    Math.abs(entries.reduce((sum,[,p])=>sum+p,0)-1)<1e-5;
}

function hiddenReviewReason() {
  return "No showdown. The opponent's cards and private strategy stay hidden.";
}

function validHandView(h) {
  const pair = v => Array.isArray(v) && v.length===2 && v.every(n=>Number.isInteger(n) && n>=0 && n<=40000);
  const token = t => typeof t==='string' && /^(check|fold|call|(bet|raise|allin):[1-9][0-9]*)$/.test(t);
  if (!h || typeof h.id!=='string' || !/^[a-f0-9]{32}$/.test(h.id) || ![0,1].includes(h.seat) ||
      typeof h.over!=='boolean' || ![0,1,2,3].includes(h.street) ||
      ![h.history,h.review,h.legal,h.hole,h.villain,h.board].every(Array.isArray) ||
      h.hole.length!==2 || h.board.length!==[0,3,4,5][h.street] || !pair(h.stacks) || !pair(h.bets) ||
      h.seq!==1+h.history.filter(move=>move?.seat===h.seat).length) return false;
  const deck=[...h.hole,...h.villain,...h.board];
  if (new Set(deck).size!==deck.length || !deck.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c))) return false;
  const frames=reviewTimeline(h,false,!h.over), s=frames.at(-1);
  if (!s) return false;
  if (!h.over) {
    if (h.villain.length || h.review.length || h.showdown || h.tip || h.profit!==0 || h.returned!==0 ||
        h.returned_to!==null || s.actor!==h.seat || s.street!==h.street || s.pot!==h.pot ||
        s.call!==h.call_add || s.stacks.some((n,i)=>n!==h.stacks[i] || s.bets[i]!==h.bets[i])) return false;
    const fixed=s.call?['fold','call']:['check'];
    const room=s.stacks[1-s.actor]>0;
    const max=room?s.stacks[s.actor]+s.bets[s.actor]:null;
    const min=room?Math.min(max,s.bets[1-s.actor]+s.minRaise):null;
    if (min!==h.min_to || max!==h.max_to || fixed.some((t,i)=>t!==h.legal[i]) ||
        new Set(h.legal).size!==h.legal.length) return false;
    return h.legal.slice(fixed.length).every(t=>{
      if (!room || !token(t)) return false;
      const total=Number(t.split(':')[1]);
      const kind=total===max?'allin':(s.call || s.street===0?'raise':'bet');
      return total>=min && total<=max && t===kind+':'+total;
    });
  }
  const fold=h.history.at(-1).token==='fold';
  const pot=fold?s.pot-s.call:s.pot+s.call;
  if (h.pot!==pot || h.legal.length || h.call_add!==0 || h.returned!==(fold?s.call:0) ||
      h.returned_to!==(fold?1-s.actor:null) || h.review.length!==h.history.length ||
      h.stacks[0]+h.stacks[1]!==40000 || h.stacks[h.seat]!==20000+h.profit) return false;
  if (h.min_to!==null || h.max_to!==null || h.bets.some(n=>n!==0)) return false;
  if (fold) {
    if (h.villain.length || h.showdown!=='' || h.profit!==(h.seat===s.actor?-pot/2:pot/2)) return false;
  } else {
    const result=compareShowdown(h.hole,h.villain,h.board);
    if (!result || h.profit!==result.sign*pot/2) return false;
    const {ours,theirs}=result;
    if (h.showdown!==`You held ${ours.label.toLowerCase()}. Your opponent held ${theirs.label.toLowerCase()}.`) return false;
  }
  return h.review.every((r,i)=>{
    const move=h.history[i];
    if (!r || r.seat!==move.seat || r.street!==move.street || r.action!==move.token ||
        typeof r.reason!=='string' || !r.reason.trim() || typeof r.source!=='string' || !r.source.trim() ||
        !r.mix || typeof r.mix!=='object' || Array.isArray(r.mix)) return false;
    const mix=Object.entries(r.mix);
    if (fold && r.seat!==h.seat)
      return r.source==='Hidden hand' && r.reason===hiddenReviewReason() && !mix.length;
    // A human can choose a zero-frequency move or a custom size. The bot samples its mix.
    if (r.seat!==h.seat && !(r.mix[r.action]>0)) return false;
    return mix.every(([t])=>token(t)) && validReviewMix(mix,frames[i]);
  });
}

function priceQuestions(rows) {
  const questions = [];
  for (const {h,frames,matches} of rows) {
    (frames||reviewTimeline(h)).forEach(({actor,street,board,pot,call,bets},i)=>{
      if (i>0 && actor===h.seat && call>0 && (!matches || matches.includes(i))) {
        questions.push({street,hole:h.hole,board,seat:actor,pot,call,mine:bets[actor],theirs:bets[1-actor],action:h.history[i].token});
      }
    });
  }
  return questions;
}

function estimatePriceLesson(q) {
  const delta=q.ticks*(q.pot+q.call)-1000*q.call;
  const amount=number(Math.abs(delta)/1000)+(Math.abs(delta)===1000?' chip':' chips');
  const message=!delta?'Either move broke even.':
    `${delta>0?'Calling':'Folding'} had an estimated advantage of ${amount}.`;
  return `<p class="estimate-price-note">You estimated a ${q.ticks/10}% share before seeing the opponent's cards.
    ${message} This comparison uses only that estimate.</p>`;
}

// This is the bettor's decision. Prior chips stay in the pot even on a re-raise.
// Keep only public wager amounts. The opponent's actual reply never enters the quiz.
function bluffQuestions(rows,events) {
  const hands=new Map(rows.map(row=>[row.index,row]));
  const result=[];
  for (const {index,step,street} of events) {
    if (street!==3) continue;
    const row=hands.get(index);
    const frame=row?.frames[step-1], response=row?.frames[step];
    if (!frame || frame.street!==3 || response?.street!==3 || !response.call ||
        frame.actor===response.actor) continue;
    const seat=frame.actor, paid=frame.bets[seat], total=response.bets[seat];
    const risk=total-paid;
    if (risk<=frame.call || response.pot!==frame.pot+risk) continue;
    result.push({street,seat,paid,total,risk,pot:frame.pot,raise:frame.call>0,
      allin:response.stacks[seat]===0,player:seat===row.h.seat?'Your wager':'Opponent wager'});
  }
  return result;
}

function bluffExamples() {
  // River opening pot, seat making the bet, street totals so far (including the new wager).
  return [[600,0,300],[1000,1,1000],[2400,0,3600],[1200,1,600,1800],
    [600,0,300,900,1800],[6000,0,2000,5000,17000]].map(([start,seat,...bets])=>{
    const total=bets.pop(), paid=bets.at(-2) || 0;
    return {street:3,seat,paid,total,risk:total-paid,pot:start+bets.reduce((a,b)=>a+b,0),
      raise:bets.length>0,allin:total===20000-start/2,player:'Example wager'};
  });
}

function bluffPrompt(q) {
  const label=q.raise?'Raise to':'Bet';
  return `<h3>${q.player} &middot; ${label} ${number(q.total)}${q.allin?' (all-in)':''}</h3>
    <div class="row"><span>Pot before the move</span><b>${number(q.pot)}</b></div>
    <div class="row"><span>Already paid on river</span><b>${number(q.paid)}</b></div>
    <p>The pot includes earlier wagers. Assume a pure bluff.
    The bettor never wins or ties when called and gives up against a raise.</p>
    <p>How many new chips does the bettor risk? What fold rate lets the bettor break even?</p>`;
}

function bluffAnswer(q,correct,entered) {
  return `<p>${correct?'Correct chip amount.':'You entered '+number(entered)+' chips.'}
    Subtract the bettor's earlier river chips from the new total.<br>
    <b>${number(q.total)} &minus; ${number(q.paid)} = ${number(q.risk)} chips</b></p>
    <p>A fold wins ${number(q.pot)} chips. A call${q.allin?'':' or raise'} costs ${number(q.risk)}.
    This exercise tests the price. It does not identify a real bluff.</p>`;
}

// Whole repetitions, no ties and no later wagers. Work in chips so that
// a rounded percentage can never move the break-even count by one.
function priceTrials(pot,cost,n) {
  const target=Math.ceil(n*cost/(pot+cost));
  const net=won=>won*pot-(n-won)*cost;
  return {target,net};
}

function trialPanel(bluff) {
  return `<details class="price-trials">
    <summary>${bluff?'How many folds cover the risk?':'How many wins cover the calls?'}</summary>
    <p>Repeat this price with no ties or later bets. These examples do not predict play.</p>
    <label>Number of ${bluff?'bluffs':'calls'}
      <select>${[10,100,1000].map(n=>`<option value="${n}" ${n===100?'selected':''}>${number(n)}</option>`).join('')}</select>
    </label>
    <div class="trial-pair"></div>
    <label>Try a different number of ${bluff?'folds':'wins'}<input type="range" min="0" step="1"></label>
    <output></output>
  </details>`;
}

function setupTrials(panel,pot,cost,bluff) {
  const count=panel.querySelector('select'),slider=panel.querySelector('input');
  const name=n=>bluff?(n===1?'fold':'folds'):(n===1?'win':'wins');
  const result=delta=>delta===0?'Break even':signed(delta)+(Math.abs(delta)===1?' chip':' chips');
  function refresh() {
    const n=+count.value;
    const {target,net}=priceTrials(pot,cost,n);
    const line=x=>`<div class="row"><span>${number(x)} ${name(x)}</span><b class="${tone(net(x))}">${result(net(x))}</b></div>`;
    panel.querySelector('.trial-pair').innerHTML=`<p>Total chip change across ${number(n)} attempts</p>${line(target-1)}${line(target)}`;
    slider.max=String(n);
    slider.value=String(target);
    slider.oninput=()=>{
      const x=slider.valueAsNumber;
      slider.setAttribute('aria-valuetext',number(x)+' '+name(x)+' in '+number(n));
      panel.querySelector('output').textContent=number(x)+' '+name(x)+' out of '+number(n)+'. '+
        number(x)+' \u00d7 '+number(pot)+' \u2212 '+number(n-x)+' \u00d7 '+number(cost)+' = '+
        (net(x)===0?'0 chips. Break even':result(net(x)))+'.';
    };
    slider.oninput();
  }
  count.onchange=refresh;
  refresh();
}

function startPrices(questions,findAmount=false) {
  if (!questions.length) return;
  const bluff=questions[0].risk!==undefined;
  findAmount ||= bluff;
  let index = 0, missed = [], high = 0, low = 0, wrongAmount = 0, round = 1;
  const box = $('#review'), dialog = $('dialog');
  $('#review-title').textContent = bluff?'River bluff prices':findAmount?'Call amount and price':'Practice call prices';
  function summary() {
    const total=questions.length;
    return `<div class="price-summary">
      <strong>Round ${round} &middot; ${total-missed.length} of ${total} ${findAmount?'correct on both':'within half a percentage point'}</strong>
      ${findAmount?`<p>${total-wrongAmount} correct chip amounts &middot; ${total-high-low} correct percentages</p>`:''}
      <p>${findAmount?'Percentage &middot; ':''}${low} too low &middot; ${high} too high</p>
      ${missed.length?`<button id="price-retry">Retry missed (${missed.length})</button>`:''}
    </div>`;
  }
  function ask() {
    const q = questions[index];
    box.innerHTML = `<div class="price-practice">
      <small>Question ${index+1} of ${questions.length} &middot; ${streets[q.street]} &middot; ${seats[q.seat]}</small>
      ${bluff?bluffPrompt(q):`<p>${cards(q.hole)}</p>${q.board.length?cards(q.board):''}
      ${findAmount?`<h3>Pot &middot; ${number(q.pot)} chips</h3>
        <p>${q.street?'Chips on this street':'Chips before the flop, including blinds'}</p>
        <div class="row"><span>You put in</span><b>${number(q.mine)}</b></div>
        <div class="row"><span>Opponent put in</span><b>${number(q.theirs)}</b></div>
        <p>Both amounts are in the pot. How many chips must you add to call?</p>`:
        `<h3>Call ${number(q.call)} into ${number(q.pot)} chips</h3>`}
      <p>What share of the pot do you need to break even? Assume no further bets.</p>`}
      <form id="price-form" autocomplete="off">
      ${findAmount?'<label>'+(bluff?'Chips at risk':'Chips to add')+' <input name="chips" required type="number" min="0" max="20000" step="1" inputmode="numeric"></label>':''}
      <label>${bluff?'Folds':'Equity'} (%) <input name="percent" required type="number" min="0" max="100" step="any" inputmode="decimal"></label>
      <button type="submit" class="primary">Check answer</button></form>
      <div role="status"></div></div>`;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    const form = $('#price-form'), input = form.elements.percent, amount = form.elements.chips;
    (amount || input).focus();
    form.onsubmit = e => {
      e.preventDefault();
      if (form.hidden || !form.checkValidity()) return;
      const cost = bluff?q.risk:q.call;
      const total = q.pot+cost;
      const exact = 100*cost/total;
      const near = Math.abs(input.valueAsNumber-exact) <= 0.5+1e-12;
      const rightAmount=!findAmount || amount.valueAsNumber===cost;
      if (!near || !rightAmount) missed.push(q);
      if (!rightAmount) wrongAmount++;
      if (!near) {
        if (input.valueAsNumber>exact) high++;
        else low++;
      }
      const last = index+1===questions.length;
      form.hidden = true;
      box.querySelector('[role="status"]').innerHTML = `
        ${bluff?bluffAnswer(q,rightAmount,amount.valueAsNumber):findAmount?`<p>${rightAmount?'Correct chip amount.':'You entered '+number(amount.valueAsNumber)+' chips.'}
        Subtract your chips on this street from the opponent's total.<br>
        <b>${number(q.theirs)} &minus; ${number(q.mine)} = ${number(q.call)} chips</b></p>
        <p>Pot after calling &middot; ${number(q.pot)} + ${number(q.call)} = ${number(total)}</p>`:''}
        <p>${near?'Within half a percentage point.':'Your estimate was '+(input.valueAsNumber>exact?'high.':'low.')} You entered ${number(input.valueAsNumber)}%.</p>
        <p>${bluff?'Risk divided by the pot plus risk':'Call divided by the pot after calling'}<br><b>${number(cost)} / ${number(total)} = ${priceDigits(exact)}%</b></p>
        ${bluff?'':`<p>Your original move was ${actionName(q.action)}. This checks the price only.</p>`}
        ${q.ticks===undefined?'':estimatePriceLesson(q)}
        ${trialPanel(bluff)}
        ${last?summary():''}
        <button class="primary" id="price-next">${last?'Finish':'Next question'}</button>`;
      setupTrials(box.querySelector('.price-trials'),q.pot,cost,bluff);
      if (last && missed.length) {
        $('#price-retry').onclick = () => {
          questions = missed;
          missed = [];
          index = high = low = wrongAmount = 0;
          round++;
          ask();
        };
      }
      $('#price-next').onclick = () => { if (last) dialog.close(); else { index++; ask(); } };
      if (findAmount) {
        const result=box.querySelector('[role="status"]');
        result.tabIndex=-1;
        result.focus({preventScroll:true});
        result.scrollIntoView({block:'start'});
      } else $('#price-next').focus();
    };
  }
  ask();
}

// Original teaching examples. Two pairs of private cards, then a complete board.
// No private match, solved exercise or evaluation deal supplies these questions.
function boardExamples() {
  const rows=[
    'Kc Jd Kh Qc As Ad 8h 7c 2d',
    'Ah 4h 4c 6d 2s 3h 5d Kh Qd',
    'Kh Qh 9c 9d Js Jd Ac Kd 2s',
    'As Ad Kh Kd Ac Ks 2d 2s 2h',
    '5s 3s 4s Qd As Ks Ts 9s 2d',
    'Ad 5s Kd 4d 8s 8h 8c 8d 9c',
    'Ac 4d 2d 5d Ah Ks Qs Jc Td',
    'Ah 4d Ad 5d Ac Ks Qs Jc 9d',
    'Ts Qs Tc 3s Td Th Jh 9d 5s',
    'Ah Kh Qd Qc 2h 3h 4h 5h Ks',
    'As Kc Qh Qs Ac Th 5h Jh 8h',
    'Jd 4s Qh 5c Ac Ks 8h 7c 2d'
  ];
  return rows.map(row=>{
    const cards=row.split(' ');
    return {left:cards.slice(0,2),right:cards.slice(2,4),board:cards.slice(4)};
  });
}

function startShowdowns(rows) {
  // Work on revealed cards only. Never copy a folded hand or the original result into a prompt.
  let questions=rows.filter(({h,frames})=>endingMatches(h,frames,'showdown'))
    .map(({h})=>({left:h.hole,right:h.villain,board:h.board}));
  boardQuiz(questions);
}

function quizDeal(left,right,board) {
  return `<div class="quiz-deal"><div class="quiz-board">${cards(board)}</div>
    <div class="quiz-pairs"><div>Hand A<br>${cards(left)}</div><div>Hand B<br>${cards(right)}</div></div></div>`;
}

function allInQuestions(rows) {
  const unique=new Map();
  for (const {h,frames} of rows) {
    if (allInStreet(h,frames)===null) continue;
    // Exclude the river, the original result and the order of cards within each hand.
    const board=h.board.slice(0,4);
    const key=[[...h.hole],[...h.villain],[...board]].map(part=>part.sort().join('')).join('/');
    if (!unique.has(key)) unique.set(key,[[...h.hole,...h.villain,...board].join(' '),null]);
  }
  return [...unique.values()];
}

function winningHands(pair,board,counts) {
  const groups=new Map();
  for (const [card,score] of Object.entries(counts.byCard)) {
    if (!score.wins) continue;
    const {label}=showdownScores([...board,card]).best(pair);
    groups.set(label,(groups.get(label)||0)+1);
  }
  if (!groups.size) return 'No river gives Hand A an outright win.';
  return 'Winning hands for A &middot; '+[...groups].map(([label,n])=>label+' ('+n+')').join(' &middot; ');
}

function flopPriceExamples() {
  // With 200 BB stacks, each seat has invested 20,000 minus the call price
  // before Hand B moves all-in. The same draw appears twice at different prices.
  const draw='8h 7h As Ad 9s 6c 2d';
  return [
    [draw,'A five or ten can make a straight. Compare the share from all 990 finishes with this price.',12000],
    ['Ks Qs Ac Ah Js Ts 2h','Hand A can make a straight or a flush. Even this strong draw wins slightly less than half the time.',19800],
    ['Ad Ac 8h 8s 8c Kd 2c','Hand B has three eights. The average payout for the aces exceeds the price by just over ten chips.',5000],
    ['Kd Kh Ah As 9s 9h 9d','Both hands already have a full house. Count the splits as half a win when comparing the price.',3300],
    ['2s 2h Ad Ac As Ah 2c','Four aces beat even four twos. No remaining pair of cards can save Hand A.',100],
    ['5h 4h Ah Ad 3h 2h 9s','A heart can help both hands. Two more hearts may give Hand B the higher flush.',19000],
    ['Qs Jc 9d 9c 9h Tc 8d','Hand A has a straight. Hand B has three nines and can still make a full house or four of a kind.',19500],
    ['7d 6d 7c 6s Ah 8d 9d','Both hands hold the same ranks. Only Hand A can make a flush. Every other finish splits the pot.',19900],
    ['7s 3s Kh 9s Kd 4c 4s','One split matters here. It brings the average payout to exactly the price of calling.',2000],
    [draw,'These are the opening cards again. The share stayed the same. The higher price changed the answer.',15000]
  ];
}

function riverQuiz(personal=null,prices=false,street=2) {
  // Derive every answer from the exposed cards and the call cost.
  let questions=personal ?? [
    ['7d 6d Ac Ad 8c 9h 2s Kc','Any five or ten makes a straight. Four of each rank remain.'],
    ['9h 8h As Ad 7h 6h 2d 3s','Nine hearts make a flush. Eight fives and tens make a straight. Count the five and ten of hearts only once.'],
    ['5c 4c Kh Kd As 2d 9h Qc','A three completes the ace-low straight. All four threes remain.'],
    ['3s 3d Ah Ac Ad 3c 9d 8s','Only the three of hearts turns three threes into four. A full house would lose to the higher full house.'],
    ['Ks 8s Qh Qd Qs 5s 2c 9d','Nine spades remain. The two and nine of spades pair the board and give Hand B a full house.'],
    ['Ad Kc As Kh Td 7d 2d 4s','A diamond makes a flush for Hand A. Both hands have ace and king, so every other river splits.'],
    ['8s 7s Qd Qc Jh Th 9h 2h','Any heart puts a flush on the board. Other eights and kings give Hand B a higher straight.'],
    ['2c 3d 9s 9c As Ks Qs Js','Only the ten of spades puts an ace-high straight flush on the board. Every other river favors Hand B.']
  ],missed=[],index=0,round=1;
  if (!questions.length) return;
  if (prices && !personal && street===1) questions=flopPriceExamples();
  else if (prices && !personal) {
    // Reuse the first board at another price to separate cards from cost.
    const calls=[6000,14500,4000,800,7000,19000,18000,500];
    questions=questions.map(([codes,why],i)=>[codes,why,calls[i]]);
    questions.push(['Ah Qh Kh Ks 8h 4h 7d 2c','Eight hearts and three aces win. The king of hearts is already in Hand B.',10000],
      [...questions[0].slice(0,2),8000]);
  }
  const panel=$('#review'), dialog=$('dialog');
  $('#review-title').textContent=!prices?'Count winning rivers':personal?'Practice saved all-in calls':
    street===1?'Call an all-in on the flop?':'Call an all-in on the turn?';
  function ask() {
    const [codes,why,cost]=questions[index];
    const hand=codes.split(' '), a=hand.slice(0,2), b=hand.slice(2,4), board=hand.slice(4);
    const flop=board.length===3;
    panel.innerHTML=`<div class="board-quiz count-rivers">
      <small>Question ${index+1} of ${questions.length}</small>
      ${personal?'<small>Saved all-in &middot; Hand A is yours</small>':''}
      ${quizDeal(a,b,board)}
      ${prices?`<h3>Hand B is all-in. Call ${number(cost)} into ${number(40000-cost)} chips?</h3>
      <p>Play Hand A against these exact cards. Choose the higher average return over ${flop?'990 turn and river pairs':'44 rivers'}.
      Select Equal if both moves pay the same.</p>
      <form class="quiz-buttons turn-prices" aria-label="Choose the best move for Hand A">
        <button type="submit" value="call">Call</button>
        <button type="submit" value="fold">Fold</button>
        <button type="submit" value="equal">Equal</button>
      </form>`:`<h3>How many rivers win or split?</h3>
      <p>44 cards remain. Count Hand A wins and split pots separately.</p>
      <form class="river-answer">
        <label>Hand A wins<input name="wins" type="number" required min="0" max="44" step="1" inputmode="numeric"></label>
        <label>Split pots<input name="ties" type="number" required min="0" max="44" step="1" inputmode="numeric"></label>
        <button type="submit" class="primary">Check answer</button>
      </form>`}
      <div class="river-result" role="status"></div></div>`;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop=0;
    const form=panel.querySelector(prices?'.turn-prices':'.river-answer');
    const {wins,ties}=form.elements;
    form.elements[0].focus({preventScroll:true});
    if (!prices) form.oninput=()=>{
      ties.setCustomValidity(wins.valueAsNumber+ties.valueAsNumber>44?'The total cannot exceed 44.':'');
    };
    form.onsubmit=event=>{
      event.preventDefault();
      if (!form.isConnected || form.hidden || !form.checkValidity()) return;
      const picked=event.submitter?.value;
      if (prices && !['call','fold','equal'].includes(picked)) return;
      if (!flop) return gradeResult(fromTurn(a,b,board),picked);
      form.hidden=true;
      panel.querySelector('.river-result').textContent='Counting 990 possible finishes...';
      countFlopAsync(a,b,board,()=>form.isConnected && dialog.open,counts=>gradeResult(counts,picked));
    };
    function gradeResult(counts,picked) {
      let right,reply,lesson='';
      if (prices) {
        const closing={street:flop?1:2,call:cost,finalPot:40000,fold:cost-20000};
        const {margin}=allInPrice(counts,closing);
        const key=margin>0?'call':margin<0?'fold':'equal';
        const label={call:'Call',fold:'Fold',equal:'Equal'};
        right=picked===key;
        reply='Your choice &middot; '+label[picked]+'. Answer &middot; '+label[key]+'.';
        lesson=allInPricePanel(counts,closing,true);
        if (flop && why) lesson+=`<p class="flop-note">${esc(why)}</p>`;
      } else {
        right=counts.wins===wins.valueAsNumber && counts.ties===ties.valueAsNumber;
        reply=`Your counts &middot; Wins ${wins.valueAsNumber} &middot; Splits ${ties.valueAsNumber}.`;
      }
      if (!right) missed.push(questions[index]);
      const end=index+1===questions.length;
      const answer=panel.querySelector('.river-result');
      answer.innerHTML=`<p tabindex="-1"><strong class="${right?'gain':'loss'}">${right?'Correct.':'Incorrect.'}</strong> ${reply}</p>${lesson}
        ${finishLine('Hand A',counts)}
        ${flop?'<div class="turn-examples"></div>':`<p>${why?esc(why):winningHands(a,board,counts)}</p>${riverMenu(counts,true)}`}
        ${end?`<div class="price-summary"><b>Round ${round} &middot; ${questions.length-missed.length} of ${questions.length} correct</b>
          ${missed.length?'<div><button id="count-retry">Retry missed ('+missed.length+')</button></div>':''}</div>`:''}
        <button id="count-next" class="primary">${end?'Finish':'Next question'}</button>`;
      form.remove();
      panel.querySelector('h3').remove();
      panel.querySelector('.count-rivers>p').remove();
      if (flop) quizTurns(answer.querySelector('.turn-examples'),counts,a,b,board);
      else chooseRiver(answer,counts,a,b,board,null,true);
      if (end && missed.length) $('#count-retry').onclick=()=>{
        questions=missed; missed=[]; index=0; round++; ask();
      };
      $('#count-next').onclick=()=>{ if (end) dialog.close(); else {index++;ask();} };
      answer.firstElementChild.focus({preventScroll:true});
      dialog.scrollTop=0;
    }
  }
  ask();
}

function quizTurns(box,counts,a,b,board) {
  // Each possible turn has 44 rivers. No selection marks the actual turn.
  const suits={c:'clubs',d:'diamonds',h:'hearts',s:'spades'};
  box.innerHTML=`${turnMenu(counts,null)}<label>Explore a turn<select><option value="">Choose a card</option>
    ${Object.keys(counts.byCard).map(card=>`<option value="${card}">${card[0]==='T'?'10':card[0]} of ${suits[card[1]]}</option>`).join('')}</select></label>
    <div class="turn-outcomes"></div>`;
  const target=box.querySelector('.turn-outcomes');
  setupTurnMenu(box,box.querySelector('select'),turn=>{
    if (!Object.hasOwn(counts.byCard,turn)) return target.replaceChildren();
    const example=[...board,turn], next=fromTurn(a,b,example);
    target.innerHTML=cards(example)+finishLine('Hand A on this turn',next)+riverMenu(next,true);
    chooseRiver(target,next,a,b,example,null,true);
  });
}

function boardQuiz(questions) {
  if (!questions.length) return;
  for (let i=questions.length-1;i>0;i--) {
    const j=Math.floor(Math.random()*(i+1));
    [questions[i],questions[j]]=[questions[j],questions[i]];
  }
  const panel=$('#review'), dialog=$('dialog');
  $('#review-title').textContent='Read the board';
  let index=0, missed=[], round=1;
  function ask() {
    const q=questions[index];
    const [a,b]=Math.random()<.5?[q.left,q.right]:[q.right,q.left];
    const result=compareShowdown(a,b,q.board);
    panel.innerHTML=`<div class="board-quiz">
      <small>Question ${index+1} of ${questions.length}</small>
      ${quizDeal(a,b,q.board)}
      <h3>Who wins at showdown?</h3>
      <div class="quiz-buttons"><button data-win="1">Hand A</button>
      <button data-win="0">Split pot</button><button data-win="-1">Hand B</button></div>
      <div role="status"></div></div>`;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop=0;
    const buttons=panel.querySelector('.quiz-buttons');
    buttons.querySelector('button').focus({preventScroll:true});
    buttons.onclick=e=>{
      const button=e.target.closest('button[data-win]');
      if (!button || !buttons.isConnected) return;
      const right=+button.dataset.win===result.sign;
      if (!right) missed.push(q);
      const last=index+1===questions.length;
      buttons.remove();
      const deal=panel.querySelector('.quiz-deal');
      const recap=document.createElement('details');
      recap.innerHTML='<summary>Show original cards</summary>';
      panel.querySelector('.board-quiz h3').replaceWith(recap);
      recap.append(deal);
      const answer=panel.querySelector('[role="status"]');
      answer.innerHTML=`<p tabindex="-1">${right?'Correct.':'Incorrect.'} You chose ${button.textContent}.</p>
        ${bestFiveDetails(result,q.board,'at showdown',true)}
        ${last?`<div class="price-summary"><strong>Round ${round} &middot; ${questions.length-missed.length} of ${questions.length} correct</strong>
          ${missed.length?`<div><button id="quiz-retry">Retry missed (${missed.length})</button></div>`:''}</div>`:''}
        <button id="quiz-next" class="primary">${last?'Finish':'Next question'}</button>`;
      if (last && missed.length) $('#quiz-retry').onclick=()=>{
        questions=missed;
        missed=[];
        index=0;
        round++;
        ask();
      };
      $('#quiz-next').onclick=()=>{ if (last) dialog.close(); else { index++; ask(); } };
      answer.firstElementChild.focus({preventScroll:true});
      dialog.scrollTop=0;
    };
  }
  ask();
}

function endedByFold(h) {
  return (Array.isArray(h.history) && h.history.some(move=>move?.token==='fold')) ||
    h.review?.some(item=>item.action==='fold');
}

// In heads-up play the call amount is the last increase, except before
// the opening preflop action. A short all-in cannot reopen the betting.
function replayBounds(frame) {
  const {actor,stacks,bets,call,pot,street}=frame;
  const high=bets[actor]+stacks[actor];
  const low=Math.min(high,bets[1-actor]+Math.max(100,call));
  return {seat:actor,stacks,bets,call_add:call,pot,street,
    min_to:stacks[1-actor]?low:null,max_to:stacks[1-actor]?high:null};
}

function replayPlan(frame,choice) {
  const h=replayBounds(frame);
  const {seat,stacks,pot,call_add:call}=h;
  if (choice==='fold' && call) return {token:'fold',added:0,left:stacks[seat],returned:call,pot:pot-call};
  if (choice===(call?'call':'check')) return {token:choice,added:call,left:stacks[seat]-call,
    returned:0,pot:pot+call};
  const wager=wagerChips(h,choice);
  if (!wager) return null;
  const kind=choice===h.max_to?'allin':call || !h.street?'raise':'bet';
  return {token:kind+':'+choice,added:wager.added,left:wager.left,returned:0,
    pot:pot+wager.added,reply:wager.reply,called:wager.called};
}

function setupReplayPlan(box,frame,recorded) {
  const h=replayBounds(frame), lo=h.min_to, hi=h.max_to;
  const verb=!h.street || h.call_add?'Raise':'Bet';
  const options=h.call_add?[['call','Call '+number(h.call_add)],['fold','Fold']]:[['check','Check']];
  if (lo!=null) {
    if (lo<hi) options.push([lo,verb+' to '+number(lo)+' (min)']);
    for (const {label,total} of fractionTotals(h)) {
      if (total>lo && total<hi) options.push([total,label+' pot to '+number(total)]);
    }
    options.push([hi,'All-in to '+number(hi)]);
    if (lo<hi) options.push(['custom','Custom amount']);
  }
  box.innerHTML=`<summary>Try a different move</summary>
    <label>Example move<select>${options.map(([key,text])=>`<option value="${key}">${text}</option>`).join('')}</select></label>
    ${lo!=null && lo<hi?`<label class="plan-custom" hidden>${verb} to a street total
       <input type="number" step="1" min="${lo}" max="${hi}" value="${lo}" inputmode="numeric" required></label>`:''}
    <div class="plan-values" role="status"></div>
    <button type="button" class="plan-reveal">Show recorded move</button>
    <p class="plan-recorded" role="status"></p>
    <p>Next move follows the recording. These examples do not change the hand.</p>`;
  const select=box.querySelector('select'), field=box.querySelector('input');
  const panel=box.querySelector('.plan-values');
  function update() {
    const custom=select.value==='custom';
    if (field) field.parentElement.hidden=!custom;
    const key=custom?field.valueAsNumber:/^\d+$/.test(select.value)?Number(select.value):select.value;
    const plan=replayPlan(frame,key);
    if (field) field.setAttribute('aria-invalid',String(custom && !plan));
    if (!plan) {
      panel.textContent='Enter a whole chip amount from '+number(lo)+' to '+number(hi)+'.';
      return;
    }
    const row=(label,value)=>`<div class="row"><span>${label}</span><b>${number(value)}</b></div>`;
    const allin=key===hi;
    panel.innerHTML=row('You add',plan.added)+row('Stack before payout',plan.left)+
      (plan.returned?row('Returned to opponent',plan.returned):'')+
      row(plan.returned?'Matched pot':plan.reply?'Pot after wager':'Pot',plan.pot)+
      (plan.reply?row('Opponent call',plan.reply)+row('Pot if called',plan.called)+
        row('Your stack if they fold',plan.left+plan.pot):'')+
      (allin?'<p>This puts you all-in.</p>':'');
  }
  select.onchange=update;
  if (field) field.oninput=update;
  box.querySelector('.plan-reveal').onclick=e=>{
    const move=recorded();
    const label=actionName(move.token)+(move.token==='call'?' '+number(move.add):'');
    const line=box.querySelector('.plan-recorded');
    line.innerHTML='Recorded move &middot; <b>'+label+'</b>';
    line.tabIndex=-1;
    line.focus({preventScroll:true});
    e.currentTarget.hidden=true;
  };
  update();
}

// Derive the matched pot and uncalled chips from the final betting frame.
// An all-in replay can add board-only frames. Never use those for accounting.
function savedSettlement(h,frames) {
  const frame=frames.at(-1);
  if (!frame || h.over!==true) return null;
  const folded=h.history.at(-1).token==='fold';
  const pot=folded?frame.pot-frame.call:frame.pot+frame.call;
  const returned=folded?frame.call:0;
  const recipient=folded?1-frame.actor:null;
  const sign=folded?(frame.actor===h.seat?-1:1):
    endedByFold(h)?null:compareShowdown(h.hole,h.villain,h.board)?.sign;
  const profit=sign==null?null:sign*pot/2;
  const conflict=h.pot!=null && h.pot!==pot || profit!=null && h.profit!==profit;
  const stale=h.returned!=null && h.returned!==returned ||
    h.returned_to!=null && h.returned_to!==recipient;
  return {seat:h.seat,pot,returned,returned_to:recipient,profit,conflict,stale};
}

function recordCheck(result) {
  if (!result) return 'incomplete';
  if (result.conflict || result.stale) return 'mismatch';
  return result.profit==null?'incomplete':'checked';
}

function savedSettlementNote(result) {
  if (!result) return '';
  let notice='';
  if (result.conflict) {
    notice=`The saved totals disagree with the replay. The matched pot was ${number(result.pot)} chips.`;
    if (result.profit!=null) notice+=` The replay gives ${signed(result.profit)} chips.`;
  } else if (result.stale) {
    notice='The saved return disagrees with the moves. This view uses the moves.';
  }
  if (result.profit==null) notice+=' Missing showdown cards prevent a result check.';
  return returnedChips(result)+(notice?`<p role="status" class="settlement-note">${notice} The saved hand is unchanged.</p>`:'');
}

function startReplay(rows,origin=null) {
  let index=0, step=origin?.step??rows[0].startStep??rows[0].matches?.[0]??0;
  const box = $('#review'), dialog = $('dialog');
  $('#review-title').textContent = 'Hand replay';
  const player = (h,seat) => seat===h.seat?'You':'Opponent';

  function draw(focus) {
    const h = rows[index].h, frames = [...rows[index].frames];
    const last = h.history.at(-1);
    // A call against an all-in can run out several streets without another action.
    if (last.token==='call' && last.street<3) {
      for (let street=last.street+1; street<=3; street++) {
        frames.push({street,actor:null,board:h.board.slice(0,street+2),
          stacks:[0,0],bets:[0,0],pot:40000,call:0});
      }
    }
    const s = frames[step], done = !s;
    const previous = h.history[step-1];
    const showCards = done && !endedByFold(h) && h.villain?.length===2;
    const seatLine = seat => `<div class="replay-seat ${s?.actor===seat?'acting':''}">
      <span>${player(h,seat)} &middot; ${seats[seat]}</span>
      ${cards(seat===h.seat?h.hole:showCards?h.villain:[null,null])}
      ${s?`<span>${number(s.stacks[seat])} left<br>Bet ${number(s.bets[seat])}</span>`:''}</div>`;
    const settlement=done?savedSettlement(h,rows[index].frames):null;
    const pot = done ? settlement.pot : s.pot;
    const decision = done ? `<strong class="${tone(h.profit)}">${settlement.conflict || settlement.profit==null?'Saved result':'Your result'} &middot; ${signed(h.profit)} chips</strong>${savedSettlementNote(settlement)}` :
      s.actor===null ? 'Both players are all-in.' :
      `<strong>${s.actor===h.seat?'Your turn':'Opponent to act'}</strong> &middot; ${s.call?'Call '+number(s.call):'Can check'}`;
    const prevText = previous ? `${player(h,previous.seat)} &middot; ${actionName(previous.token)}${previous.token==='call'?' '+number(previous.add):''}` :
      step===0?'Blinds posted &middot; 50 / 100':'Next board card';
    const more = index+1<rows.length;
    const matches = rows[index].matches;
    const nextMatch = matches?.find(i=>i>step);
    const currentMatch = matches?.indexOf(step) ?? -1;
    const paired=rows[index].pairedWagers===true;
    const replies=rows[index].replyStudy===true;
    const raised=rows[index].afterRaise===true;
    const previousMatch=paired || replies?matches.findLast(i=>i<step):null;
    const price=replies && currentMatch>=0?replyPrice(s):'';
    function matchLabel(at,direction) {
      const first=at===matches[0];
      if (raised) return first?'Your decision':'Opponent reply';
      if (paired) return first?(direction?'First wager':'First large wager'):'Second wager';
      return direction?direction+' match':`Match ${currentMatch+1} of ${matches.length}`;
    }
    const marker=currentMatch<0?'':matchLabel(step);
    const since=paired && currentMatch===1?
      `<p>Paid since the first wager &middot; ${number(rows[index].between)} chips</p>`:'';
    box.innerHTML = `<div class="hand-replay" tabindex="-1">
      <small>Hand ${index+1} of ${rows.length} &middot; ${done?'Result':streets[s.street]}
        ${marker?`&middot; ${marker}`:''}</small>
      <div class="replay-felt">${seatLine(1-h.seat)}
        <div class="replay-board"><b>${done?'Matched pot':'Pot'} &middot; ${number(pot)}</b>
        ${cards(done?h.board:s.board)}</div>${seatLine(h.seat)}</div>
      <div class="replay-status" role="status"><p>${prevText}</p>${decision}${since}${price}</div>
      <div class="replay-nav">
        <button data-step="prev" ${step?'':'disabled'}>Back</button>
        <button data-step="next" class="primary">${done?(origin?'Return to review':more?'Next hand':'Finish'):s.actor!==null?'Next move':step===frames.length-1?'Show result':'Deal card'}</button>
      </div><div class="replay-nav secondary">
        <button data-step="restart">Restart</button>
        ${previousMatch!=null?`<button data-step="previous-match">${matchLabel(previousMatch,'Previous')}</button>`:''}
        ${nextMatch!=null?`<button data-step="match">${matchLabel(nextMatch,'Next')}</button>`:''}
        ${origin?(!done?'<button data-step="return">Return to review</button>':''):
          done?'<button data-step="review">Full review</button>':more?'<button data-step="skip">Skip hand</button>':''}
      </div>
      ${done && paired?wagerComparison(rows[index]):''}
      ${done && raised?raiseResult(rows[index]):''}
      ${s?.actor===h.seat?'<details class="replay-plan"></details>':''}
      ${s?nextCardPanel(h.hole,s.board):''}</div>`;
    const panel = box.querySelector('.hand-replay');
    const plan=panel.querySelector('.replay-plan');
    if (plan) setupReplayPlan(plan,s,()=>h.history[step]);
    const advance = () => { index++; step=rows[index].matches?.[0] || 0; draw('next'); };
    function move(dir) {
      if (dir==='prev' && step>0) { step--; draw(step?'prev':'next'); }
      if (dir==='next') {
        if (!done) { step++; draw('next'); }
        else if (origin) origin.restore();
        else if (more) advance();
        else dialog.close();
      }
      if (dir==='restart') { step=0; draw('next'); }
      if (dir==='previous-match' && previousMatch!=null) { step=previousMatch; draw('next'); }
      if (dir==='match' && nextMatch!=null) { step=nextMatch; draw('next'); }
      if (dir==='skip' && more) advance();
      if (dir==='review' && done) showReview(h);
      if (dir==='return' && origin) origin.restore();
    }
    panel.onclick = e => move(e.target.closest('button')?.dataset.step);
    panel.onkeydown = e => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.repeat || e.target.matches('input,select') || e.target.closest('.next-card-study')) return;
      if (e.key==='ArrowLeft' || (e.key==='ArrowRight' && !done)) {
        e.preventDefault();
        move(e.key==='ArrowLeft'?'prev':'next');
      }
    };
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop=0;
    panel.querySelector(`[data-step="${focus}"]`).focus({preventScroll:true});
  }
  draw('next');
}

// Choose the first qualifying price from public information, then check
// the final result. A later match never replaces an earlier qualifying one.
function firstWagers(rows,limit) {
  const priced=[];
  for (const row of rows) {
    const {h,frames,matches}=row;
    const step=frames.findIndex(f=>f.street>0 && f.actor===h.seat && f.call>0 && f.pot+f.call>=limit);
    if (step<0 || (matches && !matches.includes(step))) continue;
    const end=h.history.at(-1);
    const ending=end.token==='fold'?(end.seat===h.seat?'mine':'opponent'):'showdown';
    if (!endingMatches(h,frames,ending)) continue;
    priced.push(pricedReply(row,step));
  }
  return priced;
}

function pricedReply(row,step) {
  const {h,frames}=row;
  const {street,call,pot,stacks}=frames[step], token=h.history[step].token;
  const reply=token==='call'?'Call':token==='fold'?'Fold':'Raise';
  const fold=stacks[h.seat]-20000;
  return {...row,matches:[step],street,call,after:pot+call,reply,
    net:h.profit,fold,change:h.profit-fold};
}

// The filters select the first decision only. Follow the same hand to the
// very next price, including a re-raise on the same street.
function secondWagers(entries) {
  const rows=[];
  for (const entry of entries) {
    const {frames,h,matches}=entry;
    const i=frames.findIndex((f,j)=>j>matches[0] && f.actor===h.seat && f.call>0);
    if (i<0) continue;
    const next=pricedReply(entry,i);
    rows.push({...next,firstStep:matches[0],firstStreet:entry.street,between:entry.fold-next.fold});
  }
  return rows;
}

// Keep practice questions at the second price only. Replays can visit both.
function wagerReplay(row,startSecond=false) {
  const matches=[row.firstStep,row.matches[0]];
  return {...row,matches,pairedWagers:true,startStep:matches[startSecond?1:0]};
}

function wagerComparison(row) {
  const decisions=row.matches.map(step=>pricedReply(row,step));
  const line=(label,read)=>`<tr><th scope="row">${label}</th>${decisions.map(d=>`<td>${read(d)}</td>`).join('')}</tr>`;
  const [first,second]=decisions;
  return `<section class="wager-comparison">
    <table><caption>Two decisions in chips</caption>
      <thead><tr><th scope="col">Wager</th><th scope="col">First</th><th scope="col">Second</th></tr></thead>
      <tbody>
        ${line('Street',d=>streets[d.street])}
        ${line('To call',d=>number(d.call))}
        ${line('Pot if called',d=>number(d.after))}
        ${line('Share needed',d=>priceDigits(100*d.call/d.after)+'%')}
        ${line('Your move',d=>d.reply)}
        ${line('If you folded',d=>signed(d.fold))}
        ${line('Actual vs fold',d=>`<strong class="${tone(d.change)}">${signed(d.change)}</strong>`)}
      </tbody>
    </table>
    <p>You paid <strong>${number(row.between)} chips</strong> from the first response up to the second decision.</p>
    <p>Compared with folding first, the difference was
    <strong>${signed(second.change)} &minus; ${number(row.between)} = ${signed(first.change)} chips</strong>.</p>
    <p>The call prices assume no more bets. The actual result includes all later moves and cards.
    One result cannot tell you which move was best.</p>
  </section>`;
}

function wagerTiming(rows,timing) {
  if (timing==='all') return rows;
  if (timing==='same') return rows.filter(r=>r.street===r.firstStreet);
  if (timing==='later') return rows.filter(r=>r.street>r.firstStreet);
  return [];
}

function selectedSecondWagers(panel) {
  const rows=firstWagers(reviewRows(saved.hands,reviewFilters),firstPriceLimit(reviewFilters));
  return wagerTiming(secondWagers(rows),panel.querySelector('.wager-timing').value);
}

function secondWagerSummary(entries) {
  const rows=secondWagers(entries);
  if (!rows.length) return '';
  const option=(key,text)=>{
    const n=wagerTiming(rows,key).length;
    return `<option value="${key}" ${n?'':'disabled'}>${text} (${n})</option>`;
  };
  return `<details class="second-wagers"><summary>Facing another wager (${rows.length})</summary>
    <p>You faced another bet or raise after the first large wager.
    The hand filters select the first decision. Here we show the next one, once per hand.</p>
    <label>When did you face it?
      <select class="wager-timing">
        ${option('all','Any street')}${option('same','Same street')}${option('later','Later street')}
      </select>
    </label>
    <div class="wager-subset">${secondWagerResults(rows)}</div>
  </details>`;
}

function secondWagerResults(rows) {
  if (!rows.length) return '<p>No matching decisions.</p>';
  const total=key=>rows.reduce((n,row)=>n+row[key],0);
  const count=reply=>rows.filter(r=>r.reply===reply).length;
  return `<p>Fold ${count('Fold')} &middot; Call ${count('Call')} &middot; Raise ${count('Raise')}</p>
    <div class="row"><span>Paid since the first wager</span><strong>${number(total('between')/100)} BB</strong></div>
    <div class="row"><span>Result if you folded here</span><strong>${signed(total('fold')/100)} BB</strong></div>
    <div class="row"><span>Actual hand results</span><strong>${signed(total('net')/100)} BB</strong></div>
    <div class="row"><span>Difference from folding here</span><strong>${signed(total('change')/100)} BB</strong></div>
    <p>The first amount includes your first response and any bets before the next decision.
    The difference includes later actions and cards.</p>
    <button type="button" data-do="second-prices">Find the next call amount and price</button>
    <button type="button" data-do="wager-pairs">Replay both decisions</button>
    <p>Or choose one hand to start at its second decision.</p>
    ${rows.map(r=>`<button type="button" data-second-replay="${r.index}">
      <span>Hand ${r.index+1} &middot; ${streets[r.firstStreet]} &rarr; ${streets[r.street]}</span>
      <span>${number(r.call/100)} BB to call</span><span>Replay &rsaquo;</span>
    </button>`).join('')}`;
}

function firstPriceLimit(filters) {
  return Number(filters.afterCall)*100 || 2000;
}

// If a player lost, every chip they added was matched. Split the first
// payment into the call price and the extra raise. Later payments are separate.
function lossPayments(entries) {
  const losses=[];
  for (const entry of entries) {
    if (entry.change>=0 || entry.net>=0) continue;
    const {h,matches,call,change}=entry;
    const payments=[];
    for (let i=matches[0];i<h.history.length;i++) {
      const {seat,street,add,token}=h.history[i];
      if (seat===h.seat && add>0) payments.push({step:i,street,add,token});
    }
    if (!payments.length || payments[0].step!==matches[0] || payments[0].add<call) continue;
    const raise=payments[0].add-call;
    const later=payments.slice(1).reduce((n,p)=>n+p.add,0);
    if (call+raise+later!==-change) continue;
    losses.push({entry,payments,call,raise,later,total:-change});
  }
  return losses.sort((a,b)=>b.total-a.total);
}

function continuationTotals(entries) {
  return ['Call','Raise'].map(reply=>{
    const rows=entries.filter(r=>r.reply===reply);
    const gains=rows.reduce((n,r)=>n+Math.max(0,r.change),0);
    const losses=rows.reduce((n,r)=>n+Math.min(0,r.change),0);
    return {reply,count:rows.length,gains,losses,net:gains+losses};
  });
}

function continuationSummary(entries) {
  const groups=continuationTotals(entries);
  const count=groups[0].count+groups[1].count;
  if (!count) return '';
  const amount=(title,key)=>`<tr><th scope="row">${title}</th>${groups.map(g=>
    `<td class="${tone(g[key])}">${g.count?signed(g[key]/100):'&mdash;'}</td>`).join('')}</tr>`;
  return `<details class="continuations"><summary>Gains and losses after continuing (${count})</summary>
    <p>Each amount compares the final result with folding at the first large wager.
    A split pot returns chips that folding would have lost.</p>
    <table><caption>Difference from folding in BB</caption>
      <thead><tr><th scope="col">First reply</th><th scope="col">Call</th><th scope="col">Raise</th></tr></thead>
      <tbody><tr><th scope="row">Hands</th>${groups.map(g=>`<td>${g.count}</td>`).join('')}</tr>
        ${amount('Gains','gains')}${amount('Losses','losses')}${amount('Net','net')}
      </tbody>
    </table>
    <p>${entries.length===count?'':`You folded at the first wager in ${entries.length-count} of ${entries.length} hands.`}
    The hands can differ. These totals cannot tell you whether calling or raising was better.</p>
    ${groups.filter(g=>g.count).map(g=>`<button type="button" data-continuation="${g.reply}">
      Replay ${g.reply==='Call'?'calls':'raises'} (${g.count})</button>`).join('')}
  </details>`;
}

// Every entry has passed firstWagers and endingMatches. Use only the move
// immediately after the raise. A later bet is a separate decision.
function afterRaise(entries) {
  const groups=['fold','call','raise'].map(reply=>({reply,rows:[],change:0}));
  for (const entry of entries) {
    if (entry.reply!=='Raise') continue;
    const {h,matches,frames,street,change}=entry;
    const start=matches[0], index=start+1;
    const next=frames[index], move=h.history[index];
    if (!next || !move || next.street!==street || next.actor===h.seat || next.call<=0) continue;
    const reply=move.token==='call' || move.token==='fold'?move.token:'raise';
    const group=groups.find(g=>g.reply===reply);
    group.rows.push({...entry,matches:[start,index],replyStudy:true,afterRaise:true});
    group.change+=change;
  }
  return groups;
}

// Separate the matched share of each payment from chips returned uncalled.
// At the outcome, both seats have paid exactly half of the matched pot.
function raiseLedger(entry) {
  const {h,matches,fold,call,change,net}=entry;
  const first=matches[0];
  const {pot}=entry.frames[first];
  const added=h.history[first].add;
  const immediate=h.history[first+1].token==='fold';
  const returned=immediate?added-call:0;
  const paid=h.pot/2+fold;
  const later=paid-(added-returned);
  const received=h.pot/2+net;
  if (added<=call || later<0 || received-paid!==change ||
      (immediate && (change!==pot || later!==0))) return null;
  return {pot,added,returned,later,paid,received,change};
}

function raiseResult(entry) {
  const ledger=raiseLedger(entry);
  if (!ledger) return '';
  const {pot,added,returned,later,paid,received,change}=ledger;
  const line=(label,value)=>`<tr><th scope="row">${label}</th><td>${number(value)}</td></tr>`;
  return `<section class="wager-comparison raise-result">
    <table><caption>Your raise compared with folding</caption>
      <thead><tr><th scope="col">From your decision</th><th scope="col">Chips</th></tr></thead>
      <tbody>
        ${line('Pot before raising',pot)}
        ${line('You added',added)}
        ${line('Returned from this raise',returned)}
        ${line('Matched later',later)}
        ${line('You paid in total',paid)}
        ${line('Your share of the final pot',received)}
      </tbody>
    </table>
    <p>Compared with folding, you got
      <strong class="${tone(change)}">${number(received)} &minus; ${number(paid)} = ${signed(change)} chips</strong>.</p>
    <p>${returned?'Your opponent folded. The unmatched chips came back to you. Your gain equals the pot before your raise.':
      'The final pot excludes any chips returned after later bets.'}
      You already paid ${number(-entry.fold)} chips before this decision. Those chips cancel in the comparison.</p>
  </section>`;
}

function afterRaiseSummary(entries) {
  const groups=afterRaise(entries);
  const count=groups.reduce((n,g)=>n+g.rows.length,0);
  if (!count) return '';
  const label={fold:'Fold',call:'Call',raise:'Re-raise'};
  const net=groups.reduce((n,g)=>n+g.change,0);
  const amount=n=>`<strong class="${tone(n)}">${signed(n/100)} BB</strong>`;
  return `<details class="after-raise"><summary>After you raised (${count})</summary>
    <p>When you raised at the first large wager, how did the opponent respond?
    Each amount compares your final result with folding instead of raising.</p>
    <div class="row"><span>All raises</span>${amount(net)}</div>
    ${groups.filter(g=>g.rows.length).map(g=>`<button type="button" data-after-raise="${g.reply}">
      <span>${label[g.reply]} &middot; ${g.rows.length} of ${count}</span>
      ${amount(g.change)}<span>Replay &rsaquo;</span>
    </button>`).join('')}
    <p>An immediate fold wins the pot you faced. Calls and re-raises include all later play.
    Choose a reply to replay both moves.</p>
  </details>`;
}

function lossSummary(entries) {
  const losses=lossPayments(entries);
  if (!losses.length) return '';
  const bb=n=>number(n/100)+' BB';
  const line=(key,label)=>`<div class="loss-line"><span>${label}</span>
    <strong>${bb(losses.reduce((sum,r)=>sum+r[key],0))}</strong></div>`;
  return `<details class="loss-payments"><summary>Where losses grew (${losses.length})</summary>
    <p>Only hands where you lost more than folding at the first large wager.
    These amounts exclude chips you already paid.</p>
    ${line('call','First call price')}${line('raise','Raised above that price')}
    ${line('later','Paid later')}${line('total','Extra loss')}
    <p>Open a hand to replay any payment. A loss alone cannot show whether a move was wrong.</p>
    ${losses.map(({entry,payments,total})=>`<details>
      <summary>Hand ${entry.index+1} &middot; ${bb(total)} extra</summary>
      <p>Already paid ${bb(-entry.fold)}. Final loss ${bb(-entry.net)}.</p>
      ${payments.map(p=>`<button type="button" data-loss-hand="${entry.index}" data-payment="${p.step}">
        <span>${streets[p.street]} &middot; ${actionName(p.token)}${p.token==='call'?' '+number(p.add):''}</span>
        <span>Added ${bb(p.add)}</span><span>Replay &rsaquo;</span></button>`).join('')}
    </details>`).join('')}
  </details>`;
}

function firstWagerSummary(rows,limit) {
  const entries=firstWagers(rows,limit);
  if (!entries.length) return '';
  const sum=(items,field)=>items.reduce((total,item)=>total+item[field],0);
  const amount=n=>`<b class="${tone(n)}">${signed(n/100)} BB</b>`;
  const line=(label,n)=>`<div class="row"><span>${label}</span>${amount(n)}</div>`;
  const group=street=>{
    const matches=entries.filter(e=>e.street===street);
    if (!matches.length) return '';
    return `<details data-first-street="${street}">
      <summary>${streets[street]} (${matches.length}) &middot; ${signed(sum(matches,'change')/100)} BB</summary>
      ${matches.map(e=>`<button type="button" data-first-replay="${e.index}">
        <span>Hand ${e.index+1} &middot; ${e.reply==='Call'?'Called':e.reply==='Fold'?'Folded to':'Raised facing'} ${number(e.call/100)} BB</span>
        <span>${number(e.after/100)} BB if called</span>${amount(e.change)}</button>`).join('')}
      </details>`;
  };
  return `<details class="first-wagers">
    <summary>First large wager faced (${entries.length})</summary>
    <p>Starting on the flop, find the first wager that would bring the pot to ${limit/100} BB or more if called.
    We count it only if it matches your filters. Set the minimum with <b>Pot if called</b>.</p>
    ${line('Hand results',sum(entries,'net'))}
    ${line('If you folded then',sum(entries,'fold'))}
    ${line('Difference',sum(entries,'change'))}
    <p>Folding loses the chips you already paid. The difference includes every later move and card.
    It cannot grade a single decision.</p>
    <button type="button" data-first-replay="all">Replay these decisions</button>
    <button type="button" data-do="first-prices">Practice these prices (${entries.length})</button>
    ${continuationSummary(entries)}
    ${afterRaiseSummary(entries)}
    ${lossSummary(entries)}
    ${secondWagerSummary(entries)}
    <p>Each group shows the difference from folding. Choose one hand to replay it.</p>
    ${[1,2,3].map(group).join('')}
  </details>`;
}

const recentPageSize=10;

function handPager(count,place) {
  if (count<=recentPageSize) return '';
  const options=Array.from({length:Math.ceil(count/recentPageSize)},(_,i)=>{
    const start=i*recentPageSize;
    return `<option value="${start}">${start+1}&ndash;${Math.min(start+recentPageSize,count)} of ${count}</option>`;
  });
  return `<div class="hand-pager" data-place="${place}" role="group" aria-label="Saved hands, ${place}">
    <button type="button" data-page-step="-1" disabled>Previous</button>
    <select aria-label="Show saved hands, ${place}">${options.join('')}<option value="all">All ${count}</option></select>
    <button type="button" data-page-step="1">Next</button></div>`;
}

// Page only the displayed records. Replays, totals and quizzes still use
// every matching hand, including hands outside the current page.
function setHandPage(control) {
  const recent=control.closest('#recent-hands');
  const records=recent.querySelectorAll('[data-review]');
  const value=control.closest('.hand-pager').querySelector('select').value;
  const all=value==='all';
  const start=all?0:Number(value)+Number(control.dataset.pageStep || 0)*recentPageSize;
  if (!Number.isSafeInteger(start) || start<0 || start>=records.length) return;
  records.forEach((button,i)=>button.hidden=!all && (i<start || i>=start+recentPageSize));
  const first=recent.querySelector('.hand-pager');
  recent.querySelectorAll('.hand-pager').forEach(bar=>{
    bar.querySelector('select').value=all?'all':String(start);
    bar.querySelector('[data-page-step="-1"]').disabled=all || start===0;
    bar.querySelector('[data-page-step="1"]').disabled=all || start+recentPageSize>=records.length;
  });
  const next=control.disabled || control.tagName==='SELECT'?'select':`[data-page-step="${control.dataset.pageStep}"]`;
  first.querySelector(next).focus({preventScroll:true});
  if (control.closest('.hand-pager')!==first || first.getBoundingClientRect().top<0)
    first.scrollIntoView({block:'start'});
}

// Group by chips matched at the end, including splits and excluding refunds.
// Keep complete rows to replay the same filtered decisions in the displayed order.
function resultBands(rows) {
  const group=()=>({wins:[],losses:[],splits:[],net:0,gains:0,lost:0});
  const small=group(),large=group();
  const checks=rows.map(row=>{
    const {h,frames}=row;
    const result=savedSettlement(h,frames);
    const status=recordCheck(result);
    if (status==='checked') {
      const band=result.pot>=2000?large:small;
      const value=result.profit;
      band[value>0?'wins':value<0?'losses':'splits'].push(row);
      band.net+=value;
      band.gains+=Math.max(0,value);
      band.lost+=Math.min(0,value);
    }
    return status;
  });
  return {checks,small,large};
}

// Show the effect of leaving out one whole hand. If several tie for
// the same result, the replay can visit each one but we subtract it once.
function potExtremes({small,large}) {
  const out=[];
  const net=small.net+large.net;
  for (const outcome of ['wins','losses']) {
    const rows=[...small[outcome],...large[outcome]];
    if (!rows.length) continue;
    const value=rows.reduce((v,r)=>Math.abs(r.h.profit)>Math.abs(v)?r.h.profit:v,0);
    out.push({outcome,value,rest:net-value,rows:rows.filter(r=>r.h.profit===value)});
  }
  return out;
}

function potInfluence(bands,n) {
  if (n<2) return '';
  const extremes=potExtremes(bands);
  if (!extremes.length) return '';
  const net=bands.small.net+bands.large.net;
  const bb=value=>signed(value/100)+' BB';
  const line=({outcome,value,rest,rows})=>`<button type="button" data-pot-extreme="${outcome}">
    <span>Largest ${outcome==='wins'?'win':'loss'} &middot; ${bb(value)}</span>
    <span>Without one &middot; <b class="${tone(rest)}">${bb(rest)}</b></span>
    <span>Replay ${rows.length>1?rows.length+' matches':'hand'} &rsaquo;</span>
  </button>`;
  const flips=extremes.some(g=>net*g.rest<0);
  const zero=extremes.some(g=>!g.rest);
  const note=net===0?'Your selected hands broke even.':flips?'Omitting one hand can reverse the result.':
    zero?'Without one hand, the rest can break even.':'The result stays on the same side of zero without any one hand.';
  return `<details class="pot-impact"><summary>What if you leave out one hand?</summary>
    <p>All checked hands &middot; ${bb(net)}. Each example leaves ${n-1} of ${n} hands.</p>
    ${extremes.map(line).join('')}
    <p>${note} Each example removes one result from the total only. Your saved hands stay unchanged.</p>
  </details>`;
}

function potResultSummary({small,large}) {
  const groups=[small,large];
  const count=g=>g.wins.length+g.losses.length+g.splits.length;
  const n=count(small)+count(large);
  if (!n) return '';
  const bb=v=>`<b class="${tone(v)}">${signed(v/100)}</b>`;
  const line=(label,read)=>`<tr><th scope="row">${label}</th>${groups.map((g,i)=>
    `<td>${count(g)?read(g,i):'&mdash;'}</td>`).join('')}</tr>`;
  const replay=(title,key)=>line(title,(g,i)=>{
    const total=g[key].length;
    const label=i?'20 BB or more':'under 20 BB';
    return total?`<button type="button" data-pot-group="${i?'large':'small'}" data-outcome="${key}"
      aria-label="Replay ${key} for ${label}, ${total}">${total} &rsaquo;</button>`:'0';
  });
  const wins=small.wins.length+large.wins.length;
  return `<details class="pot-results"><summary>Results by pot size (${n})</summary>
    <p>Checked hands in this selection only. You won ${wins} of ${n} (${percent(wins/n)}).
      Net result &middot; ${bb(large.net+small.net)} BB.</p>
    <table><caption>Final pot after uncalled chips came back</caption>
      <thead><tr><th scope="col">Result</th><th scope="col">Under 20 BB</th><th scope="col">20+ BB</th></tr></thead>
      <tbody>${replay('Wins','wins')}${replay('Losses','losses')}${replay('Splits','splits')}
        ${line('Won in BB',g=>bb(g.gains))}${line('Lost in BB',g=>bb(g.lost))}
        ${line('Net in BB',g=>bb(g.net))}</tbody>
    </table>
    <p>Select a count to replay those hands. A split counts as a hand but adds no profit.
    These saved hands cannot predict your next result.</p>
    ${potInfluence({small,large},n)}
  </details>`;
}

function recentHands(hands) {
  const heading = '<h2>Recent hands</h2>';
  if (!hands.length) return heading+'<p>Finish a hand to see both players&#8217; decisions here.</p>';
  const {rows,counts} = reviewDecisions(hands,reviewFilters);
  const callQuiz=reviewFilters.ending==='early'?savedAllInPrices(rows).length:0;
  const bands=resultBands(rows);
  const {checks}=bands;
  const mismatches=checks.filter(x=>x==='mismatch').length;
  const incomplete=checks.filter(x=>x==='incomplete').length;
  const net = rows.reduce((sum,row)=>sum+row.h.profit,0);
  const active=[];
  const select = (field,label,items) => {
    if (reviewFilters[field]!==defaultReviewFilters[field]) {
      const text=items.find(([key])=>key===reviewFilters[field])[1];
      active.push(`<button type="button" data-clear-recent="${field}" aria-label="Remove ${text}">${text} &times;</button>`);
    }
    return `<select data-recent="${field}" aria-label="${label}">${items.map(([key,text])=>
      `<option value="${key}" ${key===reviewFilters[field]?'selected':''}>${text}</option>`).join('')}</select>`;
  };
  return `<div class="recent-heading">${heading}
      <button type="button" data-do="hand-list" aria-expanded="${!listOnly}" aria-controls="hand-filters hand-tools">${listOnly?'Show tools':'List only'}</button>
    </div>
    <div class="recent-filters" id="hand-filters" ${listOnly?'hidden':''}>
    ${select('result','Hand result',[['all','All results'],['lost','Losses'],['won','Wins'],['split','Split pots']])}
    ${select('ending','How the hand ended',[['any','All endings'],['showdown','Showdown'],['early','All-in before river'],['same','Same hand type'],['kicker','Kicker decided'],['mine','My fold'],['opponent','Opponent fold']])}
    ${select('seat','Your seat',[['any','Both seats'],['0','Big blind'],['1','Small blind']])}
    ${select('preRaises','Raises before the flop',[['any','Preflop raises'],['0','No raise'],['1','One raise'],['2','Two (3-bet)'],['3','3+ (4-bet+)']])}
    ${select('minimum','Minimum matched pot',[['0','All pots'],['10','10+ BB'],['20','20+ BB'],['50','50+ BB'],['100','100+ BB']])}
    ${select('street','Street facing a wager',[['any','Any street'],['0','Preflop'],['1','Flop'],['2','Turn'],['3','River'],['river-repeat','River (2+ prices)']])}
    ${select('wager','Wager faced',[['any','Any wager'],['bet','Facing bet'],['raise','Facing raise'],['allin','Facing all-in'],
      ['checkraise','Check-raise chance'],['facingCheckRaise','Facing check-raise']])}
    ${select('cost','Minimum amount to call',[['0','Any call price'],['5','Call 5+ BB'],['10','Call 10+ BB'],['20','Call 20+ BB'],['50','Call 50+ BB'],['100','Call 100+ BB']])}
    ${select('afterCall','Minimum pot if you called',[['0','Pot if called'],...[20,50,100,200,400].map(n=>[String(n),n+'+ BB on call'])])}
    ${select('share','Break-even share for a call',[['any','Any share'],['low','Under 20%'],['middle','20% to &lt; 1/3'],['high','1/3 or more']])}
    ${select('response','Your response',[['any','All responses'],['fold','I folded'],['call','I called'],['raise','I raised']])}
    ${select('botMove','Bot move at showdown',[['any','Any bot move'],['mixed','Mixed strategy'],['lower','Less likely move'],['rare','Under 5% chance']])}
    ${select('record','Saved result check',[['any','All records'],['checked','Checked'],['mismatch','Mismatch'],['incomplete','Incomplete']])}
    ${select('order','Order of hands',[['recent','Newest first'],['size','Largest pot first'],['loss','Lowest net first']])}
    ${active.length || !rows.length?
      '<button type="button" data-do="all-hands">Clear filters</button>':''}
    </div>
    <div class="list-filters" ${listOnly?'':'hidden'}>${active.join('')}</div>
    <p class="recent-total" aria-live="polite">${rows.length} of ${hands.length} saved hands &middot;
      <b class="${tone(net)}">${signed(net)} chips</b></p>
    <div id="hand-tools" ${listOnly?'hidden':''}>
    <small>Final pots exclude uncalled bets. 1 BB = 100 chips.</small>
    ${rows.length?`<small class="record-checks">Checked ${rows.length-mismatches-incomplete} &middot; Mismatch ${mismatches} &middot; Incomplete ${incomplete}
      ${mismatches || incomplete?'<br>The total uses saved results. Choose Checked to exclude records with missing details or inconsistent chips.':''}</small>`:''}
    ${reviewFilters.botMove!=='any'?`<small class="bot-match">Only verified showdowns.
      ${reviewFilters.botMove==='mixed'?'The bot had at least two moves with a positive chance.':
        reviewFilters.botMove==='lower'?'The bot played a move less likely than its most frequent option.':'The bot played a move with a chance below 5%.'}
      ${targetsWager(reviewFilters)?'Only matching bets and raises you faced count.':'Each hand shows the first matching move.'}
      Select a hand to see how the bot chose. A rare move can still be correct.</small>`:''}
    ${reviewFilters.preRaises!=='any'?'<small>Count all raises before the flop, including all-in raises. Blinds do not count. Hands can end before the flop.</small>':''}
    ${reviewFilters.afterCall!=='0'?'<small>Pot if called adds your call to the current pot, even after a fold.</small>':''}
    ${reviewFilters.street==='river-repeat'?'<small>Hands where you faced at least two river wagers. Other filters select moves within those hands.</small>':''}
    ${reviewFilters.share!=='any'?'<small>Break-even share = call divided by pot after calling, assuming no later bets.</small>':''}
    ${reviewFilters.ending!=='any'?'<small>Only complete hands with a verified result appear here.</small>':''}
    ${reviewFilters.ending==='early'?'<small>Both players committed all their chips before the river. Choose a hand to explore the remaining cards.</small>':''}
    ${reviewFilters.ending==='same'?'<small>Both players made the same hand type. Split pots count.</small>':''}
    ${reviewFilters.ending==='kicker'?'<small>A kicker is the extra card that breaks a tie between matching groups.</small>':''}
    ${counts.any?`<small class="reply-counts">Before filtering your response &middot; ${counts.any} decision${counts.any===1?'':'s'}<br>
      Fold ${counts.fold} &middot; Call ${counts.call} &middot; Raise ${counts.raise}</small>`:''}
    ${targetsWager(reviewFilters)?
      '<small>Replay starts at the first matching wager you faced. Posting the blinds does not count.</small>':''}
    ${reviewFilters.wager==='checkraise'?'<small>You checked and could raise the next bet. Select I raised to find your check-raises.</small>':
      reviewFilters.wager==='facingCheckRaise'?'<small>The opponent checked and raised your bet. Review your next decision, including responses to all-in raises.</small>':
      reviewFilters.wager!=='any'?'<small>Preflop increases count as raises. All-ins also count as bets or raises.</small>':''}
    ${potResultSummary(bands)}
    ${firstWagerSummary(rows,firstPriceLimit(reviewFilters))}
    ${closingSummary(rows)}
    ${openingSummary(rows)}
    ${reviewFilters.ending==='early' && rows.length?'<button data-do="personal-rivers">Count winning rivers</button>':''}
    ${callQuiz?`<button data-do="personal-allin-prices">Practice saved all-in calls (${callQuiz})</button>`:''}
    ${rows.some(({frames})=>frames.length)?'<button data-do="replay">Replay hands</button>':''}
    ${counts[reviewFilters.response]?'<button data-do="prices">Practice call prices</button> <button data-do="price-both">Find call amount and price</button>':''}
    <span data-saved-pre>${savedPreflopButton(rows)}</span>
    ${rows.some(({h,frames})=>endingMatches(h,frames,'showdown'))?'<button data-do="showdowns">Read the board</button>':''}
    ${rows.length>recentPageSize?'<small>Totals, replays and practice include every matching hand.</small>':''}
    </div>
    ${handPager(rows.length,'top')}
    ${rows.map(({h,index,pot,frames,matches,botMove},i)=>`<button class="record" data-review="${index}" ${botMove?`data-bot-move="${botMove.index}"`:reviewFilters.street==='river-repeat'?`data-study-price="${matches[0]}"`:''} ${i>=recentPageSize?'hidden':''}>${cards(h.hole)}
      <span>${seats[h.seat]} &middot; ${reviewFilters.ending==='early'?'All-in &middot; '+streets[frames.at(-1).street]:(matches?'Ended on ':'')+streets[h.street]}<br>
      ${checks[i]==='mismatch'?'<span class="record-issue">Chip mismatch</span><br>':checks[i]==='incomplete'?'Incomplete record<br>':''}
      ${Number.isFinite(pot)?`Pot ${number(pot/100)} BB<br>`:''}
      ${botMove?`<span class="bot-marker">Bot &middot; ${streets[botMove.street]} &middot; ${actionName(botMove.action)} (${frequency(botMove.p)})</span><br>`:''}
      ${matches?`${streets[frames[matches[0]].street]} &middot; ${number(frames[matches[0]].call/100)} BB to call<br>`:''}
      ${matches && reviewFilters.afterCall!=='0'?`${number((frames[matches[0]].pot+frames[matches[0]].call)/100)} BB if called<br>`:''}<time>${new Date(h.time).toLocaleString()}</time></span>
      <b class="${tone(h.profit)}">${signed(h.profit)}</b> &rsaquo;</button>`).join('') ||
      '<p>No hands match these filters.</p>'}
    ${handPager(rows.length,'bottom')}`;
}

function updateRecent(field) {
  const panel = $('#recent-hands');
  panel.innerHTML = recentHands(saved.hands);
  const next=listOnly?panel.querySelector('[data-clear-recent]') || panel.querySelector('[data-do="hand-list"]'):
    panel.querySelector(`[data-recent="${field}"]`);
  next?.focus({preventScroll:true});
}

function missedDecisions() {
  const rows = saved.queue.map((item,index)=>({item,index})).filter(({item})=>
    activeMiss(item.key,item.miss) && !unavailableReviews.has(item.key))
    .sort((a,b)=>b.item.miss.gap-a.item.miss.gap || a.item.due-b.item.due);
  if (!rows.length) return '';
  const entry = ({item:{miss},index})=>`<button class="record" data-mistake="${index}">
    ${cards(miss.hole)}<span>${streets[miss.street]}<br>${seats[miss.seat]}</span>
    <b>${gapBB(miss.gap)} BB</b> &rsaquo;</button>`;
  return `<section id="missed-decisions"><h2>Review mistakes</h2>
    <p>Largest expected value (EV) gaps from your last missed choices. Choose a hand to try again.</p>
    ${rows.slice(0,5).map(entry).join('')}
    ${rows.length>5?`<details><summary>Show ${rows.length-5} more</summary>${rows.slice(5).map(entry).join('')}</details>`:''}
    <p>Early correct answers keep the scheduled review.</p></section>`;
}

function unanswered() {
  const known = new Set(saved.attemptTypes?.keys || []);
  saved.queue.forEach(entry=>known.add(entry.key));
  const keys = statusInfo?.practiceKeys;
  if (!Array.isArray(keys)) return [];
  return keys.filter(key=>!known.has(key) && !unavailableReviews.has(key));
}

function coveragePanel() {
  if (!Array.isArray(statusInfo?.practiceKeys) || !statusInfo.practiceKeys.length) return '';
  const left=unanswered().length;
  const total=statusInfo.practiceKeys.length;
  if (statusInfo.practiceKeys.some(k=>unavailableReviews.has(k))) {
    return '<p>The practice library changed. Reload to update your count.</p>';
  }
  return `<p>${number(left)} of ${number(total)} drills have no recorded answer since tracking began.</p>
    ${left?'<button data-do="unanswered">Practice unanswered</button>':'<strong class="gain">Library complete</strong>'}`;
}

function attemptPanel() {
  const groups = saved.attemptTypes;
  if (!groups) return '';
  const rows = Object.entries(attemptTypes).map(([key,title])=>{
    const {n,correct,gap}=groups[key];
    return `<div class="attempt-row" data-attempt="${key}"><strong>${title}</strong>
      <span>${n?number(correct)+' of '+number(n)+' accepted':'No attempts yet'}</span>
      <b>${n?gapBB(gap/n)+' BB':'&mdash;'}</b></div>`;
  });
  return `<details class="attempts"><summary>Compare attempts</summary>
    <p>Average expected value gap since ${new Date(groups.since).toLocaleDateString()}.</p>
    ${rows.join('')}
    <p>First recorded counts one answer per drill since tracking began. Due reviews cover earlier mistakes. Other repeats include early practice.</p>
    <p>Each group contains different questions. These averages cannot measure improvement on their own.</p>
    </details>`;
}

function pairStats(items,which='last') {
  const rows=items.filter(r=>r[which]);
  const sum=key=>rows.reduce((score,r)=>{
    score.n++;
    score.correct+=Number(r[key].accepted);
    score.gap+=r[key].gap;
    return score;
  },newScore());
  const lower=rows.filter(r=>r.first.gap-r[which].gap>1e-10).length;
  const higher=rows.filter(r=>r[which].gap-r.first.gap>1e-10).length;
  return {first:sum('first'),latest:sum(which),lower,higher,same:rows.length-lower-higher};
}

function higherPair(items,which) {
  const keys=Array.isArray(statusInfo?.practiceKeys)?new Set(statusInfo.practiceKeys):null;
  let top=null, increase=1e-10;
  for (const row of items) {
    if (!row[which] || unavailableReviews.has(row.key) || (keys && !keys.has(row.key))) continue;
    const delta=row[which].gap-row.first.gap;
    if (delta>increase) { top=row; increase=delta; }
  }
  return top;
}

function pairRetry(items,which) {
  const top=higherPair(items,which);
  if (!top) return '<p>No higher-gap drill is available in this library.</p>';
  return `<button type="button" data-pair-retry="${top.id}">Retry largest increase</button>
    <p>${streets[top.street]} &middot; ${potBands[top.band]} &middot; Gap rose by ${gapBB(top[which].gap-top.first.gap)} BB.
    A higher gap can still be an accepted move.</p>`;
}

function pairResults(items,which='last') {
  const {first,latest,lower,higher,same}=pairStats(items,which);
  if (!first.n) return which==='due'?'<p>No matching due reviews yet. Early answers do not count here.</p>':
    '<p>No matching repeats yet. Answer the same drill again to compare.</p>';
  const row=(name,r)=>`<div class="attempt-row"><strong>${name}</strong>
    <span>${r.correct} of ${r.n} accepted</span><b>${gapBB(r.gap/r.n)} BB</b></div>`;
  return `<p>Average expected value gap per drill. A smaller gap is better.</p>
    ${row('First answer',first)}${row(which==='due'?'Latest due review':'Latest answer',latest)}
    <p class="pair-delta">Lower gap ${lower} &middot; Same ${same} &middot; Higher gap ${higher}</p>
    ${higher?`<div class="pair-retry">${pairRetry(items,which)}</div>`:''}`;
}

function pairSelection(panel) {
  const which=panel.querySelector('.pair-which').value;
  const street=panel.querySelector('.pair-street').value;
  const band=panel.querySelector('.pair-band').value;
  const items=saved.pairedPractice.items.filter(r=>
    (!street || r.street===Number(street)) && (!band || r.band===band));
  return {items,which};
}

function pairPanel() {
  const pairs=saved.pairedPractice;
  if (!pairs?.items.length) return '';
  return `<details class="practice-pairs"><summary>Compare the same drills</summary>
    <p>Since ${new Date(pairs.since).toLocaleDateString()}. Each repeated question counts once, even after several retries.</p>
    <div class="pair-filters">
      <label>Compare first with<select class="pair-which">
        <option value="last">Latest answer</option><option value="due">Latest due review</option>
      </select></label>
      <label>Street<select class="pair-street"><option value="">All streets</option>
        ${streets.slice(1).map((s,i)=>`<option value="${i+1}">${s}</option>`).join('')}
      </select></label>
      <label>Pot after calling or checking<select class="pair-band"><option value="">All sizes</option>
        ${Object.entries(potBands).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}
      </select></label>
    </div>
    <div class="pair-results" role="status">${pairResults(pairs.items)}</div>
    <p>These scores include familiar questions. They cannot show how you will play new hands.</p>
  </details>`;
}

function practicePotSummary() {
  const stats=saved.practicePots;
  const lines=stats?Object.entries(potBands).map(([key,label])=>{
    const {n,correct,gap}=stats[key];
    return `<div class="attempt-row" data-pot-score="${key}">
      <strong>${label}</strong><span>${n?number(correct)+' of '+number(n)+' accepted':'No attempts yet'}</span>
      <b>${n?gapBB(gap/n)+' BB':'&mdash;'}</b></div>`;
  }).join(''):'';
  return `<details class="pot-score">
    <summary>Compare pot sizes</summary>
    ${stats?`<p>Average expected value gap since ${new Date(stats.since).toLocaleDateString()}, including retries.</p>${lines}`:
      '<p>Answer a drill to start tracking your results by pot size.</p>'}
    <p>Size includes the call. A smaller gap is better. Each group contains different questions.</p>
    <button data-do="large-drills">Practice 20+ BB</button></details>`;
}

function practicePairReport({since,items}) {
  // Keep drill identifiers, signatures and any unknown saved fields out of this summary.
  const compare=rows=>({latest:pairStats(rows),due:pairStats(rows,'due')});
  return {since,tracked:items.length,all:compare(items),
    byPot:Object.fromEntries(Object.keys(potBands).map(k=>[k,compare(items.filter(r=>r.band===k))])),
    byStreet:Object.fromEntries([1,2,3].map(k=>[k,compare(items.filter(r=>r.street===k))]))};
}

function exportPractice() {
  const {attempts,correct,gap,streets,strengths,queue,attemptTypes:groups}=saved;
  // Extra fields from other versions can contain played hands. Project each nested record.
  const scores = byType => Object.fromEntries(Object.entries(byType).map(([name,{n,total}])=>
    [name,{n,total}]));
  const project=(stats,labels)=>Object.fromEntries(Object.keys(labels).map(key=>{
    const {n,correct,gap}=stats[key];
    return [key,{n,correct,gap}];
  }));
  const attemptsByType = groups && {since:groups.since, keys:groups.keys,...project(groups,attemptTypes)};
  const pots=saved.practicePots;
  const data = {
    format:'riverlab-practice-v1', exportedAt:new Date().toISOString(),
    attempts,accepted:correct,totalGapBB:gap,streets:scores(streets),strengths:scores(strengths),
    attemptTypes:attemptsByType,
    ...(saved.pairedPractice?{pairedPractice:practicePairReport(saved.pairedPractice)}:{}),
    ...(pots?{practicePots:{since:pots.since,...project(pots,potBands)}}:{}),
    reviews:queue.map(({key,stage,due,miss})=>({
      key,stage,due:new Date(due).toISOString(),
      ...(activeMiss(key,miss)?{lastMistake:{street:miss.street,seat:miss.seat,hole:miss.hole,
        action:miss.action,gapBB:miss.gap}}:{})
    }))
  };
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  link.download='Riverlab-practice-'+data.exportedAt.replace(/[:.]/g,'-')+'.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),3000);
}

// Use the price groups in learning.opponents.context. Each frame is the
// decision immediately after a wager. A re-raise creates another decision.
function wagerResponses(rows,side) {
  const events=[];
  let verified=0;
  for (const {index,h,frames} of rows) {
    if (!frames.length) continue;
    const end=h.history.at(-1);
    const ending=end.token==='fold'?(end.seat===h.seat?'mine':'opponent'):'showdown';
    if (!endingMatches(h,frames,ending)) continue;
    verified++;
    const responder=side==='you'?h.seat:1-h.seat;
    frames.forEach((f,step)=>{
      if (!f.street || f.actor!==responder || !f.call) return;
      const base=f.pot-f.call;
      const size=2*f.call<=base?'small':f.call<=base?'medium':'large';
      const token=h.history[step].token;
      const reply=token==='call' || token==='fold'?token:'raise';
      events.push({index,step,street:f.street,size,reply,kind:wagerAt(f),
        allin:f.stacks[1-f.actor]===0,checkRaiseChance:checkRaiseChance(h,frames,step),
        facingCheckRaise:facingCheckRaise(h,frames,step),call:f.call,base,after:f.pot+f.call});
    });
  }
  return {verified,events};
}

function filterReplies(events,street,kind,minimum) {
  return events.filter(e=>(street==='any' || e.street===Number(street)) &&
    (kind==='any' || e.kind===kind || (kind==='allin' && e.allin) || (kind==='open' && !e.allin) ||
      (kind==='checkraise' && e.checkRaiseChance) || (kind==='facingCheckRaise' && e.facingCheckRaise)) &&
    (minimum==='under20' ? e.after<2000 : e.after>=Number(minimum)*100));
}

// Keep all matching decisions from the same hand together. Compare whole
// counts before rounding any percentage for display.
function replyLimits(events) {
  const groups=new Map(), actions=['fold','call','raise'];
  const total={fold:0,call:0,raise:0};
  for (const {index,reply} of events) {
    if (!groups.has(index)) groups.set(index,{n:0,fold:0,call:0,raise:0});
    const group=groups.get(index);
    group.n++;
    group[reply]++;
    total[reply]++;
  }
  if (groups.size<2) return [];
  return actions.map(action=>{
    let low,high;
    for (const [index,group] of groups) {
      const n=events.length-group.n, count=total[action]-group[action];
      if (!low || count*low.n<low.count*n) low={index,count,n};
      if (!high || count*high.n>high.count*n) high={index,count,n};
    }
    return {action,low,high};
  });
}

function replyCheck(events) {
  const limits=replyLimits(events).filter(r=>r.action!=='raise' || events.some(e=>!e.allin));
  if (!limits.length) return '<p>Choose at least two matching hands to check the effect of one hand.</p>';
  const cell=({index,count,n})=>`<td><button type="button" data-reply-exclude="${index}"
    aria-label="Replay hand ${index+1}, omitted for ${count} of ${n}">
    ${percent(count/n)}<span>${count} of ${n}</span></button></td>`;
  return `<details class="reply-check">
    <summary>How much did one hand change the rates?</summary>
    <p>Leave out one hand at a time, including all its replies. Compare the remaining rates across all sizes shown.</p>
    <table><caption>Rates without one hand</caption>
      <thead><tr><th scope="col">Reply</th><th scope="col">Lowest</th><th scope="col">Highest</th></tr></thead>
      <tbody>${limits.map(({action,low,high})=>`<tr><th scope="row">${actionName(action)}</th>
        ${cell(low)}${cell(high)}</tr>`).join('')}</tbody>
    </table>
    <p>Select a rate to replay one hand left out of that calculation.
    This checks the saved sample only. It does not predict future play.</p>
  </details>`;
}

function replyReplays(rows,events,size,action='any') {
  const steps=new Map();
  for (const e of events) {
    if (action!=='any' && e.reply!==action) continue;
    if (size==='live'?e.allin:size!=='all' && size!==e.size) continue;
    if (!steps.has(e.index)) steps.set(e.index,[]);
    steps.get(e.index).push(e.step);
  }
  return rows.filter(row=>steps.has(row.index))
    .map(row=>({...row,matches:steps.get(row.index),replyStudy:true}));
}

function replyPrice(frame) {
  const base=frame.pot-frame.call;
  return `<p class="reply-price">Size &middot; ${number(frame.call)} / ${number(base)} = ${number(100*frame.call/base)}%
    <br>Pot if called &middot; ${number(frame.pot+frame.call)} chips
    <br>Break-even share &middot; ${priceDigits(100*frame.call/(frame.pot+frame.call))}%${frame.street<3 && frame.stacks[1-frame.actor]?' without future bets':''}</p>`;
}

function raiseChances(events) {
  const live=events.filter(e=>!e.allin);
  if (live.length===events.length) return '';
  if (!live.length) return '<p class="raise-chances">Every wager was all-in. The player could only fold or call.</p>';
  const raises=live.filter(e=>e.reply==='raise').length;
  return `<div class="raise-chances"><p>The table includes all-ins. Excluding them, the player raised in
    <strong>${raises} of ${live.length} ${live.length===1?'reply':'replies'} (${frequency(raises/live.length)})</strong>.</p>
    <button type="button" data-reply-replay="live">Replay chances to raise</button></div>`;
}

function responseTable(events) {
  if (!events.length) return '<p>No matching postflop wagers.</p>';
  const counts=list=>['fold','call','raise'].map(action=>list.filter(r=>r.reply===action).length);
  const row=(key,title)=>{
    const list=key==='all'?events:events.filter(r=>r.size===key);
    if (!list.length) return '';
    return `<tr data-reply-size="${key}"><th scope="row"><button type="button" data-reply-replay="${key}" aria-label="Replay ${title.toLowerCase()}">
      ${title}<span>${list.length} total</span></button></th>
      ${counts(list).map((n,i)=>{
        const action=['fold','call','raise'][i];
        const rate=i===2 && list.every(e=>e.allin)?'N/A':frequency(n/list.length);
        const label=n+'<span>'+rate+'</span>';
        return n?`<td><button type="button" data-reply-action="${action}"
          aria-label="Replay ${n} ${action}${n===1?'':'s'}, ${title.toLowerCase()}, ${rate}">${label}</button></td>`:
          `<td>${label}</td>`;
      }).join('')}</tr>`;
  };
  const hands=new Set(events.map(e=>e.index)).size;
  return `<table><caption>${events.length} ${events.length===1?'reply':'replies'} in ${hands} ${hands===1?'hand':'hands'}</caption>
    <thead><tr><th scope="col">Size</th><th scope="col">Fold</th><th scope="col">Call</th><th scope="col">Raise</th></tr></thead>
    <tbody>${row('small','Up to 50%')}${row('medium','Over 50% to 100%')}${row('large','Over 100%')}</tbody>
    <tfoot>${row('all','All sizes')}</tfoot></table>
    ${raiseChances(events)}
    <p>Select a size to replay all replies. Select a count to replay only folds, calls or raises. One hand can include several replies.
    A few hands cannot establish a pattern.</p>${replyCheck(events)}`;
}

function replyPanel() {
  return `<details class="response-study">
    <summary>How often did each player fold, call or raise?</summary>
    <p>All saved hands in this browser, independent of the Recent hands filters. Postflop only.</p>
    <label>Whose replies?
      <select class="reply-side"><option value="opponent">Opponent facing my wagers</option>
        <option value="you">Me facing opponent wagers</option></select></label>
    <div class="reply-filters">
      <label>Street<select class="reply-street">
        <option value="any">All postflop</option>
        ${streets.slice(1).map((s,i)=>`<option value="${i+1}">${s}</option>`).join('')}
      </select></label>
      <label>Wager faced<select class="reply-kind">
        <option value="any">All wagers</option><option value="bet">Opening bet</option>
        <option value="raise">Raise</option><option value="allin">All-in</option>
        <option value="open">Below all-in</option>
        <option value="checkraise">Check-raise chance</option>
        <option value="facingCheckRaise">Facing check-raise</option>
      </select></label>
      <label>Pot if called<select class="reply-limit">
        <option value="0">Any pot</option><option value="under20">Under 20 BB</option>
        ${[20,50,100,200,400].map(n=>`<option value="${n}">${n}+ BB</option>`).join('')}
      </select></label>
    </div>
    <div class="reply-table" role="status"></div>
    <details><summary>How is size measured?</summary>
      <p>Divide the amount to call by the pot without the unmatched chips.
      If you bet 500 into 1,000 and face a raise to 1,500, you owe 1,000.
      The pot before that extra amount is 2,000. The size is 50%.</p>
      <p>An all-in can be the opening bet or a raise. Paying your last chips to match a bet counts as a call.
      Pot if called includes the price even when the player folded.</p>
    </details>
  </details>`;
}

document.addEventListener('toggle',event=>{
  const panel=event.target;
  if (!panel.matches?.('.response-study') || !panel.open || !panel.isConnected || panel.onchange) return;
  const rows=reviewRows(saved.hands,defaultReviewFilters);
  const read=name=>panel.querySelector('.reply-'+name).value;
  const cache=new Map();
  let selected=[], bluffs=[];
  panel.onclick=e=>{
    if (e.target.closest('[data-reply-bluffs]')) return startPrices(bluffs);
    const button=e.target.closest('[data-reply-replay],[data-reply-exclude],[data-reply-action]');
    if (!button) return;
    const {replyReplay,replyExclude,replyAction}=button.dataset;
    const size=replyReplay || button.closest('[data-reply-size]')?.dataset.replySize || 'all';
    const items=replyExclude==null?selected:selected.filter(r=>String(r.index)===replyExclude);
    const queue=replyReplays(rows,items,size,replyAction);
    if (queue.length) startReplay(queue);
  };
  function refresh() {
    const side=read('side');
    if (!cache.has(side)) cache.set(side,wagerResponses(rows,side));
    const {events,verified}=cache.get(side);
    selected=filterReplies(events,read('street'),read('kind'),read('limit'));
    const body=panel.querySelector('.reply-table');
    const expanded=body.querySelector('.reply-check')?.open;
    bluffs=bluffQuestions(rows,selected);
    body.innerHTML=(read('kind')==='checkraise'?
      '<p>The player checked, faced a bet and could raise. The Raise column counts check-raises. All-ins faced and later raises are excluded.</p>':
      read('kind')==='facingCheckRaise'?'<p>The other player checked and raised. The table shows the immediate replies to those raises.</p>':'')+
      responseTable(selected)+
      (bluffs.length?`<p>Practice the river wagers behind these replies. Both hands stay hidden.</p>
        <button type="button" data-reply-bluffs>Practice river bluff prices (${bluffs.length})</button>`:'')+
      (verified===rows.length?'':`<p>Skipped ${rows.length-verified} incomplete or inconsistent hand records.</p>`);
    const check=body.querySelector('.reply-check');
    if (expanded && check) check.open=true;
  }
  panel.onchange=refresh;
  refresh();
},true);

function progress() {
  const {count,wins,net,hands,attempts,correct,gap} = saved;
  const mistakes=missedDecisions();
  const report=attempts>0 || saved.queue.length>0;
  const shortcut=(id,name)=>`<button data-progress-jump="${id}">${name}</button>`;
  const shortcuts=hands.length || report ? `<div class="progress-jumps" role="group" aria-label="Jump to results">
      ${shortcut('recent-hands','Hands')}${shortcut('practice-stats','Practice')}${shortcut('spaced-review','Reviews')}
      ${mistakes?shortcut('missed-decisions','Mistakes'):''}${report?shortcut('practice-export','Report'):''}
    </div>` : '';
  return `<div class="heading"><h1 id="progress-title">Progress</h1><span>${storageWarning?'New results in memory only':'Saved in this browser'}</span></div>
    <small id="app-copy">${esc(statusInfo?.appCopy)}</small>
    <button data-do="sync-progress" hidden>Another tab saved progress. Refresh results</button>
    ${shortcuts}
    <div class="layout"><div class="stack"><section><h2>All sessions</h2><div class="stats">
    ${stat('Hands',count)}${stat('Won',wins)}${stat('Net chips',signed(net),tone(net))}</div>${hands.length?replyPanel():''}</section>
    <section id="recent-hands">${recentHands(hands)}</section></div>
    <aside><section id="practice-stats"><h2>Practice</h2><div class="stats">${stat('Attempts',attempts)}${stat('Accepted',attempts?percent(correct/attempts):'—')}${stat('Total gap (BB)',number(gap))}</div>${attemptPanel()}${pairPanel()}${practicePotSummary()}<div id="practice-coverage">${coveragePanel()}</div></section>${repeatPanel()}${mistakes}${streetStats()}${handTypeStats()}
      ${report ? `<section id="practice-export"><h2>Practice report</h2>
      <p>Save scores, review dates and recorded mistakes as a JSON file. It excludes played hands.</p>
      <button data-do="practice-report">Export practice report</button></section>`:''}
      ${shortcuts?shortcut('progress-title','Back to top'):''}</aside></div>`;
}
// Prices are percentage points. A one-chip call can cost just 0.0025% of the pot.
function priceDigits(points) {
  return points.toFixed((points>0 && points<.1) || (points>=19.995 && points<20) ? 4 : 2);
}
// Keep a one-percent weight on a single combination visible among 990 hands.
// Solver estimates can be even closer to zero or one than the weighted counts.
function shareDigits(points) {
  if (points>0 && points<.0001) return 'under 0.0001';
  if (points<100 && points>99.9999) return 'over 99.9999';
  return points>0 && points<=.005 || points<100 && points>=99.995 ? points.toFixed(4) : points.toFixed(2);
}
function reviewReason(reason,frame) {
  // Repair only the old generated sentence for a verified move. Keep the saved note intact.
  if (!frame?.call || typeof reason!=='string') return esc(reason);
  const prefix='Calling costs '+frame.call+' into '+frame.pot+'. Break-even equity without future bets is ';
  const i=reason.indexOf(prefix);
  if (i<0) return esc(reason);
  const start=i+prefix.length;
  return esc(reason.slice(0,start)+reason.slice(start).replace(/^\d{1,2}\.\d%\./,
    priceDigits(100*frame.call/(frame.pot+frame.call))+'%.'));
}
function customPrice(item,frame,response) {
  const price = item.custom;
  if (!price || ![price.total,price.call,price.pot].every(n=>Number.isInteger(n) && n>0) ||
      price.call>price.total || price.pot<=price.call || price.pot+price.call>40000 ||
      price.total!==Number(item.action.split(':')[1])) return '';
  if (frame && (price.call!==price.total-frame.bets[1-frame.actor] ||
      price.pot!==frame.pot+price.total-frame.bets[frame.actor])) return '';
  // The response model can differ from the menu offered before a custom bet.
  // After a fold the server deliberately withholds the opponent's source.
  const sources = {
    'Preflop Lab 2 BB':'The bot replied using the table for a 200-chip opening raise.',
    'Preflop Lab':'The bot used the preflop table for its response.',
    'Half-pot estimate':'The bot used its half-pot flop estimate for this response.',
    'Equity fallback':'The bot estimated its chances against a random hand for this response.',
    'Strategy model':'The bot used its trained postflop model for this response.',
    'Hidden hand':'The response model stays hidden after a fold.'
  };
  const explanation = Object.hasOwn(sources,response?.source) ? sources[response.source] : '';
  return `<div class="call-price"><strong>Opponent’s call · ${number(price.call)} into ${number(price.pot)}</strong>
    <p>Break-even equity · ${priceDigits(100*price.call/(price.pot+price.call))}% without future bets.</p>
    ${explanation?`<p>${explanation}</p>`:''}</div>`;
}
function callOdds(total, call, pot, label) {
  const equity = 100 * call / (pot + call);
  return `<tr><th scope="row">${label}<br>${number(total)}</th><td>${number(call)}</td><td>${number(pot)}</td><td>${priceDigits(equity)}%</td></tr>`;
}
function bluffPrice(total, paid, pot) {
  const risk = total-paid;
  return number(risk)+' chips at risk, '+priceDigits(100*risk/(pot+risk))+'% folds';
}
function compareSizes(s,frame,token) {
  if (!s || !Array.isArray(s.menu) ||
      ![s.total,s.low,s.high,s.call,s.pot].every(n=>Number.isSafeInteger(n) && n>0) ||
      s.low>=s.high || s.total<s.low || s.total>s.high || s.high>20000 ||
      s.call>s.total || s.pot<=s.call || s.pot+s.call>40000 || s.low<=s.total-s.call ||
      !s.menu.every(n=>Number.isInteger(n) && n>=s.low && n<=s.high)) return '';
  if (frame && (s.total!==Number(token.split(':')[1]) || s.total-frame.bets[1-frame.actor]!==s.call ||
      frame.pot+s.total-frame.bets[frame.actor]!==s.pot || s.high!==frame.stacks[frame.actor]+frame.bets[frame.actor])) return '';
  const other = s.menu.filter(n => n !== s.total).sort((a,b)=>Math.abs(a-s.total)-Math.abs(b-s.total));
  const first = other[0] ?? (s.low === s.total ? s.high : s.low);
  const presets = [...new Set([s.low,...s.menu,s.high])].filter(n=>n!==s.total);
  // A raise risks only chips added now. Earlier wagers stay in the pot.
  const paid = frame?.bets[frame.actor];
  const bluff = frame?.street===3 ? `<div class="bluff-price" data-paid="${paid}" data-before="${frame.pot}">
    <b>Pure bluff against a pot of ${number(frame.pot)}</b>
    <p>Played &middot; ${bluffPrice(s.total,paid,frame.pot)}</p>
    <p class="alternative-risk" aria-live="polite">What if &middot; ${bluffPrice(first,paid,frame.pot)}</p>
    <p>These fold rates break even if you never win or tie at showdown and fold to any raise.
    ${paid?'Your earlier '+number(paid)+' chips on this street already count toward the pot.':''}</p></div>` : '';
  return `<details class="size-comparison" data-total="${+s.total}" data-call="${+s.call}" data-pot="${+s.pot}">
    <summary>Compare bet sizes</summary>
    <label>Alternative total <input type="number" inputmode="numeric" min="${+s.low}" max="${+s.high}" value="${+first}"></label>
    <div class="presets">${presets.map(n=>`<button type="button" data-compare="${+n}" aria-pressed="${n===first}">${n===s.high?'All-in':number(n)}</button>`).join('')}</div>
    <table><thead><tr><th>Total</th><th>Call</th><th>Pot</th><th>Equity</th></tr></thead>
      <tbody>${callOdds(s.total,s.call,s.pot,'Played')}</tbody>
      <tbody class="alternative" aria-live="polite">${callOdds(first,s.call+first-s.total,s.pot+first-s.total,'What if')}</tbody></table>
    <p>Equity shows what the opponent needs to break even without future bets. This comparison uses chip totals only.</p>${bluff}
  </details>`;
}
function updateComparison(box) {
  const input = box.querySelector('input');
  const n = input.valueAsNumber;
  const valid = Number.isInteger(n) && n >= +input.min && n <= +input.max;
  input.setAttribute('aria-invalid',String(!valid));
  const delta = n - Number(box.dataset.total);
  const risk = box.querySelector('.bluff-price');
  if (risk) risk.querySelector('.alternative-risk').textContent = valid ?
    'What if - '+bluffPrice(n,Number(risk.dataset.paid),Number(risk.dataset.before)) : '';
  box.querySelectorAll('[data-compare]').forEach(b=>b.setAttribute('aria-pressed',valid && +b.dataset.compare===n));
  box.querySelector('.alternative').innerHTML = valid
    ? callOdds(n,Number(box.dataset.call)+delta,Number(box.dataset.pot)+delta,'What if')
    : `<tr><td colspan="4" class="loss">Enter a whole total from ${number(input.min)} to ${number(input.max)}.</td></tr>`;
}
// Remove cards and pending review output after the dialog closes. A quick
// reopen may happen before the previous close event reaches the listener.
$('dialog').addEventListener('close', event=>{
  if (!event.target.open) $('#review').replaceChildren();
});
$('#review').addEventListener('click', event=>{
  const button = event.target.closest('button[data-compare]');
  if (!button) return;
  const box = button.closest('.size-comparison');
  box.querySelector('input').value = button.dataset.compare;
  updateComparison(box);
});
$('#review').addEventListener('input', event=>{
  if (event.target.matches('.size-comparison input')) updateComparison(event.target.closest('.size-comparison'));
});
function showdownPanel(h,study=false) {
  if (!study && (!h.over || endedByFold(h))) return '';
  const result=compareShowdown(h.hole,study?h.rival:h.villain,h.board);
  if (!result) return '';
  if (!study && Math.sign(h.profit)!==result.sign)
    return '<p role="status">The saved result disagrees with these cards. Check the hand record.</p>';
  return bestFiveDetails(result,h.board,study?(h.call?'if you call':'if you check'):'at showdown');
}

function bestFiveDetails(result,board,context,quiz=false,expanded=quiz) {
  return `<details class="best-five"${expanded?' open':''}>
    <summary>Compare the best five &middot; ${context}</summary>
    ${bestFiveBody(result,board,quiz)}
  </details>`;
}

function bestFiveBody(result,board,quiz=false,position=false) {
  const {ours,theirs,sign,index}=result;
  const ahead=sign>0?ours:theirs, behind=sign>0?theirs:ours;
  const key=['2','3','4','5','6','7','8','9','10','J','Q','K','A'];
  const numberAt=(row)=>key[row.score[index]-2];
  const boardPlays=ours.cards.every(c=>board.includes(c)) && theirs.cards.every(c=>board.includes(c));
  function explain() {
    if (!sign) return boardPlays?'Both players use all five board cards.':'The five ranks match. Suits do not break ties.';
    if (!index) {
      const types=['high card','one pair','two pair','three of a kind','a straight','a flush','a full house',
        'four of a kind','a straight flush'];
      const better=types[ahead.score[0]];
      return better[0].toUpperCase()+better.slice(1)+' beats '+types[behind.score[0]]+'.';
    }
    const {part}=result;
    const plural=hand=>['twos','threes','fours','fives','sixes','sevens','eights','nines','tens','jacks',
      'queens','kings','aces'][hand.score[index]-2];
    if (part==='pair') return 'A pair of '+plural(ahead)+' beats a pair of '+plural(behind)+'.';
    if (part==='three of a kind' || part==='four of a kind') {
      const count=part==='three of a kind'?'Three':'Four';
      return count+' '+plural(ahead)+' beat '+count.toLowerCase()+' '+plural(behind)+'.';
    }
    return 'The '+part+' breaks the tie. '+numberAt(ahead)+' beats '+numberAt(behind)+'.';
  }
  function row(name,hand) {
    const rank=index>0 ? '23456789TJQKA'[hand.score[index]-2] : '';
    const rendered=hand.cards.map(c=>rank===c[0]?'<span class="deciding">'+card(c)+'</span>':card(c));
    return `<div><b>${name}</b> &middot; ${hand.label}<br><span class="cards">${rendered.join('')}</span></div>`;
  }
  const title=sign>0?(quiz?'Hand A wins':'You win'):sign<0?(quiz?'Hand B wins':'Your opponent wins'):'Split pot';
  const current=sign>0?'You lead':sign<0?'Your opponent leads':'You tie';
  return `<p><strong>${position?current:title}.</strong> ${explain()}</p>
    <div class="five-pairs">${row(quiz?'Hand A':'You',ours)}${row(quiz?'Hand B':'Opponent',theirs)}</div>
    ${index>0?'<p>Underlined cards decide the result.</p>':''}`;
}

function moveChips(frame,move) {
  const {pot,call}=frame;
  if (move.token==='fold') return {before:pot,returned:call,after:pot-call};
  const extra=move.add-call;
  return {before:pot,after:pot+move.add,added:move.add,call,extra,
    percent:extra?100*extra/(pot+call):0};
}

function chipLine(frame,move) {
  const v=moveChips(frame,move);
  const chips=n=>number(n)+(n===1?' chip':' chips');
  let text='Pot before '+number(v.before);
  if (v.returned) text+=' &middot; Returned '+number(v.returned)+' &middot; Matched pot '+number(v.after);
  else if (!v.added) text='Pot stayed at '+chips(v.before);
  else {
    text+=' &middot; Added '+number(v.added)+' &middot; Pot after '+number(v.after);
    if (v.extra) {
      const fraction=v.percent<.1?'under 0.1%':number(Math.round(v.percent*10)/10)+'%';
      text+=v.call?`<br>${chips(v.call)} to call, then ${number(v.extra)} more (${fraction} of the pot after calling).`:
        `<br>${frame.street===0?'Raise':'Bet'} size &middot; ${fraction} of the pot.`;
    }
  }
  return `<p class="move-chips">${text}</p>`;
}

function replayFromMove(h,frames,button) {
  const step=Number(button.dataset.replayMove??button.dataset.laterStep);
  if (!Number.isInteger(step) || !frames[step]) return;
  // Keep controls and their listeners off the page while showing earlier cards.
  const box=$('#review'), stored=document.createElement('div');
  stored.dataset.awaitReplay='true';
  stored.append(...box.childNodes);
  startReplay([{h,frames}],{step,restore() {
    $('#review-title').textContent='Hand review';
    box.replaceChildren(...stored.childNodes);
    button.focus({preventScroll:true});
    button.scrollIntoView({block:'center'});
  }});
}

function reviewActive(panel) {
  return panel.isConnected || (!!panel.closest('[data-await-replay]') && $('dialog').open);
}

function savedSeatComparison(h,frames) {
  if (h.over!==true || ![0,1].includes(h.seat) || !frames.length || endedByFold(h) ||
      frames.at(-1).street!==3 || h.history.at(-1).token!=='call' ||
      typeof riverSequence!=='function') return '';
  const result=compareShowdown(h.hole,h.villain,h.board);
  const last=frames.at(-1);
  if (!result || h.pot!==last.pot+last.call || h.profit!==result.sign*h.pot/2) return '';
  const state=riverSequence(frames,h.history.map(m=>m.token));
  if (!state) return '';
  return compareRiverSeats({...state,sign:result.sign*(h.seat?1:-1),seat:h.seat});
}

// Same order, strict boundary and rounding fallback as riverlab.pick.
// Review examples use their own draws. The game never saves its original draw.
function examplePick(entries,draw) {
  let most=entries[0];
  for (const row of entries) {
    if (row[1]>most[1]) most=row;
    draw-=row[1];
    if (draw<0) return row[0];
  }
  return most[0];
}

function notesAligned(h,frames) {
  return frames.length>0 && Array.isArray(h.review) && h.review.length===frames.length &&
    h.review.every((item,i)=>item?.action===h.history[i].token &&
      item.street===frames[i].street && item.seat===frames[i].actor);
}

function matchedBotMoves(h,frames,mode) {
  const choices=new Map();
  if (!notesAligned(h,frames) || !endingMatches(h,frames,'showdown')) return choices;
  h.review.forEach((item,index)=>{
    const choice=botMix(item,frames[index],h);
    if (!choice || choice.positive.length<2) return;
    const {p,rate}=choice;
    if (mode==='mixed' || (mode==='lower' && p<rate) || (mode==='rare' && p<.05))
      choices.set(index,{index,action:item.action,street:item.street,p});
  });
  return choices;
}

function botMix(item,frame,h) {
  if (!frame || item.seat===h.seat || !item.mix || Array.isArray(item.mix) ||
      typeof item.mix!=='object' || !Object.hasOwn(item.mix,item.action) ||
      // The backup rule is left out. Its rates are not a strategy to study.
      !['Preflop Lab','Preflop Lab 2 BB','Strategy model','Half-pot estimate','Menu'].includes(item.source)) return null;
  const entries=Object.entries(item.mix);
  if (!validReviewMix(entries,frame) || item.mix[item.action]<=0) return null;
  const positive=entries.filter(([,p])=>p>0);
  const [top,rate]=positive.reduce((a,b)=>a[1]>=b[1]?a:b);
  return {positive,top,rate,p:item.mix[item.action]};
}

function botChoice(item,frame,h,index) {
  const choice=botMix(item,frame,h);
  if (!choice) return '';
  const {positive,top,rate,p}=choice;
  const best=frame.street?showdownScores(frame.board).best(h.villain):null;
  const context=best?`<span>Best five then &middot; ${best.label}${cards(best.cards)}</span>`:'';
  const contrast=p<rate?` ${actionName(top)} had a higher chance (${frequency(rate)}).`:'';
  const story=positive.length===1?
    `Only <strong>${actionName(item.action)}</strong> had a positive chance in this strategy.`:
    `The bot drew one of ${positive.length} moves. <strong>${actionName(item.action)}</strong> had a ${frequency(p)} chance.${contrast}
    These numbers describe how often the bot chooses each move. They do not measure the chance of winning.`;
  return `<details class="bot-choice" data-choice="${index}"><summary>How the bot chose</summary>
    <div class="choice-cards"><span>Bot cards${cards(h.villain)}</span>${context}</div>
    <p>${story}</p>
    ${positive.length===1?'':`<p>Try a number from 0 up to 1, excluding 1. Read the moves above in order.
    The first running total above your number selects the move.</p>
    <div class="choice-draw"><label>Example draw<input type="number" min="0" step="any" value="0.5"></label>
      <button type="button">New draw</button></div>
    <p role="status"></p><small>Riverlab did not save the original draw. Examples leave the hand unchanged.</small>`}
  </details>`;
}

function setupBotChoice(panel,h) {
  const input=panel.querySelector('input');
  if (!input) return;
  const {mix,action}=h.review[+panel.dataset.choice];
  const entries=Object.entries(mix);
  const show=()=>{
    const draw=input.valueAsNumber;
    const valid=draw>=0 && draw<1;
    input.setAttribute('aria-invalid',String(!valid));
    const choice=valid?examplePick(entries,draw):null;
    panel.querySelector('[role="status"]').innerHTML=valid?
      `Example &middot; <strong>${actionName(choice)}</strong>. ${choice===action?'Same move as the hand.':'The bot played '+actionName(action)+'.'}`:
      'Enter a number from 0 to less than 1.';
  };
  input.oninput=show;
  panel.querySelector('button').onclick=()=>{
    input.value=String(Math.random());
    show();
  };
  show();
}

// Show rates only from a named table or model. The backup rule compares a hand
// with random cards, so its numbers are not advice. A save with a missing or
// unknown label gets the same treatment, because it could hold those numbers.
const ratedSources=['Preflop Lab','Preflop Lab 2 BB','Strategy model','Half-pot estimate','Menu','Hidden hand'];
function ungradedNote(item,frame,hero) {
  const reason=String(item.reason ?? '');
  const label=/^(High card|One pair|Two pair|Three of a kind|Straight|Flush|Full house|Four of a kind|Straight flush)\. /.exec(reason);
  const size=/This is \d+ chips? (?:above|below) the nearest menu size of \d+\./.exec(reason);
  const facts=[label?label[0].trim():'',
    hero?'Not graded. Riverlab has no solver values for this decision.':
      item.source==='Equity fallback'?'The bot used its backup rule here. This is not a solver strategy.':
        'This record does not say how the bot chose its move.',
    size?size[0]:'',
    reason.includes('No possible opponent hand can win outright.')?'No possible opponent hand can win outright.':'',
    frame?.call?`Calling costs ${frame.call} into ${frame.pot}. Break-even equity without future bets is ${
      priceDigits(100*frame.call/(frame.pot+frame.call))}%.`:''];
  return {...item,source:hero?'Not graded':item.source==='Equity fallback'?'Backup rule':'Unknown',mix:null,text:facts.filter(Boolean).join(' ')};
}

function displayNote(item,frame,hero,reveal) {
  if (!ratedSources.includes(item.source)) return ungradedNote(item,frame,hero);
  // A damaged strategy should not prevent reviewing a sound chip history.
  const entries=Object.entries(item.mix || {});
  const recorded=entries.length>0;
  const trusted=frame && recorded && validReviewMix(entries,frame) &&
    (hero || (reveal && item.mix[item.action]>0));
  const phrase=/(The reference) uses this action (?:&[lg]t;)?\d+(?:\.\d+)?% of the time\.$/;
  let text=reviewReason(item.reason,frame);
  if (!trusted && (recorded || phrase.test(text)))
    return {...item,mix:null,text:'The saved strategy does not match this decision. Frequencies are unavailable.'};
  if (trusted && phrase.test(text)) {
    const p=item.mix[item.action];
    text=text.replace(phrase,(_,source)=>p==null || item.custom ? '' :
      source+' uses this action '+frequency(p)+' of the time.');
  }
  return {...item,text};
}

function showReview(h,studyPrice) {
  // Older saves can carry private fields after a fold. Redact the displayed copy only.
  if (endedByFold(h)) {
    h = {...h, villain:[], showdown:'', review:h.review?.map(item=>item.seat===h.seat ? item : {
      action:item.action, street:item.street, seat:item.seat, source:'Hidden hand',
      reason:hiddenReviewReason()
    })};
  }
  const frames = reviewTimeline(h);
  h = withReviewPot(h,frames);
  const settlement=savedSettlement(h,frames);
  const opening=riverOpening(h,frames);
  const locked=allInStreet(h,frames);
  const closing=closingCall(h,frames);
  const prices=savedRiverPrices(h,frames);
  const aligned=notesAligned(h,frames);
  const reveal=aligned && endingMatches(h,frames,'showdown');
  const notes=h.review?.map((item,i)=>displayNote(item,aligned?frames[i]:null,item.seat===h.seat,reveal));
  const choices=notes?.map((item,i)=>reveal?botChoice(item,frames[i],h,i):'');
  $('#review-title').textContent = 'Hand review';
  $('#review').innerHTML = `<div class="showdown">You ${cards(h.hole)} Opponent ${cards(h.villain?.length?h.villain:[null,null])}</div>
    ${cards(h.board)}<p class="${tone(h.profit)}">${settlement?.conflict || settlement?.profit==null?'Saved result &middot; ':''}${signed(h.profit)} chips</p>
    ${!validReplayCards(h)?'<p role="status">The saved cards are inconsistent. Replay and practice are unavailable for this hand.</p>':
      h.history?.length && !frames.length?'<p role="status">The saved moves or board are incomplete. Replay is unavailable for this hand.</p>':''}
    ${savedSettlementNote(settlement)}
    ${h.showdown?`<p>${esc(h.showdown)}</p>`:''}
    ${showdownPanel(h)}
    ${closingCallPanel(closing)}
    ${laterCallPanel(h,frames,settlement)}
    ${savedSeatComparison(h,frames)}
    ${opening?riverOpeningPanel(opening):''}
    ${savedBetExample(h,frames,opening)}
    ${locked===null?'':'<details class="allin-finish"><summary>All-in &middot; Which cards could change the result?</summary><div role="status"></div></details>'}
    ${h.over?riverPanel(h,prices):''}
    ${h.tip?`<p class="tip"><b>Human play sample</b> ${esc(h.tip)}</p>`:''}
    ${notes?.map((item,i)=>`<article><small>${streets[item.street]} · ${esc(item.source)}</small>
      <h3>${item.seat===h.seat?'You':'Opponent'} · ${actionName(item.action)}</h3>
      ${aligned?chipLine(frames[i],h.history[i]):''}<p>${item.text}</p>
      ${item.seat===h.seat?customPrice(item,aligned?frames[i]:null,aligned?h.review[i+1]:null)+compareSizes(item.sizing,aligned?frames[i]:null,item.action):''}
      ${item.custom && item.seat===h.seat?'<small>Menu before your wager</small>':''}
      ${item.mix?mix(Object.keys(item.mix).map(actionName),Object.values(item.mix),undefined,undefined,
        choices[i]?Object.keys(item.mix).indexOf(item.action):-1):''}
      ${choices[i]}
      ${aligned && item.street===0 && item.seat===h.seat?preflopReview(charts,h,i):''}
      ${aligned && prices.some(p=>p.index===i)?`<button type="button" data-river-price="${i}">Study this call price</button>`:''}
      ${aligned?`<button type="button" data-replay-move="${i}">Replay from move ${i+1}</button>`:''}
      ${aligned && item.seat===h.seat ? relatedButton(h.hole,frames[i]):''}</article>`).join('') || '<p>No decision review available.</p>'}`;
  const study=prices.length?setupRiverPrices($('#review .river-counts'),prices,h):null;
  for (const panel of document.querySelectorAll('#review .bot-choice')) setupBotChoice(panel,h);
  for (const button of document.querySelectorAll('#review [data-replay-move],#review [data-later-step]')) {
    button.onclick=()=>replayFromMove(h,frames,button);
  }
  if (opening?.check===null) {
    const panel=$('#review .river-opening');
    panel.addEventListener('toggle',()=>{
      if (!panel.open || panel.querySelector('.opening-outcomes').childElementCount) return;
      panel.querySelector('.opening-outcomes').innerHTML=possibleChecks(h.hole,h.board).map(sign=>{
        const check=sign*opening.pot/2;
        const label=sign===1?'win':sign===-1?'lose':'tie';
        return `<div class="row"><span>If you ${label} by checking</span><b>${signed(check)}</b></div>`;
      }).join('');
    });
  }
  if (locked!==null) setupFinishes($('#review .allin-finish'),h,locked,closing);
  if (!$('dialog').open) $('dialog').showModal();
  else $('dialog form button').focus();
  $('dialog').scrollTop = 0;
  if (study && Number.isInteger(studyPrice)) study(studyPrice);
}

// Compare each non-closing call with folding at that point. A later fold
// hides the opponent's cards, so it cannot supply a check-down result.
function laterCallFacts(h,frames,settlement) {
  if (recordCheck(settlement)!=='checked') return [];
  const folded=endedByFold(h);
  const refund=settlement.returned_to===h.seat?settlement.returned:0;
  const entries=[];
  frames.forEach((f,i)=>{
    if (f.actor!==h.seat || ![1,2].includes(f.street) || !f.call ||
        h.history[i].token!=='call' || i+1===frames.length) return;
    const after=f.pot+f.call;
    const paid=h.history.slice(i+1).reduce((n,m)=>n+(m.seat===h.seat?m.add:0),0)-refund;
    const fold=f.stacks[h.seat]-20000;
    if (paid<0 || after+2*paid!==settlement.pot || after!==2*(f.call-fold)) return;
    const net=settlement.profit;
    const check=folded?null:Math.sign(net)*after/2;
    entries.push({step:i,street:f.street,price:f.call,after,paid,refund,fold,net,
      change:net-fold,check,later:check===null?null:net-check});
  });
  return entries;
}

function laterCallPanel(h,frames,settlement) {
  const entries=laterCallFacts(h,frames,settlement);
  if (!entries.length) return '';
  const line=(title,n,delta=false)=>`<div class="row"><span>${title}</span>
    <b>${delta?signed(n):number(n)}</b></div>`;
  return `<details class="later-calls"><summary>What happened after your call?</summary>
    <p>Amounts in chips. ${entries.length>1?'Each call starts a separate comparison. Do not add the results.':''}</p>
    ${entries.map(e=>`<h3>${streets[e.street]} · Call ${number(e.price)}</h3>
      ${line('Pot after calling',e.after)}
      ${line('Your later matched payments',e.paid)}
      ${e.refund?line('Returned to you, excluded above',e.refund):''}
      ${line('Net if you folded here',e.fold,true)}
      ${line('Actual net',e.net,true)}
      ${line('Actual minus folding',e.change,true)}
      ${e.check===null?'<p>The hand ended in a fold. The hidden cards prevent a showdown comparison.</p>':
        `<p>Keep the same cards. Suppose both players checked on every remaining street.</p>
        ${line('Net without later bets',e.check,true)}
        ${line('Effect of later bets',e.later,true)}`}
      <button type="button" data-later-step="${e.step}">Replay from your ${streets[e.street].toLowerCase()} call</button>`).join('')}
    <p>These results describe one deal. They cannot grade the call.</p></details>`;
}

// In a completed showdown, folding the final call would forfeit the chips
// already paid. An earlier call can affect later bets, so exclude it.
function closingCall(h,frames,matches=null) {
  const last=frames.at(-1);
  if (!last || last.actor!==h.seat || !last.call || h.history.at(-1).token!=='call' ||
      (matches && !matches.includes(frames.length-1)) || endedByFold(h) ||
      (last.street!==3 && last.stacks[1-h.seat]!==0)) return null;
  const finalPot=last.pot+last.call;
  const showdown=compareShowdown(h.hole,h.villain,h.board);
  if (!showdown || h.pot!==finalPot || h.profit!==showdown.sign*finalPot/2) return null;
  const fold=last.stacks[h.seat]-20000;
  return {street:last.street,call:last.call,finalPot,fold,net:h.profit,change:h.profit-fold};
}

// A check ends the hand only for the player acting second after a river check.
// Compare that option with the whole recorded line, including any later raises.
function riverOpening(h,frames) {
  if (h?.over!==true || h.seat!==1 || !frames.length) return null;
  const i=frames.findIndex(s=>s.street===3 && s.actor===1);
  const start=frames[i], last=frames.at(-1);
  if (!start || start.call || h.history[i-1]?.token!=='check' ||
      !/^(bet|allin):/.test(h.history[i].token)) return null;
  const folded=h.history.at(-1).token==='fold';
  const matched=folded?last.pot-last.call:last.pot+last.call;
  if (h.pot!==matched) return null;
  const visible=[...h.hole,...h.board];
  if (new Set(visible).size!==7 || !visible.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c))) return null;
  const info={pot:start.pot,bet:h.history[i].add,net:h.profit,raised:frames.length>i+2};
  if (folded) {
    if (h.profit!==(last.actor===h.seat?-matched/2:matched/2)) return null;
    return {...info,check:null,change:null};
  }
  if (endedByFold(h) || h.history.at(-1).token!=='call') return null;
  const result=compareShowdown(h.hole,h.villain,h.board);
  if (!result || h.profit!==result.sign*matched/2) return null;
  const check=result.sign*start.pot/2;
  return {...info,check,change:h.profit-check};
}

// Folded cards remain hidden. Stop as soon as all three outcomes are possible.
function possibleChecks(hole,board,limitsOnly=false) {
  const unseen=Array.from('cdhs').flatMap(s=>Array.from('AKQJT98765432',r=>r+s))
    .filter(c=>!hole.includes(c) && !board.includes(c));
  const scorer=showdownScores(board), best=scorer.best(hole), signs=new Set();
  for (let i=0;i<unseen.length && signs.size<3;i++) {
    for (let j=i+1;j<unseen.length && signs.size<3;j++) {
      signs.add(scorer.compare(best,scorer.best([unseen[i],unseen[j]])).sign);
      if (limitsOnly && signs.has(-1) && signs.has(1)) return [-1,1];
    }
  }
  return [...signs].sort((a,b)=>b-a);
}

function openingGroups(rows) {
  const groups={called:[],raised:[],folded:[]};
  for (const {h,index,frames,matches} of rows) {
    // An opening bet never faces a price. When filtering replies, only
    // include a later raise on that river, never a wager on an earlier street.
    if (matches && !matches.some(i=>frames[i].street===3)) continue;
    const value=riverOpening(h,frames);
    if (!value) continue;
    groups[value.check===null?'folded':value.raised?'raised':'called'].push({...value,index,hole:h.hole});
  }
  return groups;
}

function openingSummary(rows) {
  const groups=openingGroups(rows);
  const known=[...groups.called,...groups.raised];
  const total=known.length+groups.folded.length;
  if (!total) return '';
  const sum=key=>known.reduce((n,h)=>n+h[key],0);
  const amount=n=>`<b class="${tone(n)}">${signed(n/100)} BB</b>`;
  const labels={called:'Called without a raise',raised:'Showdown after a raise',folded:'Ended in a fold'};
  const band=([key,items])=>items.length?`<details data-opening-band="${key}">
    <summary>${labels[key]} (${items.length})</summary>
    <p>${key==='folded'?'Recorded hand results only. The other cards stay hidden.':'Each amount shows the difference from checking.'}</p>
    ${items.map(h=>`<button type="button" data-opening-review="${h.index}">
      <span><small>Hand ${h.index+1} &middot; ${h.hole.join(' ')}</small><br>Bet ${number(h.bet/100)} into ${number(h.pot/100)} BB</span>
      <span>${h.check===null?'Net ':''}${amount(h.change??h.net)}</span></button>`).join('')}
    </details>`:'';
  return `<details class="river-bets">
    <summary>River bets versus checking (${total})</summary>
    <p>You bet after an opponent check. A check would have ended the hand.
    ${rows.some(r=>r.matches)?'Wager filters apply to the raise you faced after betting.':''}</p>
    ${known.length?`<p>Showdowns only (${known.length})</p>
      <div class="row"><span>Results after betting</span>${amount(sum('net'))}</div>
      <div class="row"><span>If you checked</span>${amount(sum('check'))}</div>
      <div class="row"><span>Bet minus check</span>${amount(sum('change'))}</div>
      <p>These totals exclude folds. They cannot measure the value of betting across all hands.</p>`:
      '<p>No showdowns. Open a folded hand to see which checking results were possible.</p>'}
    ${Object.entries(groups).map(band).join('')}
  </details>`;
}

function checkedRiverExample(h,frames) {
  const last=frames.at(-1);
  if (h.over!==true || h.seat!==1 || !last || last.street!==3 || last.actor!==1 || last.call ||
      h.history.at(-1).token!=='check' || h.history.at(-2)?.token!=='check' ||
      h.pot!==last.pot || endedByFold(h)) return null;
  const result=compareShowdown(h.hole,h.villain,h.board);
  if (!result || h.profit!==result.sign*last.pot/2) return null;
  return {pot:last.pot,bet:Math.min(last.stacks[1],last.pot/2)};
}

// The quiz uses only the price and the cards known at the decision, plus
// both hands from a verified showdown. Never copy a later board or result.
function savedAllInPrices(rows) {
  const questions=new Map();
  for (const {h,frames,matches} of rows) {
    const last=frames.at(-1);
    if (!last || ![1,2].includes(last.street) || last.actor!==h.seat ||
        (matches && !matches.includes(frames.length-1)) || allInStreet(h,frames)===null) continue;
    const codes=[...h.hole,...h.villain,...last.board].join(' ');
    const key=[h.hole,h.villain,last.board].map(part=>[...part].sort().join('')).join('/')+'/'+last.call;
    if (!questions.has(key)) questions.set(key,[codes,null,last.call]);
  }
  return [...questions.values()];
}

function closingGroups(rows) {
  const groups={low:[],middle:[],high:[]};
  for (const {h,index,frames,matches} of rows) {
    const value=closingCall(h,frames,matches);
    if (!value) continue;
    const {call,finalPot}=value;
    const band=priceBand(call,finalPot);
    groups[band].push({...value,index});
  }
  return groups;
}

function closingSummary(rows) {
  const groups=closingGroups(rows);
  const all=Object.values(groups).flat();
  if (!all.length) return '';
  const eligible=all.filter(c=>[1,2].includes(c.street) && c.finalPot===40000).length;
  const total=(items,key)=>items.reduce((n,h)=>n+h[key],0);
  const show=n=>`<b class="${tone(n)}">${signed(n/100)} BB</b>`;
  const labels={low:'Under 20%',middle:'20% to under one third',high:'One third or more'};
  const buttons=items=>items.map(h=>`<button type="button" data-call-review="${h.index}">
    <span>${streets[h.street]} &middot; Call ${number(h.call/100)} BB</span>
    ${show(h.change)}</button>`).join('');
  const band=([key,items])=>!items.length?'':`<details data-call-band="${key}">
    <summary>${labels[key]} (${items.length}) &middot; ${show(total(items,'change'))}</summary>
    ${buttons(items)}</details>`;
  return `<details class="final-calls">
    <summary>Final calls versus folding (${all.length}) &middot; ${show(total(all,'change'))}</summary>
    <p>Only your calls that ended the betting count. The filters apply to that decision.</p>
    <div class="row"><span>Hand results</span>${show(total(all,'net'))}</div>
    <div class="row"><span>If you folded</span>${show(total(all,'fold'))}</div>
    <div class="row"><span>Difference</span>${show(total(all,'change'))}</div>
    ${eligible?`<details class="allin-audit">
      <summary>How much did the last cards change? (${eligible})</summary>
      <div role="status"></div></details>`:''}
    <p>Group by the share needed to break even. Select a call to review its result versus folding.</p>
    ${Object.entries(groups).map(band).join('')}
    <p>These results cover the selected deals. They cannot tell you how often you should call.</p>
  </details>`;
}

function renderCallAudit({scale,calls,actual,expected,difference}) {
  const amount=units=>boardAmount(units,scale);
  const changed=calls.filter(c=>Math.sign(c.expected)!==Math.sign(c.actual));
  const item=c=>`<button type="button" data-finish-review="${c.index}">
    <span>Hand ${c.index+1} &middot; ${streets[c.street]} &middot; Call ${number(c.call/100)} BB</span>
    <span>Actual ${amount(c.actual)}</span><span>Average ${amount(c.expected)}</span></button>`;
  return `<p>Each amount compares calling with folding. Only your flop and turn all-in calls count.</p>
    <div class="row"><span>Actual total</span>${amount(actual)}</div>
    <div class="row"><span>Total of averages</span>${amount(expected)}</div>
    <div class="row"><span>Actual minus average</span>${amount(difference)}</div>
    <p>Each call counts once. We average all 990 finishes from the flop or 44 from the turn against the cards shown.</p>
    <p>${changed.length} of ${calls.length} changed between a gain, a loss or break-even.
    Select a call to see the cards.</p>
    ${calls.map(item).join('')}
    <p>These selected hands cannot measure your results against unknown cards.</p>`;
}

function openCallAudit(panel) {
  if (!panel.isConnected || !panel.open || panel.dataset.ready) return;
  const box=panel.querySelector('[role=status]');
  // A new marker cancels any unfinished count when this panel reopens.
  const marker=document.createTextNode('Counting possible boards...');
  box.replaceChildren(marker);
  const rows=reviewRows(saved.hands,reviewFilters);
  runBoardCount(allInCallAudit(rows),()=>panel.open && marker.isConnected,result=>{
    box.innerHTML=renderCallAudit(result);
    panel.dataset.ready='true';
  });
}

function allInStreet(h,frames) {
  return endingMatches(h,frames,'early') ? frames.at(-1).street : null;
}

// Yield periodically so a review can close or change during a flop count.
// A flop has 45 unseen cards. Each pair of remaining cards counts once.
// In the per-turn totals, either card of the pair can be the first one dealt.
function* countFinishes(hole,rival,board) {
  if (![hole,rival,board].every(Array.isArray) || hole.length!==2 || rival.length!==2 ||
      ![3,4].includes(board.length)) throw Error('Incomplete all-in cards.');
  const known=[...hole,...rival,...board];
  if (!known.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c)) ||
      new Set(known).size!==known.length) throw Error('Invalid all-in cards.');
  const unseen=Array.from('cdhs').flatMap(s=>Array.from('AKQJT98765432',r=>r+s))
    .filter(c=>!known.includes(c));
  const blank=()=>({wins:0,ties:0,losses:0});
  const result={...blank(),byCard:Object.fromEntries(unseen.map(c=>[c,blank()]))};
  const flop=board.length===3;
  let n=0;
  for (let i=0;i<unseen.length;i++) {
    const first=flop?i+1:0, end=flop?unseen.length:1;
    for (let j=first;j<end;j++) {
      const next=flop?[unseen[i],unseen[j]]:[unseen[i]];
      const {sign}=showdownScores([...board,...next]).against(hole,rival);
      const outcome=sign>0?'wins':sign<0?'losses':'ties';
      result[outcome]++;
      for (const c of next) result.byCard[c][outcome]++;
      if (++n%32===0) yield n;
    }
  }
  return result;
}

function savedBetExample(h,frames,opening) {
  const value=opening || checkedRiverExample(h,frames);
  if (!value) return '';
  return riverExamples.render(value.pot,value.bet,false,!opening);
}

function riverOpeningPanel({pot,bet,net,check,change,raised}) {
  const actual=`<div class="row"><span>Result after betting</span><b>${signed(net)}</b></div>`;
  return `<details class="river-opening">
    <summary>River bet versus checking &middot; ${check===null?'No showdown':signed(change)+' chips'}</summary>
    <p>Your opponent checked. You bet ${number(bet)} into ${number(pot)}. Checking would have ended the hand.
    ${raised?'The betting result includes the raise and everything that followed.':''}</p>
    <p>Net chips from the start of the hand</p>
    ${check===null?`${actual}
      <div class="opening-outcomes"></div>
      <p>A fold kept the other hand hidden. These are the possible checking results based on visible cards.
      They do not show how likely each result was.</p>`:`
      <div class="row"><span>Result after checking</span><b>${signed(check)}</b></div>
      ${actual}
      <div class="row"><span>Bet minus check</span><b class="${tone(change)}">${signed(change)}</b></div>
      <p>${!change?'Both hands tied. Both choices returned the same amount.':
        (change>0?'Betting gained ':'Betting cost ')+number(Math.abs(change))+(Math.abs(change)===1?' extra chip':' extra chips')+' on this deal.'}
        One result cannot grade your decision.</p>`}
  </details>`;
}

function closingCallPanel(value) {
  if (!value) return '';
  const {street,call,finalPot,fold,net,change}=value;
  return `<details class="closing-call">
    <summary>${streets[street]} call versus folding &middot; ${signed(change)} chips</summary>
    <p>You called ${number(call)} chips. The final pot was ${number(finalPot)}.
      You needed ${priceDigits(100*call/finalPot)}% of that pot to break even.</p>
    <div class="row"><span>Hand result if you folded</span><b>${signed(fold)}</b></div>
    <div class="row"><span>Hand result after calling</span><b>${signed(net)}</b></div>
    <div class="row"><span>Difference in chips</span><b class="${tone(change)}">${signed(change)}</b></div>
    <p>${net===0?'Splitting the pot recovered the chips you had already paid. ':''}
      This compares the two results on this deal. One result cannot grade your decision.</p>
  </details>`;
}

function finishLine(label,counts) {
  const {wins,ties,losses}=counts;
  const n=wins+ties+losses;
  const share=(100*(wins+ties/2)/n).toFixed(2);
  return `<div class="finish-line"><div class="row"><strong>${label}</strong><b>${share}% share</b></div>
    <div class="river-bar" aria-hidden="true"><i style="flex:${wins}"></i><i style="flex:${ties}"></i><i style="flex:${losses}"></i></div>
    <div class="river-legend"><span>Wins <b>${wins}</b></span><span>Ties <b>${ties}</b></span><span>Losses <b>${losses}</b></span></div></div>`;
}

// Net chips at each step, in units of 1/1980 chip. An example turn never
// inherits the recorded river. A turn all-in has no earlier comparison.
function boardChanges(flop,turn,profit) {
  const scale=1980;
  function net({wins,ties,losses},n) {
    if (wins+ties+losses!==n || ![wins,ties,losses].every(x=>Number.isSafeInteger(x) && x>=0))
      throw Error('Invalid final board count.');
    return (wins-losses)*20000*(scale/n);
  }
  const after=net(turn,44);
  const before=flop?net(flop,990):after;
  if (profit!==null && ![-20000,0,20000].includes(profit)) throw Error('Invalid all-in net.');
  const final=profit===null?null:profit*scale;
  return {scale,before,after,turn:flop?after-before:null,
    river:final===null?null:final-after,change:final===null?null:final-before};
}

function boardAmount(units,scale) {
  const sign=units<0?'-':units>0?'+':'';
  const rounded=Math.floor((2*Math.abs(units)+scale)/(2*scale));
  const magnitude=units && !rounded?'&lt;0.01':number(rounded/100);
  return `<b class="${tone(units)}">${sign}${magnitude} BB</b>`;
}

function cardChangesPanel(flop,turn,turnCard,riverCard,profit) {
  const changes=boardChanges(flop,turn,profit);
  const amount=n=>boardAmount(n,changes.scale);
  const row=(label,value)=>`<div class="row"><span>${label}</span>${amount(value)}</div>`;
  const example=changes.river===null;
  return `<details class="card-changes">
    <summary>${example?'How did this example turn change the average?':'How did each card change the result?'}</summary>
    ${flop?row('Flop average',changes.before)+row((example?'Example turn ':'Turn ')+card(turnCard),changes.turn):''}
    ${row('Turn average',changes.after)}
    ${example?'':row('River '+card(riverCard),changes.river)+row('Actual result',profit*changes.scale)}
    <p>${example?'This example ends at the turn. The average includes all 44 possible rivers.':
      'Each card shows the change from the previous average. Averages include all possible remaining boards.'}
      ${flop?'Each amount uses the exact counts before rounding.':''}</p>
  </details>`;
}

function allInBalance(counts,net,locked) {
  const {wins,ties,losses}=counts;
  const n=wins+ties+losses;
  // Net result at equal 200 BB stacks. A split recovers all committed chips.
  const total=(wins-losses)*20000;
  const amount=chips=>{
    const magnitude=Math.abs(chips);
    if (!magnitude) return '0 BB';
    const prefix=chips<0?'-':'+';
    const rounded=Math.floor((2*magnitude+n)/(2*n));
    return prefix+(magnitude<n?'&lt;0.01':number(rounded/100))+' BB';
  };
  const delta=net*n-total;
  return `<div class="allin-net">
    <b>${locked===0?'After the actual flop':'When both players went all-in'}</b>
    <div class="row"><span>Average net</span><strong>${amount(total)}</strong></div>
    <div class="row"><span>Actual net</span><strong>${amount(net*n)}</strong></div>
    <div class="row"><span>Difference</span><strong class="${tone(delta)}">${amount(delta)}</strong></div>
    <p>Each win adds 200 BB. Each loss costs 200 BB. A split counts as zero.
      The average covers all ${n} possible finishes from this point.</p></div>`;
}

// Compare only actual all-in calls with complete boards from the decision street.
// Preflop counts start from a later flop, so they cannot price that call.
function allInPrice(counts,closing) {
  if (!closing || ![1,2].includes(closing.street)) return null;
  const {wins,ties,losses}=counts, {street,call,finalPot,fold}=closing;
  const n=wins+ties+losses;
  if (n!==(street===1?990:44) || ![wins,ties,losses].every(x=>Number.isInteger(x) && x>=0) ||
      finalPot!==40000 || !Number.isInteger(call) || call<=0 || call>20000 ||
      fold!==call-finalPot/2) return null;
  // Keep chip sums exact. Each split returns half the final pot.
  const receipts=(wins*2+ties)*(finalPot/2);
  return {n,share:receipts/(n*finalPot),required:call/finalPot,margin:receipts-n*call};
}

// Compare each eligible call with folding, using only the board at that call.
// 1,980 is divisible by 990 and 44. It weights calls equally across streets,
// keeps split pots exact and avoids rounding each result before summing.
function* allInCallAudit(rows) {
  const scale=1980, calls=[];
  let actual=0, expected=0;
  for (const {h,frames,index,matches} of rows) {
    const last=frames.at(-1);
    if (!last || ![1,2].includes(last.street) || last.actor!==h.seat ||
        (matches && !matches.includes(frames.length-1))) continue;
    const closing=closingCall(h,frames,matches);
    if (!closing || closing.finalPot!==40000) continue;
    const counts=yield* countFinishes(h.hole,h.villain,last.board);
    const price=allInPrice(counts,closing);
    if (!price) throw Error('Invalid all-in comparison.');
    const played=closing.change*scale;
    const average=price.margin*(scale/price.n);
    calls.push({index,street:last.street,call:last.call,actual:played,expected:average,
      difference:played-average});
    actual+=played;
    expected+=average;
  }
  return {scale,calls,actual,expected,difference:actual-expected};
}

function allInPricePanel(counts,closing,example=false) {
  const result=allInPrice(counts,closing);
  if (!result) return '';
  const {n,share,required,margin}=result;
  const magnitude=Math.abs(margin)/n;
  const amount=magnitude<0.01?'&lt;0.01':number(+magnitude.toFixed(2));
  const verdict=!margin?'Calling and folding broke even.':
    (margin>0?'Calling':'Folding')+' averaged '+amount+(magnitude===1?' chip':' chips')+' more.';
  return `<div class="allin-net allin-price">
    <b>${example?'Hand A &middot; Call':'Your '+streets[closing.street].toLowerCase()+' call'} versus folding</b>
    <div class="row"><span>Needed to break even</span><b>${priceDigits(100*required)}%</b></div>
    <div class="row"><span>Share against this hand</span><b>${(100*share).toFixed(2)}%</b></div>
    <p><b>${verdict}</b> Across ${n} finishes, your average payout was
      ${number(+(share*closing.finalPot).toFixed(2))} chips. Calling cost ${number(closing.call)} chips.</p>
    <details><summary>Check the calculation</summary>
      <p>Minimum share &middot; ${number(closing.call)} / ${number(closing.finalPot)} = ${priceDigits(100*required)}%.</p>
      <p>Hand share &middot; (${counts.wins} wins + ${counts.ties} splits / 2) / ${n} = ${(100*share).toFixed(2)}%.</p>
      <p>Multiply the exact hand share by ${number(closing.finalPot)} chips. Subtract the cost of calling.
      Earlier bets stay in the pot with either choice.</p>
    </details>
    <p>This compares only the two revealed hands. It cannot grade the call against all possible opponent hands.</p>
  </div>${priceRangePanel(result,closing.call)}`;
}

// Work from the integer sum of payouts, including half a pot for each split.
// Compare whole-chip prices before rounding either the share or the payout.
function priceLimits(receipts,n) {
  const max=19900;
  const last=Math.min(max,Math.floor((receipts-1)/n));
  const first=Math.max(1,Math.floor(receipts/n)+1);
  const equal=receipts%n===0?receipts/n:0;
  return {call:last>0?last:null,equal:equal>=1 && equal<=max?equal:null,fold:first<=max?first:null};
}

function priceRangePanel({margin,n},cost) {
  const receipts=margin+cost*n;
  const limits=priceLimits(receipts,n);
  const button=(title,value)=>value?
    `<button type="button" data-test-cost="${value}">${title} &middot; ${number(value)}</button>`:'';
  return `<details class="test-cost" data-receipts="${receipts}" data-finishes="${n}">
    <summary>When does the price change the answer?</summary>
    <p>Keep the same cards and a 40,000-chip final pot. Test whole-chip prices from 1 to 19,900.
    Earlier bets may limit the prices in a real hand.</p>
    <label>Example call in chips<input type="range" min="1" max="19900" step="1" value="${cost}"></label>
    <div class="cost-result" role="status"></div>
    <div class="cost-options">${button('Highest profitable call',limits.call)}
    ${button('Break even',limits.equal)}${button('Lowest losing call',limits.fold)}
    ${button('Original price',cost)}</div>
    <p>${!limits.call?'No tested call makes a profit.':!limits.fold?'No tested call loses chips.':
      !limits.equal?'No whole-chip price breaks even.':'At the break-even price both actions pay the same.'}
    These examples leave your answer unchanged.</p>
  </details>`;
}

function setupPriceRange(box) {
  if (!box.open || !box.isConnected || box.dataset.ready) return;
  const slider=box.querySelector('input');
  const n=Number(box.dataset.finishes), receipts=Number(box.dataset.receipts);
  const result=box.querySelector('.cost-result');
  function show() {
    const cost=slider.valueAsNumber, gap=receipts-cost*n;
    const chips=number(cost)+(cost===1?' chip':' chips');
    const amount=Math.abs(gap)/n;
    const display=amount<0.01?'&lt;0.01':number(+amount.toFixed(2));
    slider.setAttribute('aria-valuetext',chips);
    result.innerHTML=`<div class="row"><span>Call ${chips}</span><b>Need ${+(cost/400).toFixed(4)}%</b></div>
      <b class="${tone(gap)}">${gap===0?'Both actions pay the same.':
        (gap>0?'Call':'Fold')+' earns '+display+(amount===1?' chip':' chips')+' more on average.'}</b>`;
    box.querySelectorAll('[data-test-cost]').forEach(b=>
      b.setAttribute('aria-pressed',String(Number(b.dataset.testCost)===cost)));
  }
  slider.oninput=show;
  box.onclick=e=>{
    const option=e.target.closest('[data-test-cost]');
    if (!option) return;
    slider.value=option.dataset.testCost;
    show();
  };
  box.dataset.ready='true';
  show();
}

function fromTurn(left,right,turnBoard) {
  const steps=countFinishes(left,right,turnBoard);
  let state=steps.next();
  while (!state.done) state=steps.next();
  return state.value;
}

function rankedTurns(flop) {
  const buckets=new Map();
  for (const [code,counts] of Object.entries(flop.byCard)) {
    const {turn,scale}=boardChanges(flop,counts,null);
    if (!buckets.has(turn)) buckets.set(turn,{turn,scale,share:(counts.wins+counts.ties/2)/44,cards:[]});
    buckets.get(turn).cards.push(code);
  }
  return [...buckets.values()].sort((a,b)=>b.turn-a.turn);
}

function turnMenu(flop,selected,shareOnly=false) {
  const groups=rankedTurns(flop);
  const count=sign=>groups.reduce((n,g)=>n+(Math.sign(g.turn)===sign?g.cards.length:0),0);
  const suit={c:'Clubs',d:'Diamonds',h:'Hearts',s:'Spades'};
  const entry=c=>`<button type="button" data-turn="${c}" aria-pressed="${c===selected}"
    aria-label="${c[0]==='T'?'10':c[0]} of ${suit[c[1]]}">${card(c)}</button>`;
  const band=g=>`<div class="turn-band"><div class="row"><span>${(g.share*100).toFixed(2)}% share</span>
    ${shareOnly?(g.turn>0?'Higher':g.turn<0?'Lower':'Same'):boardAmount(g.turn,g.scale)}</div><div class="turn-cards">${g.cards.map(entry).join('')}</div></div>`;
  return `<details class="possible-turns">
    <summary>Compare all 45 turns</summary>
    <p>${shareOnly?'Choose a turn to keep both hands and update the comparison. Each group compares your share with the flop average.':
      'Choose a turn to explore its 44 rivers. Each group shows its pot share and the change from the flop average.'}</p>
    <p>Higher ${count(1)} &middot; Same ${count(0)} &middot; Lower ${count(-1)}</p>
    ${groups.map(band).join('')}
  </details>`;
}

function setupTurnMenu(box,select,choose) {
  const menu=box.querySelector('.possible-turns');
  function update(turn) {
    select.value=turn;
    menu.querySelectorAll('[data-turn]').forEach(button=>
      button.setAttribute('aria-pressed',String(button.dataset.turn===turn)));
    choose(turn);
  }
  menu.onclick=e=>{
    const button=e.target.closest('[data-turn]');
    if (!button) return;
    update(button.dataset.turn);
    menu.open=false;
    select.focus({preventScroll:true});
    select.scrollIntoView({block:'start'});
  };
  select.onchange=()=>update(select.value);
  return update;
}

function riverMenu(counts,quiz=false) {
  const suit={c:'Clubs',d:'Diamonds',h:'Hearts',s:'Spades'};
  const row=(key,title)=>{
    const options=Object.keys(counts.byCard).filter(c=>counts.byCard[c][key]);
    if (!options.length) return '';
    return `<div data-finish="${key}"><b>${title} (${options.length})</b>
      <div class="finish-cards">${options.map(c=>`<button type="button" data-river="${c}" aria-pressed="false"
        aria-label="${c[0]==='T'?'10':c[0]} of ${suit[c[1]]}">${card(c)}</button>`).join('')}</div></div>`;
  };
  return `<details class="possible-rivers"><summary>See all 44 rivers</summary>
        <p>Choose a river to compare both hands.</p>
        ${row('wins',quiz?'Hand A wins':'You win')}${row('ties','Split pot')}${row('losses',quiz?'Hand B wins':'Opponent wins')}
      </details>
      <div class="river-pick"></div>`;
}

function chooseRiver(box,counts,left,right,turnBoard,actual=null,quiz=false) {
  const menu=box.querySelector('.possible-rivers');
  menu.onclick=event=>{
    const choice=event.target.closest('[data-river]');
    if (!choice) return;
    const selected=choice.dataset.river;
    if (!Object.hasOwn(counts.byCard,selected)) return;
    const board=[...turnBoard,selected];
    const example=selected!==actual;
    const result=compareShowdown(left,right,board);
    const pick=box.querySelector('.river-pick');
    pick.innerHTML=cards(board)+bestFiveDetails(result,board,example?'example river':'actual river',quiz,true);
    menu.querySelectorAll('[data-river]').forEach(b=>b.setAttribute('aria-pressed',b===choice));
    menu.open=false;
    const summary=pick.querySelector('summary');
    summary.focus({preventScroll:true});
    pick.scrollIntoView({block:'nearest'});
  };
}

function countFlopAsync(left,right,flop,active,show) {
  runBoardCount(countFinishes(left,right,flop),active,show);
}

function runBoardCount(steps,active,show) {
  function advance() {
    if (!active()) return;
    const until=performance.now()+8;
    do {
      const state=steps.next();
      if (state.done) return show(state.value);
    } while (performance.now()<until);
    requestAnimationFrame(advance);
  }
  requestAnimationFrame(advance);
}

function setupFinishes(panel,h,locked,closing) {
  const box=panel.querySelector('[role=status]');
  const flop=h.board.slice(0,3), actual=h.board[3], river=h.board[4];
  const suit={c:'Clubs',d:'Diamonds',h:'Hearts',s:'Spades'};
  let started=false, fromFlop;
  function renderTurn(turn) {
    const counts=fromTurn(h.hole,h.villain,[...flop,turn]);
    const original=turn===actual;
    box.querySelector('.turn-view').innerHTML=`${cards([...flop,turn])}
      ${finishLine(original?'Turn':'Example turn',counts)}
      ${riverMenu(counts)}
      ${original?`<div class="actual-river">Actual river ${card(river)}
        <b>${h.profit>0?'You won':h.profit<0?'You lost':'Split pot'}</b></div>`:
        '<p>Example only. Your saved hand stays the same.</p>'}`;
    const changes=box.querySelector('.board-changes');
    const expanded=changes.querySelector('details')?.open;
    changes.innerHTML=cardChangesPanel(fromFlop,counts,turn,river,original?h.profit:null);
    if (expanded) changes.querySelector('details').open=true;
    const balance=box.querySelector('.allin-balance');
    if (!original) balance.replaceChildren();
    else {
      const finishes=locked===2?counts:fromFlop;
      balance.innerHTML=allInBalance(finishes,h.profit,locked)+allInPricePanel(finishes,closing);
    }
    const reset=box.querySelector('.restore-turn');
    if (reset) reset.hidden=original;
    chooseRiver(box,counts,h.hole,h.villain,[...flop,turn],original?river:null);
  }
  function show(counts) {
    fromFlop=counts;
    const options=counts?Object.keys(suit).map(s=>`<optgroup label="${suit[s]}">${Object.keys(counts.byCard)
      .filter(c=>c[1]===s).map(c=>`<option value="${c}" ${c===actual?'selected':''}>${c[0]==='T'?'10':c[0]} ${suit[s]}</option>`).join('')}</optgroup>`).join(''):'';
    box.innerHTML=`<p>${locked===0?'All-in before the flop.':'All-in on the '+streets[locked].toLowerCase()+'.'}
      ${locked===0?'The comparison starts after the flop. ':''}
      Both players showed their cards. A split pot counts as half a win.</p>
      ${counts?finishLine('Flop',counts)+`<p>990 possible finishes from the flop. Try a different turn to see how the last card matters.</p>
      ${turnMenu(counts,actual)}
      <label>Turn card<select>${options}</select></label>
      <button type="button" class="restore-turn" hidden>Restore turn</button>`:''}
      <div class="turn-view"></div><div class="board-changes"></div><div class="allin-balance"></div>
      <p>These shares use the two actual hands. Your opponent's cards were unknown during play.</p>`;
    renderTurn(actual);
    if (counts) {
      const select=box.querySelector('select');
      const choose=setupTurnMenu(box,select,renderTurn);
      box.querySelector('.restore-turn').onclick=()=>{
        choose(actual);
        select.focus({preventScroll:true});
      };
    }
  }
  panel.ontoggle=()=>{
    if (!panel.open || started) return;
    started=true;
    if (locked===2) return show(null);
    box.textContent='Counting 990 possible finishes...';
    countFlopAsync(h.hole,h.villain,flop,()=>{
      if (!panel.open) started=false;
      return panel.open && reviewActive(panel);
    },show);
  };
}

// Use only the player's cards and the board at this decision. Keep both on this device.
function relatedButton(hole,frame) {
  if (!frame || !Array.isArray(statusInfo?.relatedChoices)) return '';
  const {actor,street,board,pot,call}=frame;
  if (!statusInfo.relatedChoices.includes(street+':'+(call?'facing':'free')) ||
      !Array.isArray(board) || board.length!==street+2 || !Array.isArray(hole) || hole.length!==2) return '';
  const cards=[...hole,...board];
  if (new Set(cards).size!==cards.length || !cards.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c))) return '';
  const target={street,seat:actor,pot,call,strength:showdownScores(board).best(hole).label};
  return `<button type="button" data-related="${esc(JSON.stringify(target))}">Practice a similar decision</button>`;
}

document.addEventListener('click', event=>{
  const button=event.target.closest('button[data-related]');
  if (!button || busy) return;
  const related=JSON.parse(button.dataset.related);
  if ($('dialog').open) $('dialog').close();
  resetFilters();
  filters.street=String(related.street);
  filters.situation=related.call?'facing':'free';
  location.hash='practice';
  request('drill',{related});
});

function preferUnansweredMatch(result,body) {
  const peers=result.alternatives ?? [];
  delete result.alternatives;
  const pending=new Set(unanswered());
  const seen=new Set([result.key]);
  const candidates=[{...result}];
  if (!Array.isArray(peers)) throw Error('Invalid related questions.');
  for (const row of peers) {
    if (!validDrill(row) || !matchesDrillRequest(row,body) || seen.has(row.key))
      throw Error('Invalid related question.');
    seen.add(row.key);
    candidates.push(row);
  }
  const available=candidates.filter(q=>pending.has(q.key));
  const pick=available[0] || candidates[0];
  for (const k of ['key','seat','street','pot_type','pot','stacks','actions','hole','board','history'])
    result[k]=pick[k];
  result.moreRelated=available.slice(1).map(q=>q.key);
}

function anotherMatch(h) {
  if (!h.related || !h.moreRelated?.length) return '';
  const pending=new Set(unanswered());
  if (!h.moreRelated.some(k=>pending.has(k))) return '';
  return `<button type="button" data-related="${esc(JSON.stringify(h.related))}">Try another close match</button>`;
}

function compareCallPrices(h) {
  if (h.street!==3 || !h.related?.call) return '';
  const call=h.stacks[h.seat]-h.stacks[1-h.seat];
  const price=spot=>priceDigits(100*spot.call/(spot.pot+spot.call))+'%';
  return `<details class="price-pair"><summary>Compare the two river calls</summary>
    <p>Use the same example share of the pot for both calls. A tie counts as half a win.</p>
    <div class="pot-equity">
      <label for="price-share">Example share <b>25%</b></label>
      <input type="range" min="0" max="100" step="0.1" value="25" id="price-share" aria-valuetext="25%">
      <p>Original &middot; Break-even share ${price(h.related)}</p>
      <output for="price-share" id="price-before">${priceValue(h.related,false,250)}</output>
      <p>New drill &middot; Break-even share ${price({call,pot:h.pot})}</p>
      <output for="price-share" id="price-after">${priceValue({call,pot:h.pot},false,250)}</output>
      <small>This example compares calling with folding. The cards and opponent hands can differ.
      Only the new drill has solver values.</small>
    </div></details>`;
}

document.addEventListener('input',({target})=>{
  if (target.id!=='price-share' || !grade || !drill?.related) return;
  const ticks=Math.round(target.valueAsNumber*10);
  const text=ticks/10+'%';
  target.setAttribute('aria-valuetext',text);
  $('.price-pair label b').textContent=text;
  const call=drill.stacks[drill.seat]-drill.stacks[1-drill.seat];
  $('#price-before').textContent=priceValue(drill.related,false,ticks);
  $('#price-after').textContent=priceValue({call,pot:drill.pot},false,ticks);
});

function relatedSummary(h) {
  if (!h?.related) return '';
  const cost=h.stacks[h.seat]-h.stacks[1-h.seat];
  const line=(name,seat,kind,pot,call)=>`<div><b>${name}</b> ${seats[seat]} &middot; ${esc(kind)} &middot;
    ${call?'Call '+number(call/100)+' BB &middot; Pot after call ': 'Can check &middot; Pot '}${number((pot+call)/100)} BB${call && h.street===3?' &middot; Break even at '+priceDigits(100*call/(pot+call))+'%':''}</div>`;
  const t=h.related;
  return `<section class="related-summary" aria-label="Related solver drill">
    <strong>${streets[h.street]} practice</strong> Only the new drill gets a solver grade.
    ${line('Original',t.seat,t.strength,t.pot,t.call)}
    ${line('New drill',h.seat,showdownScores(h.board).best(h.hole).label,h.pot,cost)}
    </section>`;
}

const filters = {street:'',seat:'',pot_type:'',strength:'',situation:'',minimum:''};
function resetFilters() {
  for (const key of Object.keys(filters)) filters[key] = '';
}
function nextDrill(reset=false) {
  const cursor = (!reset && drill?.cursor) || {seed:Math.floor(Math.random()*2**32),index:0,offset:0};
  return request('drill',{filters:{...filters},previous:drill?.key||'',cursor});
}
let drillFiltersOpen=false;
function filterPanel(){
  const choices = drill?.choices;
  const select = (key,options)=>`<select data-filter="${key}" aria-label="${options[0][1]}">${options.map(([value,title])=>{
    const unavailable = value && choices && !choices[key]?.[value];
    return `<option value="${esc(value)}" ${filters[key]===value?'selected':''} ${unavailable?'disabled':''}>${esc(title)}</option>`;
  }).join('')}</select>`;
  const types = Object.entries(choices?.strength || {}).sort(([a],[b])=>a.localeCompare(b));
  if (filters.strength && !types.some(([v])=>v===filters.strength)) types.push([filters.strength,0]);
  return `<div class="filters" id="drill-filters">
    ${select('street',[['','All streets'],['1','Flop'],['2','Turn'],['3','River']])}
    ${select('seat',[['','Both seats'],['0','Big blind'],['1','Small blind']])}
    ${select('pot_type',[['','All pots'],['srp200_lab','Single raise'],['3bp200_lab','3-bet']])}
    ${select('situation',[['','All decisions'],['facing','Facing a wager'],['free','Can check']])}
    ${select('minimum',[['','Any pot size'],...['10','20','50'].map(v=>
      [v,v+'+ BB'+(choices?.minimum?' ('+(choices.minimum[v]||0)+')':'')])])}
    ${select('strength',[['','All hand types'],...types.map(([v,n])=>[v,v+' · '+n])])}
    ${Object.values(filters).some(Boolean)?'<button data-do="clear-drills">Clear filters</button>':''}
    <small>${drill?.position?(drill.pool===1?'One matching drill':'No repeats within a round'):''}</small></div>
    ${filters.minimum && drill?practicePot(drill):''}`;
}

function practicePot(h) {
  const add=h.stacks[h.seat]-h.stacks[1-h.seat];
  const total=h.pot+add;
  return `<p class="practice-pot">${add?'After calling':'After checking'} &middot; <strong>${number(total)} chips</strong>
    (${number(total/100)} BB). The size filter includes the call.</p>`;
}
// All displayed amounts come from the public betting history, before grading.
function drillAmounts(h) {
  const paid=drillStreetBets(h);
  const mine=paid[h.seat], other=paid[1-h.seat], price=other-mine;
  return h.actions.map(label=>{
    const returned=label==='Fold'?price:0;
    const wager=label.startsWith('Raise ') || label.startsWith('Bet ');
    const total=wager?Number(label.split(' ')[1]):label==='Call'?other:mine;
    const added=total-mine, reply=wager?total-other:0;
    return {added,reply,returned,left:h.stacks[h.seat]-added,pot:h.pot+added+reply-returned};
  });
}

function practiceChips(h) {
  const rows=drillAmounts(h);
  return `<details class="drill-chips"><summary>Compare chip totals</summary>
    <p>The pot already includes all chips on the table. For a bet or raise, assume the opponent calls.</p>
    ${rows.map((r,i)=>`<div>
      <b>${esc(drillAction(h,h.actions[i]))}</b>
      <span>Add ${number(r.added)} &middot; ${number(r.left)} left</span>
      ${r.returned?`<span>Return ${number(r.returned)} to opponent</span>`:''}
      ${r.reply?`<span>Opponent calls ${number(r.reply)}</span>`:''}
      <strong>${r.returned?'Matched pot':r.reply || r.added?'Pot after call':'Pot after check'} &middot; ${number(r.pot)}</strong>
    </div>`).join('')}
  </details>`;
}

function game(practice) {
  const h = practice ? drill : hand;
  const remaining = practice && h?.unanswered ? unanswered().length : null;
  const progressLabel = remaining!==null ? number(remaining)+' unanswered' : drill?.position ? `Drill ${number(drill.position)} of ${number(drill.pool)}` :
    statusInfo ? number(statusInfo.drills)+' drills' : '';
  const activeFilters=Object.values(filters).filter(Boolean).length;
  const title = practice ? `<h1>Solver practice</h1>
    <button class="drill-filters-toggle" data-do="drill-filters" aria-controls="drill-filters"
      aria-expanded="${drillFiltersOpen}">Filters${activeFilters?' ('+activeFilters+')':''}</button>
    <span aria-live="polite">${progressLabel}</span>` :
    `<h1>Heads-up Hold’em</h1><label>Next seat <select aria-label="Next seat">${['Random','Big blind','Small blind'].map((name,i)=>`<option value="${i?i-1:''}" ${seat===String(i?i-1:'')?'selected':''}>${name}</option>`).join('')}</select></label>`;
  const nextAction = remaining===null ? 'drill' : remaining ? 'unanswered' : 'finish-unanswered';
  const nextLabel = remaining!==null ? (remaining?'Next unanswered':'See progress') : h?.position === h?.pool && h?.position ? (h.pool===1?'Repeat drill':'New round') : 'Next drill';
  const buttons = !h ? '' : !practice ? controls() : grade ? `<button class="primary next" data-do="${nextAction}">${nextLabel} →</button>` :
    `<div class="actions">${h.actions.map((label,i)=>`<button data-choice="${i}">${esc(drillAction(h,label))}</button>`).join('')}</div>`;
  return `<div class="heading">${title}</div>${practice?filterPanel()+relatedSummary(h):''}<div class="layout"><section class="game">
    ${h ? table(h,practice) : '<div class="arena empty"><div class="felt"></div><strong>♠</strong></div>'}
    <div class="dock"><small>${practice?(!h?'Solver practice':h.pot_type==='srp200_lab'?'Single raise':'3-bet pot'): 'No-limit · 50 / 100'}</small>
    ${h?buttons:busy?'Dealing…':`<button class="primary" data-do="${practice?'drill':'deal'}">${practice?'Start drill':'Deal hand'}</button>`}
    ${practice && h?practiceChips(h):''}</div></section>
    <aside>${practice ? (grade?feedback():'') + repeatPanel() : tracker()}${h?history(h):''}
      ${practice?`<section class="quiz-intro"><h2>Read the board</h2>
        <p>Pick the winner in 12 examples. Learn how kickers, low aces and split pots work.</p>
        <button data-do="examples">Try 12 showdowns</button>
        <p>Count wins and split pots in eight turn examples.</p>
        <button data-do="rivers">Count winning rivers</button>
        <p>Both hands are visible. Compare ten all-in prices on each street.</p>
        <button data-do="flop-prices">Call or fold on the flop</button>
        <button data-do="turn-prices">Call or fold on the turn</button>
        <p>Find the chips at risk and the fold rate needed for six river bets and raises.</p>
        <button data-do="bluff-prices">Practice river bluff prices</button>
        <p>Separate from your solver score. Your current drill stays open.</p></section>`:''}</aside></div>`;
}
function render() {
  const current = page();
  document.querySelectorAll('nav a').forEach(a => a.hash==='#'+current ? a.setAttribute('aria-current','page') : a.removeAttribute('aria-current'));
  const failure = failures[current];
  $('#error').innerHTML = esc(storageWarning) + (failure?`<div>${esc(failure.message)} ${failure.expired?'':'<button data-do="retry">Retry</button>'}
    ${failure.uncertain?'<p>Retry to check the hand before making another move.</p>':''}
    ${failure.route==='play' && !failure.expired && !failure.uncertain && failure.body.id?'<button data-do="deal">New hand</button>':''}
    ${failure.route==='grade'?'<button data-do="drill">Skip drill</button>':''}</div>`:'');
  $('#view').innerHTML = current==='pots'?potStudy():current==='ranges'?rangeView():current==='progress'?progress():game(current==='practice');
  refreshReviewPanel();
  // Keep an unfinished edit invalid across navigation. Do not silently
  // replace it with the previous legal size, which may have been all-in.
  const field=$('.sizer input[type=number]');
  if (field && invalidSize!==null) {
    field.value=invalidSize;
    setSize(field.valueAsNumber,field);
  }
  $('#view').setAttribute('aria-busy',busy);
  if (busy || failure?.uncertain) {
    document.querySelectorAll('#view button,#view input,#view select').forEach(el=>el.disabled=true);
  }
  const events = $('.events');
  if (events) events.scrollTop = events.scrollHeight;
}
function loadCurrentGame() {
  if (busy) return false;
  if (page()==='play' && !hand && !failures.play) request('play',activeRequest());
  else if (page()==='practice' && !drill && !failures.practice) nextDrill();
  else return false;
  return true;
}
function navigate() {
  syncProgress();
  window.scrollTo(0,0);
  if (!loadCurrentGame()) render();
}
document.addEventListener('click', event=>{
  const button = event.target.closest('main button');
  if (!button || busy) return;
  const d = button.dataset;
  if (d.callReview!=null || d.openingReview!=null || d.finishReview!=null) {
    showReview(saved.hands[Number(d.callReview??d.openingReview??d.finishReview)]);
    const panel=$(d.finishReview!=null?'#review .allin-finish':
      d.callReview!=null?'#review .closing-call':'#review .river-opening');
    if (panel) {
      panel.open=true;
      panel.querySelector('summary').focus({preventScroll:true});
      panel.scrollIntoView({block:'nearest'});
    }
    return;
  }
  if (d.progressJump) {
    const target=document.getElementById(d.progressJump);
    if (!target) return;
    const heading=target.querySelector('h2') || target;
    heading.tabIndex=-1;
    heading.focus({preventScroll:true});
    if (target.id==='progress-title') window.scrollTo(0,0);
    else target.scrollIntoView({block:'start'});
    return;
  }
  if (d.do==='drill-filters') {
    drillFiltersOpen=!drillFiltersOpen;
    button.setAttribute('aria-expanded',String(drillFiltersOpen));
    return;
  }
  if (d.do==='bluff-prices') return startPrices(bluffExamples());
  if (d.do==='practice-report') return exportPractice();
  if (d.do==='sync-progress') { syncProgress(); return render(); }
  if (d.do==='reload-ranges') return fetchRanges();
  if (d.do==='retry') {
    const failure=failures[page()];
    if (!failure) return;
    checkStatus();
    return request(failure.route,failure.body,failure.unansweredOnly);
  }
  if (d.do==='hand-list') {
    listOnly=!listOnly;
    const recent=button.closest('#recent-hands');
    recent.querySelector('#hand-filters').hidden=listOnly;
    recent.querySelector('#hand-tools').hidden=listOnly;
    recent.querySelector('.list-filters').hidden=!listOnly;
    button.textContent=listOnly?'Show tools':'List only';
    button.setAttribute('aria-expanded',String(!listOnly));
    return;
  }
  if (d.clearRecent!=null && Object.hasOwn(defaultReviewFilters,d.clearRecent)) {
    reviewFilters[d.clearRecent]=defaultReviewFilters[d.clearRecent];
    return updateRecent(d.clearRecent);
  }
  if (d.pageStep!=null) return setHandPage(button);
  if (d.potExtreme!=null) {
    const bands=resultBands(reviewRows(saved.hands,reviewFilters));
    const selected=potExtremes(bands).find(e=>e.outcome===d.potExtreme);
    if (selected) startReplay(selected.rows);
    return;
  }
  if (d.potGroup!=null) {
    if (!['small','large'].includes(d.potGroup) || !['wins','losses','splits'].includes(d.outcome)) return;
    const bands=resultBands(reviewRows(saved.hands,reviewFilters));
    const selected=bands[d.potGroup][d.outcome];
    if (selected.length) startReplay(selected);
    return;
  }
  if (d.secondReplay!=null || d.do==='second-prices' || d.do==='wager-pairs') {
    const rows=selectedSecondWagers(button.closest('.second-wagers'));
    if (!rows.length) return;
    if (d.do==='second-prices') return startPrices(priceQuestions(rows),true);
    if (d.do==='wager-pairs') return startReplay(rows.map(r=>wagerReplay(r)));
    const entry=rows.find(r=>String(r.index)===d.secondReplay);
    if (entry) startReplay([wagerReplay(entry,true)]);
    return;
  }
  if (d.lossHand!=null || d.firstReplay!=null || d.continuation!=null || d.afterRaise!=null || d.do==='first-prices') {
    const rows=firstWagers(reviewRows(saved.hands,reviewFilters),firstPriceLimit(reviewFilters));
    if (d.lossHand!=null) {
      const loss=lossPayments(rows).find(r=>String(r.entry.index)===d.lossHand);
      const payment=loss?.payments.find(p=>String(p.step)===d.payment);
      if (payment) startReplay([{...loss.entry,matches:[payment.step]}]);
      return;
    }
    if (d.do==='first-prices') return rows.length?startPrices(priceQuestions(rows)):undefined;
    if (d.afterRaise!=null) {
      const subset=afterRaise(rows).find(g=>g.reply===d.afterRaise);
      if (subset?.rows.length) startReplay(subset.rows);
      return;
    }
    const selected=d.continuation!=null?rows.filter(r=>r.reply===d.continuation):
      rows.filter(r=>d.firstReplay==='all' || String(r.index)===d.firstReplay);
    if (selected.length) startReplay(selected);
    return;
  }
  if (d.do==='replay') return startReplay(reviewRows(saved.hands,reviewFilters).filter(r=>r.frames.length));
  if (d.do==='examples') return boardQuiz(boardExamples());
  if (d.do==='rivers') return riverQuiz();
  if (d.do==='flop-prices') return riverQuiz(null,true,1);
  if (d.do==='turn-prices') return riverQuiz(null,true);
  if (d.do==='personal-allin-prices') return riverQuiz(savedAllInPrices(reviewRows(saved.hands,reviewFilters)),true);
  if (d.do==='personal-rivers') return riverQuiz(allInQuestions(reviewRows(saved.hands,reviewFilters)));
  if (d.do==='showdowns') return startShowdowns(reviewRows(saved.hands,reviewFilters));
  if (d.do==='saved-pre') return practicePreflop(savedPreflop(charts,reviewRows(saved.hands,reviewFilters)));
  if (d.do==='prices' || d.do==='price-both') {
    const questions=priceQuestions(reviewRows(saved.hands,reviewFilters));
    if (questions.length) startPrices(questions,d.do==='price-both');
    return;
  }
  if (d.do==='all-hands') {
    Object.assign(reviewFilters,defaultReviewFilters);
    return updateRecent('result');
  }
  if (d.do==='deal') return request('play',newDeal());
  if (d.do==='drill') return nextDrill();
  if (d.do==='finish-unanswered') {
    drill=grade=chosen=null;
    location.hash='progress';
    return;
  }
  if (d.do==='unanswered') {
    const pool = unanswered();
    if (!pool.length) { location.hash='progress'; return; }
    resetFilters();
    location.hash='practice';
    return request('drill',{key:pool[Math.floor(Math.random()*pool.length)]},true);
  }
  if (d.do==='clear-drills') { resetFilters(); return nextDrill(true); }
  if (d.do==='large-drills') {
    resetFilters();
    filters.minimum='20';
    location.hash='practice';
    return nextDrill(true);
  }
  if (d.do==='river-drills') {
    resetFilters();
    filters.street='3';
    filters.situation='facing';
    location.hash='practice';
    return nextDrill(true);
  }
  if (d.strength) {
    resetFilters();
    filters.strength = d.strength;
    location.hash = 'practice';
    return nextDrill(true);
  }
  if (d.pairRetry!=null) {
    const {items,which}=pairSelection(button.closest('.practice-pairs'));
    const top=higherPair(items,which);
    if (top && top.id===d.pairRetry) {
      resetFilters();
      location.hash='practice';
      request('drill',{key:top.key});
    }
    return;
  }
  if (d.do==='repeat' || d.mistake!=null) {
    const item = d.mistake!=null ? saved.queue[+d.mistake] : reviewStatus().first;
    if (item) { resetFilters(); location.hash = 'practice'; request('drill',{key:item.key}); }
    return;
  }
  if (d.choice!=null) {
    const {key,street,seat,hole,board,pot,stacks,history=[],actions,pot_type} = drill;
    const question = {key,street,seat,hole,board,pot,stacks,history,actions,pot_type};
    return request('grade',{key,index:+d.choice,question});
  }
  if (d.review!=null || d.do==='review') {
    showReview(d.review!=null?saved.hands[+d.review]:hand,Number(d.studyPrice));
    if (d.review!=null && (d.botMove!=null || reviewFilters.ending==='early')) {
      const box=d.botMove!=null?$(`#review .bot-choice[data-choice="${Number(d.botMove)}"]`):$('#review .allin-finish');
      if (box) {
        box.open=true;
        box.querySelector('summary').focus({preventScroll:true});
        box.scrollIntoView({block:'start'});
      }
    }
    return;
  }
  if (d.size!=null) return setSize(+d.size);
  if (d.do==='size' && invalidSize!==null) return;
  if (d.action || d.do==='size') request('play',{id:hand.id,seq:hand.seq,action:d.action || sizedToken()});
});
function setSize(value, source) {
  const valid = Number.isInteger(value) && value>=hand.min_to && value<=hand.max_to;
  if (valid) size = value;
  invalidSize=valid?null:(source?.value??'');
  const button = $('[data-do="size"]');
  button.disabled = !valid;
  $('.sizer input[type=number]').setAttribute('aria-invalid', String(!valid));
  $('#size-preview').textContent = valid ? sizePreview()
    : `Enter a whole chip total from ${number(hand.min_to)} to ${number(hand.max_to)}.`;
  button.textContent = valid ? actionName(sizedToken()) : hand.min_to+' – '+hand.max_to;
  document.querySelectorAll('.sizer input').forEach(el=>{ if (el!==source && valid) el.value=size; });
  document.querySelectorAll('[data-size]').forEach(el=>el.setAttribute('aria-pressed',valid && +el.dataset.size===size));
}
document.addEventListener('input', ({target})=>{
  if (target.matches('select[aria-label="Next seat"]')) seat=target.value;
  if (target.matches('.sizer input')) setSize(target.valueAsNumber,target);
});
window.addEventListener('hashchange',navigate);
document.addEventListener('visibilitychange',()=>{
  if (!document.hidden) refreshReviewPanel();
});


let charts, rangeError = '', line = 0, combo = 'AKs';
// JavaScript lists integer-like keys (22 through 99) before string keys.
const ranks = Array.from('AKQJT98765432');
const labels = ranks.flatMap((a,i)=>ranks.map((b,j)=>i===j?a+b:i<j?a+b+'s':b+a+'o'));
function validChart(c) {
  const validToken = t => typeof t==='string' && /^(fold|check|call|(raise|allin):[1-9][0-9]*)$/.test(t);
  if (!['SB','BB'].includes(c?.position) || !Array.isArray(c.history) || !c.history.every(validToken)
      || !Array.isArray(c.actions) || !c.actions.length || !c.actions.every(validToken)) return false;
  const mixOK = row => Array.isArray(row) && row.length===c.actions.length &&
    row.every(v=>Number.isFinite(v) && v>=0 && v<=1) && Math.abs(row.reduce((a,b)=>a+b,0)-1)<1e-5;
  return mixOK(c.aggregate) && !!c.matrix && Object.keys(c.matrix).length===labels.length &&
    labels.every(label=>mixOK(c.matrix[label]));
}
// The 200 BB no-limp library has four successive raise sizes. Each has a
// separate shove response. Follow the exact labels even if the order changes.
function validChartSet(data) {
  if (!Array.isArray(data) || data.length!==9 || !data.every(validChart)) return false;
  const paths=new Map(data.map(row=>[row.history.join('/'),row]));
  if (paths.size!==data.length) return false;
  function visit(path,high,minRaise) {
    const node=paths.get(path.join('/'));
    if (!node || node.position!==(path.length%2?'BB':'SB')) return false;
    const {actions}=node;
    if (actions[0]!=='fold' || (path.length && actions[1]!=='call')) return false;
    if (high===20000 || path.length===4) return actions.length===2;
    const raise=actions.at(-2);
    if (actions.length!==(path.length?4:3) || actions.at(-1)!=='allin:20000' ||
        !raise.startsWith('raise:')) return false;
    const total=Number(raise.split(':')[1]);
    return total>=high+minRaise && total<20000 &&
      visit([...path,raise],total,total-high) && visit([...path,'allin:20000'],20000,0);
  }
  return visit([],100,100);
}
// Multiply only the acting seat's earlier choices with this hand. The
// opposing seat's private cards and action frequencies are not conditioned here.
function earlierRaises(data,node,hand) {
  const byPath=new Map(data.map(row=>[row.history.join('/'),row]));
  let probability=1;
  const moves=node.history.map((token,i)=>{
    const row=byPath.get(node.history.slice(0,i).join('/'));
    const own=row.position===node.position;
    const fraction=own?row.matrix[hand][row.actions.indexOf(token)]:null;
    if (own) probability*=fraction;
    return {seat:row.position,token,fraction};
  });
  return {moves,probability};
}
function shuffledHands(list,random=Math.random) {
  const copy=[...list];
  for (let i=copy.length-1;i>0;i--) {
    const j=Math.floor(random()*(i+1));
    [copy[i],copy[j]]=[copy[j],copy[i]];
  }
  return copy;
}

// This tests recall of the most frequent move. These charts contain no action EVs.
function frequentChoice(data,node,hand) {
  const mix=node.matrix[hand];
  const [first,second]=[...mix].sort((a,b)=>b-a);
  if (first-second<.01 || earlierRaises(data,node,hand).probability<.01) return -1;
  return mix.indexOf(first);
}

function preflopRound(data,node,limit=8,random=Math.random) {
  const buckets=new Map();
  for (const hand of labels) {
    const answer=frequentChoice(data,node,hand);
    if (answer<0) continue;
    if (!buckets.has(answer)) buckets.set(answer,[]);
    buckets.get(answer).push({node,hand,answer});
  }
  const groups=[...buckets.values()].map(g=>shuffledHands(g,random));
  const questions=[];
  // Draw from every available answer group before taking a second hand.
  while (questions.length<limit && groups.some(g=>g.length)) {
    for (const group of shuffledHands(groups,random)) {
      if (group.length && questions.length<limit) questions.push(group.pop());
    }
  }
  return shuffledHands(questions,random);
}

function handQuestions(data,hand) {
  return data.map(node=>({node,hand,answer:frequentChoice(data,node,hand)})).filter(q=>q.answer>=0);
}

function preflopSpot(node) {
  const history=node.history;
  const wager=t=>Number(t.split(':')[1]);
  const high=history.length?wager(history.at(-1)):100;
  const paid=history.length>=2?wager(history.at(-2)):node.position==='BB'?100:50;
  return {pot:high+paid,call:high-paid};
}

async function fetchRanges() {
  rangeError = '';
  if (page() === 'ranges') render();
  try {
    const data = await api('ranges');
    if (!validChartSet(data)) {
      throw Error('The local engine returned incomplete preflop ranges.');
    }
    charts = data;
    line = data.findIndex(row=>!row.history.length);
    const slot=$('[data-saved-pre]');
    if (slot) slot.innerHTML=savedPreflopButton(reviewRows(saved.hands,reviewFilters));
  } catch (err) { rangeError = err.message; }
  if (page() === 'ranges') render();
}
const rangeLabel = token => {
  const [kind, chips] = token.split(':');
  if (!chips) return actionName(token);
  return (kind==='allin'?'All-in':'Raise to')+' '+number(+chips/100)+' BB';
};
function preflopComparison(data,h,index) {
  const move=h.history[index];
  if (!data || !move || move.street!==0 || move.seat!==h.seat || !Array.isArray(h.hole) ||
      h.hole.length!==2 || h.hole[0]===h.hole[1] ||
      !h.hole.every(c=>typeof c==='string' && /^[AKQJT2-9][cdhs]$/.test(c))) return null;
  const path=h.history.slice(0,index).map(x=>x.token).join('/');
  const node=data.find(c=>c.history.join('/')===path);
  if (!node || node.position!==['BB','SB'][h.seat]) return null;
  const [a,b]=[...h.hole].sort((x,y)=>ranks.indexOf(x[0])-ranks.indexOf(y[0]));
  const hand=a[0]+b[0]+(a[0]===b[0]?'':a[1]===b[1]?'s':'o');
  return {hand,node,picked:node.actions.indexOf(move.token)};
}

function savedPreflop(data,rows) {
  if (!data) return [];
  const out=[];
  for (const {h,frames,matches} of rows) {
    for (const [i,frame] of frames.entries()) {
      if (frame.street!==0 || frame.actor!==h.seat || (matches && !matches.includes(i))) continue;
      const info=preflopComparison(data,h,i);
      if (!info) continue;
      const {node,hand}=info;
      const answer=frequentChoice(data,node,hand);
      if (answer<0) continue;
      out.push({node,hand,answer,hole:[...h.hole],played:h.history[i].token});
    }
  }
  return out;
}

function savedPreflopButton(rows) {
  const count=savedPreflop(charts,rows).length;
  return count?`<button data-do="saved-pre">Practice saved preflop moves (${count})</button>`:'';
}

function preflopReview(data,h,index) {
  const info=preflopComparison(data,h,index);
  if (!info) return '';
  const {hand,node,picked}=info;
  return `<details class="preflop-compare"><summary>${hand} versus the whole range</summary>
    <p>Preflop Lab &middot; ${node.position} &middot; 200 BB</p>
    <table><thead><tr><th scope="col">Action</th><th scope="col">${hand}</th><th scope="col">Range</th></tr></thead>
      <tbody>${node.actions.map((t,i)=>`<tr><th scope="row">${rangeLabel(t)}
        ${picked===i?'<span>Your move</span>':''}</th>
        <td>${frequency(node.matrix[hand][i])}</td><td>${frequency(node.aggregate[i])}</td></tr>`).join('')}
      </tbody></table>
    ${picked<0?'<p>Your move falls outside this chart. No other move stands in for it.</p>':''}
    <p>Range covers all starting hands for your seat at this decision.
    The percentages show how often the chart takes each action.</p>
    ${earlierPanel(node,hand)}
  </details>`;
}

function earlierPanel(node,hand) {
  if (!node.history.length) return '';
  const {moves,probability}=earlierRaises(charts,node,hand);
  const active=moves.filter(m=>m.fraction!==null);
  const show=n=>n>0 && n<.00001?'&lt;0.001%':n>0 && n<.0001?'&lt;0.01%':frequency(n);
  const seat=node.position;
  return `<div class="earlier-raises">
    <h3>Earlier moves</h3>
    ${moves.map(m=>`<div class="row"><span>${m.seat} &middot; ${rangeLabel(m.token)}</span>
      ${m.fraction===null?'<span>Opponent</span>':`<strong>${show(m.fraction)}</strong>`}</div>`).join('')}
    ${active.length?`<div class="prior-total">
      <b>${seat} with ${hand} &middot; ${show(probability)}</b>
      <p>${probability<.01?'This hand rarely takes this path. ':''}The chart above applies only after these moves.</p>
      <p>We ${active.length>1?'multiply both earlier frequencies':'count the earlier move'} for ${seat} with ${hand}.
      This excludes the deal and the opponent's moves.</p></div>`:
      `<p>This is the first decision for ${seat}.</p>`}
  </div>`;
}

function rangeBars(selected) {
  const colors = selected.actions.map(t=>({call:'#24755e',fold:'#2b3e50',raise:'#a54f52',allin:'#703655'}[t.split(':')[0]]));
  const bars = values => selected.actions.map((t,i)=>`<div class="row"><span><i class="swatch" style="background:${colors[i]}"></i>${rangeLabel(t)}</span><strong>${frequency(values[i])}</strong></div>`).join('');
  return {colors,bars};
}

function rangeHand(selected) {
  const {bars}=rangeBars(selected);
  return `<h2>${combo} <small>${selected.position}</small></h2>${bars(selected.matrix[combo])}
    <p>${combo.length===2?'Pair · 6 combinations':combo.endsWith('s')?'Same suit · 4 combinations':'Different suits · 12 combinations'}</p>${earlierPanel(selected,combo)}`;
}

function handPracticeLabel() {
  const count=handQuestions(charts,combo).length;
  return count?`Practice ${combo} on ${count} ${count===1?'line':'lines'}`:'';
}

function practicePreflop(questions) {
  if (!questions.length) return;
  const panel=$('#review'), dialog=$('dialog');
  $('#review-title').textContent='Preflop practice';
  let index=0, round=1, missed=[];
  function ask() {
    const {node,hand,answer,hole,played}=questions[index];
    const history=node.history.map((t,i)=>(i%2?'BB':'SB')+' '+rangeLabel(t)).join(' &rarr; ');
    const {pot,call}=preflopSpot(node);
    const price=t=>t==='call'?'Call '+number(call/100)+' BB':rangeLabel(t);
    const pair=hole || [hand[0]+'s',hand[1]+(hand.endsWith('s')?'s':'h')];
    panel.innerHTML=`<div class="board-quiz preflop-quiz">
      <small>Round ${round} &middot; Question ${index+1} of ${questions.length}</small>
      <p>${hole?'Saved hand &middot; ':''}${history||'First to act'} &middot; 200 BB starting stacks</p>
      ${cards(pair)}
      <h3>${node.position} &middot; ${hand} &middot; Pot ${number(pot/100)} BB</h3>
      <p>Which move does the chart use most often?</p>
      <div class="quiz-buttons">${node.actions.map((t,i)=>`<button data-pre-pick="${i}">${price(t)}</button>`).join('')}</div>
      <div class="pre-result" role="status"></div>
      <p>Try to recall the chart. Other moves can also be part of its strategy. This score stays in this window.</p>
    </div>`;
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop=0;
    const options=panel.querySelector('.quiz-buttons');
    options.querySelector('button').focus({preventScroll:true});
    options.onclick=e=>{
      const button=e.target.closest('[data-pre-pick]');
      if (!button || !options.isConnected) return;
      const choice=Number(button.dataset.prePick);
      const right=choice===answer, end=index+1===questions.length;
      if (!right) missed.push(questions[index]);
      options.remove();
      const result=panel.querySelector('.pre-result');
      const mix=node.matrix[hand];
      result.innerHTML=`<p tabindex="-1"><strong>${right?'Correct.':'Another move is more frequent.'}</strong>
        You chose ${price(node.actions[choice])} (${frequency(mix[choice])}).</p>
        <b>Most frequent &middot; ${price(node.actions[answer])}</b>
        <div class="range">${rangeBars(node).bars(mix)}</div>
        ${played?`<p class="pre-record">Your recorded move &middot; ${price(played)}
          ${node.actions.includes(played)?'('+frequency(mix[node.actions.indexOf(played)])+')':'(outside this chart)'}</p>`:''}
        ${node.history.at(-1)==='allin:20000'?`<p class="pre-price">Calling adds ${number(call/100)} BB to a ${number(pot/100)} BB pot.
          You need ${100*call/(pot+call)}% of the final ${number((pot+call)/100)} BB pot to break even.
          This percentage measures pot share, not how often to call.</p>`:''}
        ${end?`<div class="price-summary"><b>Round ${round} &middot; ${questions.length-missed.length} of ${questions.length} correct</b>
          ${missed.length?'<div><button data-pre-retry>Retry missed ('+missed.length+')</button></div>':''}</div>`:''}
        <button class="primary" data-pre-next>${end?'Finish':'Next question'}</button>`;
      result.querySelector('p').focus({preventScroll:true});
      result.querySelector('[data-pre-next]').onclick=()=>{
        if (end) return dialog.close();
        index++;
        ask();
      };
      if (end && missed.length) result.querySelector('[data-pre-retry]').onclick=()=>{
        questions=shuffledHands(missed);
        missed=[];
        round++;
        index=0;
        ask();
      };
    };
  }
  ask();
}

function rangeView() {
  if (rangeError) return `<section><p role="alert">${esc(rangeError)}</p><button data-do="reload-ranges">Retry ranges</button></section>`;
  if (!charts) return '<p>Loading preflop ranges&hellip;</p>';
  const selected = charts[line];
  const options = charts.map((c,i)=>`<option value="${i}" ${i===line?'selected':''}>${c.position} · ${c.history.map(rangeLabel).join(' → ')||'First to act'}</option>`).join('');
  const {colors,bars}=rangeBars(selected);
  const practice=handPracticeLabel();
  const cells = labels.map(label=>{
    const values = selected.matrix[label];
    let pos = 0;
    const gradient = values.map((v,i)=>`${colors[i]} ${pos}% ${pos+=100*v}%`).join(',');
    return `<div role="gridcell"><button data-combo="${label}" tabindex="${combo===label?0:-1}"
      ${combo===label?'aria-describedby="range-hand"':''} style="background:linear-gradient(90deg,${gradient})" aria-pressed="${combo===label}">${label}</button></div>`;
  });
  const rows=ranks.map((_,i)=>`<div role="row">${cells.slice(i*13,i*13+13).join('')}</div>`).join('');
  return `<div class="heading"><h1>Preflop ranges</h1><span>200 BB · Heads-up</span></div>
    <div class="layout range"><section><select aria-label="Preflop action sequence" id="line">${options}</select>
    <div class="matrix" role="grid" aria-label="Starting hands" aria-describedby="grid-help">${rows}</div>
    <p id="grid-help">Use the arrow keys to change hands. Home and End move across a row.</p>
    <div class="pre-tools">
      ${labels.some(h=>frequentChoice(charts,selected,h)>=0)?'<button class="primary" data-pre-line>Practice this line</button>':''}
      <button data-pre-hand ${practice?'':'hidden'}>${practice}</button>
    </div></section>
    <aside><section id="range-hand">${rangeHand(selected)}</section>
    <section><h2>Whole range</h2>${bars(selected.aggregate)}
    <p>Select a hand to see the action frequencies. Each color shows one action. A split cell shows a mixed strategy.</p>
    <small>Preflop Lab · No opening calls</small></section></aside></div>`;
}
document.addEventListener('change', e=>{
  if (e.target.matches('.pot-fraction') && e.target.value) {
    const total=Number(e.target.value);
    e.target.value='';
    setSize(total);
    return;
  }
  if (e.target.matches('.pair-filters select')) {
    const panel=e.target.closest('.practice-pairs');
    const {items,which}=pairSelection(panel);
    panel.querySelector('.pair-results').innerHTML=pairResults(items,which);
    return;
  }
  if (e.target.matches('.second-wagers .wager-timing')) {
    const panel=e.target.closest('.second-wagers');
    panel.querySelector('.wager-subset').innerHTML=secondWagerResults(selectedSecondWagers(panel));
    return;
  }
  if (e.target.matches('#recent-hands .hand-pager select')) return setHandPage(e.target);
  const recent=e.target.dataset.recent;
  if (recent && Object.hasOwn(reviewFilters,recent)) {
    reviewFilters[recent]=e.target.value;
    return updateRecent(recent);
  }
  if(e.target.dataset.filter){filters[e.target.dataset.filter]=e.target.value;nextDrill(true);}
  if(e.target.id==='line'){line=+e.target.value; render(); $('#line').focus();}
});
function selectCombo(next,scroll) {
  if (combo!==next) {
    const old=$('.matrix [aria-pressed="true"]');
    old.tabIndex=-1;
    old.setAttribute('aria-pressed','false');
    old.removeAttribute('aria-describedby');
    combo=next;
    $('#range-hand').innerHTML=rangeHand(charts[line]);
    const practice=$('[data-pre-hand]');
    practice.textContent=handPracticeLabel();
    practice.hidden=!practice.textContent;
  }
  const cell=$(`[data-combo="${combo}"]`);
  cell.tabIndex=0;
  cell.setAttribute('aria-describedby','range-hand');
  cell.setAttribute('aria-pressed','true');
  cell.focus({preventScroll:true});
  if (scroll) cell.scrollIntoView({block:'nearest',inline:'nearest'});
}
document.addEventListener('click', e=>{
  if (e.target.dataset.combo && !e.target.disabled) selectCombo(e.target.dataset.combo,false);
  if (e.target.matches('[data-pre-line]:enabled')) practicePreflop(preflopRound(charts,charts[line]));
  if (e.target.matches('[data-pre-hand]:enabled')) practicePreflop(shuffledHands(handQuestions(charts,combo)));
});
document.addEventListener('keydown', e=>{
  if (!e.target.dataset?.combo || e.target.disabled || e.altKey || e.metaKey || e.shiftKey) return;
  const i=labels.indexOf(e.target.dataset.combo);
  const width=ranks.length, start=i-i%width, last=labels.length-1;
  const keys={
    Home:e.ctrlKey?0:start,
    End:e.ctrlKey?last:start+width-1,
    ArrowLeft:Math.max(start,i-1),
    ArrowRight:Math.min(start+width-1,i+1),
    ArrowUp:i>=width?i-width:i,
    ArrowDown:i+width<=last?i+width:i
  };
  if (!Object.hasOwn(keys,e.key) || (e.ctrlKey && e.key.startsWith('Arrow'))) return;
  e.preventDefault();
  selectCombo(labels[keys[e.key]],true);
});
checkStatus();
fetchRanges();
navigate();

// River comparisons use only the seven cards the player saw.
// A heads-up call on the river always ends betting. Include prices the player
// actually raised over. Earlier street bets cannot be evaluated on the final board.
function savedRiverPrices(h,frames) {
  if (!frames.length || frames.at(-1).street!==3) return [];
  const last=h.history.at(-1);
  const ending=last.token==='fold'?(last.seat===h.seat?'mine':'opponent'):'showdown';
  if (!endingMatches(h,frames,ending)) return [];
  const result=[];
  frames.forEach((frame,index)=>{
    if (frame.street!==3 || frame.actor!==h.seat || !frame.call) return;
    result.push({index,cost:frame.call,pot:frame.pot,action:h.history[index].token});
  });
  return result;
}

function pricePicker(prices) {
  if (!prices.length) return '';
  const options=prices.map(({index,cost},i)=>`<option value="${index}" ${i===prices.length-1?'selected':''}>
    Move ${index+1} &middot; Call ${number(cost)}</option>`).join('');
  return `<div class="river-price">
    ${prices.length>1?`<label>Compare river prices<select>${options}</select></label>`:''}
    <div aria-live="polite"></div>
    <p>Compare calling with folding only. The same cards and weights apply at every price.
    The opponent's likely hands can change after a raise.</p>
  </div>`;
}

// Only use public card outcomes verified against all 990 possible pairs.
// An earlier river call closes betting, even if the recorded hand had more raises.
function foldedRiverOutcomes(price,profit,counts) {
  const {pot,cost}=price;
  const stake=(pot+cost)/2;
  const fold=cost-stake;
  return [1,0,-1].filter(sign=>counts[sign===1?'wins':sign===0?'ties':'losses']>0)
    .map(sign=>({sign,call:sign*stake,fold,vsFold:sign*stake-fold,vsPlayed:sign*stake-profit}));
}

function setupFoldedRiver(panel,priceBox,selected,profit) {
  const section=document.createElement('details');
  section.className='folded-call';
  section.innerHTML='<summary>What if you had called?</summary><div></div>';
  function update(counts) {
    const price=selected();
    const outcomes=foldedRiverOutcomes(price,profit,counts);
    const amount=v=>`<td class="${tone(v)}">${signed(v)}</td>`;
    const name=sign=>sign===1?'Win':sign===0?'Split':'Lose';
    const folded=price.action==='fold';
    section.querySelector('div').innerHTML=`
      <p>Calling here ends betting. Your recorded result was ${signed(profit)} chips.
      Folding here gives ${signed(outcomes[0].fold)} chips.</p>
      <table><caption>Call at move ${price.index+1} in chips</caption>
        <thead><tr><th scope="col">If you</th><th scope="col">Net</th>
        <th scope="col">Vs fold</th>${folded?'':'<th scope="col">Vs play</th>'}</tr></thead>
        <tbody>${outcomes.map(r=>`<tr><th scope="row">${name(r.sign)}</th>
          ${amount(r.call)}${amount(r.vsFold)}${folded?'':amount(r.vsPlayed)}</tr>`).join('')}</tbody>
      </table>
      <p>Net includes earlier payments. ${folded?'You folded at this move.':
        'Vs play compares calling with your raise and everything that followed.'}
        Positive differences favor calling.</p>
      <p>${outcomes.length===1?'The visible cards force this result.':
        'The visible cards allow these results. The table gives no probabilities.'}
        Changing your range below does not change this table.</p>`;
  }
  panel.addEventListener('verified-river',e=>{
    const counts=e.detail;
    update(counts);
    priceBox.append(section);
    panel.addEventListener('river-price',()=>update(counts));
  },{once:true});
}

const reviewPrices=new WeakMap();
function setupRiverPrices(panel,prices,h) {
  const box=panel?.querySelector('.river-price');
  if (!box) return;
  reviewPrices.set(panel,prices);
  const picker=box.querySelector('select');
  function show(price) {
    const {index,cost,pot,action}=price;
    panel.dataset.cost=String(cost);
    panel.dataset.pot=String(pot);
    const original=action==='fold'?'You folded.':action==='call'?'You called.':
      'Your move &middot; '+actionName(action)+'.';
    box.querySelector('div').innerHTML=`<strong>Move ${index+1} &middot; ${original}</strong>
      <p>Call ${number(cost)} into ${number(pot)} chips.
      Break even at ${priceDigits(100*cost/(pot+cost))}%.</p>`;
    panel.dispatchEvent(new Event('river-price'));
  }
  const selected=()=>prices[picker?.selectedIndex??0];
  if (endedByFold(h)) setupFoldedRiver(panel,box,selected,h.profit);
  if (picker) picker.onchange=()=>show(selected());
  show(prices.at(-1));
  function study(index) {
    const price=prices.find(p=>p.index===index);
    if (!price) return;
    if (picker) picker.value=String(index);
    show(price);
    panel.open=true;
    const filter=panel.querySelector('.rank-filter');
    if (filter) filter.open=true;
    else panel.dataset.openRange='1';
    (picker || panel.querySelector('summary')).focus({preventScroll:true});
    panel.scrollIntoView({block:'start'});
  }
  for (const button of document.querySelectorAll('#review [data-river-price]'))
    button.onclick=()=>study(+button.dataset.riverPrice);
  return study;
}

function riverPanel(h,prices=[]) {
  if (!Array.isArray(h.board) || h.board.length!==5 || h.hole?.length!==2) return '';
  const visible = [...h.hole,...h.board];
  if (new Set(visible).size!==7 || !visible.every(c=>typeof c==='string' && /^[2-9TJQKA][cdhs]$/.test(c))) return '';
  // Only verified river decisions supply saved prices. Default to the latest one.
  let cost=0, pot=0;
  if (h===drill) {
    const facts=riverCallFacts(h,grade);
    if (facts) {cost=facts.cost;pot=h.pot;}
  } else if (h.over) {
    if (prices.length) ({cost,pot}=prices.at(-1));
  } else if (h.call>0) {
    cost=h.call;pot=h.pot;
  }
  const ref=h===drill && grade?solverRiverShare(h,grade):null;
  return `<details class="river-counts" data-visible="${visible.join(' ')}" data-cost="${Number(cost)}" data-pot="${Number(pot)}"
    ${ref===null?'':'data-solver-share="'+ref+'"'}>
    <summary>Which hands could beat yours?</summary>${pricePicker(prices)}<div role="status"></div></details>`;
}

function riverBreakdown(result, visible) {
  const {rank,best,wins,ties,losses,stronger} = result;
  if (typeof rank!=='string' || !rank || !Array.isArray(best) || best.length!==5 ||
      new Set(best).size!==5 || !best.every(c=>visible.includes(c)) ||
      ![wins,ties,losses].every(n=>Number.isInteger(n) && n>=0) || wins+ties+losses!==990 ||
      !Array.isArray(stronger) || stronger.some(r=>typeof r?.rank!=='string' || !r.rank ||
        !Number.isInteger(r.count) || r.count<1) ||
      new Set(stronger.map(r=>r.rank)).size!==stronger.length ||
      stronger.reduce((n,r)=>n+r.count,0)!==losses) throw Error('Invalid counts');
  const rules=showdownScores(visible.slice(2));
  const hero=rules.best(visible.slice(0,2));
  // Different suits can make equally good hands. Compare scores, not card order.
  if (rank!==hero.label || rules.compare(hero,rules.five([...best])).sign)
    throw Error('The best five do not match the visible cards');
  const {groups}=result;
  if (!Array.isArray(groups) || !groups.length || groups.length>9 ||
      new Set(groups.map(r=>r?.rank)).size!==groups.length ||
      groups.some(g=>typeof g?.rank!=='string' || !g.rank ||
        ![g.wins,g.ties,g.losses].every(n=>Number.isInteger(n) && n>=0) ||
        !rules.names.includes(g.rank) ||
        (g.wins && rules.names.indexOf(g.rank)>hero.score[0]) ||
        (g.losses && rules.names.indexOf(g.rank)<hero.score[0]) ||
        g.wins+g.ties+g.losses===0 || (g.ties && g.rank!==rank) ||
        g.losses!==(stronger.find(r=>r.rank===g.rank)?.count || 0)) ||
      ['wins','ties','losses'].some(k=>groups.reduce((n,g)=>n+g[k],0)!==result[k])) throw Error('Invalid range');
  for (const row of stronger) {
    if (row.rank!==rank) {
      if (row.reasons!==undefined) throw Error('Unexpected comparison');
      continue;
    }
    const items = row.reasons;
    if (!Array.isArray(items) || !items.length ||
        items.some(x=>typeof x?.label!=='string' || !x.label || !Number.isInteger(x.count) || x.count<1) ||
        new Set(items.map(x=>x.label)).size!==items.length ||
        items.reduce((n,x)=>n+x.count,0)!==row.count) throw Error('Incorrect comparison');
  }
  const same = stronger.find(r=>r.rank===rank);
  const equity = (100*(wins+ties/2)/990).toFixed(2);
  const caption = ties===990 ? 'Every possible hand splits the pot.' :
    !losses ? (ties ? 'You can tie, but you cannot lose.' : 'You beat every possible hand.') :
    'Stronger hands by category';
  return `<p>Your best five &middot; <strong>${esc(rank)}</strong></p>
    ${cards(best)}
    <p>Against all 990 possible hands</p>
    <div class="river-bar" aria-hidden="true"><i style="flex:${wins}"></i><i style="flex:${ties}"></i><i style="flex:${losses}"></i></div>
    <div class="river-legend"><span>Wins <b>${wins}</b></span><span>Ties <b>${ties}</b></span><span>Losses <b>${losses}</b></span></div>
    <p><b>${equity}%</b> average share of the pot. A tie counts as half.</p>
    ${reviewRange(groups)}
    <details class="river-blockers"><summary>Which hands do your cards block?</summary>
      <div class="blocker-body"></div></details>
    <details class="river-example"><summary>Try an opponent hand</summary>
      <div class="example-content"></div></details>
    <strong>${caption}</strong>
    ${stronger.map(r=>`<div class="row"><span>${esc(r.rank)}</span><b>${r.count}</b></div>`).join('')}
    ${same?`<div class="rank-reasons">
      <strong>How the same hand type wins</strong>
      <p>${esc(rank)} &middot; ${same.count} ${same.count===1?'combination':'combinations'}. Each counts once, at the first difference.</p>
      ${same.reasons.map(x=>`<div><span>${esc(x.label)}</span><b>${x.count}</b></div>`).join('')}
      ${same.reasons.some(x=>/kicker/i.test(x.label))?'<p>A kicker is a remaining card that breaks a tie.</p>':''}
    </div>`:''}
    <p>The full count gives every hand equal weight. This exercise does not grade your play.</p>`;
}

function reviewRange(groups) {
  return `<details class="rank-filter">
    <summary>Try a smaller range</summary>
    <p>A range is a set of possible hands. Select the hand types you think the opponent could hold.</p>
    <p>Set a relative weight for each combination. At 25%, a hand counts a quarter as much as one at 100%.</p>
    <div class="rank-options"><button type="button" data-mark="all">All</button>
      <button type="button" data-mark="none">Clear</button>
      <button type="button" data-mark="equal">Equal weights</button></div>
    ${groups.map((row,i)=>`<div class="rank-item"><label><input type="checkbox" value="${i}" checked>
      <span>${esc(row.rank)}</span><b>${row.wins+row.ties+row.losses}</b></label>
      <select aria-label="${esc(row.rank)} relative weight">${[100,75,50,25,10,5,1].map(w=>
        `<option value="${w}">${w}%</option>`).join('')}</select></div>`).join('')}
    <div class="rank-output" role="status"></div>
    <details class="rank-impact" hidden><summary>What if you remove one hand type?</summary>
      <div></div></details>
    <p>These weights are your assumptions. They do not change the bot or predict the opponent's strategy.</p>
  </details>`;
}

function rangeSummary(groups, cost, pot, solver=null, prices=[]) {
  if (!groups.length) return 'Select at least one hand type.';
  const weights=groups.map(g=>g.weight===undefined?100:g.weight);
  if (weights.some(w=>!Number.isInteger(w) || w<1 || w>100)) return 'Choose a valid weight for each hand type.';
  const weighted=new Set(weights).size>1;
  // Keep weights as whole percentages until the final division. A tie wins half the pot.
  const total = (key,apply=false)=>groups.reduce((n,r,i)=>n+r[key]*(apply?weights[i]:1),0);
  const wins=total('wins',true), ties=total('ties',true), losses=total('losses',true);
  const count=wins+ties+losses;
  if (!count) return 'Select at least one hand type.';
  const raw=total('wins')+total('ties')+total('losses');
  const share=(wins+ties/2)/count, equal=(total('wins')+total('ties')/2)/raw;
  const pct=n=>shareDigits(100*n/count)+'%';
  let text=`<strong>${shareDigits(share*100)}% share</strong> &middot; ${raw} ${raw===1?'hand':'hands'}`;
  text+=weighted?
    `<p>With equal weights &middot; ${shareDigits(equal*100)}%</p>
      <p>Weighted results &middot; Wins ${pct(wins)} &middot; Ties ${pct(ties)} &middot; Losses ${pct(losses)}</p>`:
    `<p>Wins ${total('wins')} &middot; Ties ${total('ties')} &middot; Losses ${total('losses')}</p>`;
  if (Number.isFinite(solver) && solver>=0 && solver<=1) {
    const points=100*(share-solver);
    const distance=Math.abs(points)<.005?'Shares match within 0.005 percentage points.':
      'Your selection is '+shareDigits(Math.abs(points))+' percentage points '+(points>0?'higher':'lower')+'.';
    text+=`<div class="solver-share"><b>Solver share after ${cost?'calling':'checking'} &middot; ${shareDigits(solver*100)}%</b>
      <p>${distance} The solver uses its own range. Changing your selection cannot change your grade.</p></div>`;
  }
  if (cost>0 && cost<=pot) {
    const gap=(wins+ties/2)*(pot+cost)-cost*count;
    const magnitude=Math.abs(gap)/count;
    const amount=magnitude<0.01?'less than 0.01 chip':number(Math.round(magnitude*100)/100)+(Math.round(magnitude*100)===100?' chip':' chips');
    text+=`<p>Call ${number(cost)} into ${number(pot)}. You need ${priceDigits(100*cost/(pot+cost))}% to break even.</p>`;
    text+=gap===0?'Calling and folding have equal value.':
      `${gap>0?'Calling':'Folding'} returns ${amount} more on average against this selection.`;
    if (prices.length>1) {
      const rows=rangePrices(prices,wins,ties,count);
      text+=`<div class="range-prices"><b>Calling compared with folding</b>
        <p>Average chip change with these same hands and weights at each price.</p>
        ${rows.map(row=>{
          const active=row.cost===cost && row.pot===pot;
          const value=row.gain===0?'Equal':Math.abs(row.gain)<.01?
            (row.gain>0?'Gain':'Loss')+' under 0.01':signed(Math.sign(row.gain)*Math.round(Math.abs(row.gain)*100)/100);
          return `<div class="price-point" ${active?'aria-current="true"':''}>
            <span>Move ${row.index+1} &middot; Call ${number(row.cost)}<br>Need ${priceDigits(row.required)}%</span>
            <b class="${tone(row.gain)}">${value}</b></div>`;
        }).join('')}
        <p>These are separate choices. You cannot add the results because the first call would end the hand.</p></div>`;
    }
  }
  return text;
}

function rangePrices(prices,wins,ties,count) {
  // Use the unrounded weighted counts. Subtract the price before dividing
  // to preserve exact ties when a displayed percentage is approximate.
  return prices.map(({index,cost,pot})=>({
    index,cost,pot,required:100*cost/(pot+cost),
    gain:((2*wins+ties)*(pot+cost)-2*cost*count)/(2*count)
  }));
}

// Compare call and fold again after omitting each selected type separately.
// Preserve half-chip prices and split pots as integers until the final division.
function rangeOmissions(groups,cost,pot) {
  if (groups.length<2 || !(cost>0 && cost<=pot && pot<=40000) ||
      !Number.isSafeInteger(2*cost) || !Number.isSafeInteger(2*pot)) return null;
  const parts=[];
  let total=0, value=0;
  for (const g of groups) {
    const w=g.weight===undefined?100:g.weight;
    if (!Number.isInteger(w) || w<1 || w>100 ||
        ![g.wins,g.ties,g.losses].every(n=>Number.isInteger(n) && n>=0)) return null;
    const count=g.wins+g.ties+g.losses;
    if (!count || count>990) return null;
    const mass=count*w;
    // Return relative to folding: win the old pot, lose the call, or split the final pot.
    const delta=w*(4*pot*g.wins-4*cost*g.losses+2*(pot-cost)*g.ties);
    parts.push({g,count,mass,delta});
    total+=mass;
    value+=delta;
  }
  const current=value/(4*total);
  const rows=parts.map(({g,count,mass,delta})=>{
    const after=(value-delta)/(4*(total-mass));
    return {rank:g.rank,index:g.index,count,after,changed:Math.sign(value-delta)!==Math.sign(value)};
  });
  rows.sort((a,b)=>Number(b.changed)-Number(a.changed) || Math.abs(b.after-current)-Math.abs(a.after-current));
  return {current,rows};
}

function omissionPanel(data) {
  const amount=value=>{
    if (value===0) return 'Equal value';
    const chips=Math.abs(value);
    const text=chips<.01?'under 0.01 chip':number(Math.round(chips*100)/100)+(Math.round(chips*100)===100?' chip':' chips');
    return (value>0?'Calling':'Folding')+' earns '+text+' more';
  };
  const changed=data.rows.filter(row=>row.changed).length;
  return `<p>Current selection &middot; <strong>${amount(data.current)}</strong></p>
    <p>${changed?'Removing one type changes the result in '+changed+' of '+data.rows.length+' comparisons.':
      'Removing any one type keeps the same result.'}
    Compare calling with folding only. Amounts are averages. Each row keeps the other weights fixed.</p>
    <p>Select a row to exclude that type. Check its box again to restore it.</p>
    ${data.rows.map(row=>`<button type="button" data-omit-rank="${row.index}">
      <span>Without ${esc(row.rank)} (${number(row.count)})</span>
      <strong>${amount(row.after)}</strong>${row.changed?'<small>Result changes</small>':''}</button>`).join('')}`;
}

function setupRange(panel,groups) {
  const box=panel.querySelector('.rank-filter');
  const checks=[...box.querySelectorAll('input')];
  const weights=[...box.querySelectorAll('select')];
  const impact=box.querySelector('.rank-impact');
  function update() {
    const cost=Number(panel.dataset.cost),pot=Number(panel.dataset.pot);
    const selected=[];
    groups.forEach((group,i)=>{
      weights[i].disabled=!checks[i].checked;
      if (checks[i].checked) selected.push({...group,index:i,weight:Number(weights[i].value)});
    });
    box.querySelector('.rank-output').innerHTML=rangeSummary(selected,cost,pot,Number(panel.dataset.solverShare),reviewPrices.get(panel));
    const data=rangeOmissions(selected,cost,pot);
    impact.hidden=!data;
    impact.querySelector('div').innerHTML=data?omissionPanel(data):'';
  }
  panel.addEventListener('river-price',update);
  box.onchange=update;
  box.onclick=e=>{
    const button=e.target.closest('button');
    const index=button?.dataset.omitRank;
    if (index!==undefined && checks[index]?.checked) {
      checks[index].checked=false;
      update();
      checks[index].focus();
      return;
    }
    const mark=button?.dataset.mark;
    if (!mark) return;
    if (mark==='equal') weights.forEach(field=>field.value='100');
    else checks.forEach(input=>input.checked=mark==='all');
    update();
  };
  update();
}

function callSensitivity(rows,price,pot) {
  if (!rows.length || !(price>0 && price<=pot) ||
      ![price,pot].every(n=>Number.isSafeInteger(2*n) && n<=40000)) return null;
  const cost=price*2, before=pot*2;
  // The factor of two counts split pots exactly. Every added hand has weight 100.
  const delta=rows.reduce((sum,r)=>sum+r.weight*(r.wins*2*before+r.ties*(before-cost)-r.losses*2*cost),0);
  if (delta===0) return {needed:0};
  const outcome=delta>0?'losses':'wins';
  const step=200*(delta>0?cost:before);
  return {outcome,needed:Math.ceil(Math.abs(delta)/step),exact:Math.abs(delta)%step===0};
}

// The list is local to one finished review. Reversing the same two cards
// must never turn one possible holding into two independent outcomes.
function riverList(groups) {
  const key=cards=>[...cards].sort().join('');
  const lookup=new Map(), chosen=new Map();
  for (const [rank,rows] of groups) for (const result of ['wins','ties','losses']) {
    for (const pair of rows[result]) {
      const id=key(pair);
      if (lookup.has(id)) throw Error('Repeated possible hand');
      lookup.set(id,{id,pair,rank,result,wins:0,ties:0,losses:0,[result]:1});
    }
  }
  return {
    find(pair) { return lookup.get(key(pair)); },
    has(id) { return chosen.has(id); },
    add(id) {
      if (!lookup.has(id) || chosen.has(id)) return false;
      chosen.set(id,{...lookup.get(id),weight:100});
      return true;
    },
    weight(id,value) {
      if (!chosen.has(id) || !Number.isInteger(value) || value<1 || value>100) return false;
      chosen.get(id).weight=value;
      return true;
    },
    remove(id) { return chosen.delete(id); },
    clear() { chosen.clear(); },
    rows() { return Array.from(chosen.values()); },
    sensitivity(price,pot) {
      const target=callSensitivity(this.rows(),price,pot);
      if (!target?.needed) return target;
      const more=Array.from(lookup.values()).filter(r=>r.result===target.outcome && !chosen.has(r.id));
      return {...target,remaining:more.length,example:more[0]?.pair};
    }
  };
}

function sensitivityText(value) {
  if (!value) return '';
  const {outcome,needed,exact,remaining}=value;
  if (!needed) return 'Calling and folding break even. A new winning hand favors calling. A new losing hand favors folding.';
  const hands=outcome==='wins'?'you beat':'that beat you';
  const amount=n=>n===1?'1 hand '+(outcome==='wins'?'you beat':'that beats you'):number(n)+' hands '+hands;
  if (needed>remaining) return 'Even adding every remaining hand '+(outcome==='wins'?'you beat':'that beats you')+
    ' at 100% weight cannot change the comparison. '+number(remaining)+' available.';
  const effect=exact?'Calling and folding would break even.':
    (outcome==='wins'?'Calling':'Folding')+' would then return more.';
  return 'Add '+amount(needed)+' at 100% weight. '+effect+' Keep the other weights fixed.';
}

function setupRiverList(panel,box,groups,showPair) {
  const list=riverList(groups);
  const add=box.querySelector('[data-list-add]'), drawer=box.querySelector('.hand-list');
  const rows=drawer.querySelector('.hand-list-rows'), reset=drawer.querySelector('[data-list-clear]');
  const output=drawer.querySelector('.hand-list-value');
  const sensitivity=drawer.querySelector('.list-sensitivity');
  const find=sensitivity.querySelector('button');
  const label={wins:'You win',ties:'Split pot',losses:'You lose'};
  let current=null;
  function choose(pair) {
    current=list.find(pair);
    const saved=current && list.has(current.id);
    add.disabled=!current || saved;
    add.textContent=saved?'In your list':'Add to list';
  }
  function refresh() {
    const selected=list.rows();
    drawer.hidden=!selected.length;
    if (!selected.length) drawer.open=false;
    drawer.querySelector('summary').textContent='Compare selected hands ('+selected.length+')';
    output.innerHTML=selected.length?rangeSummary(selected,+panel.dataset.cost,+panel.dataset.pot,Number(panel.dataset.solverShare),reviewPrices.get(panel)):'';
    const value=list.sensitivity(+panel.dataset.cost,+panel.dataset.pot);
    sensitivity.hidden=!value;
    sensitivity.querySelector('p').textContent=sensitivityText(value);
    find.hidden=!value?.example || value.needed>value.remaining;
    find.onclick=find.hidden?null:()=>{
      showPair(value.example);
      add.focus();
      add.scrollIntoView({block:'center'});
    };
    choose(current?.pair||[]);
  }
  panel.addEventListener('river-price',refresh);
  add.onclick=()=>{
    if (!current || !list.add(current.id)) return;
    const {id,pair,rank,result}=current;
    const entry=document.createElement('div');
    entry.className='hand-list-item';
    const name=pair.join(' ');
    entry.innerHTML=`<div>${cards(pair)}<span>${label[result]}<br>${esc(rank)}</span></div>
      <div><label>Weight<select aria-label="Weight for ${name}">
        ${[100,75,50,25,10,5,1].map(n=>`<option value="${n}">${n}%</option>`).join('')}</select></label>
        <button type="button" aria-label="Remove ${name}">Remove</button></div>`;
    const weight=entry.querySelector('select');
    weight.onchange=()=>{
      if (list.weight(id,Number(weight.value))) refresh();
    };
    entry.querySelector('button').onclick=()=>{
      const next=entry.nextElementSibling||entry.previousElementSibling;
      list.remove(id);
      entry.remove();
      refresh();
      (next?.querySelector('button')||(!add.disabled?add:box.querySelector('.sample-group select'))).focus();
    };
    rows.prepend(entry);
    refresh();
    drawer.open=true;
    rows.scrollTop=0;
    drawer.querySelector('summary').focus({preventScroll:true});
  };
  reset.onclick=()=>{
    list.clear();
    rows.replaceChildren();
    refresh();
    (current?add:box.querySelector('.sample-group select')).focus();
  };
  return choose;
}

// Board alone: 47 choose 2. The 990 legal pairs were scored during verification.
// Add only the 91 missing pairs. Mask 3 is the single pair containing both cards.
function blockerRows(visible,groups) {
  const hole=visible.slice(0,2), scorer=showdownScores(visible.slice(2));
  const rows=scorer.names.map(rank=>{
    const g=groups.get(rank);
    const live=g?g.wins.length+g.ties.length+g.losses.length:0;
    return {rank,base:live,removed:[]};
  });
  function add(pair,mask) {
    const row=rows[scorer.best(pair).score[0]];
    row.base++;
    row.removed.push({pair,mask});
  }
  for (const r of 'AKQJT98765432') for (const s of 'shdc') {
    if (visible.includes(r+s)) continue;
    add([hole[0],r+s],1);
    add([hole[1],r+s],2);
  }
  add(hole,3);
  return rows.filter(row=>row.base).reverse();
}

function blockerView(rows,mask) {
  return rows.map(({rank,base,removed})=>{
    const blocked=removed.filter(r=>r.mask & mask);
    return {rank,base,out:blocked.length,left:base-blocked.length,blocked};
  });
}

function setupBlockers(panel,visible,groups) {
  const box=panel.querySelector('.river-blockers');
  const body=box.querySelector('.blocker-body');
  box.ontoggle=()=>{
    if (!box.open || body.childElementCount) return;
    const rows=blockerRows(visible,groups);
    body.innerHTML=`<p>A blocker is a card you hold that rules out opponent hands. Select the cards to remove from the deck.</p>
      <div class="blocker-switches">${visible.slice(0,2).map(c=>
        `<label><input checked type="checkbox" aria-label="Remove ${esc(c)}">${cards([c])}</label>`).join('')}</div>
      <p>Board counts all two-card hands possible on this board. Out counts hands that use a selected card. Left counts the rest.</p>
      <div class="blocker-results" role="status"></div>
      <label class="blocked-pick">Inspect a removed hand<select></select></label>
      <div class="blocked-hand" role="status"></div>
      <p>Only the count with both cards selected applies to this hand. We count each hand once by its best five cards.
      Betting can make some hands more likely than others.</p>`;
    const checks=body.querySelectorAll('input');
    const picker=body.querySelector('select'), example=body.querySelector('.blocked-hand');
    const board=visible.slice(2), rules=showdownScores(board);
    const label=c=>(c[0]==='T'?'10':c[0])+({s:'&spades;',h:'&hearts;',d:'&diams;',c:'&clubs;'})[c[1]];
    function explain() {
      example.replaceChildren();
      if (!picker.value) return;
      const pair=picker.value.split(' ');
      const blocked=pair.filter(c=>visible.slice(0,2).includes(c));
      const best=rules.best(pair);
      example.innerHTML=`<p>Unavailable hand</p>${cards(pair)}
        <p>You hold ${blocked.map(label).join(' and ')}. Your opponent cannot hold this hand.</p>
        <p>Best five on this board &middot; ${esc(best.label)}</p>${cards(best.cards)}`;
    }
    picker.onchange=explain;
    function update() {
      const mask=Number(checks[0].checked)+2*Number(checks[1].checked);
      const shown=blockerView(rows,mask);
      const previous=picker.value;
      picker.closest('label').hidden=!mask;
      picker.innerHTML='<option value="">Choose a blocked hand</option>'+shown.filter(r=>r.out).map(r=>
        `<optgroup label="${esc(r.rank)} (${r.out})">${r.blocked.map(({pair})=>
          `<option value="${esc(pair.join(' '))}">${esc(r.rank)} &middot; ${pair.map(label).join(' ')}</option>`
        ).join('')}</optgroup>`).join('');
      if ([...picker.options].some(o=>o.value===previous)) picker.value=previous;
      explain();
      const count=shown.reduce((n,r)=>n+r.out,0);
      body.querySelector('.blocker-results').innerHTML=`<table>
        <caption>${mask===3?'Both cards':mask?'One card only':'Board only'} &middot; ${number(1081-count)} possible hands</caption>
        <thead><tr><th scope="col">Best hand</th><th scope="col">Board</th><th scope="col">Out</th><th scope="col">Left</th></tr></thead>
        <tbody>${shown.map(r=>`<tr><th scope="row">${esc(r.rank)}</th><td>${r.base}</td>
          <td>${r.out}</td><td>${r.left}</td></tr>`).join('')}</tbody>
        <tfoot><tr><th scope="row">Total</th><td>1,081</td><td>${count}</td><td>${number(1081-count)}</td></tr></tfoot>
      </table>
      ${mask===3?'<p>Each card rules out 46 pairs. One pair contains both, so the total is 91.</p>':''}`;
    }
    checks.forEach(check=>check.onchange=update);
    update();
  };
}

function setupExample(panel,visible,groups) {
  // The controls depend only on the same seven cards used for the 990-hand count.
  const box=panel.querySelector('.river-example');
  const choices=box.querySelector('.example-content');
  const labels={s:'Spades',h:'Hearts',d:'Diamonds',c:'Clubs'};
  const suit={s:'&spades;',h:'&hearts;',d:'&diams;',c:'&clubs;'};
  const available=Object.keys(labels).flatMap(s=>Array.from('AKQJT98765432',r=>r+s))
    .filter(c=>!visible.includes(c));
  box.ontoggle=()=>{
    if (!box.open || choices.childElementCount) return;
    const options=Object.keys(labels).map(s=>
      `<optgroup label="${labels[s]}">${available.filter(c=>c[1]===s).map(c=>
        `<option value="${c}">${c[0]==='T'?'10':c[0]} ${suit[s]}</option>`).join('')}</optgroup>`).join('');
    const sections={losses:'You lose',ties:'Split pot',wins:'You win'};
    const buckets=[];
    const grouped=Object.entries(sections).map(([key,name])=>{
      const rows=[...groups].filter(([,g])=>g[key].length).map(([rank,g])=>{
        const index=buckets.push(g[key])-1;
        return `<option value="${index}">${name} &middot; ${rank} (${g[key].length})</option>`;
      });
      return rows.length?`<optgroup label="${name}">${rows.join('')}</optgroup>`:'';
    }).join('');
    choices.innerHTML=`<p>Find an example by your result and the opponent's best hand type. Counts include all possible hands before weighting.</p>
      <label class="sample-group">Result and hand type<select>
        <option value="">Choose cards yourself</option>${grouped}</select></label>
      <div class="sample-steps" hidden><button type="button" data-pair-step="-1" aria-label="Previous example hand">Back</button>
        <span role="status"></span><button type="button" data-pair-step="1" aria-label="Next example hand">Next</button></div>
      <p>Choose two cards for an example opponent. Only your cards and the board are unavailable.</p>
      <div class="example-picks">${[1,2].map(i=>`<label>Card ${i}<select>
        <option value="">Select</option>${options}</select></label>`).join('')}</div>
      <div class="sample-tools"><button type="button" data-list-add disabled>Add to list</button>
        <button type="button" data-clear-example>Reset cards</button></div>
      <details class="hand-list" hidden><summary>Compare selected hands</summary>
        <div class="hand-list-value" role="status"></div>
        <details class="list-sensitivity" hidden>
          <summary>What could change the call?</summary>
          <p role="status"></p><button type="button">Show one example</button>
        </details>
        <p>Weights apply to this list only. At 25%, a hand counts a quarter as much as one at 100%.</p>
        <div class="hand-list-rows"></div>
        <button data-list-clear type="button">Clear list</button>
      </details>
      <div class="example-result" role="status"></div>
      <p>These examples do not change other ranges or your results. Leaving this review clears the list.</p>`;
    const choose=setupRiverList(panel,choices,groups,pair=>{
      filter.value='';
      nav.hidden=true;
      picks.forEach((select,i)=>select.value=pair[i]);
      update();
    });
    const picks=[...choices.querySelectorAll('.example-picks select')];
    const filter=choices.querySelector('.sample-group select'), nav=choices.querySelector('.sample-steps');
    let offset=0;
    function browse(index) {
      const list=filter.value===''?null:buckets[+filter.value];
      nav.hidden=!list;
      offset=index;
      picks.forEach((input,i)=>input.value=list?list[index][i]:'');
      if (list) {
        nav.querySelector('span').textContent=(index+1)+' of '+list.length;
        nav.querySelector('[data-pair-step="-1"]').disabled=index===0;
        nav.querySelector('[data-pair-step="1"]').disabled=index===list.length-1;
      }
      update();
    }
    nav.onclick=event=>{
      const step=event.target.closest('button');
      if (step && !step.disabled) browse(offset+Number(step.dataset.pairStep));
    };
    const result=choices.querySelector('.example-result');
    function update() {
      const pair=picks.map(input=>input.value);
      choose(pair);
      picks.forEach((input,i)=>{
        for (const option of input.options) option.disabled=!!option.value && option.value===pair[1-i];
      });
      result.replaceChildren();
      if (!pair.every(c=>available.includes(c))) return;
      const board=visible.slice(2), example=compareShowdown(visible.slice(0,2),pair,board);
      if (!example) return;
      result.innerHTML=`<div class="example-cards"><div>Your cards<br>${cards(visible.slice(0,2))}</div>
        <div>Example<br>${cards(pair)}</div></div>${cards(board)}
        ${bestFiveDetails(example,board,'example only',false,true)}`;
    }
    choices.onchange=e=>{
      if (e.target===filter) return browse(0);
      if (!picks.includes(e.target)) return;
      filter.value='';
      nav.hidden=true;
      update();
    };
    choices.querySelector('[data-clear-example]').onclick=()=>{
      filter.value='';
      browse(0);
      picks[0].focus();
    };
  };
}

// Validate the response against the same cards the player can actually see.
// Keep the legal holdings by outcome so they can also be inspected one by one.
async function verifyRiverGroups(result,visible,active=()=>true) {
  const scorer=showdownScores(visible.slice(2)), hero=scorer.best(visible.slice(0,2));
  const remaining=Array.from('AKQJT98765432').flatMap(r=>Array.from('shdc',s=>r+s))
    .filter(c=>!visible.includes(c));
  const groups=new Map(), reasons=new Map();
  let count=0;
  for (let i=0;i<remaining.length;i++) for (let j=i+1;j<remaining.length;j++) {
    const pair=[remaining[i],remaining[j]];
    const rival=scorer.best(pair);
    const {index,sign}=scorer.compare(hero,rival);
    const key=sign>0?'wins':sign<0?'losses':'ties';
    if (!groups.has(rival.label)) groups.set(rival.label,{wins:[],losses:[],ties:[]});
    groups.get(rival.label)[key].push(pair);
    if (sign<0 && index>0) {
      const part=scorer.parts[hero.score[0]][index-1].replace(' high card',' ending');
      const rank=hero.score[index];
      const name=part[0].toUpperCase()+part.slice(1)+' above '+({11:'jack',12:'queen',13:'king',14:'ace'}[rank]||rank);
      reasons.set(name,(reasons.get(name)||0)+1);
    }
    if (++count%100===0) {
      if (globalThis.scheduler?.yield) await globalThis.scheduler.yield();
      if (!active()) return null;
    }
  }
  const same=result.stronger.find(r=>r.rank===hero.label)?.reasons || [];
  if (count!==990 || groups.size!==result.groups.length || reasons.size!==same.length ||
      same.some(r=>reasons.get(r.label)!==r.count) ||
      result.groups.some(row=>['wins','losses','ties'].some(key=>groups.get(row.rank)?.[key].length!==row[key])))
    throw Error('Counts differ from the visible cards');
  return groups;
}

async function openRiverPanel(panel) {
  if (!panel.open || panel.dataset.state) return;
  const visible = panel.dataset.visible.split(' ');
  const box = panel.querySelector('[role="status"]');
  panel.dataset.state='loading';
  box.textContent='Counting possible hands...';
  try {
    const result = await api('river-review',{hole:visible.slice(0,2),board:visible.slice(2)});
    if (!reviewActive(panel)) return;
    const html=riverBreakdown(result,visible);
    const verified=await verifyRiverGroups(result,visible,()=>reviewActive(panel));
    if (!verified || !reviewActive(panel)) return;
    box.innerHTML=html;
    setupRange(panel,result.groups);
    setupBlockers(panel,visible,verified);
    setupExample(panel,visible,verified);
    if (panel.dataset.openRange) {
      panel.querySelector('.rank-filter').open=true;
      delete panel.dataset.openRange;
    }
    panel.dataset.state='ready';
    panel.dispatchEvent(new CustomEvent('verified-river',{detail:result}));
  } catch {
    delete panel.dataset.state;
    box.innerHTML='Counts unavailable. <button type="button">Retry</button>';
    box.querySelector('button').onclick=()=>{
      panel.querySelector('summary').focus();
      openRiverPanel(panel);
    };
  }
}
document.addEventListener('toggle',event=>{
  if (event.target.matches?.('.river-counts')) openRiverPanel(event.target);
  if (event.target.matches?.('.allin-audit')) openCallAudit(event.target);
  if (event.target.matches?.('.test-cost')) setupPriceRange(event.target);
  if (event.target.matches?.('.final-calls') && !event.target.open) {
    const audit=event.target.querySelector('.allin-audit');
    if (audit) audit.open=false;
  }
},true);
