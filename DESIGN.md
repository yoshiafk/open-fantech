# OpenFantech Design Direction

**Product:** OpenFantech (`open-fantech`)
**Type:** Calm multi-peripheral Windows desktop utility (PySide6 native shell + optional `--web` mode)
**Audience:** Fantech peripheral owners who want clear everyday controls with optional technical details tucked out of the way.

## Design Read

Reading this as: calm desktop peripheral studio (**OpenFantech**) in a **Washi & Moss** editorial stationery and gallery language (warm unbleached rice paper, porcelain mats, sumi ink, Forest Moss accent, Light default with Slate-Sage Dark mode), dial **ENERGY 2 / RHYTHM 2 / MOTION 1**.

## Identity Motif

- Warm unbleached washi canvas (`#F5F2EB`) with soft porcelain mat cards (`#FDFCF9`) separated by whisper hairlines (`#DFD9CE`) and generous gallery whitespace.
- Deep Forest Moss (`#2B594B` light / `#2F6B59` dark) as the single deliberate brand accent, paired with warm clay ochre (`#8C5B1A` light / `#D7A964` dark) strictly for secondary plot series.
- Editorial plain-language copy: zero protocol names, register addresses, or redundant card subtitles on primary screens. Technical readouts live inside collapsed **Advanced** sections.
- Ceramic OpenFantech emblem: warm ivory squircle, subtle stone bezel, sumi-ink open ring, and a Forest Moss calibration notch.

## Color System (WCAG AA Verified, 28/28 Pairs)

### Light Mode (Default: Washi & Moss)

| Token | Hex | Role | Verified Ratio |
| :--- | :--- | :--- | :--- |
| `bg` | `#F5F2EB` | Unbleached washi canvas | Text: 15.40:1 |
| `card` | `#FDFCF9` | Soft porcelain card surface | Text: 16.79:1 |
| `surface` | `#EDE8DF` | Warm linen recessed surface | Text: 14.11:1 |
| `surface_alt` | `#E3DDD2` | Gentle hover stone | Structural |
| `border` | `#DFD9CE` | Whisper hairline divider | Structural |
| `border_strong` | `#868076` | Interactive control edge | 3.82:1 on `card` |
| `text` | `#1C1B18` | Deep sumi ink | Primary copy |
| `muted` | `#5E5A52` | Warm stone secondary text | 6.69:1 on `card`, 5.62:1 on `surface` |
| `accent` | `#2B594B` | Forest Moss primary fill | `#FFFFFF` text: 7.97:1 |
| `accent_hover` | `#21473C` | Forest Moss hover fill | High contrast |
| `accent_text` | `#255043` | Accent label and link text | 8.87:1 on `card`, 7.46:1 on `surface` |
| `accent_glow` | `#2B594B` | Keyboard focus ring | Clear visibility |
| `accent_bg` | `#E6EFEA` | Soft sage wash | Contextual |
| `cyan` | `#8C5B1A` | Warm ochre secondary plot series | 4.75:1 on `surface` |
| `purple` | `#255043` | Alias for `accent_text` | 8.87:1 on `card` |
| `green` / `green_bg` | `#1E5631` / `#E2F0E6` | Connected status | 7.34:1 |
| `amber` / `amber_bg` | `#7C4A03` / `#F9EEDB` | Ready, standby, or recording | 6.44:1 |
| `red` / `red_bg` | `#8C2318` / `#F9E4E1` | Error or disconnect fault | 7.27:1 |
| `canvas_bg` | `#F0ECE3` | Diagram and log inset | Base |
| `shell_fill` / `shell_stroke` | `#ECE7DD` / `#9A9488` | Hardware illustration body | Structural |

### Dark Mode (Slate & Sage)

| Token | Hex | Role | Verified Ratio |
| :--- | :--- | :--- | :--- |
| `bg` | `#151716` | Deep slate sumi canvas | Text: 15.26:1 |
| `card` | `#1C1F1D` | Matte dark ceramic card | Text: 14.08:1 |
| `surface` | `#242826` | Charcoal moss recessed surface | Text: 12.65:1 |
| `surface_alt` | `#2E3330` | Hover surface | Structural |
| `border` | `#313734` | Hairline divider | Structural |
| `border_strong` | `#6B736E` | Interactive control edge | 3.41:1 on `card` |
| `text` | `#EFECE4` | Warm parchment ink | Primary copy |
| `muted` | `#A6A298` | Warm stone grey secondary text | 6.53:1 on `card`, 5.86:1 on `surface` |
| `accent` | `#2F6B59` | Deep Sage primary fill | `#FFFFFF` text: 6.23:1 |
| `accent_hover` | `#397E69` | Deep Sage hover fill | High contrast |
| `accent_text` | `#84C3AE` | Eucalyptus accent text | 8.23:1 on `card`, 7.39:1 on `surface` |
| `accent_glow` | `#84C3AE` | Keyboard focus ring | Clear visibility |
| `accent_bg` | `#1D2D27` | Subtle moss wash | Contextual |
| `cyan` | `#D7A964` | Sand ochre secondary plot series | 6.93:1 on `surface` |
| `purple` | `#84C3AE` | Alias for `accent_text` | 8.23:1 on `card` |
| `green` / `green_bg` | `#7BD89E` / `#182C21` | Connected status | 8.56:1 |
| `amber` / `amber_bg` | `#F0BE6B` / `#2E2514` | Ready, standby, or recording | 8.83:1 |
| `red` / `red_bg` | `#F28B82` / `#311B1A` | Error or disconnect fault | 6.75:1 |
| `canvas_bg` | `#181B19` | Diagram and log inset | Base |
| `shell_fill` / `shell_stroke` | `#232725` / `#59615C` | Hardware illustration body | Structural |

## Typography, Spacing & Radius

- **UI typeface:** `"Segoe UI", system-ui, sans-serif` (clean native Windows legibility).
- **Numeric readouts:** `"Cascadia Mono", "Consolas", monospace` for live Hz, DPI, and trigger values so numbers stay steady while updating.
- **Radius scale:** `14px` gallery cards, `10px` buttons, inputs, and tab hosts, `8px` status badges, `4px` progress bars.
- **Elevation:** Flat warm hairlines and generous whitespace instead of shadows or frosted glass.

## Written Decisions (R-31)

- **Light default with Dark toggle (R-21):** Warm rice paper and Forest Moss read calm and inviting in daylight desktop use; Slate-Sage Dark mode keeps the same ceramic harmony at night.
- **Single Forest Moss accent (R-29):** One natural accent anchors active states, primary buttons, and connected artwork across all peripherals.
- **Plain-language copy:** Everyday words (`Devices`, `Controller`, `Mouse`, `Camera`, `Settings`, `Lighting`, `Picture`, `Microphone`) replace vendor and protocol jargon (`EEPROM`, `UVC`, `GATT`, `PnP`, `dBFS`, hex registers).
- **Progressive disclosure:** Polling sparklines, packet intervals, raw event logs, Bluetooth logs, and Windows hardware tables live inside collapsed **Advanced** sections so default views stay airy and readable.
- **RHYTHM 2 composition:** The Devices gallery displays larger sculptural line-art mats with clear separation between connected devices and standby setup tiles.
- **MOTION 1 restraint:** Crisp hover, pressed, and disclosure toggles only; zero looping pulses; full `prefers-reduced-motion: reduce` support on the web UI.
- **Icons (R-04):** Crisp `QPainter` nav icons avoid icon-font bloat and embed real live connection dots inside each peripheral icon.
