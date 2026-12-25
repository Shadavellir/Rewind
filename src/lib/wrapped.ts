import type { WrappedStats } from "./types";

export const CARD_W = 1080;
export const CARD_H = 1350;

export type CardTheme = "light" | "dark";

const PALETTES = {
  dark: {
    bg0: "#111113", bg1: "#1E1E21", surface: "#161618", line: "#343439",
    ink: "#F4F4F5", mute: "#A1A1AA", faint: "rgba(161,161,170,0.6)", star: "#71717A",
    brand: "#F4F4F5", onBrand: "#111113", game: "#D4D4D8", call: "#A1A1AA", music: "#71717A",
    glowA: "rgba(244,244,245,0.10)", glowB: "rgba(161,161,170,0.10)",
  },
  light: {
    bg0: "#FAFAFA", bg1: "#EFEFF1", surface: "#FFFFFF", line: "#E0E0E4",
    ink: "#18181B", mute: "#5F5F68", faint: "rgba(95,95,104,0.75)", star: "#71717A",
    brand: "#18181B", onBrand: "#FFFFFF", game: "#3F3F46", call: "#71717A", music: "#A1A1AA",
    glowA: "rgba(24,24,27,0.05)", glowB: "rgba(113,113,122,0.08)",
  },
};

const DISPLAY = '"Bricolage Grotesque Variable", "Segoe UI", sans-serif';
const BODY = '"Figtree Variable", "Segoe UI", system-ui, sans-serif';

// Same shape as PATHS.rewind in components/ui.tsx (24 x 24 grid). Keep the two in step.
const REWIND_PATH = "M11 6 4 12l7 6zM20 6l-7 6 7 6z";

const hours = (secs: number) => {
  const h = secs / 3600;
  return String(h >= 100 ? Math.round(h) : Math.round(h * 10) / 10);
};

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  if (ctx.roundRect) { ctx.roundRect(x, y, w, h, r); return; }
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** The app logo: a flat rounded tile with the outlined rewind icon centred on it. */
function drawLogo(ctx: CanvasRenderingContext2D, x: number, y: number, size: number, tile: string, stroke: string) {
  ctx.fillStyle = tile;
  roundRect(ctx, x, y, size, size, size * 0.24);
  ctx.fill();

  const icon = size * 0.66; // width of the 24-unit icon grid inside the tile
  ctx.save();
  ctx.translate(x + (size - icon) / 2, y + (size - icon) / 2);
  ctx.scale(icon / 24, icon / 24);
  ctx.strokeStyle = stroke;
  ctx.lineWidth = 2.2;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.stroke(new Path2D(REWIND_PATH));
  ctx.restore();
}

/** Shrinks the font until the text fits; falls back to an ellipsis. */
function fit(ctx: CanvasRenderingContext2D, text: string, maxW: number, weight: number, family: string, size: number, min: number): string {
  let s = size;
  for (; s >= min; s -= 2) {
    ctx.font = `${weight} ${s}px ${family}`;
    if (ctx.measureText(text).width <= maxW) return text;
  }
  ctx.font = `${weight} ${min}px ${family}`;
  let t = text;
  while (t.length > 1 && ctx.measureText(`${t}…`).width > maxW) t = t.slice(0, -1);
  return `${t.trimEnd()}…`;
}

async function loadFonts() {
  try {
    await Promise.all([
      document.fonts.load(`700 64px ${DISPLAY}`, "Rewind 0123456789"),
      document.fonts.load(`500 28px ${BODY}`, "Rewind 0123456789"),
      document.fonts.load(`600 28px ${BODY}`, "Rewind 0123456789"),
    ]);
  } catch { /* fall back to system fonts */ }
}

