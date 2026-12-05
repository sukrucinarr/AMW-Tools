use crate::tetromino::{Piece, TetrominoType};

pub const BOARD_WIDTH: usize = 10;
pub const VISIBLE_HEIGHT: usize = 20;
pub const BUFFER_HEIGHT: usize = 2;
pub const TOTAL_HEIGHT: usize = VISIBLE_HEIGHT + BUFFER_HEIGHT; // 22

/// Guideline T-Spin result using the 3-corner T rule.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TSpinKind {
    None,
    Mini,
    Full,
}

/// Tetris Matrix (Board grid)
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Board {
    pub grid: Vec<Vec<Option<TetrominoType>>>,
}

impl Default for Board {
    fn default() -> Self {
        Self::new()
    }
}

impl Board {
    /// Creates a new empty matrix of 10x22 cells.
    pub fn new() -> Self {
        Self {
            grid: vec![vec![None; BOARD_WIDTH]; TOTAL_HEIGHT],
        }
    }

    /// Checks whether the piece is completely within boundaries and doesn't overlap existing locked minos.
    pub fn is_valid_position(&self, piece: &Piece) -> bool {
        for (x, y) in piece.mino_positions() {
            if x < 0 || x >= BOARD_WIDTH as i32 {
                return false;
            }
            if y < 0 || y >= TOTAL_HEIGHT as i32 {
                return false;
            }
            if self.grid[y as usize][x as usize].is_some() {
                return false;
            }
        }
        true
    }

    /// Attempts to translate a piece by (dx, dy). Returns true if successful.
    pub fn try_move(&self, piece: &mut Piece, dx: i32, dy: i32) -> bool {
        let mut test_piece = *piece;
        test_piece.x += dx;
        test_piece.y += dy;

        if self.is_valid_position(&test_piece) {
            *piece = test_piece;
            true
        } else {
            false
        }
    }

    /// Attempts to rotate a piece clockwise or counter-clockwise using SRS wall kicks.
    /// Returns the kick test index that succeeded (0 = no kick).
    pub fn try_rotate(&self, piece: &mut Piece, clockwise: bool) -> Option<usize> {
        let new_rot = if clockwise {
            (piece.rotation + 1) % 4
        } else {
            (piece.rotation + 3) % 4
        };

        let kicks = piece.srs_kicks(new_rot);

        for (index, &(kx, ky)) in kicks.iter().enumerate() {
            let mut test_piece = *piece;
            test_piece.rotation = new_rot;
            test_piece.x += kx;
            test_piece.y += ky;

            if self.is_valid_position(&test_piece) {
                *piece = test_piece;
                return Some(index);
            }
        }

        None
    }

    /// Computes the ghost piece position directly below the active piece.
    pub fn calculate_ghost(&self, piece: &Piece) -> Piece {
        let mut ghost = *piece;
        while self.is_valid_position(&Piece {
            y: ghost.y + 1,
            ..ghost
        }) {
            ghost.y += 1;
        }
        ghost
    }

    /// Locks an active piece into the matrix grid.
    pub fn lock_piece(&mut self, piece: &Piece) {
        for (x, y) in piece.mino_positions() {
            if x >= 0 && (x as usize) < BOARD_WIDTH && y >= 0 && (y as usize) < TOTAL_HEIGHT {
                self.grid[y as usize][x as usize] = Some(piece.kind);
            }
        }
    }

    /// Clears all full rows and shifts upper rows downward. Returns the number of cleared lines.
    pub fn clear_lines(&mut self) -> usize {
        let mut cleared = 0;
        let mut new_grid = Vec::with_capacity(TOTAL_HEIGHT);

        for row in &self.grid {
            if row.iter().all(|cell| cell.is_some()) {
                cleared += 1;
            } else {
                new_grid.push(row.clone());
            }
        }

        // Insert new empty rows at the top for every cleared line
        while new_grid.len() < TOTAL_HEIGHT {
            new_grid.insert(0, vec![None; BOARD_WIDTH]);
        }

        self.grid = new_grid;
        cleared
    }

    /// Lock-out: the piece locked entirely above the visible 20-row playfield.
    pub fn is_lock_out(piece: &Piece) -> bool {
        piece
            .mino_positions()
            .iter()
            .all(|&(_, y)| y < BUFFER_HEIGHT as i32)
    }

    /// True when the matrix has no locked minos (used for Perfect Clear).
    pub fn is_empty(&self) -> bool {
        self.grid.iter().all(|row| row.iter().all(Option::is_none))
    }

    fn cell_blocked(&self, x: i32, y: i32) -> bool {
        if x < 0 || x >= BOARD_WIDTH as i32 || y < 0 || y >= TOTAL_HEIGHT as i32 {
            return true;
        }
        self.grid[y as usize][x as usize].is_some()
    }

