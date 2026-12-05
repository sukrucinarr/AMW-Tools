// QR codes of pairing codes, for the phone app to scan: half-block text for a
// terminal (`hopbot-server pair`), and SVG for the desktop's Pair a phone.
// Always black on white, whatever the theme.
import qrcode from 'qrcode-generator';

function modules(text) {
  const qr = qrcode(0, 'L');
  qr.addData(text, 'Byte');
  qr.make();
  const size = qr.getModuleCount();
  return { size, dark: (row, col) => row >= 0 && col >= 0 && row < size && col < size && qr.isDark(row, col) };
}

/** Two rows of modules per line with half-block characters. */
export function terminalQR(text, { margin = 2 } = {}) {
  const { size, dark } = modules(text);
  const lines = [];
  for (let row = -margin; row < size + margin; row += 2) {
    let line = '';
    for (let col = -margin; col < size + margin; col++) {
      const top = dark(row, col);
      const bottom = dark(row + 1, col);
      line += top && bottom ? '█' : top ? '▀' : bottom ? '▄' : ' ';
    }
    lines.push(`\x1b[30;107m${line}\x1b[0m`);
  }
  return lines.join('\n');
}

/** A square SVG, one unit per module, with a white quiet zone. */
export function svgQR(text, { margin = 4 } = {}) {
  const { size, dark } = modules(text);
  const span = size + margin * 2;
  let path = '';
  for (let row = 0; row < size; row++) {
    for (let col = 0; col < size; col++) {
      if (!dark(row, col)) continue;
      // Join runs of dark modules in a row into one rectangle.
      let run = 1;
      while (col + run < size && dark(row, col + run)) run++;
      path += `M${col + margin} ${row + margin}h${run}v1h-${run}z`;
      col += run - 1;
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${span} ${span}" shape-rendering="crispEdges"><rect width="${span}" height="${span}" fill="#fff"/><path fill="#000" d="${path}"/></svg>`;
}
