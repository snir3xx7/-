# 03 · Color and audio

# Part A: Color (Lumetri)

## Set up color management first

1. **Project settings > Color**: for most work leave the working space at Rec. 709 and turn
   on **Auto Detect Log Video Color Space**. Premiere then converts recognized Log footage
   (S-Log, C-Log, V-Log and others) and HDR (iPhone HLG) to the sequence automatically with
   accurate transforms, so a technical LUT is not needed.
2. Turn on **Auto Tone Map Media** when HDR or Log clips sit in a Rec. 709 sequence.
3. The display gamma setting should match the destination: 2.4 for broadcast, and the
   default for web/computer viewing. A mismatch causes contrast and saturation shifts after
   export.
4. If a clip shows "Not Color Managed" (Lumetri > Settings), add a technical LUT manually.
5. 3D LUT interpolation: Tetrahedral (best quality; needs GPU acceleration).
6. Per clip: right-click > `Modify > Color` to override the input color space.

## The Lumetri Color panel (Color workspace, Alt+Shift+5)

| Section | What it does |
|---|---|
| Basic Correction | Input LUT, White Balance (Temperature, Tint), Tone (Exposure, Contrast, Highlights, Shadows, Whites, Blacks), Saturation, Auto |
| Creative | Look (creative LUT), Intensity, Faded Film, Sharpen, Vibrance, Saturation, shadow/highlight tint |
| Curves | RGB curves, plus Hue vs Sat, Hue vs Hue, Hue vs Luma, Luma vs Sat, Sat vs Sat |
| Color Wheels & Match | Shadows / Midtones / Highlights wheels, Comparison View, Apply Match |
| HSL Secondary | Key a colour range (skin, sky, logo) and adjust only that |
| Vignette | Amount, Midpoint, Roundness, Feather |

Tone controls in short:
- Exposure: overall brightness. Contrast: mostly midtones.
- Highlights / Shadows: recover bright or dark detail with minimal clipping.
- Whites / Blacks: set the white and black clip points.
- White balance: eyedropper on something that should be neutral (Ctrl/Cmd-click averages a
  5x5 area), or manually: Temperature until red and blue match on the parade, then Tint
  until green matches.

## Read the scopes, not just the screen

Open `Window > Lumetri Scopes`. Right-click to choose:
- **Waveform (Luma)**: brightness from 0 (black) to 100 (white). Keep important detail
  inside the range. Skin usually sits around 50–70 IRE (darker skin lower).
- **RGB Parade**: R, G, B side by side. Neutral blacks and whites mean the three channels
  line up at the bottom and top.
- **Vectorscope**: hue and saturation. Skin tones of all ethnicities fall near the
  **skin tone line** (between red and yellow). Saturation too far toward the edge risks
  becoming illegal.

## Professional grading order

1. RAW: adjust Source Settings first (Effect Controls > Source tab).
2. **Correct** each shot (primary): blacks, whites, then midtones, then white balance.
   Pick a "hero shot" that represents most of the scene (not the best-looking one) and
   correct it first.
3. **Match** the others to it: Comparison View (side-by-side or split) and **Apply Match**
   (Color Wheels & Match), then fine-tune by hand.
4. **Secondaries**: HSL Secondary for skin, sky and foliage; mask-tracked Lumetri for faces
   or areas.
5. **Look**: creative LUT or grade on an **adjustment layer** above the scene (Intensity to
   taste).
6. **Legal levels**: a final adjustment layer with **Video Limiter** (for example clip at
   100 IRE, or the broadcast preset). Turn on Gamut Warning to see clipped pixels, fix them
   in the grade, and **switch the warning off before export**.

Tips:
- Multiple Lumetri instances per clip are fine (for example one for correction and one for
  a masked secondary). Rename them in Effect Controls.
- If you key with HSL Secondary, do it early: the key reads the pixels after the sections
  above it, so later exposure changes break the key.
