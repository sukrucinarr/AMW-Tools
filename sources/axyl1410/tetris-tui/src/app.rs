use std::time::{Duration, Instant};

use color_eyre::Result;
use crossterm::event::{
    self, Event, KeyCode, KeyEvent, KeyEventKind, KeyModifiers, ModifierKeyCode,
};
use ratatui::DefaultTerminal;

use crate::board::{Board, TOTAL_HEIGHT, TSpinKind};
use crate::randomizer::SevenBag;
use crate::tetromino::{Piece, TetrominoType};

/// Action commands that mutate the game state.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    MoveLeft,
    MoveRight,
    SoftDrop,
    HardDrop,
    RotateCW,
    RotateCCW,
    Hold,
    TogglePause,
    Restart,
    Quit,
}

/// Overall Game Lifecycle status.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GameState {
    Playing,
    Paused,
    GameOver,
}

/// Main Tetris Application State Machine following Ratatui standards.
#[derive(Debug)]
pub struct App {
    pub board: Board,
    pub current_piece: Option<Piece>,
    pub hold_piece: Option<TetrominoType>,
    pub can_hold: bool,
    pub randomizer: SevenBag,
    pub score: u64,
    pub best_score: u64,
    pub lines_cleared: u32,
    pub level: u32,
    pub combo: i32,
    pub back_to_back: bool,
    pub state: GameState,
    pub running: bool,

    // Timing & Physics
    pub last_fall_time: Instant,
    pub lock_timer: Option<Instant>,
    pub lock_resets: u32,
    last_was_rotation: bool,
    last_kick_index: usize,
    lowest_mino_y: i32,
}

impl Default for App {
    fn default() -> Self {
        Self::new()
    }
}

impl App {
    /// Initializes a new game session.
    ///
    /// Set `TETRIS_SEED` to a u64 to replay a fixed 7-bag sequence (VHS demos).
    pub fn new() -> Self {
        let mut randomizer = std::env::var("TETRIS_SEED")
            .ok()
            .and_then(|value| value.parse().ok())
            .map(SevenBag::with_seed)
            .unwrap_or_else(SevenBag::new);
        let first_kind = randomizer.next();

        let mut app = Self {
            board: Board::new(),
            current_piece: None,
            hold_piece: None,
            can_hold: true,
            randomizer,
            score: 0,
            best_score: 0,
            lines_cleared: 0,
            level: 1,
            combo: -1,
            back_to_back: false,
            state: GameState::Playing,
            running: true,
            last_fall_time: Instant::now(),
            lock_timer: None,
            lock_resets: 0,
            last_was_rotation: false,
            last_kick_index: 0,
            lowest_mino_y: 0,
        };
        app.enter_piece(first_kind);
        app
    }

    /// Runs the main event and gravity loop.
    pub fn run(&mut self, terminal: &mut DefaultTerminal) -> Result<()> {
        while self.running {
            terminal.draw(|frame| crate::ui::render(frame, self))?;
            self.handle_events()?;
            self.tick();
        }
        Ok(())
    }

    /// Tetris Worlds / Guideline Marathon: `(0.8 - (level-1)*0.007)^(level-1)` seconds per row.
    /// Level 1 is 0.8s (`x^0` would otherwise be 1).
    pub fn gravity_interval(&self) -> Duration {
        let n = self.level.saturating_sub(1) as f64;
        let seconds = if n == 0.0 {
            0.8
        } else {
            (0.8 - n * 0.007).max(0.0).powf(n)
        };
        Duration::from_secs_f64(seconds)
    }

    /// Handles automatic piece falling, lock delay, and line clearing.
    pub fn tick(&mut self) {
        if self.state != GameState::Playing {
            return;
        }

        let now = Instant::now();

        if self.is_on_ground() {
            if self.lock_timer.is_none() {
                self.lock_timer = Some(now);
            } else if let Some(lock_time) = self.lock_timer {
                if now.duration_since(lock_time) >= Duration::from_millis(500) {
                    self.lock_and_spawn();
                }
            }
        } else {
            self.lock_timer = None;
            self.apply_gravity(now);
        }
    }

