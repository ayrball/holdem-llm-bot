'use strict';

function priceValue(h, bluff, equityTenths) {
  // At zero showdown value, every non-fold costs exactly the bluff.
  // Thousandths of a chip keep the sign exact even near break-even.
  const risk = bluff ? h.bet : h.call;
  const delta = equityTenths*(h.pot+risk) - 1000*risk;
  // Round half chips up before converting to big blinds.
  const chips = Math.abs(delta)/1000;
  const unit = chips < 1 ? 'less than 0.01 BB' : (Math.round(chips)/100).toFixed(2)+' BB';
  const [take,pass] = bluff ? ['Bluffing','checking'] : ['Calling','folding'];
  if (!delta) return take+' and '+pass+' have the same average result.';
  const better = delta>0 ? take : pass[0].toUpperCase()+pass.slice(1);
  return better+' returns '+unit+' more on average.';
}

// Each rate is an integer percent. Return total chips across 10,000 equally
// weighted examples so that break-even comparisons use exact integers.
function riverBetTotals(pot,bet,{fold,raise,vsFold,vsCall,vsRaise}) {
  if (![pot,bet].every(Number.isSafeInteger) || pot<200 || bet<1 || (bet<100 && pot+2*bet!==40000) || pot+2*bet>40000 ||
      ![fold,raise,vsFold,vsCall,vsRaise].every(x=>Number.isInteger(x) && x>=0 && x<=100) ||
      fold+raise>100 || (pot+2*bet===40000 && raise>0)) throw Error('Invalid river example.');
  const call=100-fold-raise;
  const checking=pot*(fold*vsFold+call*vsCall+raise*vsRaise);
  const changes={
    fold:fold*(100-vsFold)*pot,
    call:call*(2*vsCall-100)*bet,
    raise:-raise*(100*bet+vsRaise*pot)
  };
  const difference=changes.fold+changes.call+changes.raise;
  return {checking,betting:checking+difference,difference,changes};
}

function breakEvenAgainstCalls(bet,{fold,raise},{changes}) {
  // Changing the share against calls affects both choices. The original pot
  // cancels, leaving twice the bet for each call.
  const calls=100-fold-raise;
  if (!calls) return 'There are no calls. The share against calls has no effect.';
  const step=2*calls*bet;
  const target=100*calls*bet-changes.fold-changes.raise;
  if (target<0) return 'Betting earns more even if you lose every call.';
  if (target>100*step) return 'Checking earns more even if you win every call.';
  if (!target) return 'The choices tie at 0% against calls. Any higher share favors betting.';
  if (target===100*step) return 'The choices tie at 100% against calls. Any lower share favors checking.';
  const rounded=Math.round(100*target/step);
  const share=rounded===0?'under 0.01%':rounded===10000?'over 99.99%':'about '+(rounded/100).toFixed(2)+'%';
  return 'Break-even share against calls: '+share+'. A higher share favors betting.';
}

// Read the recorded result only after the learner commits to a move.
// Shares use thousandths so the price comparison is exact, even for a tie.
function reviewEstimate(h,ticks,move) {
  if (!Number.isInteger(ticks) || ticks<0 || ticks>1000 || !['call','fold'].includes(move))
    throw Error('Invalid river estimate');
  const delta=ticks*(h.pot+h.call)-1000*h.call;
  const preferred=delta===0?'either':delta>0?'call':'fold';
  const actual=h.outcomes.call>0?1000:h.outcomes.call<0?0:500;
  return {ticks,actual,preferred,move,consistent:preferred==='either' || preferred===move};
}

function estimatePrice(h,record) {
  // Order by the decision gap under the learner's own estimate, never by
  // the revealed cards. Retain the exact line, including seat and call amount.
  const {pot,call,hole,board,seat}=h;
  const delta=record.ticks*(pot+call)-1000*call;
  const gap=Math.max(0,record.move==='call'?-delta:delta);
  return {pot,call,hole:[...hole],board:[...board],seat,street:3,action:record.move,
    ticks:record.ticks,gap};
}

function estimateSummary(entries) {
  const group=list=>{
    const count=list.length;
    if (!count) return null;
    const total=fn=>list.reduce((sum,e)=>sum+fn(e),0);
    return {count,estimated:total(e=>e.ticks)/(10*count),observed:total(e=>e.actual)/(10*count),
      rmse:Math.sqrt(total(e=>(e.ticks-e.actual)**2)/count)/10,
      matched:total(e=>Number(e.consistent)),indifferent:total(e=>Number(e.preferred==='either'))};
  };
  const bins=[[],[],[],[]];
  for (const row of entries) bins[Math.min(3,Math.floor(row.ticks/250))].push(row);
  return {all:group(entries),bins:bins.map(group)};
}

// Each amount is a total for this street. Sign is the small blind's
// showdown result. Only a bet after a check has a closing check alternative.
function riverTransfers(pot,amounts,first,sign) {
  const paid=pot/2, left=20000-paid;
  if (!Number.isSafeInteger(paid) || paid<100 || ![0,1].includes(first) ||
      ![-1,0,1].includes(sign) || !Array.isArray(amounts) || !amounts.length)
    throw Error('Invalid river amounts.');
  const lines=[];
  function settle(key,label,added,winner) {
    const matched=Math.min(...added);
    const total=pot+2*matched;
    const sides=added.map((amount,seat)=>{
      const returned=amount-matched;
      const payout=winner===0?total/2:seat===Number(winner>0)?total:0;
      const net=payout+returned-amount-paid;
      return {paid,added:amount,returned,payout,net,stack:20000+net};
    });
    lines.push({key,label,total,sides});
  }
  if (first===1) settle('check','Check behind',[0,0],sign);
  let prior=0, minimum=100;
  for (const [i,total] of amounts.entries()) {
    if (!Number.isSafeInteger(total) || total<=prior || total>left ||
        (total-prior<minimum && total!==left)) throw Error('Invalid river increase.');
    const actor=(first+i)%2;
    const prefix=i<1?'':i===1?'raise-':'raise'+i+'-';
    const name=(i===0?'Bet':i===1?'Raise':'Raise '+i)+', '+(actor?'BB':'SB');
    settle(prefix+'fold',name+' folds',actor?[prior,total]:[total,prior],actor?1:-1);
    settle(prefix+'call',name+' calls',[total,total],sign);
    minimum=total-prior;
    prior=total;
  }
  return lines;
}

