# Tetris TUI

A terminal-based Tetris game built in Rust using Ratatui and Crossterm, implementing official Tetris Guideline mechanics.

---

## Demo

<p align="center">
  <img src="demo.gif" alt="Tetris TUI Demo" width="700"/>
</p>

Record a fresh GIF with [VHS](https://github.com/charmbracelet/vhs) from the repo root:

```bash
vhs demo.tape
```

The tape hides compile/launch noise, keeps `LetterSpacing 0` so borders and minos sit flush, and sizes the window around the 60×26 playfield. `TETRIS_SEED` is set in `demo.tape` so the bag sequence is repeatable.

VHS needs `ttyd`, `ffmpeg`, and a Chromium browser. On Debian/Ubuntu/WSL, install the libraries Chromium loads:

```bash
sudo apt install libnss3 libnspr4 libasound2
```


---

## Features

- **7-Bag Randomizer**: Generates balanced piece sequences according to the Tetris Guideline.
- **Super Rotation System (SRS)**: Standard wall kick and floor kick tables for all tetrominoes.
- **Ghost Piece**: Real-time landing projection.
- **Hold Queue**: Swap and hold pieces with single-hold per turn constraint.
- **Next Queue**: Previews the upcoming 3 pieces.
- **Lock Delay**: 500 ms lock delay with 15 move/rotation resets and lowest-Y reset.
- **Top-out**: Block-out on spawn overlap; lock-out only if the piece locks fully above the visible field.
- **Scoring & Levels**: Guideline points (including T-Spin / Mini, Perfect Clear, Back-to-Back, combo). Level is applied after the clear is scored. Marathon gravity follows the Tetris Worlds curve.
- **Modals**: Pause and Game Over overlays.
- **Automated Tests**: Comprehensive unit and UI test suite using Ratatui `TestBackend`.

---

## Controls

| Action | Key |
| :--- | :--- |
| Move Left | `Left Arrow`, `A`, `H` |
| Move Right | `Right Arrow`, `D`, `L` |
| Soft Drop | `Down Arrow`, `S`, `J` |
| Hard Drop | `Space` |
| Rotate Clockwise | `Up Arrow`, `W`, `K`, `X` |
| Rotate Counter-Clockwise | `Z` |
| Hold Piece | `C`, `Shift` |
| Pause / Resume | `P`, `Esc` |
| Restart | `R` |
| Quit | `Q`, `Ctrl+C` |

---

## Project Structure

```
src/
├── app.rs          # Application state machine, gravity loop, action dispatching
├── board.rs        # 10x22 Matrix, collision detection, SRS kicks, line clearing
├── lib.rs          # Public module exports
├── main.rs         # Terminal initialization, error hooks, and main runner
├── randomizer.rs   # 7-Bag Randomizer implementation
├── tetromino.rs    # Tetromino definitions, bounding boxes, SRS kick tables
└── ui.rs           # Ratatui widget implementations
```

---

## Getting Started

### Prerequisites

- Rust (1.80+ or Edition 2024)

### Running

```bash
cargo run --release
```

### Running Tests

```bash
cargo test
```

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
