use color_eyre::Result;
use tetris_tui::App;

fn main() -> Result<()> {
    // Install panic & error reporting hooks
    color_eyre::install()?;

    // Interactive TUI: keep ANSI colors even if the parent set NO_COLOR
    // (VHS/CI/Cursor often do). Otherwise tetrominoes record as plain white.
    crossterm::style::Colored::set_ansi_color_disabled(false);

    // Initialize Ratatui terminal backend
    let mut terminal = ratatui::init();

    // Run the Tetris application loop
    let mut app = App::new();
    let app_result = app.run(&mut terminal);

    // Restore terminal safely
    ratatui::restore();

    app_result
}
