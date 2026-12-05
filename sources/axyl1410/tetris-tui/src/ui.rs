use ratatui::{
    Frame,
    buffer::Buffer,
    layout::{Alignment, Constraint, Direction, Layout, Rect},
    style::{Color, Modifier, Style},
    text::{Line, Span},
    widgets::{Block, BorderType, Borders, Clear, Paragraph, Widget},
};

use crate::app::{App, GameState};
use crate::board::{BOARD_WIDTH, BUFFER_HEIGHT, VISIBLE_HEIGHT};
use crate::tetromino::TetrominoType;

const PANEL_BORDER: Color = Color::Rgb(88, 158, 168);
const WELL_DOT: Color = Color::Rgb(58, 64, 86);
const LABEL_CYAN: Color = Color::Rgb(88, 176, 186);
const LABEL_GREEN: Color = Color::Rgb(120, 176, 112);
const LABEL_GOLD: Color = Color::Rgb(214, 180, 72);
const LABEL_ORANGE: Color = Color::Rgb(210, 132, 56);

/// Main render entry point.
pub fn render(frame: &mut Frame, app: &App) {
    let area = frame.area();

    // Ensure minimum terminal size
    if area.width < 60 || area.height < 26 {
        let warning = Paragraph::new(vec![
            Line::from(""),
            Line::from(Span::styled(
                "Terminal window is too small for Tetris!",
                Style::default().fg(Color::Red).add_modifier(Modifier::BOLD),
            )),
            Line::from(""),
            Line::from(format!(
                "Current: {}x{} | Minimum required: 60x26",
                area.width, area.height
            )),
            Line::from("Please enlarge your terminal window."),
        ])
        .alignment(Alignment::Center);
        frame.render_widget(warning, area);
        return;
    }

    // Centered container (width: 58, height: 26)
    let container_width = 58.min(area.width);
    let container_height = 26.min(area.height);

    let vertical_layout = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Length((area.height.saturating_sub(container_height)) / 2),
            Constraint::Length(container_height),
            Constraint::Min(0),
        ])
        .split(area);

    let horizontal_layout = Layout::default()
        .direction(Direction::Horizontal)
        .constraints([
            Constraint::Length((area.width.saturating_sub(container_width)) / 2),
            Constraint::Length(container_width),
            Constraint::Min(0),
        ])
        .split(vertical_layout[1]);

    let main_area = horizontal_layout[1];

    let main_chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Length(22), // Main Game View (Hold | Board | Next + Score)
            Constraint::Length(3),  // Footer
            Constraint::Min(0),
        ])
        .split(main_area);

    let game_chunks = Layout::default()
        .direction(Direction::Horizontal)
        .constraints([
            Constraint::Length(16), // Left sidebar: Hold + Level/Lines
            Constraint::Length(22), // Center: 10x20 Matrix (2 chars per block + 2 borders)
            Constraint::Length(18), // Right sidebar: Next Queue + Score
            Constraint::Min(0),
        ])
        .split(main_chunks[0]);

    // Render Left Column
    render_left_sidebar(frame, game_chunks[0], app);

    // Render Center Matrix
    frame.render_widget(MatrixWidget { app }, game_chunks[1]);

    // Render Right Column
    render_right_sidebar(frame, game_chunks[2], app);

    // Render Footer
    frame.render_widget(FooterWidget, main_chunks[1]);

    // Render Modals
    match app.state {
        GameState::Paused => {
            frame.render_widget(PauseModalWidget, main_area);
        }
        GameState::GameOver => {
            frame.render_widget(GameOverModalWidget { app }, main_area);
        }
        _ => {}
    }
}