export async function drawWrapped(canvas: HTMLCanvasElement, s: WrappedStats, theme: CardTheme): Promise<void> {
  await loadFonts();
  canvas.width = CARD_W;
  canvas.height = CARD_H;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const C = PALETTES[theme];
  const typeColor: Record<string, string> = { anime: C.brand, movie: C.music, series: C.call };
  const W = CARD_W, H = CARD_H, PAD = 64;

  // background + soft glows
  const bg = ctx.createLinearGradient(0, 0, W, H);
  bg.addColorStop(0, C.bg0); bg.addColorStop(1, C.bg1);
  ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
  const glow = (x: number, y: number, r: number, color: string) => {
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, color); g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  };
  glow(W - 40, 80, 560, C.glowA);
  glow(40, H - 60, 620, C.glowB);

  // header: logo + wordmark + period
  drawLogo(ctx, PAD, 64, 72, C.brand, C.onBrand);
  ctx.textBaseline = "alphabetic"; ctx.textAlign = "left";
  ctx.fillStyle = C.ink; ctx.font = `700 46px ${DISPLAY}`; ctx.fillText("Rewind", PAD + 92, 115);
  ctx.textAlign = "right"; ctx.fillStyle = C.mute; ctx.font = `600 34px ${BODY}`; ctx.fillText(s.label, W - PAD, 113);
  ctx.textAlign = "left";

  // headline
  const when = s.period === "year" ? s.label : s.label.split(" ")[0];
  ctx.fillStyle = C.ink; ctx.font = `700 112px ${DISPLAY}`;
  ctx.fillText(fit(ctx, `Your ${when},`, W - PAD * 2, 700, DISPLAY, 112, 70), PAD, 292);
  ctx.fillStyle = C.brand; ctx.font = `700 112px ${DISPLAY}`; ctx.fillText("rewound.", PAD, 408);

  // 2 x 2 stat cards
  const top = s.games.top[0];
  const artist = s.music.top_artists[0];
  const byType = s.watched.by_type;
  const kinds = [["anime", "anime"], ["movie", "movies"], ["series", "series"]]
    .filter(([k]) => (byType[k] ?? 0) > 0).map(([k, l]) => `${byType[k]} ${l}`).join(" · ");
  const cards = [
    { label: "Top game", color: C.game, value: top ? top.name : "—", sub: top ? `${hours(top.secs)} h · ${top.sessions} session${top.sessions === 1 ? "" : "s"}` : "No games tracked" },
    { label: "Top artist", color: C.music, value: artist ? artist.name : "—", sub: artist ? `${hours(artist.ms / 1000)} h listened · ${artist.plays} plays` : "No listening tracked" },
    { label: "Time in Discord calls", color: C.call, value: `${hours(s.calls.seconds)} h`, sub: s.calls.count ? `${s.calls.count} call${s.calls.count === 1 ? "" : "s"}` : "No calls tracked" },
    { label: "Finished watching", color: C.brand, value: String(s.watched.total), sub: kinds || "Nothing finished yet" },
  ];
  const gap = 28, cw = (W - PAD * 2 - gap) / 2, ch = 232, y0 = 474;
  cards.forEach((c, i) => {
    const x = PAD + (i % 2) * (cw + gap), y = y0 + Math.floor(i / 2) * (ch + gap);
    ctx.fillStyle = C.surface; roundRect(ctx, x, y, cw, ch, 28); ctx.fill();
    ctx.strokeStyle = C.line; ctx.lineWidth = 2; roundRect(ctx, x, y, cw, ch, 28); ctx.stroke();
    ctx.fillStyle = c.color; ctx.beginPath(); ctx.arc(x + 38, y + 48, 9, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = C.mute; ctx.font = `600 26px ${BODY}`; ctx.fillText(c.label, x + 60, y + 57);
    ctx.fillStyle = C.ink;
    ctx.fillText(fit(ctx, c.value, cw - 56, 700, DISPLAY, 64, 34), x + 28, y + 140);
    ctx.fillStyle = C.mute;
    ctx.fillText(fit(ctx, c.sub, cw - 56, 500, BODY, 26, 20), x + 28, y + 192);
  });

  // finished list
  let y = y0 + ch * 2 + gap + 54;
  ctx.fillStyle = C.ink; ctx.font = `700 34px ${DISPLAY}`;
  ctx.fillText(`Finished this ${s.period}`, PAD, y);
  y += 6;
  const titles = s.watched.titles.slice(0, 5);
  if (!titles.length) {
    ctx.fillStyle = C.mute; ctx.font = `500 28px ${BODY}`; ctx.fillText("Nothing marked as completed yet.", PAD, y + 40);
  }
  titles.forEach((t) => {
    y += 40;
    ctx.fillStyle = typeColor[t.media_type] ?? C.mute; ctx.beginPath(); ctx.arc(PAD + 9, y - 9, 8, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = C.ink; ctx.textAlign = "left";
    ctx.fillText(fit(ctx, t.title, W - PAD * 2 - 150, 600, BODY, 30, 22), PAD + 32, y);
    if (t.rating != null) { ctx.textAlign = "right"; ctx.fillStyle = C.star; ctx.font = `700 28px ${BODY}`; ctx.fillText(`★ ${t.rating}`, W - PAD, y); ctx.textAlign = "left"; }
  });

  // footer
  ctx.textAlign = "center";
  ctx.fillStyle = C.mute; ctx.font = `500 26px ${BODY}`;
  ctx.fillText(`${hours(s.games.total_seconds)} h gaming  ·  ${hours(s.music.ms / 1000)} h listening  ·  ${s.music.plays.toLocaleString()} plays`, W / 2, H - 66);
  ctx.fillStyle = C.faint; ctx.font = `600 22px ${BODY}`;
  ctx.fillText("Made with Rewind", W / 2, H - 32);
  ctx.textAlign = "left";
}

export async function canvasToBase64(canvas: HTMLCanvasElement): Promise<string> {
  const blob: Blob = await new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Couldn't create the image."))), "image/png"));
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}