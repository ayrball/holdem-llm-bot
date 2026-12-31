// WizGTO with another bet size and extra bluffs. The text of eval/wiz_cycle.cjs is
// changed in memory, as variant.cjs of the review did. No file and no checkout changes.
// Use: node strength/wiz.cjs <bet size as a share of the pot> <bluff rate>
//      node strength/wiz.cjs inputs   (list the source files that the bundle reads)
"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");

const file = path.resolve(__dirname, "../eval/wiz_cycle.cjs");
const listing = process.argv[2] === "inputs";
const size = Number(process.argv[2]), bluff = Number(process.argv[3]);
if (!listing && (!(size > 0) || !(bluff >= 0 && bluff <= 1))) throw Error("Give a bet size and a bluff rate");

// Replace a text that must be there exactly once.
function once(text, from, to) {
  if (text.split(from).length !== 2) throw Error("Expected exactly one: " + from);
  return text.replace(from, () => to);
}

let source = fs.readFileSync(file, "utf8");
if (listing) {
  // Ask esbuild itself which files it read, then stop.
  source = once(source, "const {outputFiles}=esbuild.buildSync({",
    "const {outputFiles,metafile}=esbuild.buildSync({metafile:true,");
  source = once(source, "function fastRank(cards){",
    "console.log(JSON.stringify(Object.keys(metafile.inputs)));process.exit(0);\nfunction fastRank(cards){");
} else {
  const mark = "let text=outputFiles[0].text;";
  let changes = `
  ${once.toString()}
  text=once(text,"BET_POT_FRAC = 0.6;","BET_POT_FRAC = ${size};");`;
  if (bluff > 0) {
    changes += `
  text=once(text,'if (equity > 0.6 && can("raise"))',
    'if ((equity > 0.6 || (board.length>0 && equity < 0.35 && roll(state.handNumber*7+board.length, hole.join("")) < ${bluff})) && can("raise"))');`;
  }
  source = once(source, mark, mark + changes);
}
// The old file name keeps its relative paths working.
const copy = new Module(file, module);
copy.filename = file;
copy.paths = Module._nodeModulePaths(path.dirname(file));
copy._compile(source, file);