function riverSequence(frames,tokens) {
  const start=frames.findIndex(f=>f.street===3);
  if (start<0 || frames.length!==tokens.length) return null;
  const end=tokens.at(-1);
  if (end!=='call' && end!=='fold') return null;
  const first=tokens[start]==='check'?1:0;
  const amounts=tokens.slice(start+first,-1).map(token=>Number(token.split(':')[1]));
  if (!amounts.length) return null;
  const prefix=amounts.length===1?'':amounts.length===2?'raise-':'raise'+(amounts.length-1)+'-';
  return {first,amounts,pot:frames[start].pot,original:prefix+end,prefix};
}

function compareRiverSeats({pot,amounts,first,sign,seat,original,choice}) {
  const lines=riverTransfers(pot,amounts,first,sign);
  const amount=n=>number(n/100)+' BB';
  const baseline=lines.find(line=>line.key===original);
  if (!baseline || (choice && !lines.some(line=>line.key===choice))) return '';
  const selected=choice || original;
  const shortcut=(key,title)=>`<button type="button" data-river-line="${key}"
    aria-pressed="${key===selected}">${title}</button>`;
  const menu=lines.map(({key,label})=>
    `<option value="${key}" ${key===selected?'selected':''}>${label}</option>`).join('');
  function panel({key,sides,total}) {
    const row=(field,label)=>`<tr><th scope="row">${label}</th>${sides.map(s=>
      `<td class="${field==='net'?tone(s.net):''}">${field==='net'?signed(s.net):number(s[field])}</td>`).join('')}</tr>`;
    const tags=[choice===key?'Your choice':'',original===key?'Original play':''].filter(Boolean);
    const refund=sides.findIndex(s=>s.returned);
    const changes=sides.map((s,i)=>s.stack-baseline.sides[i].stack);
    return `<div data-transfer="${key}" ${selected===key?'':'hidden'}>
      <p>${tags.join(' &middot; ') || 'Alternative'} &middot; Matched pot ${amount(total)}</p>
      <table><thead><tr><th>Chips</th><th scope="col">BB${seat===0?' (you)':''}</th>
      <th scope="col">SB${seat===1?' (you)':''}</th></tr></thead>
      <tbody>${row('paid','Before river')}${row('added','Added on river')}
      ${row('returned','Uncalled return')}${row('payout','Pot payout')}
      ${row('net','Net for hand')}${row('stack','Final stack')}</tbody>
      <tfoot><tr><th scope="row">Vs. original</th>${changes.map(change=>
        `<td class="${tone(change)}">${signed(change)}</td>`).join('')}</tr></tfoot></table>
      ${refund<0?'':`<p>The ${seats[refund]} gets ${amount(sides[refund].returned)} back.
      Those chips stay outside the matched pot.</p>`}
    </div>`;
  }
  return `<details class="seat-ledger">
    <summary>Compare both seats</summary>
    <p>${first?'The big blind (BB) checked. The small blind (SB) bet ':'The big blind (BB) bet '}${amount(amounts[0])}.
    ${amounts.slice(1).map((n,i)=>'Raise '+(i+1)+' by '+seats[(first+i+1)%2]+' to '+amount(n)+'.').join(' ')}</p>
    <label>River actions<select>${menu}</select></label>
    <div class="river-shortcuts">${shortcut(original,'Original play')}
    ${choice && choice!==original?shortcut(choice,'Your choice'):''}</div>
    <div aria-live="polite">${lines.map(panel).join('')}</div>
    <small>Vs. original shows the change in each final stack for these cards alone.
    Each player started with 20,000 chips.</small>
  </details>`;
}