fn render_left_sidebar(frame: &mut Frame, area: Rect, app: &App) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Length(7),  // Hold Box
            Constraint::Length(15), // Stats (Level, Lines, Combo, B2B)
            Constraint::Min(0),
        ])
        .split(area);

    // Hold Box
    frame.render_widget(HoldWidget { app }, chunks[0]);

    // Stats Box
    let mut stats_lines = vec![
        Line::from(Span::styled(
            "LEVEL",
            Style::default().fg(LABEL_CYAN).add_modifier(Modifier::BOLD),
        )),
        Line::from(Span::styled(
            format!("  {}", app.level),
            Style::default()
                .fg(Color::White)
                .add_modifier(Modifier::BOLD),
        )),
        Line::from(""),
        Line::from(Span::styled(
            "LINES",
            Style::default()
                .fg(LABEL_GREEN)
                .add_modifier(Modifier::BOLD),
        )),
        Line::from(Span::styled(
            format!("  {}", app.lines_cleared),
            Style::default()
                .fg(Color::White)
                .add_modifier(Modifier::BOLD),
        )),
    ];

    if app.combo > 0 {
        stats_lines.push(Line::from(""));
        stats_lines.push(Line::from(Span::styled(
            format!("COMBO x{}", app.combo),
            Style::default().fg(LABEL_GOLD).add_modifier(Modifier::BOLD),
        )));
    }

    if app.back_to_back {
        stats_lines.push(Line::from(Span::styled(
            "BACK-TO-BACK",
            Style::default()
                .fg(Color::Rgb(168, 96, 186))
                .add_modifier(Modifier::BOLD),
        )));
    }

    let stats_block = Block::default()
        .title(" Stats ")
        .title_alignment(Alignment::Center)
        .borders(Borders::ALL)
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(PANEL_BORDER));

    Paragraph::new(stats_lines)
        .block(stats_block)
        .alignment(Alignment::Left)
        .render(chunks[1], frame.buffer_mut());
}

fn render_right_sidebar(frame: &mut Frame, area: Rect, app: &App) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Length(14), // Next Queue (Top 3)
            Constraint::Length(8),  // Score & Best
            Constraint::Min(0),
        ])
        .split(area);

    frame.render_widget(NextQueueWidget { app }, chunks[0]);

    // Score & Best Box
    let score_lines = vec![
        Line::from(Span::styled(
            "SCORE",
            Style::default().fg(LABEL_GOLD).add_modifier(Modifier::BOLD),
        )),
        Line::from(Span::styled(
            format!("  {}", app.score),
            Style::default()
                .fg(Color::White)
                .add_modifier(Modifier::BOLD),
        )),
        Line::from(""),
        Line::from(Span::styled(
            "BEST",
            Style::default()
                .fg(LABEL_ORANGE)
                .add_modifier(Modifier::BOLD),
        )),
        Line::from(Span::styled(
            format!("  {}", app.best_score),
            Style::default()
                .fg(Color::White)
                .add_modifier(Modifier::BOLD),
        )),
    ];

    let score_block = Block::default()
        .title(" Score ")
        .title_alignment(Alignment::Center)
        .borders(Borders::ALL)
        .border_type(BorderType::Rounded)
        .border_style(Style::default().fg(PANEL_BORDER));

    Paragraph::new(score_lines)
        .block(score_block)
        .render(chunks[1], frame.buffer_mut());
}

/// Matrix Widget rendering the main 10x20 playfield.
pub struct MatrixWidget<'a> {
    pub app: &'a App,
}

impl<'a> Widget for MatrixWidget<'a> {
    fn render(self, area: Rect, buf: &mut Buffer) {
        let block = Block::default()
            .title(" TETRIS ")
            .title_alignment(Alignment::Center)
            .borders(Borders::ALL)
            .border_type(BorderType::Rounded)
            .border_style(Style::default().fg(PANEL_BORDER));

        let ghost_minos = if let Some(piece) = &self.app.current_piece {
            self.app.board.calculate_ghost(piece).mino_positions()
        } else {
            [(0, 0); 4]
        };
        let active_minos = if let Some(piece) = &self.app.current_piece {
            piece.mino_positions()
        } else {
            [(0, 0); 4]
        };

        let mut rows: Vec<Line> = Vec::with_capacity(VISIBLE_HEIGHT);
        for vy in 0..VISIBLE_HEIGHT {
            let y = vy + BUFFER_HEIGHT;
            let mut spans: Vec<Span> = Vec::with_capacity(BOARD_WIDTH);
            for x in 0..BOARD_WIDTH {
                let coord = (x as i32, y as i32);
                if self.app.current_piece.is_some() && active_minos.contains(&coord) {
                    let color = self.app.current_piece.unwrap().kind.color();
                    spans.push(active_span(color));
                } else if self.app.current_piece.is_some() && ghost_minos.contains(&coord) {
                    let color = self.app.current_piece.unwrap().kind.color();
                    spans.push(ghost_span(color));
                } else if let Some(kind) = self.app.board.grid[y][x] {
                    spans.push(locked_span(kind.color()));
                } else {
                    spans.push(well_dot_span());
                }
            }
            rows.push(Line::from(spans));
        }

        Paragraph::new(rows).block(block).render(area, buf);
    }
}

