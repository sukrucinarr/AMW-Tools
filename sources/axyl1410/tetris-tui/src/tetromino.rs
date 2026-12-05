use ratatui::style::Color;

/// The 7 standard Tetromino types.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum TetrominoType {
    I,
    O,
    T,
    S,
    Z,
    J,
    L,
}

impl TetrominoType {
    pub const ALL: [TetrominoType; 7] = [
        TetrominoType::I,
        TetrominoType::O,
        TetrominoType::T,
        TetrominoType::S,
        TetrominoType::Z,
        TetrominoType::J,
        TetrominoType::L,
    ];

    /// Tetris Guideline palette, slightly desaturated for a dark TUI.
    pub fn color(&self) -> Color {
        match self {
            TetrominoType::I => Color::Rgb(56, 184, 212), // Cyan
            TetrominoType::O => Color::Rgb(228, 196, 56), // Yellow
            TetrominoType::T => Color::Rgb(168, 96, 186), // Purple
            TetrominoType::S => Color::Rgb(88, 176, 96),  // Green
            TetrominoType::Z => Color::Rgb(208, 78, 82),  // Red
            TetrominoType::J => Color::Rgb(86, 118, 196), // Blue
            TetrominoType::L => Color::Rgb(220, 136, 56), // Orange
        }
    }

    /// Returns the 4 mino coordinates (x, y) for a given rotation state (0, 1, 2, 3).
    /// Grid origin (0, 0) is top-left of the bounding box.
    pub fn mino_offsets(&self, rotation: u8) -> [(i32, i32); 4] {
        let rot = (rotation % 4) as usize;
        match self {
            TetrominoType::I => match rot {
                0 => [(0, 1), (1, 1), (2, 1), (3, 1)],
                1 => [(2, 0), (2, 1), (2, 2), (2, 3)],
                2 => [(0, 2), (1, 2), (2, 2), (3, 2)],
                _ => [(1, 0), (1, 1), (1, 2), (1, 3)],
            },
            TetrominoType::O => [(1, 0), (2, 0), (1, 1), (2, 1)],
            TetrominoType::T => match rot {
                0 => [(1, 0), (0, 1), (1, 1), (2, 1)],
                1 => [(1, 0), (1, 1), (2, 1), (1, 2)],
                2 => [(0, 1), (1, 1), (2, 1), (1, 2)],
                _ => [(1, 0), (0, 1), (1, 1), (1, 2)],
            },
            TetrominoType::S => match rot {
                0 => [(1, 0), (2, 0), (0, 1), (1, 1)],
                1 => [(1, 0), (1, 1), (2, 1), (2, 2)],
                2 => [(1, 1), (2, 1), (0, 2), (1, 2)],
                _ => [(0, 0), (0, 1), (1, 1), (1, 2)],
            },
            TetrominoType::Z => match rot {
                0 => [(0, 0), (1, 0), (1, 1), (2, 1)],
                1 => [(2, 0), (1, 1), (2, 1), (1, 2)],
                2 => [(0, 1), (1, 1), (1, 2), (2, 2)],
                _ => [(1, 0), (0, 1), (1, 1), (0, 2)],
            },
            TetrominoType::J => match rot {
                0 => [(0, 0), (0, 1), (1, 1), (2, 1)],
                1 => [(1, 0), (2, 0), (1, 1), (1, 2)],
                2 => [(0, 1), (1, 1), (2, 1), (2, 2)],
                _ => [(1, 0), (1, 1), (0, 2), (1, 2)],
            },
            TetrominoType::L => match rot {
                0 => [(2, 0), (0, 1), (1, 1), (2, 1)],
                1 => [(1, 0), (1, 1), (1, 2), (2, 2)],
                2 => [(0, 1), (1, 1), (2, 1), (0, 2)],
                _ => [(0, 0), (1, 0), (1, 1), (1, 2)],
            },
        }
    }
}

/// An active piece on the board with type, position, and rotation state.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Piece {
    pub kind: TetrominoType,
    pub x: i32,
    pub y: i32,
    pub rotation: u8, // 0 = Spawn, 1 = Right, 2 = 180, 3 = Left
}