// All hands are completed local simulations. Nothing here reads the active table.
const potStudy = (() => {
  const names = {cfr:'CFR-NLHE', wiz:'WizGTO'};
  const calls={path:'/pots.json'}, bets={path:'/checkbacks.json'}, defend={};
  const opponentName=h=>h.defending?'Riverlab':names[h.opponent];
  const library=()=>mode===defend?bets:mode;
  let defendBand='';
  let mode=calls, rival='', band='', wager='', repeats='', betBand='', index=0, guess='', hint=false;
  let equityTenths = 250, raised=false, tracking=false, recorded=null;
  const revealed=new Set(), estimates=new Map(), seenSeats=new Map();
  const bb = n => number(n/100) + ' BB';
  const change = n => signed(n/100) + ' BB';
  const options = (pairs, picked) => pairs.map(([key,label]) =>
    `<option value="${key}" ${picked===key?'selected':''}>${label}</option>`).join('');
  const facing = h => h.line.at(-1)[2].split(':')[0];
  const matching = () => mode===defend ?
    defend.items.filter(h=>!defendBand || (defendBand==='large' ? h.before>=2000 : h.before<2000)) :
    mode===bets ?
    bets.items.filter(h=>!betBand || (betBand==='raised' ? hasRaise(h) : betBand==='large' ? h.pot>=2000 : h.pot<2000)) :
    (calls.items||[]).filter(h => (!rival||h.opponent===rival) && (!wager||wager===facing(h)) &&
    (!band || (band==='big' ? h.pot>=5000 : h.pot<5000)));

  function hands() {
    const list=matching();
    if (mode!==calls || !repeats) return list;
    // Multiple opponents and reversed seats can share a deal. Keep the first
    // eligible line only after applying the player's wager and opponent filters.
    const seen=new Set();
    return list.filter(h=>{
      if (seen.has(h.key)) return false;
      seen.add(h.key);
      return true;
    });
  }

  function canEstimate(h) {
    return !revealed.has(h.key) && (!seenSeats.has(h.key) || seenSeats.get(h.key)===h.seat);
  }

  function remainingDeals(list) {
    return new Set(list.filter(canEstimate).map(h=>h.key)).size;
  }

  function nextUnseen() {
    const list=hands();
    const offset=list.slice(index+1).concat(list.slice(0,index)).findIndex(canEstimate);
    if (offset<0) return;
    go((index+1+offset)%list.length);
    $('.pot-page').scrollIntoView({block:'start'});
    $('.pot-controls').focus({preventScroll:true});
  }

  function studyFrames(h) {
    const history = h.line.map(([street,seat,token])=>({street,seat,token}));
    // The final frame is before the user's choice. Never use the original move to build it.
    history.push({street:3,seat:h.seat,token:h.line.at(-1)[2]==='check'?'check':'call'});
    return reviewTimeline({over:true,seat:h.seat,hole:h.hole,board:h.board,history},true);
  }

  // Only render a complete heads-up river decision. Both players started with 20,000 chips.
  function playedFrames(h) {
    const history=h.line.map(([street,seat,token])=>({street,seat,token}));
    h.finish.forEach((token,i)=>history.push({street:3,seat:1-i%2,token}));
    return reviewTimeline({over:true,seat:1,hole:h.hole,board:h.board,history},true);
  }

  const hasRaise=h=>h.finish.length===3 && /^(raise|allin):/.test(h.finish[1]);

  function afterRaise(h) {
    const state=playedFrames(h)[h.line.length+2];
    const paid=20000-state.stacks[1];
    return {...h,pot:state.pot,stacks:state.stacks,call:state.call,move:h.finish[2],
      line:[...h.line,[3,1,h.finish[0]],[3,0,h.finish[1]]],
      outcomes:{fold:-paid,call:Math.sign(h.outcomes.check)*(paid+state.call)},
      opening:h};
  }

  // The big blind checked. Use the button's actual bet, but stop before
  // the big blind's reply. The original file still records the full line.
  function faceBet(h) {
    const state=playedFrames(h)[h.line.length+1];
    const paid=h.pot/2;
    if (state.actor!==0 || state.pot!==h.pot+h.bet || state.call!==h.bet)
      throw Error('Invalid first reply');
    return {...h,defending:true,seat:0,before:h.pot,hole:h.rival,rival:h.hole,
      ours:h.theirs,theirs:h.ours,stacks:state.stacks,pot:state.pot,call:state.call,
      move:h.finish[1],originalNet:-h.outcomes.bet,
      line:[...h.line,[3,1,h.finish[0]]],
      outcomes:{fold:-paid,call:-Math.sign(h.outcomes.check)*(paid+h.bet)}};
  }

  function currentHand() {
    const h=hands()[index];
    return raised && h ? afterRaise(h) : h;
  }

  function validBet(h) {
    const {pot,bet,finish,outcomes} = h;
    if (h.seat!==1 || h.opponent!=='cfr' || h.call!==0 || facing(h)!=='check' ||
        !Number.isSafeInteger(bet) || !Array.isArray(finish) || finish[0]!=='bet:'+bet ||
        ![-pot/2,0,pot/2].includes(outcomes?.check)) return false;
    const end=playedFrames(h).at(-1);
    if (!end || (finish.length!==2 && !hasRaise(h))) return false;
    const paid=20000-end.stacks[end.actor];
    if (finish.at(-1)==='fold') return outcomes.bet===(end.actor===1?-paid:paid);
    return finish.at(-1)==='call' && outcomes.bet===Math.sign(outcomes.check)*(paid+end.call);
  }

  function validHand(h,free) {
    if (!h || !Object.hasOwn(names,h.opponent) || ![0,1].includes(h.seat) ||
        (!free && !['fold','call'].includes(h.move)) || typeof h.key!=='string' || !/^(0|[1-9]\d*):(0|[1-9]\d*)$/.test(h.key) ||
        !h.key.split(':').every(n=>Number.isSafeInteger(+n)) ||
        typeof h.phh!=='string' || !h.phh.trim() || !h.ours || !h.theirs) return false;
    if (![h.hole,h.rival,h.board,h.stacks].every(Array.isArray) ||
        h.hole.length!==2 || h.rival.length!==2 || h.stacks.length!==2 || h.board.length!==5) return false;
    const result=compareShowdown(h.hole,h.rival,h.board);
    if (!result || result.ours.label!==h.ours || result.theirs.label!==h.theirs ||
        result.sign!==Math.sign(h.outcomes?.[free?'check':'call'])) return false;
    const {pot,call,seat,stacks,line,outcomes} = h;
    if (!Number.isSafeInteger(pot) || !Number.isSafeInteger(call) || (free ? pot<200 : pot<2000 || call<=0) ||
        !stacks.every(n=>Number.isSafeInteger(n) && n>=0 && n<=20000) ||
        stacks[0]+stacks[1]+pot!==40000 || stacks[seat]-stacks[1-seat]!==call) return false;
    const risk = (pot+call)/2;
    if (!free && (outcomes?.fold!==call-risk || ![-risk,0,risk].includes(outcomes?.call))) return false;
    if (!Array.isArray(line) || !line.length || !line.every(x=>
        Array.isArray(x) && x.length===3 && [0,1,2,3].includes(x[0]) && [0,1].includes(x[1]) &&
        typeof x[2]==='string' && /^(check|call|(bet|raise|allin):[1-9][0-9]*)$/.test(x[2]))) return false;
    const [street,actor] = line.at(-1);
    const last = studyFrames(h).at(-1);
    if (last?.pot!==pot || last.call!==call || !stacks.every((n,i)=>last.stacks[i]===n) ||
        street!==3 || actor===seat) return false;
    if (free) return validBet(h);
    return ['bet','raise','allin'].includes(facing(h)) &&
      (facing(h)==='allin')===(stacks[seat]===call);
  }

  // Only accept the exact PokerKit export format shipped with version 1.
  // Rebuild the original line, never the learner's alternative decision.
  function originalExport(h,free) {
    const seats=h.seat===0?[h.hole,h.rival]:[h.rival,h.hole];
    const moves=seats.map((cards,i)=>'d dh p'+(i+1)+' '+cards.join(''));
    const boards=['',h.board.slice(0,3).join(''),h.board[3],h.board[4]];
    const end=free ? h.finish.map((token,i)=>[3,1-i%2,token]) : [[3,h.seat,h.move]];
    const line=h.line.concat(end);
    let dealt=0;
    for (const [street,actor,token] of line) {
      if (street!==dealt) {
        moves.push('d db '+boards[street]);
        dealt=street;
      }
      const action=token==='fold'?'f':token.includes(':')?'cbr '+token.split(':')[1]:'cc';
      moves.push('p'+(actor+1)+' '+action);
    }
    const [,caller,choice]=line.at(-1);
    if (choice==='call') {
      const won=h.outcomes[free?'bet':'call']*(caller===h.seat?1:-1);
      const show=won>=0 || line.at(-2)[2].startsWith('allin:');
      moves.push('p'+(2-caller)+' sm '+seats[1-caller].join(''));
      moves.push('p'+(caller+1)+' sm'+(show?' '+seats[caller].join(''):''));
    }
    return `variant = 'NT'
ante_trimming_status = false
antes = [0, 0]
blinds_or_straddles = [50, 100]
min_bet = 100
starting_stacks = [20000, 20000]
actions = ['${moves.join("', '")}']`;
  }

  function validLibrary(items,free) {
    if (!Array.isArray(items) || !items.length) return false;
    const deals=new Map(), exports=new Set();
    for (const h of items) {
      if (!validHand(h,free) || h.phh!==originalExport(h,free)) return false;
      const identity=h.key+':'+h.opponent+':'+h.seat;
      if (exports.has(identity)) return false;
      exports.add(identity);
      // Reversed seats are valid only when the underlying deal stays the same.
      const seats=h.seat===0?[h.hole,h.rival]:[h.rival,h.hole];
      const dealt=JSON.stringify([...seats,h.board]);
      if (deals.has(h.key) && deals.get(h.key)!==dealt) return false;
      deals.set(h.key,dealt);
    }
    return true;
  }

  async function load(bank) {
    if (bank.loading) return;
    bank.loading=true;
    try {
      const response=await fetch(bank.path);
      if (!response.ok) throw Error();
      const data=await response.json();
      if (data.version!==1 || !validLibrary(data.items,bank===bets)) throw Error();
      if (bank===bets) defend.items=data.items.map(faceBet);
      bank.items=data.items;
    } catch { bank.error='The local hand library could not load.'; }
    finally {
      bank.loading=false;
      if (library()===bank && page()==='pots') {
        const focus=document.activeElement?.matches('.pot-modes button');
        render();
        if (focus) $('.pot-modes [aria-pressed=true]').focus({preventScroll:true});
      }
    }
  }

  function wagerLabel(t, added) {
    if (t==='call') return 'Call '+bb(added);
    if (!t.includes(':')) return actionName(t);
    const [kind,total]=t.split(':');
    return ({raise:'Raise to ',allin:'All-in to ',bet:'Bet '})[kind]+bb(+total);
  }

  // Stop at the decision even after the answer has been revealed on the main page.
  function replayStudy(h) {
    const frames=studyFrames(h), dialog=$('dialog'), box=$('#review');
    const player=i=>i===h.seat?'You':opponentName(h);
    let step=0;
    $('#review-title').textContent='Road to the river';
    function draw(focus='next') {
      const s=frames[step], last=step===frames.length-1;
      const previous=h.line[step-1];
      const caption=previous ? player(previous[1])+' &middot; '+wagerLabel(previous[2],frames[step-1].call) :
        'Blinds posted &middot; 0.5 / 1 BB';
      const seat=i=>`<div class="replay-seat ${s.actor===i?'acting':''}">
        <span>${player(i)}<br>${seats[i]}</span>${cards(i===h.seat?h.hole:[null,null])}
        <span>${bb(s.stacks[i])} left<br>${bb(20000-s.stacks[i])} in</span></div>`;
      box.innerHTML=`<div class="hand-replay pot-replay">
        <div class="pot-jumps">${streets.map((name,i)=>`<button data-jump="${i}"
          ${i===s.street?'aria-current="step"':''}>${name}</button>`).join('')}</div>
        <div class="replay-felt">${seat(1-h.seat)}
          <div class="replay-board"><b>Pot &middot; ${bb(s.pot)}</b>${cards(s.board)}</div>${seat(h.seat)}</div>
        <div class="replay-status" role="status">
          <small>${streets[s.street]} &middot; ${step} of ${h.line.length} moves</small>
          <p>${caption}</p><strong>${s.actor===h.seat?'Your turn':player(s.actor)+' to act'}</strong>
          &middot; ${s.call?bb(s.call)+' to call':'Can check'}</div>
        <div class="replay-nav">
          <button data-nav="prev" ${step?'':'disabled'}>Back</button>
          <button data-nav="next" class="primary">${last?(guess?'Back to answer':'Make choice'):'Next move'}</button>
        </div><div class="replay-nav secondary">
          <button data-nav="start">Restart</button>
          <button data-nav="end" ${last?'disabled':''}>Jump to decision</button>
        </div></div>`;
      const panel=box.querySelector('.pot-replay');
      function move(dir) {
        if (dir==='next' && last) {
          dialog.close();
          $('.pot-controls').focus();
          return;
        }
        if (dir==='next') step++;
        if (dir==='prev' && step) step--;
        if (dir==='start') step=0;
        if (dir==='end') step=frames.length-1;
        draw(dir==='prev' && step?'prev':'next');
      }
      panel.onclick=e=>{
        const button=e.target.closest('button');
        if (!button || button.disabled) return;
        if (button.dataset.jump!=null) {
          step=frames.findIndex(f=>f.street===Number(button.dataset.jump));
          draw();
        } else move(button.dataset.nav);
      };
      panel.onkeydown=e=>{
        if (e.altKey || e.ctrlKey || e.metaKey || e.repeat) return;
        if (e.key==='ArrowLeft' || (e.key==='ArrowRight' && !last)) {
          e.preventDefault();
          move(e.key==='ArrowLeft'?'prev':'next');
        }
      };
      if (!dialog.open) dialog.showModal();
      panel.querySelector('[data-nav="'+focus+'"]').focus();
    }
    draw();
  }

  function trail(h) {
    const frames=studyFrames(h);
    let k=0;
    return streets.map((name,i)=>{
      const moves=h.line.filter(x=>x[0]===i).map(([,who,t])=>{
        const label=wagerLabel(t,frames[k++].call);
        return `<li><span>${who===h.seat?'You':opponentName(h)}</span><b>${label}</b></li>`;
      }).join('');
      const board=i?h.board.slice(i===1?0:i+1,i+2).map(c=>esc(c)).join(' '):'';
      return `<div><h3>${name}<small>${board}</small></h3><ul>${moves}</ul></div>`;
    }).join('');
  }

  function unseenOption() {
    const remaining=remainingDeals(hands());
    return remaining?
      `<button data-study="unseen">Next unrevealed deal (${remaining} left)</button>`:
      '<p class="all-seen" role="status">You have seen every matching deal in this tab. Next hand repeats the list.</p>';
  }

  function shareReport() {
    if (!estimates.size) return '';
    const {all,bins}=estimateSummary([...estimates.values()]);
    const bands=['0 to 24.9%','25 to 49.9%','50 to 74.9%','75 to 100%'];
    const row=(name,r)=>r?`<tr><th scope="row">${name}</th><td>${r.count}</td>
      <td>${r.estimated.toFixed(1)}%</td><td>${r.observed.toFixed(1)}%</td></tr>`:'';
    return `<details class="estimate-summary">
      <summary>Review ${all.count} river ${all.count===1?'estimate':'estimates'}</summary>
      <p>Across all exercises and filters, ${all.matched} of ${all.count} recorded choices matched the price and your estimate.
      ${all.indifferent?'Either choice broke even on '+all.indifferent+'.':''}</p>
      <button data-study="price-review">Practice these call prices</button>
      <p>Choices that went against your estimates come first. This checks the price only.</p>
      <table><caption>Average share by estimate</caption>
        <thead><tr><th scope="col">Estimate</th><th scope="col">Deals</th><th scope="col">Yours</th><th scope="col">Actual</th></tr></thead>
        <tbody>${bins.map((b,i)=>row(bands[i],b)).join('')}</tbody>
        <tfoot>${row('All deals',all)}</tfoot>
      </table>
      <p>Actual counts a win as 100%, a tie as 50% and a loss as 0%, even when you folded.
      One deal counts once, regardless of pot size.</p>
      <details><summary>How far apart were the estimates and results?</summary>
        <p>Root mean squared error &middot; ${all.rmse.toFixed(1)} percentage points.</p>
        <p>Square each difference, average the squares, then take the square root. Large differences weigh more.</p>
      </details>
      <p>These deals are a small, selected sample. Results can vary even with accurate estimates.
      This exercise has no effect on the solver score.</p>
    </details>`;
  }

  function estimateControl(h) {
    if ((mode===bets && !raised) || guess) return '';
    if (!canEstimate(h)) return '<p>You already saw this deal. Try the slider without recording another estimate.</p>';
    return `<label class="track-share"><input type="checkbox" id="track-share" ${tracking?'checked':''}>
      Record my estimate when I call or fold</label>
      <small>One estimate per deal in this tab. Reloading clears the estimates.</small>`;
  }

  function showEstimate(entry) {
    if (!entry) return '';
    const {ticks,actual,preferred,consistent}=entry;
    const reason=preferred==='either'?'Both choices break even at your estimate.':
      `Your estimate favored ${preferred==='call'?'calling':'folding'}. ${consistent?'Your choice matched it.':'Your choice went against it.'}`;
    return `<div class="share-note"><b>Your estimate &middot; ${ticks/10}%</b>
      <p>${reason}</p><p>On this deal a call would win ${actual/10}% of the final pot.
      A single result cannot tell you the correct estimate.</p>
      <small>Moving the slider now keeps the original estimate.</small></div>`;
  }

  function calculator(h, bluff=false) {
    const risk = bluff ? h.bet : h.call;
    const total = h.pot+risk, price = (100*risk/total).toFixed(2);
    const lesson = bluff ?
      `<b>Pure bluff example</b> &middot; You need your opponent to fold <b>${price}%</b> of the time to break even.
      You risk ${bb(risk)} to win ${bb(h.pot)}. Divide ${bb(risk)} by ${bb(total)}.` :
      `You need <b>${price}%</b> of the final pot to break even.
      Divide ${bb(risk)} by ${bb(total)}. Count a tie as half a win.`;
    const note = bluff ?
      'Assume checking never wins or ties. You lose the bet after any call or raise. You choose the example fold rate.' :
      'Set your estimated share of the pot. This comparison excludes chips you already put in.';
    return `<div class="pot-hint">
      ${lesson}
      <div class="pot-equity">
        <label for="pot-equity">${bluff?'Opponent fold rate':'Example equity'} <b id="pot-share">${equityTenths/10}%</b></label>
        <input type="range" id="pot-equity" min="0" max="100" step="0.1" value="${equityTenths/10}"
          aria-describedby="pot-explain" aria-valuetext="${equityTenths/10}%">
        <output for="pot-equity" id="pot-value">${priceValue(h,bluff,equityTenths)}</output>
        <small id="pot-explain">${note}</small>
        ${estimateControl(h)}
      </div>
    </div>`;
  }

  document.addEventListener('input',({target})=>{
    if (target.id!=='pot-equity') return;
    equityTenths=Math.round(target.valueAsNumber*10);
    const share=equityTenths/10+'%';
    target.setAttribute('aria-valuetext',share);
    $('#pot-share').textContent=share;
    $('#pot-value').textContent=priceValue(currentHand(),mode===bets && !raised,equityTenths);
  });

  function raiseResults(h) {
    const lines=[
      ['check','Check',h.opening.outcomes.check],
      ['fold','Bet, then fold',h.outcomes.fold],
      ['call','Bet, then call',h.outcomes.call]
    ];
    return `<div class="river-lines">
      <b>Three river lines</b>
      ${lines.map(([move,label,net])=>`<div class="row">
        <span>${label}</span><b class="${tone(net)}">${change(net)}</b>
        ${move===guess || move===h.move?`<small>${[move===guess?'Your choice':'',move===h.move?'Original play':''].filter(Boolean).join(' &middot; ')}</small>`:''}
      </div>`).join('')}
      <p>Checking was only available before the bet. Both betting lines use the same raise.</p>
    </div>`;
  }

  function seatLedger(h) {
    if (!guess) return '';
    if (mode===calls) {
      const state=riverSequence(studyFrames(h),[...h.line.map(row=>row[2]),h.move]);
      if (!state) return '';
      const sign=Math.sign(h.outcomes.call)*(h.seat?1:-1);
      return compareRiverSeats({...state,sign,seat:h.seat,choice:state.prefix+guess});
    }
    const original=h.opening || h;
    const raiseTo=hasRaise(original)?Number(original.finish[1].split(':')[1]):0;
    const played=raiseTo?'raise-'+original.finish[2]:original.finish[1];
    const choice=h.opening?'raise-'+guess:guess==='bet'?played:guess;
    const pot=h.defending?h.before:original.pot;
    const sign=h.defending?-Math.sign(h.outcomes.call):Math.sign(original.outcomes.check);
    const amounts=raiseTo?[original.bet,raiseTo]:[original.bet];
    return compareRiverSeats({pot,amounts,first:1,sign,seat:h.seat,original:played,choice});
  }

  function answer(h) {
    const gap=h.outcomes.call-h.outcomes.fold;
    const actual=h.move==='call'?'called':h.move==='fold'?'folded':'raised to '+bb(+h.move.split(':')[1]);
    const player=h.defending?'CFR-NLHE':'Riverlab';
    return `<div class="pot-answer" aria-live="polite">
      <small>Your choice · ${actionName(guess)}</small>
      <h2>You ${guess==='call'?'called':'folded'} <strong class="${tone(h.outcomes[guess])}">${change(h.outcomes[guess])}</strong></h2>
      <p>Net result from the start of the hand. ${player} ${actual} in the original simulation.</p>
      ${h.defending && hasRaise(h)?`<p>The original raise and Riverlab's reply returned ${change(h.originalNet)} to CFR-NLHE.
      The two choices below end the hand immediately.</p>`:''}
      ${showEstimate(recorded)}
      ${h.opening?raiseResults(h):`<div class="pot-results"><span>Call <b>${change(h.outcomes.call)}</b></span><span>Fold <b>${change(h.outcomes.fold)}</b></span></div>`}
      <p>${gap===0?'Both choices returned the same amount.':`On this deal, ${gap>0?'calling':'folding'} returned ${bb(Math.abs(gap))} more than ${gap>0?'folding':'calling'}.`}
      One result cannot tell you which choice wins more over time.</p>
      <div class="pot-actions"><button data-study="next">Next hand →</button>
      <button data-study="export" title="Poker Hand History file with both simulated hands">Export PHH</button></div>
      <small>The export includes both simulated hands and the original move.</small>
      ${mode!==bets || betBand==='raised'?unseenOption():''}
      ${shareReport()}
      ${h.opening?`<p class="transfer-note">Folding loses the ${bb(h.bet)} bet and ${bb(h.opening.pot/2)} committed before the river.
      Checking instead of betting would have returned <b>${change(h.opening.outcomes.check)}</b>.
      </p>`:''}
      <p>Try a different river decision with solver feedback.</p>
      <button data-do="river-drills">Practice river calls</button></div>`;
  }

  function explainBet(h) {
    // Describe observed cards and transfers without guessing the opponent's intent.
    const win=h.outcomes.check;
    const fold=h.finish.at(-1)==='fold';
    if (fold && hasRaise(h)) {
      return 'Riverlab folded to the raise. It lost the '+bb(h.bet)+' bet plus '+bb(h.pot/2)+' already in the pot.';
    }
    if (fold) {
      if (win<0) return 'CFR-NLHE folded the stronger hand. Betting changed a loss into a win.';
      if (!win) return 'A check would have split the pot. The fold gave Riverlab the whole pot.';
      return 'CFR-NLHE folded the weaker hand. Its fold paid nothing extra because it never matched the bet.';
    }
    if (!win) return 'The hands tied. Both players recovered their contributions at showdown.';
    const amount=Math.abs(h.outcomes.bet-win);
    return (hasRaise(h)?'Riverlab called the raise. ':'CFR-NLHE called. ')+
      'Each player added '+bb(amount)+' on the river. Riverlab '+(win>0?'won':'lost')+' that extra amount.';
  }

  function betChoice(h) {
    if (!guess) return `<div class="pot-price"><b>CFR-NLHE checked</b><span>${(100*h.bet/h.pot).toFixed(1)}% pot bet</span></div>
      <p>Check to see the showdown, or try the recorded bet. If CFR-NLHE raises, you decide whether to call or fold.</p>
      <div class="pot-actions"><button data-study="check">Check</button><button data-study="bet">Bet ${bb(h.bet)}</button></div>
      <small>These hands come from simulations where Riverlab bet. One outcome cannot grade the decision.</small>`;
    const name=move=>move==='check'?'Checking':hasRaise(h)?'Betting and then '+(h.finish[2]==='call'?'calling':'folding'):'Betting';
    const diff=h.outcomes.bet-h.outcomes.check;
    const frames=playedFrames(h);
    const reply=h.finish.map((token,i)=>`<li><span>${i%2?'CFR-NLHE':'Riverlab'}</span>
      <b>${wagerLabel(token,frames[h.line.length+i].call)}</b></li>`).join('');
    return `<div class="pot-answer" aria-live="polite">
      <small>Your choice &middot; ${guess==='check'?'Check':'Bet '+bb(h.bet)}</small>
      <h2>${name(guess)} <strong class="${tone(h.outcomes[guess])}">${change(h.outcomes[guess])}</strong></h2>
      <p>Net result from the start of this hand.</p>
      ${hasRaise(h)?raiseResults(afterRaise(h)):`<div class="pot-results"><span>Check <b>${change(h.outcomes.check)}</b></span>
      <span>Bet <b>${change(h.outcomes.bet)}</b></span></div>`}
      <p>${!diff?'Checking and the original betting line returned the same amount.':name(diff>0?'bet':'check')+' returned '+bb(Math.abs(diff))+' more than '+(diff>0?'checking':'the original betting line')+' on this deal.'}
      Checking ends the hand immediately.</p>
      <p class="transfer-note">${explainBet(h)}</p>
      <div class="pot-trail"><h3>Recorded betting line</h3><ul>${reply}</ul></div>
      <p>This comparison uses one deal. It cannot tell you which play earns more on average.</p>
      <div class="pot-actions"><button data-study="next">Next hand &rarr;</button>
      <button data-study="export">Export PHH</button></div>
      <small>The file contains both simulated hands and the original betting line.</small></div>`;
  }

  function view() {
    const free=mode===bets, defending=mode===defend, bank=library();
    const tabs=`<div class="pot-modes" role="group" aria-label="River exercise">
      <button data-study="calls" aria-pressed="${mode===calls}">Call or fold</button>
      <button data-study="bets" aria-pressed="${free}">Bet or check</button>
      <button data-study="defend" aria-pressed="${defending}">Face a bet</button></div>`;
    if (bank.error) return tabs+`<section>${bank.error} <button data-study="retry">Retry</button></section>`;
    if (!bank.items) { load(bank); return tabs+'<section>Loading river hands&hellip;</section>'; }
    const list=hands(), h=currentHand();
    const lines=mode===calls?matching():[];
    const deals=new Set(lines.map(item=>item.key)).size;
    const heading = `<div class="pot-page">
      <div class="heading"><h1>${defending?'Defend the river':free?'River betting':'Big pot review'}</h1><span>River &middot; ${h?'Hand '+(index+1)+' of '+list.length:'No matches'}</span></div>
      ${tabs}` + (defending?`<div class="pot-filters"><select id="defend-band" aria-label="Pot before Riverlab bet">
        ${options([['','All pots'],['small','Below 20 BB'],['large','20+ BB']],defendBand)}</select>
        ${h?'<button data-study="skip">Skip hand</button>':''}</div>
        <p class="deal-count">Play the big blind in the same deals as Bet or check.
        You checked. Riverlab bet. The filter uses the pot before that bet.</p>` : free ? `<div class="pot-filters"><select id="bet-band" aria-label="River situation">
        ${options([['','All pot sizes'],['small','Below 20 BB'],['large','20+ BB'],['raised','Face a raise']],betBand)}</select>
        ${h?'<button data-study="skip">Skip hand</button>':''}</div>` : `
      <div class="pot-filters"><select aria-label="Opponent" id="pot-rival">${options([['','Both bots'],...Object.entries(names)],rival)}</select>
      <select aria-label="Pot size" id="pot-band">${options([['','All pots'],['medium','20–49.99 BB'],['big','50+ BB']],band)}</select>
      <select aria-label="Wager faced" id="pot-wager">${options([['','All wagers'],['bet','Facing a bet'],['raise','Facing a raise'],['allin','Facing all-in']],wager)}</select>
      <select aria-label="Repeated deals" id="pot-repeats">${options([['','All lines'],['once','One per deal']],repeats)}</select>
      ${h?'<button data-study="skip">Skip hand</button>':''}</div>
      ${lines.length>deals?`<p class="deal-count" role="status">${lines.length} betting lines use ${deals} deals.
      ${repeats?'Showing the first match for each deal.':'Choose One per deal to avoid repeated cards.'}</p>`:''}`);
    if (!h) return heading+`<section><p role="status">No saved hands match these filters.</p>
      <button data-study="clear">Clear filters</button></section></div>`;
    // Skipping without answering still exposes this seat's two cards.
    if (seenSeats.has(h.key) && seenSeats.get(h.key)!==h.seat) revealed.add(h.key);
    seenSeats.set(h.key,h.seat);
    return heading+`<div class="pot-layout"><div><section class="pot-felt">
      <small>${opponentName(h)} · ${seats[1-h.seat]}</small>
      ${cards(guess?h.rival:[null,null])}
      ${guess?`<strong>${esc(h.theirs)}</strong>`:''}
      <div class="pot-amount">Pot &nbsp; ${bb(h.pot)}</div>
      ${cards(h.board)}
      <div class="pot-own">${cards(h.hole)}</div>
      <b>You · ${seats[h.seat]} · ${esc(h.ours)}</b></section>
      <section class="pot-controls" tabindex="-1" aria-label="River decision">
      ${defending && !guess && !canEstimate(h)?'<p class="raise-notice">You already saw both hands. This repeat will not count as a new estimate.</p>':''}
      ${h.opening?`<p class="raise-notice">You bet ${bb(h.bet)}. CFR-NLHE raised to ${bb(h.bet+h.call)}.</p>`:''}
      ${free && !raised?betChoice(h)+(hint?calculator(h,true):
        '<button class="pot-help" data-study="hint">What if I bluff?</button>'):`<div class="pot-price"><b>${bb(h.call)} to call</b><span>${bb(h.pot+h.call)} after calling</span></div>
      ${guess?answer(h):`<p>${facing(h)==='allin'?'Your opponent is all-in. Calling uses your remaining chips.':'Choose between calling and folding. This exercise leaves out raises.'}</p>
      <div class="pot-actions"><button data-study="fold">Fold</button><button data-study="call">Call ${bb(h.call)}</button></div>`}
      ${hint||guess?calculator(h):
        '<button class="pot-help" data-study="hint">Show pot odds</button>'}`}
      ${free && !raised?riverExamples.render(h.pot,h.bet,true):''}
      ${seatLedger(h)}
      ${guess?relatedButton(h.hole,{actor:h.seat,street:3,board:h.board,pot:h.pot,call:h.call})+
        showdownPanel(h,true)+riverPanel(h):''}
      </section></div>
      <section class="pot-trail"><h2>Action history</h2><p>200 BB each · Blinds 0.5 / 1 BB</p>
      <button data-study="replay">Replay to river</button>
      ${trail(h)}<small>Completed simulation · ${esc(h.key)}</small></section></div></div>`;
  }

  function go(n) {
    if (mode===bets) riverExamples.reset();
    tracking=false;recorded=null;
    equityTenths=250;guess='';hint=false;index=n;raised=mode===bets && betBand==='raised';render();
  }
  document.addEventListener('change',e=>{
    if (e.target.matches('.seat-ledger select')) {
      const ledger=e.target.closest('.seat-ledger');
      ledger.querySelectorAll('[data-transfer]').forEach(p=>p.hidden=p.dataset.transfer!==e.target.value);
      ledger.querySelectorAll('[data-river-line]').forEach(b=>
        b.setAttribute('aria-pressed',String(b.dataset.riverLine===e.target.value)));
      return;
    }
    if (e.target.id==='track-share') {
      tracking=e.target.checked;
      return;
    }
    if (e.target.id==='defend-band') defendBand=e.target.value;
    else if (e.target.id==='bet-band') betBand=e.target.value;
    else if (e.target.id==='pot-rival') rival=e.target.value;
    else if (e.target.id==='pot-band') band=e.target.value;
    else if (e.target.id==='pot-wager') wager=e.target.value;
    else if (e.target.id==='pot-repeats') repeats=e.target.value;
    else return;
    go(0);
    document.getElementById(e.target.id)?.focus({preventScroll:true});
  });
  document.addEventListener('click',e=>{
    const jump=e.target.closest('.seat-ledger [data-river-line]');
    if (jump) {
      const menu=jump.closest('.seat-ledger').querySelector('select');
      menu.value=jump.dataset.riverLine;
      menu.dispatchEvent(new Event('change',{bubbles:true}));
      return;
    }
    const a=e.target.closest('[data-study]')?.dataset.study;
    if (!a || page()!=='pots') return;
    if (a==='calls' || a==='bets' || a==='defend') {
      mode.state={index,guess,hint,equityTenths,raised,tracking,recorded};
      mode=a==='calls'?calls:a==='bets'?bets:defend;
      ({index,guess,hint,equityTenths,raised,tracking,recorded}=mode.state ||
        {index:0,guess:'',hint:false,equityTenths:250,raised:false,tracking:false,recorded:null});
      render();
      $('[data-study="'+a+'"]').focus({preventScroll:true});
      return;
    }
    if (a==='clear') {
      if (mode===calls) rival=band=wager=repeats='';
      else if (mode===defend) defendBand='';
      else betBand='';
      go(0);
      $(mode===calls?'#pot-rival':mode===defend?'#defend-band':'#bet-band').focus();
      return;
    }
    if (a==='retry') { library().error='';render();return; }
    if (a==='replay') return replayStudy(currentHand());
    if (a==='export' && guess) {
      const h=hands()[index], link=document.createElement('a');
      link.href=URL.createObjectURL(new Blob([h.phh],{type:'text/plain;charset=utf-8'}));
      link.download='Riverlab-'+h.opponent+'-'+h.key.replace(':','-')+'-'+seats[h.seat]+'.phh';
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000);return;
    }
    if (a==='price-review' && guess && estimates.size) {
      return startPrices([...estimates.values()].map(e=>e.question).sort((a,b)=>b.gap-a.gap));
    }
    if (a==='unseen' && (mode!==bets || betBand==='raised') && guess) return nextUnseen();
    if (a==='skip'||a==='next') {
      go((index+1)%hands().length);
      $('.pot-page').scrollIntoView({block:'start'});return;
    }
    if (a==='bet' && hasRaise(hands()[index])) {
      // Fold rate and call equity describe different decisions.
      raised=true;hint=false;equityTenths=250;
      render();
      $('.pot-controls').focus();
      return;
    }
    // A check also shows both hands, even if the learner never faced the raise.
    if (mode===bets && !guess && (a==='check' || a==='bet')) revealed.add(currentHand().key);
    if (!guess && (a==='call' || a==='fold')) {
      const h=currentHand();
      if (tracking && hint && canEstimate(h)) {
        recorded=reviewEstimate(h,equityTenths,a);
        estimates.set(h.key,{...recorded,question:estimatePrice(h,recorded)});
      }
      revealed.add(h.key);
    }
    if (a==='hint') hint=true;
    if (a==='fold'||a==='call'||a==='bet'||a==='check') guess=a;
    render();
    if (a==='hint') $('#pot-equity').focus();
    if (guess) $('.pot-answer').scrollIntoView({block:'nearest'});
  });
  return view;
})();