/// Hold Box Widget
pub struct HoldWidget<'a> {
    pub app: &'a App,
}

impl<'a> Widget for HoldWidget<'a> {
    fn render(self, area: Rect, buf: &mut Buffer) {
        let border_color = if self.app.can_hold {
            PANEL_BORDER
        } else {
            Color::DarkGray
        };
        let block = Block::default()
            .title(" Hold (C) ")
            .title_alignment(Alignment::Center)
            .borders(Borders::ALL)
            .border_type(BorderType::Rounded)
            .border_style(Style::default().fg(border_color));

        if let Some(kind) = self.app.hold_piece {
            let lines = mini_tetromino_lines(kind, self.app.can_hold);
            Paragraph::new(lines)
                .alignment(Alignment::Center)
                .block(block)
                .render(area, buf);
        } else {
            Paragraph::new("").block(block).render(area, buf);
        }
    }
}

/// Next Queue Widget
pub struct NextQueueWidget<'a> {
    pub app: &'a App,
}

impl<'a> Widget for NextQueueWidget<'a> {
    fn render(self, area: Rect, buf: &mut Buffer) {
        let block = Block::default()
            .title(" Next ")
            .title_alignment(Alignment::Center)
            .borders(Borders::ALL)
            .border_type(BorderType::Rounded)
            .border_style(Style::default().fg(PANEL_BORDER));

        let preview = self.app.randomizer.peek_next(3);
        let mut lines: Vec<Line> = Vec::new();
        for (i, &kind) in preview.iter().enumerate().take(3) {
            if i > 0 {
                lines.push(Line::from(""));
            }
            lines.extend(mini_tetromino_lines(kind, true));
        }

        Paragraph::new(lines)
            .alignment(Alignment::Center)
            .block(block)
            .render(area, buf);
    }
}

fn mini_tetromino_lines<'a>(kind: TetrominoType, active: bool) -> Vec<Line<'a>> {
    let offsets = kind.mino_offsets(0);
    let color = if active {
        kind.color()
    } else {
        Color::DarkGray
    };
    let mut grid = [["  "; 4]; 2];
    for (x, y) in offsets {
        if (0..4).contains(&x) && (0..2).contains(&y) {
            grid[y as usize][x as usize] = "██";
        }
    }
    let style = solid_style(color);
    grid.iter()
        .map(|row| {
            Line::from(
                row.iter()
                    .map(|cell| {
                        if *cell == "██" {
                            Span::styled(*cell, style)
                        } else {
                            Span::raw(*cell)
                        }
                    })
                    .collect::<Vec<_>>(),
            )
        })
        .collect()
}

/// Locked / Next / Hold: full block + matching bg so cells look solid in a
/// real terminal and still show up on VHS (text-layer customGlyphs).
fn solid_style(color: Color) -> Style {
    Style::default().fg(color).bg(color)
}

fn well_dot_span<'a>() -> Span<'a> {
    Span::styled("· ", Style::default().fg(WELL_DOT))
}

fn active_span<'a>(color: Color) -> Span<'a> {
    Span::styled(
        "[]",
        Style::default().fg(color).add_modifier(Modifier::BOLD),
    )
}

fn locked_span<'a>(color: Color) -> Span<'a> {
    Span::styled("██", solid_style(color))
}

fn ghost_span<'a>(color: Color) -> Span<'a> {
    Span::styled("::", Style::default().fg(color))
}

/// Footer Widget displaying active keybindings.
pub struct FooterWidget;

