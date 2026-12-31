//! pfs-cli: read one JSON request on stdin, build (and optionally solve) a postflop-solver game,
//! write one JSON response on stdout. Spike version: reports tree size, memory, timings,
//! exploitability and the per-hand strategy/EV/equity at one node (root or after `history`).

use postflop_solver::*;
use serde::{Deserialize, Serialize};
use std::io::Read;
use std::time::Instant;

#[derive(Deserialize, Clone)]
struct StreetSizes {
    bet: String,
    raise: String,
}

fn d_allin() -> f64 { 1.5 }
fn d_force() -> f64 { 0.15 }
fn d_merge() -> f64 { 0.1 }
fn d_target() -> f64 { 0.5 }
fn d_iters() -> u32 { 1000 }
fn d_true() -> bool { true }

#[derive(Deserialize)]
struct Request {
    oop_range: String,
    ip_range: String,
    /// 3, 4 or 5 cards, e.g. "Td9d6h", "Td9d6hQc", "Td9d6hQc2s"
    board: String,
    starting_pot: i32,
    effective_stack: i32,
    flop: StreetSizes,
    turn: StreetSizes,
    river: StreetSizes,
    #[serde(default)]
    turn_donk: Option<String>,
    #[serde(default)]
    river_donk: Option<String>,
    #[serde(default = "d_allin")]
    add_allin_threshold: f64,
    #[serde(default = "d_force")]
    force_allin_threshold: f64,
    #[serde(default = "d_merge")]
    merging_threshold: f64,
    /// target exploitability as a percentage of the starting pot
    #[serde(default = "d_target")]
    target_exploitability_pct: f64,
    #[serde(default = "d_iters")]
    max_iterations: u32,
    /// 16-bit compressed storage
    #[serde(default)]
    compression: bool,
    /// if false: build the tree, report memory, do not allocate or solve
    #[serde(default = "d_true")]
    solve: bool,
    /// action indices to apply before reporting the node
    #[serde(default)]
    history: Vec<usize>,
    /// 0 = rayon default (all logical cores)
    #[serde(default)]
    threads: usize,
    /// include per-hand vectors in the response
    #[serde(default = "d_true")]
    include_hands: bool,
}

#[derive(Serialize, Default)]
struct NodeOut {
    player: usize,
    is_terminal: bool,
    is_chance: bool,
    actions: Vec<String>,
    total_bet: [i32; 2],
    hands: Vec<String>,
    weights: Vec<f32>,
    /// strategy[action][hand]
    strategy: Vec<Vec<f32>>,
    /// Chip EV for each action and hand, in the same order as strategy.
    action_ev: Vec<Vec<f32>>,
    ev: Vec<f32>,
    equity: Vec<f32>,
    avg_equity: f32,
    avg_ev: f32,
}

#[derive(Serialize, Default)]
struct Response {
    ok: bool,
    error: Option<String>,
    board: String,
    initial_state: String,
    threads: usize,
    num_oop_hands: usize,
    num_ip_hands: usize,
    root_actions: Vec<String>,
    memory_bytes: u64,
    memory_bytes_compressed: u64,
    compression: bool,
    build_ms: u128,
    alloc_ms: u128,
    solve_ms: u128,
    /// The solver returned, possibly at the iteration limit.
    completed: bool,
    target_met: bool,
    /// Compatibility flag for clients that require a usable result.
    solved: bool,
    exploitability: f32,
    exploitability_pct_pot: f32,
    target_exploitability: f32,
    max_iterations: u32,
    node: Option<NodeOut>,
}

impl Response {
    fn record_result(&mut self, expl: f32, pot: i32) {
        self.completed = true;
        self.target_met = expl.is_finite() && expl <= self.target_exploitability;
        self.solved = self.target_met;
        self.exploitability = expl;
        self.exploitability_pct_pot = 100.0 * expl / pot as f32;
    }
}

fn action_rows(flat: &[f32], actions: usize, hands: usize) -> Result<Vec<Vec<f32>>, String> {
    if hands == 0 || actions.checked_mul(hands) != Some(flat.len()) {
        return Err("unexpected action/hand dimensions".into());
    }
    Ok(flat.chunks_exact(hands).map(<[f32]>::to_vec).collect())
}

fn parse_board(s: &str) -> Result<([Card; 3], Card, Card), String> {
    let s: String = s.chars().filter(|c| !c.is_whitespace()).collect();
    if s.len() < 6 || s.len() > 10 || s.len() % 2 != 0 {
        return Err(format!("board must have 3-5 cards, got '{}'", s));
    }
    let flop = flop_from_str(&s[0..6])?;
    let turn = if s.len() >= 8 { card_from_str(&s[6..8])? } else { NOT_DEALT };
    let river = if s.len() == 10 { card_from_str(&s[8..10])? } else { NOT_DEALT };
    Ok((flop, turn, river))
}

fn sizes(st: &StreetSizes) -> Result<BetSizeOptions, String> {
    BetSizeOptions::try_from((st.bet.as_str(), st.raise.as_str()))
}

