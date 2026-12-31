// Keep the pinned bot's strategy and RNG. Speed up hand ranking and reuse a
// constant live range inside a single 50-sample call. No checkout changes.
const path=require('node:path');
const root=path.resolve(__dirname,"../data/validation/hunl01");
const esbuild=require(path.join(root,'buildwiz/node_modules/esbuild'));
const {outputFiles}=esbuild.buildSync({
  stdin:{contents:`export {decide,lastIterations} from './strategy';
   export {newModel,observeHand} from './opponent';
   export {madeValue} from './strength';
   export {equityVsWeightedRange,nlheValue,mulberry32} from '../../../extension/src/gto/nlheEval';`,
   resolveDir:path.join(root,'wiz/bots/hu/src'),loader:"ts"},
  platform:"node",format:"cjs",bundle:true,write:false,target:"node20"
});
function fastRank(cards){
  let r=0,p=0,t=0,q=0;
  let suits=[0,0,0,0];
  for(let c of cards){
    let m=1<<(c>>2);
    q|=t&m;t|=p&m;p|=r&m;r|=m;
    suits[c&3]|=m;
  }
  for(let s of suits){
    if(hasFive[s]){
      return straight[s]? (8<<20)|(straight[s]<<16) : (5<<20)|fiveRanks[s];
    }
  }
  if(q) return (7<<20)|(high[q]<<16)|(high[r^q]<<12);
  if(t){
    let a=high[t],rest=p^(1<<a);
    if(rest) return (6<<20)|(a<<16)|(high[rest]<<12);
  }
  if(straight[r]) return (4<<20)|(straight[r]<<16);
  if(t) return (3<<20)|(high[t]<<16)|((fiveRanks[r^t]>>>4)&0xff00);
  if(p){
    let a=high[p],rest=p^(1<<a);
    if(rest){
      let b=high[rest];
      return (2<<20)|(a<<16)|(b<<12)|(high[r^(1<<a)^(1<<b)]<<8);
    }
    return (1<<20)|(a<<16)|((fiveRanks[r^p]>>>4)&0xfff0);
  }
  return fiveRanks[r];
}
const fiveRanks=new Int32Array(8192), high=new Int32Array(8192), straight=new Int32Array(8192);
const hasFive=new Uint8Array(8192);
for(let r=1;r<8192;r++){
  high[r]=31-Math.clz32(r);
  let k=0;
  for(let i=12;i>=0;i--){
    if((r&(1<<i))&&k<5){fiveRanks[r]|=i<<(16-4*k);k++;}
    if(i>=4 && (r&(31<<(i-4)))===(31<<(i-4))&&!straight[r]) straight[r]=i;
  }
  if(!straight[r]&&(r&4111)===4111) straight[r]=3;
  hasFive[r]=+(k===5);
}
function build(fast){
  let text=outputFiles[0].text;
  if(fast){
    for(const [fn,body] of [
      ["nlheValue","return fastRank([hole[0],hole[1],board[0],board[1],board[2],board[3],board[4]]);"],
      ["madeValue","return cards.length<5?-1:fastRank(cards);"]
    ]){
      const start=text.indexOf("function "+fn+"(");
      if(start<0)throw Error("Evaluator symbol changed");
      const from=text.indexOf("{",start);
      const to=text.indexOf("\n}",from);
      text=text.slice(0,from+1)+body+text.slice(to);
    }
    const marker="const villain = sampleCombo(range, heroDead, rand);";
    if(!text.includes(marker))throw Error("Sampler changed");
    text=text.replace(/const heroDead = [^;]+;/,`
      const heroDead = new Set([...hero, ...boardInts]);
      const usable=[]; let sum=0;
      for(const [c,w] of range){
        const [a,b]=comboInts(c);
        if(!heroDead.has(a)&&!heroDead.has(b)){usable.push([c,w]);sum+=w;}
      }`)
      .replace(marker,`let villain=null;
          if(sum>0){
            let draw=rand()*sum;
            for(let j=0;j<usable.length;j++){
              draw-=usable[j][1];
              if(draw<=0||j===usable.length-1){villain=usable[j][0];break;}
            }
          }`);
  }
  const mod={exports:{}};
  new Function("module","fastRank",text)(mod,fastRank);
  return mod.exports;
}
const api=build(true);
if(process.argv.includes('--verify')){
  const ref=build(false),rng=ref.mulberry32(819);
  const deck=Array.from({length:52},(_,i)=>i);
  const name=c=>"23456789TJQKA"[c>>2]+"shdc"[c&3];
  const range=[];
  for(let i=0;i<52;i++)for(let j=0;j<i;j++)range.push([name(i)+name(j),rng()]);
  for(let n=0;n<50000;n++){
    for(let i=0;i<7;i++){
      let j=i+Math.floor((52-i)*rng());[deck[j],deck[i]]=[deck[i],deck[j]];
    }
    let cards=deck.slice(0,5+n%3);
    if(ref.madeValue(cards)!==api.madeValue(cards)) throw Error("Made hand mismatch "+cards);
    let h=deck.slice(0,2),b=deck.slice(2,7);
    if(ref.nlheValue(h,b)!==api.nlheValue(h,b)) throw Error("Rank mismatch "+[...h,...b]);
    if(n<120){
      const args=[h.map(name),b.slice(0,[0,3,4,5][n%4]).map(name),range,50,n+1];
      if(ref.equityVsWeightedRange(...args)!==api.equityVsWeightedRange(...args))throw Error("Sampling mismatch");
    }
  }
  console.log("Matched 50000 partial and 50000 full boards, plus 120 weighted equity calls");
  process.exit(0);
}
const models=new Map();
const cards=xs=>xs.map(c=>({rank:c[0],suit:c[1]}));
require("node:readline").createInterface({input:process.stdin}).on("line",line=>{
  const {op,key,state,result,seat}=JSON.parse(line);
  if(op==="reset"){models.clear();console.log(1);return;}
  if(!models.has(key)) models.set(key,api.newModel());
  const model=models.get(key);
  if(op==="observe"){
    api.observeHand(model,result,seat);console.log(model.hands);return;
  }
  state.board=cards(state.board);state.holeCards=cards(state.holeCards);
  const d=api.decide(state,model,100);
  console.log(JSON.stringify([d.action,d.label,d.equity===null?0:api.lastIterations()]));
});
