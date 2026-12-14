# THE HUMAN ZOO

The animals are the visitors. The humans are the exhibits. Powered by
[Open Delirium++](https://github.com/apikun/Open-Delirium-PlusPlus) — real
Euphoria-style active ragdolls, no game required, CPU only.

## What happens each day

- **GATES OPEN** — animal visitors walk in through the gate and find their
  viewing spots (the pug takes its time; it is a pug).
- **FEEDING TIME** — feed crates are tossed over the fences into the pens.
  The humans inside react physically. Anything that falls is logged.
- **THE PUG MEETS DAD** — the pug taps the glass of Pen A. Three times. Dad
  is a 77.7 kg physics humanoid, so this is an escalating experiment.

Every fall, poke, arrival and crate landing is written to
`day_N_incidents.jsonl`, and every day renders to `day_N.mp4`
(isometric capsule view, 30 fps).

## Run it on Google Colab (no setup needed)

1. Open <https://colab.research.google.com> and click **New notebook**.
2. Click into the first code cell and paste **both lines**:

```
!test -d /content/odp || git clone --depth 1 -b zoo-week https://github.com/apikun/Open-Delirium-PlusPlus.git /content/odp
!bash /content/odp/zoo/run_zoo.sh
```

3. Press the **play** button on the cell (or Ctrl+Enter).
4. Wait roughly 15-25 minutes. Keep the tab open. You will see each day's
   progress printed under the cell.
5. When it prints `DONE: 7/7 day videos ...`, click the **folder icon** on the
   left edge of Colab, open the `output` folder, and download
   `zoo_videos.zip` (or the individual `day_1.mp4` ... `day_7.mp4`).

If the Colab session dies halfway: just run the same cell again. Finished
days are skipped, it continues where it stopped.

## Run it locally (Linux, x86_64)

```sh
git clone --depth 1 -b zoo-week https://github.com/apikun/Open-Delirium-PlusPlus.git
cd Open-Delirium-PlusPlus
bash zoo/run_zoo.sh
```

Needs: Python 3.10+, `pip install pillow`, and `ffmpeg` on PATH.
No GPU, no game, no compiling — the prebuilt `SDK/bin/linux/libdelirium_room.so`
does all the physics.

## Options

```sh
python3 zoo/director.py --day 3 --seed 11 --seconds 120 --visitors 8 --out output
```

- `--seed` — same seed = the exact same day replays; change it for an
  alternate timeline.
- `--seconds` — length of the simulated day in sim-seconds (default 90).
- `--visitors` — animal visitors (default 8; first 3 are the pug, sheep and
  cow, the rest wander).

## Honest notes

- 90 sim-seconds per day is the **proof scale** (M1). Full 8-hour zoo days are
  the next milestone; the benchmark says the full opening-hours week is about
  6-7 hours of compute at the current roster.
- The no-game physics profile is *provisional* (upstream's own wording).
- Animal locomotion uses the mode-1 RDR2-reconstruction brain with the
  documented env gates (`HORSE_BRAIN=ours`, `HORSE_OURSWALK=1`) and a
  per-species walk lean (`HORSE_WALKLEAN`, flipped per animal each step).
  The authored mode-0 controller is a pose-hold model and cannot walk.
- GPL-3.0-only, same as upstream.