    fn apply_gravity(&mut self, now: Instant) {
        let interval = self.gravity_interval();
        if !interval.is_zero() && now.duration_since(self.last_fall_time) < interval {
            return;
        }

        let steps = if interval.is_zero() {
            TOTAL_HEIGHT as u32
        } else {
            let elapsed = now.duration_since(self.last_fall_time).as_secs_f64();
            (elapsed / interval.as_secs_f64()).floor().max(1.0) as u32
        };

        for _ in 0..steps {
            let moved = if let Some(piece) = &mut self.current_piece {
                self.board.try_move(piece, 0, 1)
            } else {
                false
            };
            if !moved {
                break;
            }
            self.last_was_rotation = false;
            self.update_lowest_y();
        }
        self.last_fall_time = now;
    }

    /// Locks current piece, clears lines, updates score/level, and spawns the next piece.
    pub fn lock_and_spawn(&mut self) {
        let Some(piece) = self.current_piece.take() else {
            return;
        };

        let tspin = self
            .board
            .detect_tspin(&piece, self.last_was_rotation, self.last_kick_index);
        let lock_out = Board::is_lock_out(&piece);
        self.board.lock_piece(&piece);

        if lock_out {
            self.game_over();
            return;
        }

        let cleared = self.board.clear_lines();
        let perfect_clear = cleared > 0 && self.board.is_empty();
        self.update_score_and_level(cleared, tspin, perfect_clear);

        self.can_hold = true;
        self.lock_timer = None;
        self.lock_resets = 0;
        self.last_was_rotation = false;
        self.last_kick_index = 0;

        let next_type = self.randomizer.next();
        self.enter_piece(next_type);
    }

    /// Guideline scoring uses the level *before* this clear. T-Spins with no lines
    /// still score and do not break Back-to-Back.
    pub fn update_score_and_level(
        &mut self,
        cleared: usize,
        tspin: TSpinKind,
        perfect_clear: bool,
    ) {
        let level = self.level.max(1) as u64;

        if cleared == 0 {
            self.combo = -1;
            let points = match tspin {
                TSpinKind::Full => 400 * level,
                TSpinKind::Mini => 100 * level,
                TSpinKind::None => 0,
            };
            self.add_score(points);
            return;
        }

        self.combo += 1;
        let is_difficult = cleared == 4 || tspin != TSpinKind::None;
        let b2b = is_difficult && self.back_to_back;

        let base: u64 = match (tspin, cleared) {
            (TSpinKind::Mini, 1) => 200,
            (TSpinKind::Mini, 2) => 400,
            (TSpinKind::Full, 1) => 800,
            (TSpinKind::Full, 2) => 1200,
            (TSpinKind::Full, 3) => 1600,
            (_, 1) => 100,
            (_, 2) => 300,
            (_, 3) => 500,
            (_, 4) => 800,
            _ => 0,
        };

        let mut points = if b2b {
            base * level * 3 / 2
        } else {
            base * level
        };

        if self.combo > 0 {
            points += 50 * self.combo as u64 * level;
        }

        if perfect_clear {
            let pc = match (cleared, b2b && cleared == 4) {
                (1, _) => 800,
                (2, _) => 1200,
                (3, _) => 1800,
                (4, true) => 3200,
                (4, false) => 2000,
                _ => 0,
            };
            points += pc * level;
        }

        self.add_score(points);
        self.lines_cleared += cleared as u32;
        self.level = 1 + self.lines_cleared / 10;
        self.back_to_back = is_difficult;
    }

    fn add_score(&mut self, points: u64) {
        if points == 0 {
            return;
        }
        self.score += points;
        if self.score > self.best_score {
            self.best_score = self.score;
        }
    }

    fn enter_piece(&mut self, kind: TetrominoType) {
        let mut piece = Piece::spawn(kind);
        let blocked = !self.board.is_valid_position(&piece);
        if !blocked {
            // Guideline: pieces move down immediately after appearing.
            let _ = self.board.try_move(&mut piece, 0, 1);
        }

        self.lowest_mino_y = piece
            .mino_positions()
            .iter()
            .map(|&(_, y)| y)
            .max()
            .unwrap_or(piece.y);
        self.current_piece = Some(piece);
        self.last_fall_time = Instant::now();
        self.lock_timer = None;
        self.lock_resets = 0;
        self.last_was_rotation = false;
        self.last_kick_index = 0;

        if blocked {
            self.game_over();
        }
    }