impl Widget for FooterWidget {
    fn render(self, area: Rect, buf: &mut Buffer) {
        let help_line = Line::from(vec![
            Span::styled(
                " [←/→/↓] ",
                Style::default()
                    .fg(Color::Yellow)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "Move  ",
                Style::default()
                    .fg(Color::White)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "[Space] ",
                Style::default()
                    .fg(Color::Cyan)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "Drop  ",
                Style::default()
                    .fg(Color::White)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "[↑/Z] ",
                Style::default()
                    .fg(Color::Green)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "Rotate  ",
                Style::default()
                    .fg(Color::White)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "[C] ",
                Style::default()
                    .fg(Color::Magenta)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "Hold  ",
                Style::default()
                    .fg(Color::White)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "[P] ",
                Style::default()
                    .fg(Color::Rgb(255, 200, 50))
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "Pause  ",
                Style::default()
                    .fg(Color::White)
                    .add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "[Q] ",
                Style::default().fg(Color::Red).add_modifier(Modifier::BOLD),
            ),
            Span::styled(
                "Quit",
                Style::default()
                    .fg(Color::White)
                    .add_modifier(Modifier::BOLD),
            ),
        ]);

        Paragraph::new(help_line)
            .block(
                Block::default()
                    .borders(Borders::ALL)
                    .border_type(BorderType::Rounded)
                    .border_style(Style::default().fg(PANEL_BORDER)),
            )
            .alignment(Alignment::Center)
            .render(area, buf);
    }
}

/// Pause Modal Widget
pub struct PauseModalWidget;

impl Widget for PauseModalWidget {
    fn render(self, area: Rect, buf: &mut Buffer) {
        let popup_area = centered_rect(50, 30, area);
        Clear.render(popup_area, buf);

        let text = vec![
            Line::from(""),
            Line::from(Span::styled(
                "❚❚ GAME PAUSED",
                Style::default()
                    .fg(Color::Yellow)
                    .add_modifier(Modifier::BOLD),
            )),
            Line::from(""),
            Line::from("Press [P] or [Esc] to Resume"),
            Line::from("Press [R] to Restart | [Q] to Quit"),
        ];

        let block = Block::default()
            .title(" Paused ")
            .title_alignment(Alignment::Center)
            .borders(Borders::ALL)
            .border_type(BorderType::Double)
            .border_style(Style::default().fg(Color::Yellow));

        Paragraph::new(text)
            .block(block)
            .alignment(Alignment::Center)
            .render(popup_area, buf);
    }
}

/// Game Over Modal Widget
pub struct GameOverModalWidget<'a> {
    pub app: &'a App,
}

impl<'a> Widget for GameOverModalWidget<'a> {
    fn render(self, area: Rect, buf: &mut Buffer) {
        let popup_area = centered_rect(60, 40, area);
        Clear.render(popup_area, buf);

        let text = vec![
            Line::from(""),
            Line::from(Span::styled(
                "✖ GAME OVER ✖",
                Style::default().fg(Color::Red).add_modifier(Modifier::BOLD),
            )),
            Line::from(""),
            Line::from(format!("Final Score: {}", self.app.score)),
            Line::from(format!("Lines Cleared: {}", self.app.lines_cleared)),
            Line::from(format!("Level Reached: {}", self.app.level)),
            Line::from(""),
            Line::from(vec![
                Span::styled(
                    " [R] ",
                    Style::default()
                        .fg(Color::Green)
                        .add_modifier(Modifier::BOLD),
                ),
                Span::raw("Play Again    "),
                Span::styled(
                    " [Q] ",
                    Style::default().fg(Color::Red).add_modifier(Modifier::BOLD),
                ),
                Span::raw("Quit"),
            ]),
        ];

        let block = Block::default()
            .title(" Game Over ")
            .title_alignment(Alignment::Center)
            .borders(Borders::ALL)
            .border_type(BorderType::Double)
            .border_style(Style::default().fg(Color::Red));

        Paragraph::new(text)
            .block(block)
            .alignment(Alignment::Center)
            .render(popup_area, buf);
    }
}

