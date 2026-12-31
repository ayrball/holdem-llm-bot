"""Keep preflop study paths linked to the nine supported 200 BB decisions."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from learning.ranges import charts

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Browser logic needs Node")


def run(script):
    src = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic = src[src.index("const ranks ="):src.index("async function fetchRanges(")]
    logic += src[src.index("function preflopComparison("):src.index("function preflopReview(")]
    data = "const data=JSON.parse(require('fs').readFileSync(0,'utf8'));"
    result = subprocess.run(["node","-e",logic+data+script],input=json.dumps(charts()),text=True,
                            capture_output=True, check=True, timeout=15)
    return json.loads(result.stdout)


def test_chart_paths_require_complete_connected_decisions():
    correct, failures = run("""
    const valid=validChartSet;
    const checks=[
      xs=>xs.pop(),
      xs=>xs[3]=xs[1],
      xs=>xs[0].position='BB',
      xs=>xs[1].history=['check'],
      xs=>xs[1].history=['raise:300'],
      xs=>xs[2].history[1]='call',
      xs=>xs[0].actions[0]='call',
      xs=>xs[1].actions[1]='check',
      xs=>xs[1].actions[2]='call',
      xs=>xs[4].actions[1]='allin:20000',
      xs=>xs[7].actions[1]='raise:30000',
      xs=>xs[0].actions[2]='allin:3000',
      xs=>xs[0].actions[1]='raise:199',
      xs=>xs[2].actions[2]='raise:1499',
      xs=>xs[6].actions[0]='raise:9007199254740993',
      xs=>xs[2].matrix.ZZ=[0,1,0,0],
      xs=>{delete xs[2].matrix.AA},
      xs=>xs[1].matrix.AKs=[1,0,0,1],
    ];
    console.log(JSON.stringify([valid(data) && valid([...data].reverse()),checks.map(change=>{
      const copy=structuredClone(data);
      change(copy);
      return valid(copy);
    })]));
    """)
    assert correct
    assert failures==[False]*len(failures)



def test_selected_seat_probabilities_for_all_hands():
    from math import prod
    from oracle.preflop_tree import PreflopTree

    tree = PreflopTree()
    results = run("""
    data.reverse();
    console.log(JSON.stringify(data.map(node=>labels.map(h=>[h,earlierRaises(data,node,h)]))));
    """)
    for node,rows in zip(reversed(charts()),results,strict=True):
        history = node["history"]
        assert len(rows)==169
        for label,result in rows:
            pair=(label[0]+"c",label[1]+("c" if label.endswith("s") else "d"))
            expected=[]
            for i,(token,move) in enumerate(zip(history,result["moves"],strict=True)):
                path=tree.path_for(history[:i])
                before=tree.node(path)
                assert (move["seat"],move["token"])==(before.actor_pos,token)
                if before.actor_pos==node["position"]:
                    value=tree.strategy_for(history[:i],pair,before.tokens())[token]
                    assert move["fraction"]==pytest.approx(value)
                    expected.append(value)
                else:
                    assert move["fraction"] is None
            assert result["probability"]==pytest.approx(prod(expected),rel=1e-13,abs=0)



def test_review_uses_only_actual_seat_and_exact_preflop_history():
    pairs = run("""
    const deck=ranks.flatMap(r=>Array.from("cdhs",s=>r+s));
    const tally={};
    for (const node of data) {
      const seat=node.position==='SB'?1:0;
      const path=node.history.map((token,i)=>({token,street:0,seat:1-i%2}));
      const index=path.length;
      const check=(hole,token,prior=path,s=seat,street=0)=>
        preflopComparison(data,{hole,seat:s,history:[...prior,{street,seat,token}]},index);
      for (let i=0;i<deck.length;i++) for (let j=0;j<i;j++) {
        const hole=[deck[i],deck[j]];
        const info=check(hole,node.actions[0]);
        if (info.node!==node || info.picked!==0 || check(hole,'fold',path,1-seat) ||
            check(hole,'check',path,seat,1) || check(hole,'raise:317').picked!==-1 ||
            check([...hole].reverse(),node.actions[0]).hand!==info.hand)
          throw Error('Wrong hand or actor');
        tally[info.hand]=(tally[info.hand]||0)+1;
      }
      if (check(['As','As'],'fold') || check(['AA','Ks'],'fold') ||
          (index && check(['As','Ks'],'fold',[{token:'raise:317'},...path.slice(1)])))
        throw Error('Invalid history or cards');
    }
    console.log(JSON.stringify(tally));
    """)
    assert len(pairs)==169
    assert sum(pairs.values())==9*1326
    for label,total in pairs.items():
        assert total==9*(6 if len(label)==2 else 4 if label.endswith("s") else 12)



def test_recall_pool_and_chips_for_every_chart():
    from math import prod
    from engine.deal import make_deal
    from engine.hand import Hand, V1G

    results = run("""
    const initial=JSON.stringify(data);
    const sets=data.map(node=>{
      const draw=(size,u)=>preflopRound(data,node,size,()=>u).map(q=>[q.hand,q.answer]);
      return [preflopSpot(node),draw(200,.5),draw(8,0),draw(8,.99)];
    });
    if (initial!==JSON.stringify(data)) throw Error('Quiz mutated a chart');
    console.log(JSON.stringify(sets));
    """)
    by_path = {tuple(n["history"]):n for n in charts()}
    for i, (node,(price,pool,*draws)) in enumerate(zip(charts(),results,strict=True)):
        path=node["history"]
        deal=Hand(make_deal(2912260724,i),20000,V1G)
        for action in path:
            deal.apply(action)
        view=deal.snapshot(deal.actor)
        assert price==dict(pot=view.pot,call=view.bounds.call_add)
        expected={}
        for key,mix in node["matrix"].items():
            prior=[]
            for j,move in enumerate(path):
                row=by_path[tuple(path[:j])]
                if row["position"]==node["position"]:
                    prior.append(row["matrix"][key][row["actions"].index(move)])
            best,second=sorted(mix,reverse=True)[:2]
            if best-second>=.01 and prod(prior)>=.01:
                expected[key]=mix.index(best)
        assert dict(pool)==expected and len(pool)==len(expected)
        for draw in draws:
            assert len(draw)==len(dict(draw))==8
            assert set(dict(draw).values())==set(expected.values())
            assert all(expected[hand]==answer for hand,answer in draw)



def test_same_hand_covers_eligible_lines_exactly_once():
    selected = run("""
    console.log(JSON.stringify(Object.fromEntries(labels.map(hand=>[hand,
      handQuestions(data,hand).map(q=>[data.indexOf(q.node),q.answer])
    ]))));
    """)
    assert len(selected)==169
    assert [i for i,a in selected["AKs"]]==list(range(9))
    assert [i for i,a in selected["72o"]]==[0,1,8]
    assert sum(len(rows) for rows in selected.values())==920
    for hand,rows in selected.items():
        assert len(rows)==len(dict(rows))
        for i,answer in rows:
            mix=charts()[i]["matrix"][hand]
            assert mix[answer]==max(mix)