    fn game_over(&mut self) {
        self.state = GameState::GameOver;
        if self.score > self.best_score {
            self.best_score = self.score;
        }
    }

    fn is_on_ground(&self) -> bool {
        let Some(piece) = &self.current_piece else {
            return false;
        };
        let mut test = *piece;
        test.y += 1;
        !self.board.is_valid_position(&test)
    }

    fn update_lowest_y(&mut self) -> bool {
        let Some(piece) = &self.current_piece else {
            return false;
        };
        let low = piece
            .mino_positions()
            .iter()
            .map(|&(_, y)| y)
            .max()
            .unwrap_or(piece.y);
        if low > self.lowest_mino_y {
            self.lowest_mino_y = low;
            self.lock_resets = 0;
            true
        } else {
            false
        }
    }

    fn after_player_motion(&mut self) {
        if self.update_lowest_y() {
            if self.is_on_ground() {
                self.lock_timer = Some(Instant::now());
            }
            return;
        }
        self.reset_lock_delay();
    }

    /// Polls terminal input.
    pub fn handle_events(&mut self) -> Result<()> {
        if event::poll(Duration::from_millis(20))? {
            if let Event::Key(key) = event::read()? {
                if key.kind == KeyEventKind::Press {
                    self.handle_key(key);
                }
            }
        }
        Ok(())
    }

    /// Maps key input to actions.
    pub fn handle_key(&mut self, key: KeyEvent) {
        if key.modifiers.contains(KeyModifiers::CONTROL) && key.code == KeyCode::Char('c') {
            self.update(Action::Quit);
            return;
        }

        match key.code {
            KeyCode::Char('q') | KeyCode::Char('Q') => self.update(Action::Quit),
            KeyCode::Char('p') | KeyCode::Char('P') | KeyCode::Esc => {
                self.update(Action::TogglePause)
            }
            KeyCode::Char('r') | KeyCode::Char('R') => self.update(Action::Restart),
            KeyCode::Left
            | KeyCode::Char('a')
            | KeyCode::Char('A')
            | KeyCode::Char('h')
            | KeyCode::Char('H') => {
                self.update(Action::MoveLeft);
            }
            KeyCode::Right
            | KeyCode::Char('d')
            | KeyCode::Char('D')
            | KeyCode::Char('l')
            | KeyCode::Char('L') => {
                self.update(Action::MoveRight);
            }
            KeyCode::Down
            | KeyCode::Char('s')
            | KeyCode::Char('S')
            | KeyCode::Char('j')
            | KeyCode::Char('J') => {
                self.update(Action::SoftDrop);
            }
            KeyCode::Char(' ') => self.update(Action::HardDrop),
            KeyCode::Up
            | KeyCode::Char('w')
            | KeyCode::Char('W')
            | KeyCode::Char('k')
            | KeyCode::Char('K')
            | KeyCode::Char('x')
            | KeyCode::Char('X') => {
                self.update(Action::RotateCW);
            }
            KeyCode::Char('z') | KeyCode::Char('Z') => self.update(Action::RotateCCW),
            KeyCode::Char('c') | KeyCode::Char('C') => {
                self.update(Action::Hold);
            }
            KeyCode::Modifier(ModifierKeyCode::LeftShift | ModifierKeyCode::RightShift) => {
                self.update(Action::Hold);
            }

            _ => {}
        }
    }