/// Helper to center modal rect
pub fn centered_rect(percent_x: u16, percent_y: u16, r: Rect) -> Rect {
    let popup_layout = Layout::default()
        .direction(Direction::Vertical)
        .constraints([
            Constraint::Percentage((100 - percent_y) / 2),
            Constraint::Percentage(percent_y),
            Constraint::Percentage((100 - percent_y) / 2),
        ])
        .split(r);

    Layout::default()
        .direction(Direction::Horizontal)
        .constraints([
            Constraint::Percentage((100 - percent_x) / 2),
            Constraint::Percentage(percent_x),
            Constraint::Percentage((100 - percent_x) / 2),
        ])
        .split(popup_layout[1])[1]
}

#[cfg(test)]
mod tests {
    use super::*;
    use ratatui::Terminal;
    use ratatui::backend::TestBackend;

    #[test]
    fn test_ui_renders_matrix_and_stats() {
        let backend = TestBackend::new(80, 30);
        let mut terminal = Terminal::new(backend).unwrap();

        let mut app = App::new();
        app.score = 12400;
        app.lines_cleared = 18;
        app.level = 2;
        if let Some(piece) = app.current_piece.as_mut() {
            piece.y = BUFFER_HEIGHT as i32 + 2;
        }

        terminal.draw(|f| render(f, &app)).unwrap();
        let buffer = terminal.backend().buffer();
        let content = format!("{buffer:?}");

        assert!(
            content.contains("TETRIS"),
            "Buffer should render TETRIS title"
        );
        assert!(content.contains("LEVEL"), "Buffer should render LEVEL");
        assert!(content.contains("LINES"), "Buffer should render LINES");
        assert!(content.contains("18"), "Buffer should render lines count");
        assert!(content.contains("SCORE"), "Buffer should render SCORE");
        assert!(content.contains("12400"), "Buffer should render score");
        assert!(content.contains("Hold"), "Buffer should render Hold box");
        assert!(content.contains("Next"), "Buffer should render Next queue");
        assert!(
            content.contains("[]"),
            "Buffer should render the falling piece as []"
        );
        assert!(
            content.contains('█'),
            "Buffer should render locked/next minos as solid blocks"
        );
        assert!(
            content.contains('·'),
            "Empty well cells should show a dim background dot"
        );
    }

    #[test]
    fn test_ui_renders_pause_modal() {
        let backend = TestBackend::new(80, 30);
        let mut terminal = Terminal::new(backend).unwrap();

        let mut app = App::new();
        app.state = GameState::Paused;

        terminal.draw(|f| render(f, &app)).unwrap();
        let buffer = terminal.backend().buffer();
        let content = format!("{buffer:?}");

        assert!(content.contains("GAME PAUSED"));
    }

    #[test]
    fn test_ui_renders_game_over_modal() {
        let backend = TestBackend::new(80, 30);
        let mut terminal = Terminal::new(backend).unwrap();

        let mut app = App::new();
        app.state = GameState::GameOver;
        app.score = 5600;

        terminal.draw(|f| render(f, &app)).unwrap();
        let buffer = terminal.backend().buffer();
        let content = format!("{buffer:?}");

        assert!(content.contains("GAME OVER"));
        assert!(content.contains("Final Score: 5600"));
    }

    #[test]
    fn test_mini_preview_only_styles_actual_minos() {
        let lines = mini_tetromino_lines(TetrominoType::T, true);
        assert_eq!(lines.len(), 2);

        let spans: Vec<_> = lines.iter().flat_map(|line| line.spans.iter()).collect();
        let filled: Vec<_> = spans
            .iter()
            .filter(|s| s.content.as_ref() == "██")
            .collect();
        let empty: Vec<_> = spans
            .iter()
            .filter(|s| s.content.as_ref() == "  ")
            .collect();

        assert_eq!(filled.len(), 4, "T piece has 4 minos");
        assert_eq!(empty.len(), 4, "4x2 preview keeps empty cells empty");
        assert!(
            empty.iter().all(|s| s.style.bg.is_none()),
            "empty preview cells must not inherit the piece background"
        );
        assert!(
            filled
                .iter()
                .all(|s| s.style.bg == Some(TetrominoType::T.color()))
        );
    }
}
