<div align="center">

# Disney Wand

A webcam photo booth where you draw glowing wand lines in the air with your hand, then print a photo strip.

[![MIT](https://img.shields.io/badge/license-MIT-191919?style=flat-square)](LICENSE)
[![html: no build step](https://img.shields.io/badge/html-no%20build%20step-191919?style=flat-square)](index.html)
[![hand tracking: MediaPipe](https://img.shields.io/badge/hand%20tracking-MediaPipe-191919?style=flat-square)](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker)
[![Live site](https://img.shields.io/badge/live-disney--nu--ashen.vercel.app-191919?style=flat-square&logo=vercel&logoColor=white)](https://disney-nu-ashen.vercel.app)

**Made by [@madsinmaking](https://www.instagram.com/madsinmaking/) on Instagram →**

<a href="https://www.instagram.com/madsinmaking/"><img src="docs/instagram.svg" height="28" alt="Instagram @madsinmaking"></a>

### [▶ Try it live](https://disney-nu-ashen.vercel.app)

<a href="https://disney-nu-ashen.vercel.app"><img src="docs/screenshot.jpg" width="720" alt="Disney Wand"></a>

</div>

## What it does

- **Pick a color:** the colors sit in a rail just outside the picture's right edge. Swipe an open palm left to slide the rail onto the picture, then hold your fingertip on a color until its ring fills. Swipe an open palm right to tuck the rail away again; while it's tucked away, a fingertip can't pick colors (a click or keys 1–7 still can).
- **Draw:** make a fist, then raise your pointer finger. The line comes from the wand on your fingertip.
- **Let go:** open your hand or make a fist. The line and its fairy dust stay put.
- **Blow:** blow to send the sparkles flying. It's read from your face, so there's no microphone.
- **Photo:** rest your chin on one flat hand and hold, or press the round button. You get a four-photo 2x6 strip that prints out, then you can save it (the saved PNG is stamped 600 dpi, so it prints at 2x6 at 100% scale).
- **ID mode:** snap your fingers for the Disney Channel bumper look (white set, solid wand line in your color), and snap again to go back. **I** on the keyboard does the same.
- **Wand ID**, under the colors, shows or hides the Disney ears guide to trace. It fades once you finish a line and comes back after Clear. **Cursor** switches to drawing with the mouse and **Hand** switches back.
- Press **⌘K** (Ctrl+K) for help and keyboard shortcuts.

## Run your own copy

1. **Get the code.** Clone it:

   ```bash
   git clone https://github.com/madisonho/disney-wand.git
   cd disney-wand
   ```

   Or click the green **Code** button above, choose **Download ZIP**, and unzip it.

2. **Start a local server.** The camera only works on `localhost` or HTTPS, so opening the file directly won't work. From the project folder, run:

   ```bash
   python3 -m http.server 8001
   ```

   (Python 3 comes with macOS. On Windows, use `py -m http.server 8001`.)

3. **Open it.** Go to http://localhost:8001 in Chrome or Safari and allow camera access. Hand and face tracking load from a CDN, so you need to be online.

4. **Put it online (optional).** Import the repo on [Vercel](https://vercel.com/new) or any static host. There's no build step, so the default settings work.

## Files

- `index.html` is the whole booth: styles, hand and face tracking, drawing, and the photo strip.
- `art/` holds the watercolor look: `backdrop.jpg` (the night-sky background), the torn-paper pieces the controls sit on (`paper-*.webp`), the step washes and castle vignette on the help screen. All of it is original and painted by `tools/paint_watercolor.py` (`python3 tools/paint_watercolor.py`, needs numpy, scipy and Pillow). Bump the `?v=` tags in `index.html` after repainting so browsers don't show stale art.
- `favicon.svg`, `favicon-32.png` and `apple-touch-icon.png` are the black Mickey-ears tab icon.
- `palette/` holds the watercolor color swatches and shutter. See `palette/README.md`.

## Tuning

All in `index.html`:

- `COLORS` holds the wand colors (hue and saturation).
- `FOLDED`, `RAISED` and `ARM_MS` set how the fist-then-point gesture is read.
- `brushSize` and `wandWidth()` set line thickness; `drawTube()` holds the glow layers.
- `SHOTS` is the number of photos on the strip.
- `handleFace()` decides what counts as a blow (`BLOW_HOLD_MS` is how long the lips stay pursed, `BLOW_LIP_GAP` how far apart they must be).

## Credits

- Hand and face tracking: [MediaPipe Tasks Vision](https://ai.google.dev/edge/mediapipe) (Apache 2.0), loaded from a CDN.
- `fonts/waltograph-logo.otf`: Waltograph by mickeyavenue.com, under its own [noncommercial license](fonts/waltograph-license.txt), not MIT. Keep `fonts/waltograph.txt` and `fonts/waltograph-license.txt` with it.
- This is a fan project. It isn't affiliated with or endorsed by Disney.

## License

[MIT](LICENSE). Made by [@madsinmaking](https://www.instagram.com/madsinmaking/). If you post something made with this, please tag so that I can see!