    /// Executes game actions and maintains lock delay resets.
    pub fn update(&mut self, action: Action) {
        match action {
            Action::Quit => self.running = false,
            Action::TogglePause => {
                if self.state == GameState::Playing {
                    self.state = GameState::Paused;
                } else if self.state == GameState::Paused {
                    self.state = GameState::Playing;
                    self.last_fall_time = Instant::now();
                }
            }
            Action::Restart => {
                if self.score > self.best_score {
                    self.best_score = self.score;
                }
                let best = self.best_score;
                *self = Self::new();
                self.best_score = best;
            }
            Action::MoveLeft => {
                if self.state == GameState::Playing && self.try_shift(-1, 0) {
                    self.last_was_rotation = false;
                    self.after_player_motion();
                }
            }
            Action::MoveRight => {
                if self.state == GameState::Playing && self.try_shift(1, 0) {
                    self.last_was_rotation = false;
                    self.after_player_motion();
                }
            }
            Action::SoftDrop => {
                if self.state == GameState::Playing && self.try_shift(0, 1) {
                    self.add_score(1);
                    self.last_was_rotation = false;
                    self.last_fall_time = Instant::now();
                    self.after_player_motion();
                }
            }
            Action::HardDrop => {
                if self.state == GameState::Playing {
                    if let Some(piece) = &self.current_piece {
                        let ghost = self.board.calculate_ghost(piece);
                        let dropped_distance = (ghost.y - piece.y).max(0) as u64;
                        self.add_score(dropped_distance * 2);
                        self.current_piece = Some(ghost);
                        // Hard drop locks; it does not cancel a T-Spin rotation.
                        self.lock_and_spawn();
                    }
                }
            }
            Action::RotateCW => self.rotate(true),
            Action::RotateCCW => self.rotate(false),
            Action::Hold => {
                if self.state == GameState::Playing && self.can_hold {
                    if let Some(piece) = self.current_piece.take() {
                        let current_kind = piece.kind;
                        let incoming = self
                            .hold_piece
                            .replace(current_kind)
                            .unwrap_or_else(|| self.randomizer.next());
                        self.can_hold = false;
                        self.enter_piece(incoming);
                    }
                }
            }
        }
    }

    fn try_shift(&mut self, dx: i32, dy: i32) -> bool {
        self.current_piece
            .as_mut()
            .is_some_and(|piece| self.board.try_move(piece, dx, dy))
    }

    fn rotate(&mut self, clockwise: bool) {
        if self.state != GameState::Playing {
            return;
        }
        let kick = self
            .current_piece
            .as_mut()
            .and_then(|piece| self.board.try_rotate(piece, clockwise));
        if let Some(kick) = kick {
            self.last_was_rotation = true;
            self.last_kick_index = kick;
            self.after_player_motion();
        }
    }

