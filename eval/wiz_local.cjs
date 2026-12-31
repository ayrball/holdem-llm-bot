// Build the pinned offline HU strategy only. No extension, SDK or network service.
const path = require("node:path");
const root = path.resolve(__dirname, "../data/validation/hunl01");
const esbuild = require(path.join(root, "buildwiz/node_modules/esbuild"));
const {outputFiles} = esbuild.buildSync({
  stdin: {
    contents: "export {decide,lastIterations} from './strategy';export {newModel,observeHand} from './opponent';",
    resolveDir: path.join(root, "wiz/bots/hu/src"), loader: "ts"
  },
  platform: "node", format: "cjs", bundle: true, write: false, target: "node20"
});
const code = {exports:{}};
require("node:vm").runInThisContext("(function(module){"+outputFiles[0].text+"\n})")(code);
const api=code.exports;
const models=new Map();
const cards=xs=>xs.map(c=>({rank:c[0],suit:c[1]}));
const lines=require("node:readline").createInterface({input:process.stdin});
lines.on("line", line=>{
  const {op,key,state,result,seat}=JSON.parse(line);
  if(op==="reset"){
    models.clear();
    console.log("1");
    return;
  }
  if(!models.has(key)) models.set(key,api.newModel());
  const model=models.get(key);
  if(op==="observe"){
    api.observeHand(model,result,seat);
    console.log(model.hands);
    return;
  }
  state.board=cards(state.board);
  state.holeCards=cards(state.holeCards);
  const d=api.decide(state,model,100);
  console.log(JSON.stringify([d.action,d.label,d.equity===null?0:api.lastIterations()]));
});