// Only the study page keeps slider choices across renders. Saved hand reviews start fresh.
const riverExamples=(()=>{
  const cases={
    thin:{name:'Small edge',fold:35,raise:0,vsFold:100,vsCall:55,vsRaise:20},
    risk:{name:'With raises',fold:35,raise:15,vsFold:100,vsCall:55,vsRaise:20},
    bluff:{name:'Bluff',fold:40,raise:0,vsFold:0,vsCall:0,vsRaise:0}
  };
  const bb=n=>number(n/100)+' BB';
  let studyPlan=cases.thin, planOpen=false;
  function reset() { studyPlan=cases.thin;planOpen=false; }

  function amount(n,unsigned=false) {
    const size=Math.abs(n);
    const unit=size && size<1000?'&lt;0.001':number(Math.round(size/1000)/1000);
    return (unsigned?'':n<0?'-':n>0?'+':'')+unit+' BB';
  }

  function valueHeadline(pot,bet,betPlan) {
    const {difference}=riverBetTotals(pot,bet,betPlan);
    if (!difference) return 'Same average return';
    return (difference>0?'Betting':'Checking')+' earns '+amount(difference,true)+' more';
  }

  function valueResult(pot,bet,betPlan) {
    const result=riverBetTotals(pot,bet,betPlan);
    const row=(name,n)=>`<div class="row"><span>${name}</span><b class="${tone(n)}">${amount(n)}</b></div>`;
    const {difference,changes}=result;
    return `<h3>Average returns</h3>
      ${row('Check',result.checking)}${row('Bet',result.betting)}
      ${row('Bet minus check',difference)}
      <p>How each response changes the result</p>
      ${row('Folds',changes.fold)}${row('Calls',changes.call)}${row('Raises',changes.raise)}
      <p data-call-target>${breakEvenAgainstCalls(bet,betPlan,result)}</p>`;
  }

  function render(pot,bet,study=false,checked=false) {
    const allIn=pot+2*bet===40000;
    const betPlan=study?studyPlan:cases.thin;
    const slider=(key,name,off=false)=>`<label>${name}<b>${betPlan[key]}%</b>
      <input type="range" min="0" max="100" step="1" value="${betPlan[key]}" data-rate="${key}"
        aria-label="${name}" aria-valuetext="${betPlan[key]}%" ${off?'disabled':''}></label>`;
    const calls=100-betPlan.fold-betPlan.raise;
    return `<details class="value-example" data-pot="${pot}" data-bet="${bet}" data-for="${study?'study':'review'}" ${study && planOpen?'open':''}>
      <summary>What if checking can win?</summary>
      ${study?'':`<p>${checked?'You checked. Try a half-pot bet, limited to your remaining chips.':'This example uses your opening bet.'}
      The rates below are examples. They do not use the actual reply or result.</p>`}
      <p>Compare checking with betting ${bb(bet)} into ${bb(pot)}. ${allIn?'You are all-in. Your opponent cannot raise.':'Assume you fold to a raise.'}</p>
      <div class="value-presets">${Object.entries(cases).filter(([,v])=>!allIn || !v.raise).map(([key,value])=>
        `<button type="button" data-case="${key}" aria-pressed="${value.name===betPlan.name}">${value.name}</button>`).join('')}</div>
      <div class="value-headline" role="status">${valueHeadline(pot,bet,betPlan)}</div>
      <p>How often does your opponent respond each way?</p>
      ${slider('fold','Folds')}${slider('raise','Raises',allIn)}
      <div class="row">Calls <b data-call-rate>${calls}%</b></div>
      <p>If you check, what share of the pot do you expect against each group? A tie counts as half.</p>
      ${slider('vsFold','Against hands that fold',!betPlan.fold)}
      ${slider('vsCall','Against hands that call',!calls)}
      ${slider('vsRaise','Against hands that raise',!betPlan.raise)}
      <div class="value-result">${valueResult(pot,bet,betPlan)}</div>
      <p>These are example rates. The comparison excludes earlier bets and uses no hidden cards.</p>
    </details>`;
  }

  function updateExample(box,betPlan) {
    const pot=+box.dataset.pot, bet=+box.dataset.bet;
    if (box.dataset.for==='study') studyPlan=betPlan;
    const calls=100-betPlan.fold-betPlan.raise;
    box.querySelector('[data-call-rate]').textContent=calls+'%';
    const empty={raise:pot+2*bet===40000,vsFold:!betPlan.fold,vsCall:!calls,vsRaise:!betPlan.raise};
    for (const slider of box.querySelectorAll('[data-rate]')) {
      const key=slider.dataset.rate;
      slider.value=betPlan[key];
      slider.disabled=!!empty[key];
      slider.setAttribute('aria-valuetext',slider.value+'%');
      slider.previousElementSibling.textContent=slider.value+'%';
    }
    box.querySelectorAll('[data-case]').forEach(b=>
      b.setAttribute('aria-pressed',cases[b.dataset.case].name===betPlan.name));
    box.querySelector('.value-headline').innerHTML=valueHeadline(pot,bet,betPlan);
    box.querySelector('.value-result').innerHTML=valueResult(pot,bet,betPlan);
  }

  document.addEventListener('toggle',({target})=>{
    if (target.matches?.('.value-example[data-for="study"]') && target.isConnected) planOpen=target.open;
  },true);
  document.addEventListener('click',({target})=>{
    const button=target.closest('.value-example [data-case]');
    if (!button || !Object.hasOwn(cases,button.dataset.case)) return;
    updateExample(button.closest('.value-example'),cases[button.dataset.case]);
  });
  document.addEventListener('input',({target})=>{
    const key=target.dataset?.rate;
    if (!key || !target.closest('.value-example') || !['fold','raise','vsFold','vsCall','vsRaise'].includes(key)) return;
    const box=target.closest('.value-example');
    if (target.disabled) return;
    const betPlan={name:''};
    for (const input of box.querySelectorAll('[data-rate]')) betPlan[input.dataset.rate]=input.valueAsNumber;
    if (betPlan.fold+betPlan.raise>100) betPlan[key==='fold'?'raise':'fold']=100-betPlan[key];
    updateExample(box,betPlan);
  });

  return {render,reset};
})();