- LUT workflow: put a Log-to-709 LUT in Creative > Look (not Input LUT) so you can balance
  "under the LUT" without clipping.
- Global FX Mute (Program Monitor button) shows the image without effects for fast A/B.
- Save looks as presets (Effect Controls > right-click > Save Preset) or export a .cube
  LUT from Lumetri.

# Part B: Audio

## Track layout convention

A1–A2 dialogue, A3–A4 sound effects and ambience, A5–A6 music. Name the tracks. Keep
dialogue mono (or dual mono); music stereo.

## Essential Sound panel (Audio workspace, Alt+Shift+3)

1. Select clips and tag a type: **Dialogue, Music, SFX, Ambience**. Recent versions
   auto-tag. Each type shows only the relevant tools.
2. **Dialogue** (typical order):
   - Loudness > **Auto-Match**: levels the clip to dialogue standard (shown in LUFS).
   - Repair: **Reduce Noise**, **Reduce Rumble**, **DeHum** (50 Hz in Europe, Israel and
     most of the world; 60 Hz in North America), **DeEss** (harsh S), **Reduce Reverb**.
     Use only what you need; too much makes the voice sound underwater.
   - **Enhance Speech** (AI) for poor recordings: one click, then use the Mix amount.
   - Clarity: Dynamics (compression), EQ presets (for example Vocal Presence), Enhance.
3. **Music**: Loudness Auto-Match, then **Ducking**: Duck Against Dialogue, set
   Sensitivity, Duck Amount (for example −15 to −20 dB), Fade Duration and Fade Position,
   then **Generate Keyframes**. Keep **Auto-update keyframes** on so ducking follows edits.
   Manual keyframe edits turn auto-update off.
4. Duration remix (Music > Duration): **Remix** stretches or shortens a song to the length
   you need, with musical cuts.

## Levels and loudness targets

| Delivery | Integrated loudness | True peak |
|---|---|---|
| YouTube, web, social | about −14 LUFS | ≤ −1 dBTP |
| Podcasts | about −16 LUFS (stereo) | ≤ −1 dBTP |
| Broadcast EBU R128 | −23 LUFS | ≤ −1 dBTP |
| Broadcast US ATSC A/85 | −24 LKFS | ≤ −2 dBTP |

Rough mix levels: dialogue peaks around −6 to −10 dBFS; music under dialogue roughly −18 to
−24 dB; nothing should clip at 0. Measure with the **Loudness Radar** or the
**Loudness Meter** effect on the Master track, or use the export Loudness Normalization
option.

## Clip vs track mixing

- Clip volume: Effect Controls > Volume, the rubber band on the clip (Ctrl-click adds a
  keyframe), or Audio Gain `G` (gain before effects; use it to bring quiet clips up to a
  workable level).
- **Audio Clip Mixer** (Shift+9): per-clip faders.
- **Audio Track Mixer** (Shift+6): per-track faders, pan, track effects (EQ, compressor,
  limiter on the whole track) and **submixes** (route all dialogue tracks to a Dialogue
  submix, all music to a Music submix; like an adjustment layer for audio).
- Automation modes: Off, Read, Latch, Touch, Write. Use Touch or Latch to "ride" the music
  fader live during playback.
- Master track: a Hard Limiter (or Dynamics limiter) at −1 dB as a safety net.

## Common audio fixes

- Audio only in one ear: right-click > `Audio Channels` (Shift+G) and map to mono, or use
  the `Fill Left with Right` / `Fill Right with Left` effects.
- Clicks at cuts: add a 2–4 frame Constant Power crossfade (Ctrl+Shift+D on the cut).
- Room tone: keep a few seconds of silence from location and lay it under the dialogue
  edits so the background never drops to dead silence.
- Sync drift: unlink, nudge with Alt+Left/Right (Cmd+Left/Right), relink.

Try it: take one interview clip and one music track. Tag them, Auto-Match both, reduce the
noise, duck the music and measure the master at −14 LUFS.