    /// Resets lock delay up to 15 times on move or rotation.
    fn reset_lock_delay(&mut self) {
        if self.lock_timer.is_some() && self.lock_resets < 15 {
            self.lock_timer = Some(Instant::now());
            self.lock_resets += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::board::{BOARD_WIDTH, BUFFER_HEIGHT};
    use crate::tetromino::TetrominoType;

    #[test]
    fn test_app_initialization() {
        let app = App::new();
        assert_eq!(app.score, 0);
        assert_eq!(app.lines_cleared, 0);
        assert_eq!(app.level, 1);
        assert_eq!(app.state, GameState::Playing);
        assert!(app.current_piece.is_some());
        assert!(app.hold_piece.is_none());
        assert!(app.can_hold);
    }

    #[test]
    fn test_spawn_drops_one_row_immediately() {
        let app = App::new();
        let piece = app.current_piece.unwrap();
        assert_eq!(piece.y, 1);
        assert!(
            piece
                .mino_positions()
                .iter()
                .any(|&(_, y)| y >= BUFFER_HEIGHT as i32),
            "at least one mino should reach the visible field after spawn drop"
        );
    }

    #[test]
    fn test_gravity_level_1_is_800ms() {
        let app = App::new();
        assert_eq!(app.gravity_interval(), Duration::from_millis(800));
    }

    #[test]
    fn test_gravity_follows_tetris_worlds_curve() {
        let mut app = App::new();
        app.level = 2;
        let expected = Duration::from_secs_f64(0.793);
        assert_eq!(app.gravity_interval(), expected);
    }

    #[test]
    fn test_app_hold_piece() {
        let mut app = App::new();
        let initial_kind = app.current_piece.unwrap().kind;
        app.update(Action::Hold);

        assert_eq!(app.hold_piece, Some(initial_kind));
        assert!(!app.can_hold);

        // Cannot hold twice in a row without locking
        let second_kind = app.current_piece.unwrap().kind;
        app.update(Action::Hold);
        assert_eq!(app.hold_piece, Some(initial_kind));
        assert_eq!(app.current_piece.unwrap().kind, second_kind);
    }

    #[test]
    fn test_app_hard_drop_locks_piece() {
        let mut app = App::new();
        app.update(Action::HardDrop);

        // New piece spawned
        assert!(app.current_piece.is_some());
        assert!(app.can_hold);
        assert!(app.score > 0);
    }

    #[test]
    fn test_app_scoring_tetris_and_b2b() {
        let mut app = App::new();
        app.update_score_and_level(4, TSpinKind::None, false);
        assert_eq!(app.score, 800);
        assert!(app.back_to_back);
        assert_eq!(app.combo, 0);

        app.update_score_and_level(4, TSpinKind::None, false);
        // 800 + 1200 (B2B 1.5x) + 50 (Combo 1 * 50) = 2050
        assert_eq!(app.score, 800 + 1200 + 50);
        assert_eq!(app.combo, 1);
    }

    #[test]
    fn test_score_uses_level_before_clear() {
        let mut app = App::new();
        app.lines_cleared = 9;
        app.level = 1;
        app.update_score_and_level(1, TSpinKind::None, false);
        assert_eq!(app.score, 100);
        assert_eq!(app.level, 2);
        assert_eq!(app.lines_cleared, 10);
    }

    #[test]
    fn test_tspin_scores_and_keeps_back_to_back() {
        let mut app = App::new();
        app.update_score_and_level(4, TSpinKind::None, false);
        assert!(app.back_to_back);

        app.update_score_and_level(0, TSpinKind::Full, false);
        assert_eq!(app.score, 800 + 400);
        assert!(app.back_to_back, "0-line T-Spin must not break B2B");

        app.update_score_and_level(1, TSpinKind::Full, false);
        // 0-line T-Spin broke the combo; TSS is still difficult B2B: 800 * 1.5 = 1200
        assert_eq!(app.score, 800 + 400 + 1200);
        assert!(app.back_to_back);
    }

    #[test]
    fn test_perfect_clear_adds_bonus() {
        let mut app = App::new();
        app.update_score_and_level(4, TSpinKind::None, true);
        // Tetris 800 + PC 2000
        assert_eq!(app.score, 2800);
    }

    #[test]
    fn test_lock_out_when_piece_fully_above_visible() {
        let mut app = App::new();
        let piece = Piece {
            kind: TetrominoType::T,
            x: 3,
            y: 0,
            rotation: 0,
        };
        app.current_piece = Some(piece);
        app.lock_and_spawn();
        assert_eq!(app.state, GameState::GameOver);
    }

    #[test]
    fn test_partial_buffer_lock_is_not_lock_out() {
        let mut app = App::new();
        // Park the T on the left so spawn columns stay free (not block-out).
        let piece = Piece {
            kind: TetrominoType::T,
            x: 0,
            y: 1,
            rotation: 0,
        };
        app.current_piece = Some(piece);
        app.lock_and_spawn();
        assert_eq!(app.state, GameState::Playing);
        assert!(app.board.grid[1][1].is_some());
        assert!(app.board.grid[BUFFER_HEIGHT][1].is_some());
    }

    #[test]
    fn test_block_out_when_spawn_overlaps() {
        let mut app = App::new();
        for y in 0..BUFFER_HEIGHT + 2 {
            for x in 0..BOARD_WIDTH {
                app.board.grid[y][x] = Some(TetrominoType::I);
            }
        }
        app.enter_piece(TetrominoType::T);
        assert_eq!(app.state, GameState::GameOver);
    }

    #[test]
    fn test_regular_single_breaks_back_to_back() {
        let mut app = App::new();
        app.update_score_and_level(4, TSpinKind::None, false);
        app.update_score_and_level(1, TSpinKind::None, false);
        assert!(!app.back_to_back);
        assert_eq!(app.score, 800 + 100 + 50);
    }

    #[test]
    fn test_app_pause_toggle() {
        let mut app = App::new();
        app.update(Action::TogglePause);
        assert_eq!(app.state, GameState::Paused);
        app.update(Action::TogglePause);
        assert_eq!(app.state, GameState::Playing);
    }

    #[test]
    fn test_app_soft_drop_increments_score() {
        let mut app = App::new();
        let initial_score = app.score;
        app.update(Action::SoftDrop);
        assert_eq!(app.score, initial_score + 1);
    }

    #[test]
    fn test_app_restart_preserves_best_score() {
        let mut app = App::new();
        app.score = 5000;
        app.update(Action::Restart);
        assert_eq!(app.score, 0);
        assert_eq!(app.best_score, 5000);
        assert_eq!(app.level, 1);
        assert_eq!(app.lines_cleared, 0);
    }
}