impl Piece {
    /// Spawns a piece at the top center of the board.
    pub fn spawn(kind: TetrominoType) -> Self {
        let (x, y) = match kind {
            TetrominoType::I => (3, 0),
            TetrominoType::O => (3, 0),
            _ => (3, 0),
        };
        Self {
            kind,
            x,
            y,
            rotation: 0,
        }
    }

    /// Returns absolute coordinates of the 4 minos on the board grid.
    pub fn mino_positions(&self) -> [(i32, i32); 4] {
        let offsets = self.kind.mino_offsets(self.rotation);
        [
            (self.x + offsets[0].0, self.y + offsets[0].1),
            (self.x + offsets[1].0, self.y + offsets[1].1),
            (self.x + offsets[2].0, self.y + offsets[2].1),
            (self.x + offsets[3].0, self.y + offsets[3].1),
        ]
    }

    /// Returns SRS wall kick test offsets for clockwise (CW) or counter-clockwise (CCW) rotation.
    pub fn srs_kicks(&self, new_rotation: u8) -> &'static [(i32, i32)] {
        let from = (self.rotation % 4) as usize;
        let to = (new_rotation % 4) as usize;

        if self.kind == TetrominoType::O {
            return &[(0, 0)];
        }

        if self.kind == TetrominoType::I {
            match (from, to) {
                (0, 1) => &[(0, 0), (-2, 0), (1, 0), (-2, 1), (1, -2)],
                (1, 0) => &[(0, 0), (2, 0), (-1, 0), (2, -1), (-1, 2)],
                (1, 2) => &[(0, 0), (-1, 0), (2, 0), (-1, -2), (2, 1)],
                (2, 1) => &[(0, 0), (1, 0), (-2, 0), (1, 2), (-2, -1)],
                (2, 3) => &[(0, 0), (2, 0), (-1, 0), (2, -1), (-1, 2)],
                (3, 2) => &[(0, 0), (-2, 0), (1, 0), (-2, 1), (1, -2)],
                (3, 0) => &[(0, 0), (1, 0), (-2, 0), (1, 2), (-2, -1)],
                (0, 3) => &[(0, 0), (-1, 0), (2, 0), (-1, -2), (2, 1)],
                _ => &[(0, 0)],
            }
        } else {
            // J, L, S, T, Z
            match (from, to) {
                (0, 1) => &[(0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)],
                (1, 0) => &[(0, 0), (1, 0), (1, 1), (0, -2), (1, -2)],
                (1, 2) => &[(0, 0), (1, 0), (1, 1), (0, -2), (1, -2)],
                (2, 1) => &[(0, 0), (-1, 0), (-1, -1), (0, 2), (-1, 2)],
                (2, 3) => &[(0, 0), (1, 0), (1, -1), (0, 2), (1, 2)],
                (3, 2) => &[(0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)],
                (3, 0) => &[(0, 0), (-1, 0), (-1, 1), (0, -2), (-1, -2)],
                (0, 3) => &[(0, 0), (1, 0), (1, -1), (0, 2), (1, 2)],
                _ => &[(0, 0)],
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_all_tetrominoes_have_four_minos() {
        for kind in &TetrominoType::ALL {
            for rot in 0..4 {
                let offsets = kind.mino_offsets(rot);
                assert_eq!(offsets.len(), 4);
                // Check all minos are within reasonable bounding box
                for (x, y) in offsets {
                    assert!(x >= 0 && x <= 3);
                    assert!(y >= 0 && y <= 3);
                }
            }
        }
    }

    #[test]
    fn test_piece_spawn() {
        let piece = Piece::spawn(TetrominoType::T);
        assert_eq!(piece.kind, TetrominoType::T);
        assert_eq!(piece.rotation, 0);
        let minos = piece.mino_positions();
        assert_eq!(minos.len(), 4);
    }

    #[test]
    fn test_srs_wall_kicks_table_exists() {
        let piece_t = Piece::spawn(TetrominoType::T);
        let kicks_cw = piece_t.srs_kicks(1);
        assert_eq!(kicks_cw.len(), 5);
        assert_eq!(kicks_cw[0], (0, 0));

        let piece_i = Piece::spawn(TetrominoType::I);
        let kicks_i = piece_i.srs_kicks(1);
        assert_eq!(kicks_i.len(), 5);
    }
}
