//! `pfs-cli --serve`: a persistent worker. One JSON request per stdin line, one JSON response per stdout line.
//!
//! ops: `solve` (build, solve and keep a game, returns a handle), `node` (query any node of a kept game),
//! `release`, `ping`. The protocol is documented in oracle/README.md; the Python side is oracle/pfs_client.py.
//!
//! Tokens are the engine's: fold, check, call, bet:<to>, raise:<to>, allin:<to>, deal:<card>, where <to> is the
//! acting player's total for the street in chips (postflop-solver uses the same amounts).

use postflop_solver::*;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, Write};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::time::{Duration, Instant};

use crate::{parse_board, sizes, StreetSizes};

type Fail = (&'static str, String);

fn bad<E: ToString>(e: E) -> Fail {
    ("E_BAD_REQUEST", e.to_string())
}

#[derive(Deserialize)]
#[serde(untagged)]
enum RangeIn {
    Text(String),
    Raw(Vec<f32>), // 1,326 weights in [0, 1], combo_index order
}

impl RangeIn {
    fn parse(&self) -> Result<Range, String> {
        match self {
            RangeIn::Text(s) => s.parse(),
            RangeIn::Raw(v) => Range::from_raw_data(v),
        }
    }
}

fn d_add_allin() -> f64 { 1.5 }
fn d_force_allin() -> f64 { 0.15 }
fn d_merge() -> f64 { 0.1 }
fn d_target() -> f64 { 0.5 }
fn d_iters() -> u32 { 1000 }
fn d_time() -> u64 { 15_000 }
fn d_mem() -> u64 { 4096 }
fn d_true() -> bool { true }

#[derive(Deserialize)]
struct SolveReq {
    oop_range: RangeIn,
    ip_range: RangeIn,
    board: String,
    starting_pot: i32,
    effective_stack: i32,
    #[serde(default)]
    flop: Option<StreetSizes>,
    #[serde(default)]
    turn: Option<StreetSizes>,
    river: StreetSizes,
    /// Actions already played on the root street. Each is inserted if the menu lacks it, and every
    /// alternative is removed, so the ranges must be the ranges *after* those actions.
    #[serde(default)]
    forced_line: Vec<String>,
    #[serde(default = "d_add_allin")]
    add_allin_threshold: f64,
    #[serde(default = "d_force_allin")]
    force_allin_threshold: f64,
    #[serde(default = "d_merge")]
    merging_threshold: f64,
    #[serde(default = "d_target")]
    target_exploitability_pct: f64,
    #[serde(default = "d_iters")]
    max_iterations: u32,
    #[serde(default = "d_time")]
    time_limit_ms: u64,
    #[serde(default = "d_mem")]
    max_memory_mb: u64,
    #[serde(default = "d_true")]
    compression: bool,
}

#[derive(Deserialize)]
struct NodeReq {
    handle: u64,
    #[serde(default)]
    history: Vec<String>,
}

fn token(a: &Action) -> String {
    match a {
        Action::None => "none".into(),
        Action::Fold => "fold".into(),
        Action::Check => "check".into(),
        Action::Call => "call".into(),
        Action::Bet(x) => format!("bet:{x}"),
        Action::Raise(x) => format!("raise:{x}"),
        Action::AllIn(x) => format!("allin:{x}"),
        Action::Chance(c) => format!("deal:{}", card_to_string(*c).unwrap_or_default()),
    }
}

fn parse_action(tok: &str) -> Result<Action, Fail> {
    let (kind, amount) = tok.split_once(':').unwrap_or((tok, ""));
    let chips = || amount.parse::<i32>().map_err(|_| bad(format!("bad amount in token '{tok}'")));
    Ok(match kind {
        "fold" => Action::Fold,
        "check" => Action::Check,
        "call" => Action::Call,
        "bet" => Action::Bet(chips()?),
        "raise" => Action::Raise(chips()?),
        "allin" => Action::AllIn(chips()?),
        _ => return Err(bad(format!("unknown token '{tok}'"))),
    })
}

fn amount(a: &Action) -> Option<i32> {
    match a {
        Action::Bet(x) | Action::Raise(x) | Action::AllIn(x) => Some(*x),
        _ => None,
    }
}

/// Aggressive actions match by amount: the solver may call an all-in what the engine calls a bet.
fn find(actions: &[Action], want: &Action) -> Option<usize> {
    actions.iter().position(|a| match amount(want) {
        Some(x) => amount(a) == Some(x),
        None => a == want,
    })
}

fn force_line(tree: &mut ActionTree, line: &[String]) -> Result<(), Fail> {
    for tok in line {
        let want = parse_action(tok)?;
        if find(tree.available_actions(), &want).is_none() {
            tree.add_action(want).map_err(|e| ("E_BAD_LINE", format!("{tok}: {e}")))?;
        }
        let actions = tree.available_actions().to_vec();
        let keep = find(&actions, &want).ok_or(("E_BAD_LINE", format!("{tok} is not playable")))?;
        for (i, a) in actions.iter().enumerate() {
            if i != keep {
                tree.remove_action(*a).map_err(|e| ("E_BAD_LINE", e))?;
            }
        }
        tree.play(actions[keep]).map_err(|e| ("E_BAD_LINE", e))?;
    }
    tree.back_to_root();
    Ok(())
}

fn do_solve(req: &SolveReq) -> Result<(PostFlopGame, Value), Fail> {
    let (flop, turn, river) = parse_board(&req.board).map_err(bad)?;
    if req.starting_pot <= 0 || req.effective_stack <= 0 {
        return Err(bad("starting_pot and effective_stack must be positive"));
    }
    let initial_state = match (turn, river) {
        (NOT_DEALT, _) => BoardState::Flop,
        (_, NOT_DEALT) => BoardState::Turn,
        _ => BoardState::River,
    };
    let street = |s: &Option<StreetSizes>, name: &str, needed: bool| match s {
        Some(s) => sizes(s).map_err(bad),
        None if needed => Err(bad(format!("missing {name} sizes"))),
        None => Ok(BetSizeOptions::default()),
    };
    let fs = street(&req.flop, "flop", initial_state == BoardState::Flop)?;
    let ts = street(&req.turn, "turn", initial_state != BoardState::River)?;
    let rs = sizes(&req.river).map_err(bad)?;
    let mut tree = ActionTree::new(TreeConfig {
        initial_state,
        starting_pot: req.starting_pot,
        effective_stack: req.effective_stack,
        rake_rate: 0.0,
        rake_cap: 0.0,
        flop_bet_sizes: [fs.clone(), fs],
        turn_bet_sizes: [ts.clone(), ts],
        river_bet_sizes: [rs.clone(), rs],
        turn_donk_sizes: None,
        river_donk_sizes: None,
        add_allin_threshold: req.add_allin_threshold,
        force_allin_threshold: req.force_allin_threshold,
        merging_threshold: req.merging_threshold,
    })
    .map_err(bad)?;
    force_line(&mut tree, &req.forced_line)?;

    let cards = CardConfig {
        range: [req.oop_range.parse().map_err(bad)?, req.ip_range.parse().map_err(bad)?],
        flop,
        turn,
        river,
    };
    let t0 = Instant::now();
    let mut game = PostFlopGame::with_config(cards, tree).map_err(|e| ("E_BAD_SPOT", e))?;
    let (full, compressed) = game.memory_usage();
    let bytes = if req.compression { compressed } else { full };
    if bytes > req.max_memory_mb << 20 {
        return Err(("E_MEMORY_BUDGET", format!("tree needs {} MB, limit {} MB", bytes >> 20, req.max_memory_mb)));
    }
    game.allocate_memory(req.compression);

    // postflop_solver::solve plus a wall-clock limit (checked between iterations).
    let target = (req.starting_pot as f64 * req.target_exploitability_pct / 100.0) as f32;
    let limit = Duration::from_millis(req.time_limit_ms);
    let mut expl = compute_exploitability(&game);
    let mut iterations = 0;
    let mut status = "max_iterations";
    loop {
        if expl <= target {
            status = "converged";
            break;
        }
        if iterations >= req.max_iterations {
            break;
        }
        let timed_out = t0.elapsed() >= limit;
        if timed_out {
            status = "time_limit";
            break;
        }
        solve_step(&game, iterations);
        iterations += 1;
        if iterations % 10 == 0 || iterations == req.max_iterations || t0.elapsed() >= limit {
            expl = compute_exploitability(&game);
        }
    }
    finalize(&mut game);
    let info = json!({
        "status": status, "iterations": iterations, "exploitability": expl,
        "exploitability_pct_pot": 100.0 * expl / req.starting_pot as f32,
        "memory_bytes": bytes, "solve_ms": t0.elapsed().as_millis() as u64,
    });
    Ok((game, info))
}

fn seat_view(game: &PostFlopGame, player: usize) -> Value {
    let combos: Vec<usize> = game
        .private_cards(player)
        .iter()
        .map(|&(a, b)| {
            let (lo, hi) = (a.min(b) as usize, a.max(b) as usize);
            lo * (101 - lo) / 2 + hi - 1
        })
        .collect();
    json!({
        "combos": combos,
        "reach": game.weights(player),                 // range weight after the history; 0 if blocked by the board
        "matchups": game.normalized_weights(player),   // reach x compatible opponent reach
        "equity": game.equity(player),
        "ev": game.expected_values(player),
    })
}

fn do_node(game: &mut PostFlopGame, history: &[String]) -> Result<Value, Fail> {
    game.back_to_root();
    for tok in history {
        if game.is_terminal_node() {
            return Err(("E_NOT_IN_TREE", format!("{tok}: the line already ended")));
        }
        if let Some(card) = tok.strip_prefix("deal:") {
            let c = card_from_str(card).map_err(bad)?;
            if game.possible_cards() & (1u64 << c) == 0 {
                return Err(("E_NOT_IN_TREE", format!("{tok} cannot be dealt here")));
            }
            game.play(c as usize);
        } else {
            if game.is_chance_node() {
                return Err(("E_NOT_IN_TREE", format!("{tok}: a card must be dealt first")));
            }
            let want = parse_action(tok)?;
            let actions = game.available_actions();
            let i = find(&actions, &want).ok_or_else(|| {
                let have: Vec<String> = actions.iter().map(token).collect();
                ("E_NOT_IN_TREE", format!("{tok} is not one of {}", have.join(", ")))
            })?;
            game.play(i);
        }
    }
    game.cache_normalized_weights();
    let kind = if game.is_terminal_node() {
        "terminal"
    } else if game.is_chance_node() {
        "chance"
    } else {
        "action"
    };
    let bets = game.total_bet_amount();
    let board: String = game.current_board().iter().map(|&c| card_to_string(c).unwrap_or_default()).collect();
    let mut out = json!({
        "kind": kind, "board": board, "total_bet": bets,
        "pot": game.tree_config().starting_pot + bets[0] + bets[1],
        "seats": [seat_view(game, 0), seat_view(game, 1)],
    });
    if kind == "action" {
        let p = game.current_player();
        let n = game.private_cards(p).len();
        let rows = |flat: Vec<f32>| flat.chunks_exact(n).map(|r| r.to_vec()).collect::<Vec<_>>();
        out["player"] = json!(p);
        out["actions"] = json!(game.available_actions().iter().map(token).collect::<Vec<_>>());
        out["strategy"] = json!(rows(game.strategy()));
        out["action_ev"] = json!(rows(game.expected_values_detail(p)));
    }
    Ok(out)
}

fn handle(req: Value, games: &mut HashMap<u64, PostFlopGame>, next: &mut u64) -> Result<Value, Fail> {
    match req["op"].as_str().unwrap_or("") {
        "ping" => Ok(json!({"version": env!("CARGO_PKG_VERSION"), "threads": rayon::current_num_threads()})),
        "solve" => {
            let r: SolveReq = serde_json::from_value(req).map_err(bad)?;
            let (game, mut info) = do_solve(&r)?;
            *next += 1;
            games.insert(*next, game);
            info["handle"] = json!(*next);
            Ok(info)
        }
        "node" => {
            let r: NodeReq = serde_json::from_value(req).map_err(bad)?;
            let game = games.get_mut(&r.handle).ok_or(("E_NO_HANDLE", format!("no handle {}", r.handle)))?;
            do_node(game, &r.history)
        }
        "release" => Ok(json!({"released": games.remove(&req["handle"].as_u64().unwrap_or(0)).is_some()})),
        other => Err(bad(format!("unknown op '{other}'"))),
    }
}

pub fn serve() {
    let mut games = HashMap::new();
    let mut next = 0;
    let stdout = std::io::stdout();
    for line in std::io::stdin().lock().lines() {
        let Ok(line) = line else { break };
        if line.trim().is_empty() {
            continue;
        }
        let parsed = serde_json::from_str::<Value>(&line);
        let id = parsed.as_ref().map(|v| v["id"].clone()).unwrap_or(Value::Null);
        let result = match parsed {
            Err(e) => Err(bad(e)),
            Ok(req) => catch_unwind(AssertUnwindSafe(|| handle(req, &mut games, &mut next)))
                .unwrap_or_else(|p| {
                    let msg = p.downcast_ref::<String>().cloned()
                        .or_else(|| p.downcast_ref::<&str>().map(|s| s.to_string()));
                    Err(("E_PANIC", msg.unwrap_or_else(|| "solver panicked".into())))
                }),
        };
        let mut out = match result {
            Ok(v) => v,
            Err((code, error)) => json!({"code": code, "error": error}),
        };
        out["ok"] = json!(out.get("code").is_none());
        out["id"] = id;
        let mut w = stdout.lock();
        if writeln!(w, "{out}").and_then(|_| w.flush()).is_err() {
            break; // the client is gone
        }
    }
}
