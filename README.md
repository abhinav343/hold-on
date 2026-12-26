# Hold On

A webcam page that watches your hand and beeps before you touch the wrong part.

![A recorded reach on the page. The hand is about to touch part 5, but part 6 is the right one.](docs/page.png)

You draw a box around each part on your table and put them in order. A small network guesses which part your hand is
going to, about 30 times a second, in the browser. If it's sure you're heading for the wrong one, it beeps.

No video leaves your computer. The hand tracker, MediaPipe, also tries to send Google a usage log every minute, so the
page tells the browser to block every request to another site.

I built it to answer one question: can a camera tell early enough for a beep to stop you?

## Results

Sometimes. I trained on recordings of 27 people and scored it once on 13 others. A warning counts as **in time** if it
comes at least 0.35 s before the touch: 0.25 s to stop a moving hand and 0.1 s for the camera and sound.

| Method | Wrong reaches warned in time | 95% range | Beeps at correct reaches |
|---|---|---|---|
| Closest part | 10% | 5% to 14% | 3% |
| Where the hand is heading | 5% | 1% to 9% | 5% |
| Direction since the start | 11% | 5% to 16% | 7% |
| Logistic model | 23% | 11% to 32% | 5% |
| **Small network (on the page)** | **33%** | 13% to 49% | 4% |

- **Short reaches beat it.** With parts in bins it warned in time on 49% of wrong reaches. With parts loose on the
  table, where a reach takes about half a second, it managed 4%. The closest-part rule got 11% there.
- **Waiting is what kills it.** If the answer takes 0.3 s instead of 0.1 s, 33% drops to 8%. At 0.5 s it's 3%. An
  online model that takes a second to answer can't do this job.
- **Fewer pictures hurt less.** Five a second gave 27%, against 33% for thirty.
- **Put the camera above.** From above it did as well as a depth camera (33%). From the front it got 19%.
- **It's usually right, just late.** It spotted 99% of wrong reaches before the touch.

I wrote [six claims](docs/plan.md) before opening the held-back people, and all six held. The full numbers are in
[data/results/final.json](data/results/final.json).

## What this doesn't show

- Nobody in the recordings was making a mistake. I took normal reaches and treated a different part as the right one.
  Real mistakes may look different.
- The camera views are worked out from depth and marker recordings. They aren't webcam video.
- Moving your hand back can set it off. The page treats the spot your hand set off from as one more harmless place to go.
  I played the training reaches backwards to check: it beeped on 2% of them with bins and 4% on the table. Without that
  spot it was 9% and 15%. Real ways back may differ.
- The hand tracker can lose a fast hand. With a drawn hand as the video, its default settings lost most of a quick
  reach, so I lowered them. I haven't measured this with real hands.
- 13 people is few, which is why the ranges are wide.

Don't use it for anything that could hurt you, such as mains wiring or blades.

## How it works

1. Each reach becomes 15 numbers per part, such as how far away the part is, how directly the hand points at it, and
   whether the hand is slowing down. They don't depend on the camera's distance, rotation or mirroring.
2. The same small network scores every part, so it works with any number of parts in any layout.
3. The scores become probabilities. The alarm goes off when one wrong part passes a level chosen on the training people
   so that at most 5% of correct reaches would set it off.

The page has its own JavaScript copy of steps 1 to 3. A test checks that it gives the same numbers as the Python code.

## Run it

The page:

```
python -m http.server 8000 --directory site
```

Then open http://localhost:8000.

The study (I used Python 3.14, and some tests need Node):

```
pip install -r requirements.txt
pytest
python -m holdon.download
python -m holdon.study dev
```

`python -m holdon.live` repeats the check on moving your hand back.

`python -m holdon.study final` won't run while `data/results/final.json` exists, so that the held-back people are scored
only once. Delete that file to repeat it.

`node tests/walkthrough.mjs` opens the page in Chrome with a drawn hand as the camera and tries a wrong reach and a right one.
Add `--rounds` for the 20-round test, or `--controls` for the boxes and buttons and for what happens when the camera fails.

## Data and credits

- [HA4M-THMS](https://doi.org/10.5281/zenodo.18363094), CC BY 4.0: people assembling a gear train. `site/replays.json`
  holds 40 reaches from it, cut out and turned into a view from above.
- [Sequential reaching movements with coarticulation](https://doi.org/10.6084/m9.figshare.31188148) by Cuevas Rivera,
  Szpilska and Kiebel, CC BY 4.0: used only to check that the method carries over to another lab.
- [Wolf and others, 2021](https://doi.org/10.1109/ismar52148.2021.00031) warned people before a wrong grab with a headset
  that tracks the eyes. This project asks what a plain camera can do.
- Time to stop a reach: [Mirabella and others, 2006](https://doi.org/10.1007/s00221-006-0456-0), and later studies.
- Hands are found with [MediaPipe](https://github.com/google-ai-edge/mediapipe) (Apache 2.0). The typeface is Sofia Sans
  (SIL Open Font License).

My code is under the [MIT licence](LICENSE).
