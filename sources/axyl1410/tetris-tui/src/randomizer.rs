use rand::SeedableRng;
use rand::prelude::*;
use rand::rngs::StdRng;
use std::collections::VecDeque;

use crate::tetromino::TetrominoType;

/// Standard 7-Bag Randomizer following the official Tetris Guideline.
#[derive(Debug)]
pub struct SevenBag {
    queue: VecDeque<TetrominoType>,
    rng: StdRng,
}

impl Default for SevenBag {
    fn default() -> Self {
        Self::new()
    }
}

impl SevenBag {
    /// Creates a new randomizer initialized with 2 shuffled bags (14 pieces).
    pub fn new() -> Self {
        Self::from_rng(StdRng::from_rng(&mut rand::rng()))
    }

    /// Deterministic bag sequence, used by VHS tapes via `TETRIS_SEED`.
    pub fn with_seed(seed: u64) -> Self {
        Self::from_rng(StdRng::seed_from_u64(seed))
    }

    fn from_rng(rng: StdRng) -> Self {
        let mut bag = Self {
            queue: VecDeque::with_capacity(14),
            rng,
        };
        bag.fill_bag();
        bag.fill_bag();
        bag
    }

    /// Fills and shuffles all 7 tetrominoes into the queue.
    fn fill_bag(&mut self) {
        let mut new_bag = TetrominoType::ALL;
        new_bag.shuffle(&mut self.rng);
        for piece in new_bag {
            self.queue.push_back(piece);
        }
    }

    /// Pulls the next tetromino from the queue.
    pub fn next(&mut self) -> TetrominoType {
        let piece = self.queue.pop_front().unwrap_or(TetrominoType::T);
        if self.queue.len() < 7 {
            self.fill_bag();
        }
        piece
    }

    /// Peeks at the upcoming `n` tetrominoes in the preview queue.
    pub fn peek_next(&self, n: usize) -> Vec<TetrominoType> {
        self.queue.iter().take(n).copied().collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn test_seven_bag_contains_all_seven_types() {
        let mut randomizer = SevenBag::new();
        let mut first_seven = Vec::new();
        for _ in 0..7 {
            first_seven.push(randomizer.next());
        }

        let unique: HashSet<TetrominoType> = first_seven.into_iter().collect();
        assert_eq!(
            unique.len(),
            7,
            "First 7 pieces must contain all 7 distinct tetrominoes"
        );
    }

    #[test]
    fn test_peek_next_does_not_consume() {
        let randomizer = SevenBag::new();
        let preview = randomizer.peek_next(5);
        assert_eq!(preview.len(), 5);
        assert_eq!(randomizer.peek_next(5), preview);
    }

    #[test]
    fn test_with_seed_is_deterministic() {
        let mut a = SevenBag::with_seed(2026);
        let mut b = SevenBag::with_seed(2026);
        let seq_a: Vec<_> = (0..14).map(|_| a.next()).collect();
        let seq_b: Vec<_> = (0..14).map(|_| b.next()).collect();
        assert_eq!(seq_a, seq_b);
    }
}