fn run(req: &Request) -> Result<Response, String> {
    let mut resp = Response { ok: true, board: req.board.clone(), ..Default::default() };

    if req.threads > 0 {
        let _ = rayon::ThreadPoolBuilder::new().num_threads(req.threads).build_global();
    }
    resp.threads = rayon::current_num_threads();

    let (flop, turn, river) = parse_board(&req.board)?;
    let initial_state = if river != NOT_DEALT {
        BoardState::River
    } else if turn != NOT_DEALT {
        BoardState::Turn
    } else {
        BoardState::Flop
    };
    resp.initial_state = format!("{:?}", initial_state);

    let card_config = CardConfig {
        range: [req.oop_range.parse()?, req.ip_range.parse()?],
        flop,
        turn,
        river,
    };

    let fs = sizes(&req.flop)?;
    let ts = sizes(&req.turn)?;
    let rs = sizes(&req.river)?;
    let tree_config = TreeConfig {
        initial_state,
        starting_pot: req.starting_pot,
        effective_stack: req.effective_stack,
        rake_rate: 0.0,
        rake_cap: 0.0,
        flop_bet_sizes: [fs.clone(), fs],
        turn_bet_sizes: [ts.clone(), ts],
        river_bet_sizes: [rs.clone(), rs],
        turn_donk_sizes: match &req.turn_donk {
            Some(s) => Some(DonkSizeOptions::try_from(s.as_str())?),
            None => None,
        },
        river_donk_sizes: match &req.river_donk {
            Some(s) => Some(DonkSizeOptions::try_from(s.as_str())?),
            None => None,
        },
        add_allin_threshold: req.add_allin_threshold,
        force_allin_threshold: req.force_allin_threshold,
        merging_threshold: req.merging_threshold,
    };

    let t0 = Instant::now();
    let action_tree = ActionTree::new(tree_config)?;
    let mut game = PostFlopGame::with_config(card_config, action_tree)?;
    resp.build_ms = t0.elapsed().as_millis();

    resp.num_oop_hands = game.private_cards(0).len();
    resp.num_ip_hands = game.private_cards(1).len();
    resp.root_actions = game.available_actions().iter().map(|a| format!("{:?}", a)).collect();
    let (m, mc) = game.memory_usage();
    resp.memory_bytes = m;
    resp.memory_bytes_compressed = mc;
    resp.compression = req.compression;
    resp.max_iterations = req.max_iterations;
    resp.target_exploitability = (req.starting_pot as f64 * req.target_exploitability_pct / 100.0) as f32;

    if !req.solve {
        return Ok(resp);
    }

    if !resp.target_exploitability.is_finite() || req.target_exploitability_pct < 0.0 {
        return Err("target exploitability must be finite and nonnegative".into());
    }
    let t1 = Instant::now();
    game.allocate_memory(req.compression);
    resp.alloc_ms = t1.elapsed().as_millis();

    let t2 = Instant::now();
    let expl = solve(&mut game, req.max_iterations, resp.target_exploitability, false);
    resp.solve_ms = t2.elapsed().as_millis();
    resp.record_result(expl, req.starting_pot);

    game.back_to_root();
    if !req.history.is_empty() {
        game.apply_history(&req.history);
    }
    game.cache_normalized_weights();

    let mut node = NodeOut {
        is_terminal: game.is_terminal_node(),
        is_chance: game.is_chance_node(),
        total_bet: game.total_bet_amount(),
        ..Default::default()
    };
    if !node.is_terminal && !node.is_chance {
        let player = game.current_player();
        node.player = player;
        let actions = game.available_actions();
        node.actions = actions.iter().map(|a| format!("{:?}", a)).collect();
        let hands = game.private_cards(player);
        let n = hands.len();
        let weights = game.normalized_weights(player).to_vec();
        let equity = game.equity(player);
        let ev = game.expected_values(player);
        node.avg_equity = compute_average(&equity, &weights);
        node.avg_ev = compute_average(&ev, &weights);
        if req.include_hands {
            node.hands = holes_to_strings(hands)?;
            node.strategy = action_rows(&game.strategy(), actions.len(), n)?;
            node.action_ev = action_rows(&game.expected_values_detail(player), actions.len(), n)?;
            node.weights = weights;
            node.equity = equity;
            node.ev = ev;
        }
    }
    resp.node = Some(node);
    Ok(resp)
}

fn main() {
    let mut input = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut input) {
        println!("{}", serde_json::json!({"ok": false, "error": format!("stdin: {e}")}));
        std::process::exit(2);
    }
    let req: Request = match serde_json::from_str(&input) {
        Ok(r) => r,
        Err(e) => {
            println!("{}", serde_json::json!({"ok": false, "error": format!("bad request: {e}")}));
            std::process::exit(2);
        }
    };
    match run(&req) {
        Ok(resp) => println!("{}", serde_json::to_string(&resp).unwrap()),
        Err(e) => {
            println!("{}", serde_json::json!({"ok": false, "error": e}));
            std::process::exit(1);
        }
    }
}


#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn completion_and_target_are_independent() {
        let mut response = Response {
            target_exploitability: 2.5,
            max_iterations: 1,
            ..Default::default()
        };
        assert!(!response.completed && !response.target_met && !response.solved);
        for (expl, met) in [(3.0, false), (2.5, true), (2.0, true), (f32::NAN, false),
                            (f32::NEG_INFINITY, false)] {
            response.record_result(expl, 500);
            assert!(response.completed);
            assert_eq!(response.target_met, met);
            assert_eq!(response.solved, met);
        }
    }

    #[test]
    fn action_values_align_with_strategy_and_hand_ev() {
        let strategy = action_rows(&[0.25, 0.0, 1.0, 0.75, 1.0, 0.0], 2, 3).unwrap();
        let values = action_rows(&[4., 5., 6., 8., 9., 10.], 2, 3).unwrap();
        assert_eq!(values[1], [8., 9., 10.]);
        for (hand, expected) in [7., 9., 6.].into_iter().enumerate() {
            let ev: f32 = (0..2).map(|a| strategy[a][hand] * values[a][hand]).sum();
            assert_eq!(ev, expected);
        }
        assert!(action_rows(&[1.], 2, 3).is_err());
        assert!(action_rows(&[], 2, 0).is_err());
    }
}