    /// 3-corner T / pointing-side Mini, including the SRS 5th-kick exception.
    pub fn detect_tspin(
        &self,
        piece: &Piece,
        last_was_rotation: bool,
        kick_index: usize,
    ) -> TSpinKind {
        if piece.kind != TetrominoType::T || !last_was_rotation {
            return TSpinKind::None;
        }

        let corners = [
            (piece.x, piece.y),
            (piece.x + 2, piece.y),
            (piece.x, piece.y + 2),
            (piece.x + 2, piece.y + 2),
        ];
        let filled: [bool; 4] = corners.map(|(x, y)| self.cell_blocked(x, y));
        if filled.iter().filter(|occupied| **occupied).count() < 3 {
            return TSpinKind::None;
        }

        // Front corners sit beside the T's pointing mino.
        let (front_a, front_b) = match piece.rotation % 4 {
            0 => (filled[0], filled[1]), // up
            1 => (filled[1], filled[3]), // right
            2 => (filled[2], filled[3]), // down
            _ => (filled[0], filled[2]), // left
        };
        let front_count = u8::from(front_a) + u8::from(front_b);

        // Kick 5 (index 4) is the 1×2 TST kick and is always a full T-Spin.
        if kick_index >= 4 || front_count >= 2 {
            TSpinKind::Full
        } else {
            TSpinKind::Mini
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_board_initial_empty() {
        let board = Board::new();
        assert_eq!(board.grid.len(), TOTAL_HEIGHT);
        assert_eq!(board.grid[0].len(), BOARD_WIDTH);
        for row in &board.grid {
            assert!(row.iter().all(|c| c.is_none()));
        }
    }

    #[test]
    fn test_try_move_within_bounds() {
        let board = Board::new();
        let mut piece = Piece::spawn(TetrominoType::T);
        assert!(board.try_move(&mut piece, 1, 0));
        assert_eq!(piece.x, 4);
        assert!(board.try_move(&mut piece, -1, 0));
        assert_eq!(piece.x, 3);
    }

    #[test]
    fn test_try_move_blocked_by_wall() {
        let board = Board::new();
        let mut piece = Piece::spawn(TetrominoType::T);
        piece.x = 0;
        // Cannot move further left
        assert!(!board.try_move(&mut piece, -1, 0));
    }

    #[test]
    fn test_ghost_piece_lands_at_bottom() {
        let board = Board::new();
        let piece = Piece::spawn(TetrominoType::O);
        let ghost = board.calculate_ghost(&piece);
        // O piece height is 2, so it should land at bottom (y = TOTAL_HEIGHT - 2)
        assert_eq!(ghost.y, TOTAL_HEIGHT as i32 - 2);
    }

    #[test]
    fn test_clear_full_lines() {
        let mut board = Board::new();
        // Fill bottom row completely
        for x in 0..BOARD_WIDTH {
            board.grid[TOTAL_HEIGHT - 1][x] = Some(TetrominoType::I);
        }

        let cleared = board.clear_lines();
        assert_eq!(cleared, 1);
        // Bottom row should now be empty
        assert!(board.grid[TOTAL_HEIGHT - 1].iter().all(|c| c.is_none()));
    }

    #[test]
    fn test_srs_rotation_wall_kick() {
        let board = Board::new();
        let mut piece = Piece::spawn(TetrominoType::T);
        piece.x = 0; // Against left wall
        let rotated = board.try_rotate(&mut piece, false); // CCW
        assert!(rotated.is_some(), "Should wall-kick off left wall");
    }

    #[test]
    fn test_clear_multiple_lines_simultaneously() {
        let mut board = Board::new();
        // Fill bottom 4 rows completely (Tetris scenario)
        for y in (TOTAL_HEIGHT - 4)..TOTAL_HEIGHT {
            for x in 0..BOARD_WIDTH {
                board.grid[y][x] = Some(TetrominoType::I);
            }
        }

        let cleared = board.clear_lines();
        assert_eq!(cleared, 4);
        // All bottom 4 rows should now be empty
        for y in (TOTAL_HEIGHT - 4)..TOTAL_HEIGHT {
            assert!(board.grid[y].iter().all(|c| c.is_none()));
        }
    }

    #[test]
    fn test_i_piece_wall_kick() {
        let board = Board::new();
        let mut piece = Piece::spawn(TetrominoType::I);
        piece.x = -1; // Outside boundary
        // I-piece rotation kick should move it back into valid playfield
        let rotated = board.try_rotate(&mut piece, true);
        assert!(rotated.is_some());
    }

    #[test]
    fn test_lock_out_requires_entire_piece_above_visible() {
        let mut piece = Piece::spawn(TetrominoType::T);
        assert!(
            Board::is_lock_out(&piece),
            "spawn T sits in the 2-row buffer"
        );

        piece.y = 1;
        assert!(
            !Board::is_lock_out(&piece),
            "after the spawn drop, a mino reaches the visible field"
        );
    }

    #[test]
    fn test_tspin_full_when_both_front_corners_filled() {
        let mut board = Board::new();
        // T pointing down at (3, 18): front corners are (3,20) and (5,20).
        let piece = Piece {
            kind: TetrominoType::T,
            x: 3,
            y: 18,
            rotation: 2,
        };
        board.grid[18][3] = Some(TetrominoType::I);
        board.grid[20][3] = Some(TetrominoType::I);
        board.grid[20][5] = Some(TetrominoType::I);

        assert_eq!(board.detect_tspin(&piece, true, 0), TSpinKind::Full);
        assert_eq!(board.detect_tspin(&piece, false, 0), TSpinKind::None);
    }

    #[test]
    fn test_tspin_mini_when_only_one_front_corner_filled() {
        let mut board = Board::new();
        let piece = Piece {
            kind: TetrominoType::T,
            x: 3,
            y: 18,
            rotation: 2,
        };
        // Both back corners + one front => Mini, unless kick 5.
        board.grid[18][3] = Some(TetrominoType::I);
        board.grid[18][5] = Some(TetrominoType::I);
        board.grid[20][3] = Some(TetrominoType::I);

        assert_eq!(board.detect_tspin(&piece, true, 0), TSpinKind::Mini);
        assert_eq!(board.detect_tspin(&piece, true, 4), TSpinKind::Full);
    }

    #[test]
    fn test_board_is_empty_after_perfect_clear() {
        let mut board = Board::new();
        for x in 0..BOARD_WIDTH {
            board.grid[TOTAL_HEIGHT - 1][x] = Some(TetrominoType::I);
        }
        assert!(!board.is_empty());
        assert_eq!(board.clear_lines(), 1);
        assert!(board.is_empty());
    }
}
